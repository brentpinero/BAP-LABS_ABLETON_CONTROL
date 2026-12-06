//! plughost_bridge — C ABI over plughost (see plughost_bridge.h) so the C++ engine can host
//! plugins out of process. A `Bridge` lives on the control thread; an `Rt` (plughost's
//! RealtimeEndpoint) lives on the audio thread and is never blocked, locked or allocated in.

use std::collections::HashMap;
use std::ffi::{CStr, c_char};
use std::path::Path;
use std::sync::Mutex;
use std::time::Instant;

use plughost::{
    AutomationEvent, ParameterChange, BlockContext, Chain, ChainSlot, Event, Events, Layout, PluginKind, PluginRef, ProcessMode,
    RealtimeConfig, RealtimeEndpoint, RealtimeOutput, Scanner, SpawnOptions, Transport,
};
use serde::Deserialize;

/// One plugin of a chain.
#[derive(Deserialize, Clone)]
struct SlotJob {
    #[serde(default = "vst3")]
    format: String,
    bundle: Option<String>,
    class_name: Option<String>,
    class_index: Option<usize>,
    au: Option<[String; 3]>,
    component_state: Option<String>,
    preset: Option<String>,
}

fn vst3() -> String { "vst3".into() }

/// One plugin (the fields of a slot), or a serial chain of `slots` in ONE helper process.
#[derive(Deserialize)]
struct Job {
    #[serde(flatten)]
    single: SlotJob,
    slots: Option<Vec<SlotJob>>,
    sr: f64,
    block: usize,
    #[serde(default)]
    realtime: bool,
}

pub struct Bridge {
    chain: Chain,
    plugins: Vec<PluginRef>,
    name: String,
    vendor: String,
    instrument: bool,
    inputs: usize,
    outputs: usize,
    sr: f64,
    snapshot: Option<Vec<ChainSlot>>,
    automation: Vec<AutomationEvent>,
    lent: Vec<u8>,    // bytes handed to the caller (state or parameter JSON); valid until the next lend
    produced: Events,
    error: std::ffi::CString,
}

pub struct Rt {
    endpoint: RealtimeEndpoint,
    sr: f64,
    inputs: usize,   // 0, 1 or 2
    outputs: usize,  // 1 or 2
    events: Events,
    produced: Events,
    automation: Vec<AutomationEvent>,   // reserved up front: the audio thread never allocates
}

/// One parameter change inside a block: `value` (normalized 0..1) for parameter `id` of the
/// plugin in `slot`, from sample `offset`.
#[repr(C)]
pub struct PhParam {
    slot: u32,
    offset: u32,
    id: u64,
    value: f64,
}

/// The most parameter changes one block carries; more are dropped.
const MAX_AUTOMATION: usize = 1024;

/// Fills `out` (reserved for MAX_AUTOMATION, so no allocation) from the C array.
fn fill_automation(out: &mut Vec<AutomationEvent>, ptr: *const PhParam, n: u32, frames: usize) {
    out.clear();
    if ptr.is_null() || n == 0 {
        return;
    }
    for p in unsafe { std::slice::from_raw_parts(ptr, n as usize) }.iter().take(MAX_AUTOMATION) {
        if (p.offset as usize) < frames && p.value.is_finite() {
            out.push(AutomationEvent::new(p.slot as usize, ParameterChange::new(p.id, p.offset as usize, p.value.clamp(0.0, 1.0))));
        }
    }
}

#[repr(C)]
pub struct PhMidi {
    offset: u32,
    status: u8,
    data1: u8,
    data2: u8,
    _pad: u8,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct PhTransport {
    tempo: f64,
    sample_position: i64,
    playing: i32,
}

fn describe(error: &dyn std::error::Error) -> String {
    let mut text = error.to_string();
    let mut cause = error.source();
    while let Some(e) = cause {
        text = format!("{text}: {e}");
        cause = e.source();
    }
    text
}

fn au_class_id(codes: &[String; 3]) -> String {
    codes.iter().flat_map(|c| c.as_bytes().iter().take(4).map(|b| format!("{b:02X}")).collect::<Vec<_>>()).collect()
}

/// A VST3 .vstpreset holding one component state (same layout as host_rs's).
fn vstpreset(class_id: &str, component: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(component.len() + 80);
    out.extend_from_slice(b"VST3");
    out.extend_from_slice(&1i32.to_le_bytes());
    out.extend_from_slice(class_id.as_bytes());
    out.extend_from_slice(&(48 + component.len() as i64).to_le_bytes());
    out.extend_from_slice(component);
    out.extend_from_slice(b"List");
    out.extend_from_slice(&1i32.to_le_bytes());
    out.extend_from_slice(b"Comp");
    out.extend_from_slice(&48i64.to_le_bytes());
    out.extend_from_slice(&(component.len() as i64).to_le_bytes());
    out
}

const STATE_MAGIC: &[u8; 4] = b"PHS1";

/// A chain's state as one blob: magic, slot count, then each slot's native preset
/// (.vstpreset / .aupreset bytes) behind its length. Little-endian.
fn pack_state(presets: &[Vec<u8>]) -> Vec<u8> {
    let mut out = Vec::with_capacity(8 + presets.iter().map(|p| p.len() + 8).sum::<usize>());
    out.extend_from_slice(STATE_MAGIC);
    out.extend_from_slice(&(presets.len() as u32).to_le_bytes());
    for p in presets {
        out.extend_from_slice(&(p.len() as u64).to_le_bytes());
        out.extend_from_slice(p);
    }
    out
}

fn unpack_state(blob: &[u8]) -> Result<Vec<&[u8]>, String> {
    let bad = || "not a plughost bridge state".to_string();
    if blob.len() < 8 || &blob[..4] != STATE_MAGIC { return Err(bad()); }
    let count = u32::from_le_bytes(blob[4..8].try_into().unwrap()) as usize;
    let mut rest = &blob[8..];
    let mut presets = Vec::new();
    for _ in 0..count {
        if rest.len() < 8 { return Err(bad()); }
        let len = u64::from_le_bytes(rest[..8].try_into().unwrap()) as usize;
        rest = &rest[8..];
        if rest.len() < len { return Err(bad()); }
        presets.push(&rest[..len]);
        rest = &rest[len..];
    }
    if rest.is_empty() { Ok(presets) } else { Err(bad()) }
}

fn context(frames: usize, t: PhTransport, sr: f64) -> BlockContext {
    let ctx = BlockContext::new(frames);
    if t.tempo <= 0.0 {
        return ctx;
    }
    let mut transport = Transport::new(t.sample_position, t.playing != 0);
    transport.tempo = Some(t.tempo);
    transport.beat_position = Some(t.sample_position as f64 / sr * t.tempo / 60.0);
    ctx.with_transport(transport)
}

/// Fills `events` (reserved for one block, so no allocation) from the C array.
fn fill_events(events: &mut Events, ptr: *const PhMidi, n: u32) -> bool {
    events.clear();
    if ptr.is_null() || n == 0 {
        return true;
    }
    let raw = unsafe { std::slice::from_raw_parts(ptr, n as usize) };
    raw.iter().all(|m| events.push(Event::midi(m.offset as usize, [m.status, m.data1, m.data2])).is_ok())
}

/// Borrowed channel slices from C pointer arrays.
unsafe fn slices<'a>(ptrs: *const *const f32, n: usize, frames: usize) -> Vec<&'a [f32]> {
    if ptrs.is_null() { return Vec::new(); }
    (0..n).map(|i| unsafe { std::slice::from_raw_parts(*ptrs.add(i), frames) }).collect()
}

unsafe fn slices_mut<'a>(ptrs: *const *mut f32, n: usize, frames: usize) -> Vec<&'a mut [f32]> {
    (0..n).map(|i| unsafe { std::slice::from_raw_parts_mut(*ptrs.add(i), frames) }).collect()
}

/// VST3 bundle scans, once per bundle per process: bridges open on several threads at once
/// (one helper per track), and each scan spawns a helper of its own.
static SCANS: Mutex<Option<HashMap<String, Vec<(PluginRef, String)>>>> = Mutex::new(None);

fn resolve(helper: &Path, slot: &SlotJob) -> Result<PluginRef, String> {
    if slot.format == "au" {
        return Ok(PluginRef::audio_unit(au_class_id(slot.au.as_ref().ok_or("au job without codes")?)));
    }
    let bundle = slot.bundle.as_ref().ok_or("vst3 job without bundle")?;
    let mut scans = SCANS.lock().unwrap_or_else(|e| e.into_inner());
    let scans = scans.get_or_insert_with(HashMap::new);
    if !scans.contains_key(bundle) {
        let cache = std::env::temp_dir().join(format!("ph-bridge-scan-{}.json", std::process::id()));
        let scanned = Scanner::new(helper, &cache).retry(Path::new(bundle)).map_err(|e| describe(&e))?;
        let _ = std::fs::remove_file(&cache);
        let classes: Vec<_> = scanned.plugins().into_iter().map(|(p, i)| (p, i.name.clone())).collect();
        if classes.is_empty() {
            return Err(format!("no class in {bundle}: {:?}", scanned.outcome));
        }
        scans.insert(bundle.clone(), classes);
    }
    let classes = &scans[bundle];
    let found = match &slot.class_name {
        Some(name) => classes.iter().find(|(_, n)| n == name),
        None => classes.get(slot.class_index.unwrap_or(0)),
    };
    found.map(|(p, _)| p.clone()).ok_or(format!("no class {:?} in {bundle}", slot.class_name))
}

fn open(helper: &Path, job: &Job) -> Result<Bridge, String> {
    let specs = job.slots.clone().unwrap_or_else(|| vec![job.single.clone()]);
    let plugins = specs.iter().map(|s| resolve(helper, s)).collect::<Result<Vec<_>, _>>()?;
    let slots: Vec<ChainSlot> = plugins.iter().cloned().map(ChainSlot::new).collect();
    let mut chain = Chain::spawn(helper, &slots, &SpawnOptions::default()).map_err(|e| describe(&e))?;
    let infos = chain.plugins().to_vec();
    let instrument = infos[0].kind == PluginKind::Instrument;   // an instrument can only lead
    let mode = if job.realtime { ProcessMode::Realtime } else { ProcessMode::Offline };
    let mut prepared = None;
    let mut last = String::new();
    for layout in [Layout::Stereo, Layout::Mono] {
        let input = if instrument { Layout::None } else { layout };
        match chain.main_bus_config(job.sr, job.block, input, &vec![layout; infos.len()])
            .and_then(|c| chain.prepare_audio(&c.with_mode(mode)))
        {
            Ok(_) => { prepared = Some(layout.channels()); break; }
            Err(e) => last = describe(&e),
        }
    }
    let outputs = prepared.ok_or(last)?;
    for (i, (spec, plugin)) in specs.iter().zip(&plugins).enumerate() {
        if let Some(p) = &spec.preset {
            let bytes = std::fs::read(p).map_err(|e| e.to_string())?;
            chain.import_preset(i, &bytes).map_err(|e| describe(&e))?;
        }
        if let Some(p) = &spec.component_state {
            let state = std::fs::read(p).map_err(|e| e.to_string())?;
            chain.import_preset(i, &vstpreset(plugin.id().class_id().as_str(), &state)).map_err(|e| describe(&e))?;
        }
    }
    let name = infos.iter().map(|i| i.name.as_str()).collect::<Vec<_>>().join(" > ");
    Ok(Bridge {
        chain, plugins, name, vendor: infos[0].vendor.clone(), instrument,
        inputs: if instrument { 0 } else { outputs }, outputs, sr: job.sr,
        snapshot: None, automation: Vec::with_capacity(MAX_AUTOMATION), lent: Vec::new(), produced: Events::for_block(), error: Default::default(),
    })
}

fn write_out(s: &str, out: *mut c_char, len: usize) -> i32 {
    if out.is_null() || len == 0 { return -1; }
    let bytes = s.as_bytes();
    let n = bytes.len().min(len - 1);
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), out as *mut u8, n);
        *out.add(n) = 0;
    }
    if n < bytes.len() { -1 } else { 0 }
}

impl Bridge {
    fn fail(&mut self, msg: String) -> i32 {
        self.error = std::ffi::CString::new(msg.replace('\0', " ")).unwrap_or_default();
        -1
    }

    /// Keeps `bytes` alive for the caller to copy; null (with the error set) on failure.
    fn lend(&mut self, bytes: Result<Vec<u8>, String>, len_out: *mut usize) -> *const u8 {
        match bytes {
            Ok(bytes) => {
                self.lent = bytes;
                if !len_out.is_null() { unsafe { *len_out = self.lent.len() } }
                self.lent.as_ptr()
            }
            Err(e) => { self.fail(e); std::ptr::null() }
        }
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_open(helper: *const c_char, job_json: *const c_char, err: *mut c_char, err_len: usize) -> *mut Bridge {
    let result = (|| {
        let helper = unsafe { CStr::from_ptr(helper) }.to_str().map_err(|e| e.to_string())?;
        let json = unsafe { CStr::from_ptr(job_json) }.to_str().map_err(|e| e.to_string())?;
        let job: Job = serde_json::from_str(json).map_err(|e| e.to_string())?;
        open(Path::new(helper), &job)
    })();
    match result {
        Ok(b) => Box::into_raw(Box::new(b)),
        Err(e) => { write_out(&e, err, err_len); std::ptr::null_mut() }
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_close(b: *mut Bridge) {
    if !b.is_null() { drop(unsafe { Box::from_raw(b) }); }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_last_error(b: *const Bridge) -> *const c_char {
    if b.is_null() { return c"null bridge".as_ptr(); }
    unsafe { &*b }.error.as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_info_json(b: *mut Bridge, out: *mut c_char, len: usize) -> i32 {
    let b = unsafe { &mut *b };
    let s = serde_json::json!({"name": b.name, "vendor": b.vendor, "instrument": b.instrument,
        "inputs": b.inputs, "outputs": b.outputs, "latency": b.chain.latency()}).to_string();
    write_out(&s, out, len)
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_process(b: *mut Bridge, inputs: *const *const f32, outputs: *const *mut f32,
                             frames: u32, events: *const PhMidi, num_events: u32, t: PhTransport,
                             automation: *const PhParam, num_automation: u32) -> i32 {
    let b = unsafe { &mut *b };
    let n = frames as usize;
    let ins = unsafe { slices(inputs, b.inputs, n) };
    let mut outs = unsafe { slices_mut(outputs, b.outputs, n) };
    let mut evs = Events::for_block();
    if !fill_events(&mut evs, events, num_events) { return b.fail("too many events".into()); }
    fill_automation(&mut b.automation, automation, num_automation, n);
    match b.chain.process_audio_f32(&context(n, t, b.sr), &ins, &mut outs, &b.automation, &evs, &mut b.produced) {
        Ok(()) => 0,
        Err(e) => b.fail(describe(&e)),
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_rt_open(b: *mut Bridge, quantum: u32, latency_quanta: u32) -> *mut Rt {
    let b = unsafe { &mut *b };
    let mut config = RealtimeConfig::new(quantum as usize);
    config.latency = latency_quanta.clamp(1, 3) as usize;
    match b.chain.realtime_endpoint(&config) {
        Ok(endpoint) => Box::into_raw(Box::new(Rt {
            endpoint, sr: b.sr, inputs: b.inputs, outputs: b.outputs,
            events: Events::for_block(), produced: Events::for_block(),
            automation: Vec::with_capacity(MAX_AUTOMATION),
        })),
        Err(e) => { b.fail(describe(&e)); std::ptr::null_mut() }
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_rt_close(rt: *mut Rt) {
    if !rt.is_null() { drop(unsafe { Box::from_raw(rt) }); }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_rt_start(b: *mut Bridge, latency_out: *mut u32) -> i32 {
    let b = unsafe { &mut *b };
    match b.chain.start_realtime() {
        Ok(l) => { if !latency_out.is_null() { unsafe { *latency_out = l } } 0 }
        Err(e) => b.fail(describe(&e)),
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_rt_stop(b: *mut Bridge) -> i32 {
    let b = unsafe { &mut *b };
    match b.chain.stop_realtime() { Ok(()) => 0, Err(e) => b.fail(describe(&e)) }
}

/// Audio thread: channel slices live in stack arrays and events in storage reserved up front,
/// so this call does not allocate (plughost's endpoint never waits, locks or allocates either).
#[unsafe(no_mangle)]
pub extern "C" fn ph_rt_process(rt: *mut Rt, inputs: *const *const f32, outputs: *const *mut f32,
                                frames: u32, events: *const PhMidi, num_events: u32, t: PhTransport,
                                automation: *const PhParam, num_automation: u32) -> i32 {
    let rt = unsafe { &mut *rt };
    let n = frames as usize;
    let mut ins: [&[f32]; 2] = [&[], &[]];
    for (c, slot) in ins.iter_mut().enumerate().take(if inputs.is_null() { 0 } else { rt.inputs }) {
        *slot = unsafe { std::slice::from_raw_parts(*inputs.add(c), n) };
    }
    let mut outs: [&mut [f32]; 2] = [&mut [], &mut []];
    for (c, slot) in outs.iter_mut().enumerate().take(rt.outputs) {
        *slot = unsafe { std::slice::from_raw_parts_mut(*outputs.add(c), n) };
    }
    let n_in = if inputs.is_null() { 0 } else { rt.inputs };
    if !fill_events(&mut rt.events, events, num_events) { return -1; }
    fill_automation(&mut rt.automation, automation, num_automation, n);
    match rt.endpoint.process_audio_f32(&context(n, t, rt.sr), &ins[..n_in], &mut outs[..rt.outputs],
                                        &rt.automation, &rt.events, &mut rt.produced) {
        Ok(RealtimeOutput::Processed) => 0,
        Ok(_) => 1,
        Err(_) => -1,
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_rt_status_json(b: *mut Bridge, out: *mut c_char, len: usize) -> i32 {
    let b = unsafe { &mut *b };
    let exited = b.chain.helper_monitor().exit_status().is_some();
    let s = match b.chain.realtime_status() {
        Some(st) => serde_json::json!({"running": st.running, "callbacks": st.callbacks,
            "processed": st.processed, "missed": st.missed, "late": st.late, "failures": st.failures,
            "resync": st.resync, "stalled_ms": st.stalled.as_secs_f64() * 1e3,
            "latency": st.latency, "helper_exited": exited}),
        None => serde_json::json!({"running": false, "helper_exited": exited}),
    };
    write_out(&s.to_string(), out, len)
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_snapshot(b: *mut Bridge) -> i32 {
    let b = unsafe { &mut *b };
    match b.chain.snapshot() {
        Ok(snap) => { b.snapshot = Some(snap.slots); 0 }
        Err(e) => b.fail(describe(&e)),
    }
}

/// The parameters of one slot as JSON: [{"id","title","units","value","default","steps"}],
/// values normalized to 0..1 (null when the plugin gives none). Returned like ph_state_save.
#[unsafe(no_mangle)]
pub extern "C" fn ph_parameters_json(b: *mut Bridge, slot: u32, len_out: *mut usize) -> *const u8 {
    let b = unsafe { &mut *b };
    let json = b.chain.parameters(slot as usize).map_err(|e| describe(&e)).map(|params| {
        let list: Vec<_> = params.iter().map(|(p, value)| serde_json::json!({
            "id": p.id, "title": p.title, "units": p.units, "value": value,
            "default": p.default_value, "steps": p.step_count})).collect();
        serde_json::Value::Array(list).to_string().into_bytes()
    });
    b.lend(json, len_out)
}

/// Sets one parameter (normalized 0..1), as an edit in the plugin's own editor would.
#[unsafe(no_mangle)]
pub extern "C" fn ph_set_parameter(b: *mut Bridge, slot: u32, id: u64, value: f64) -> i32 {
    let b = unsafe { &mut *b };
    match b.chain.set_parameter(slot as usize, id, value) { Ok(()) => 0, Err(e) => b.fail(describe(&e)) }
}

/// Saves every slot's state; the blob stays valid until the next call on this bridge.
#[unsafe(no_mangle)]
pub extern "C" fn ph_state_save(b: *mut Bridge, len_out: *mut usize) -> *const u8 {
    let b = unsafe { &mut *b };
    let presets: Result<Vec<_>, _> = (0..b.plugins.len()).map(|i| b.chain.export_preset(i)).collect();
    b.lend(presets.map(|p| pack_state(&p)).map_err(|e| describe(&e)), len_out)
}

/// Restores a ph_state_save blob into the same chain of plugins.
#[unsafe(no_mangle)]
pub extern "C" fn ph_state_load(b: *mut Bridge, data: *const u8, len: usize) -> i32 {
    let b = unsafe { &mut *b };
    if data.is_null() { return b.fail("null state".into()); }
    let presets = match unpack_state(unsafe { std::slice::from_raw_parts(data, len) }) {
        Ok(p) if p.len() == b.plugins.len() => p,
        Ok(p) => return b.fail(format!("state has {} slots, chain has {}", p.len(), b.plugins.len())),
        Err(e) => return b.fail(e),
    };
    for (i, preset) in presets.iter().enumerate() {
        if let Err(e) = b.chain.import_preset(i, preset) { return b.fail(describe(&e)); }
    }
    0
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_recover_rt(b: *mut Bridge, recover_ms: *mut f64) -> i32 {
    let b = unsafe { &mut *b };
    let slots = b.snapshot.clone().unwrap_or_else(|| b.plugins.iter().cloned().map(ChainSlot::new).collect());
    let t = Instant::now();
    match b.chain.recover_realtime(&slots) {
        Ok(chain) => {
            b.chain = chain;
            if !recover_ms.is_null() { unsafe { *recover_ms = t.elapsed().as_secs_f64() * 1e3 } }
            0
        }
        Err(e) => b.fail(describe(&e)),
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn ph_resync_rt(b: *mut Bridge) -> i32 {
    let b = unsafe { &mut *b };
    match b.chain.resync_realtime() { Ok(_) => 0, Err(e) => b.fail(describe(&e)) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn single_plugin_job_keeps_its_fields() {
        let job: Job = serde_json::from_str(
            r#"{"format":"vst3","bundle":"/x/Serum2.vst3","class_name":"Serum 2","sr":44100,"block":512,"realtime":true}"#,
        ).unwrap();
        assert!(job.slots.is_none() && job.realtime);
        assert_eq!(job.single.class_name.as_deref(), Some("Serum 2"));
    }

    #[test]
    fn automation_is_bounded_checked_and_never_grows_its_buffer() {
        let mut out = Vec::with_capacity(MAX_AUTOMATION);
        let capacity = out.capacity();
        let changes: Vec<PhParam> = (0..MAX_AUTOMATION as u32 + 50)
            .map(|i| PhParam { slot: 1, offset: i % 64, id: 7, value: i as f64 / 100.0 }).collect();
        fill_automation(&mut out, changes.as_ptr(), changes.len() as u32, 64);
        assert_eq!((out.len(), out.capacity()), (MAX_AUTOMATION, capacity));
        assert_eq!((out[5].slot, out[5].change.id, out[5].change.offset), (1, 7, 5));
        assert_eq!(out[300].change.value, 1.0);                        // clamped to 0..1
        let odd = [PhParam { slot: 0, offset: 64, id: 1, value: 0.5 },      // past the block
                   PhParam { slot: 0, offset: 0, id: 1, value: f64::NAN },
                   PhParam { slot: 0, offset: 3, id: 1, value: 0.25 }];
        fill_automation(&mut out, odd.as_ptr(), 3, 64);
        assert_eq!(out.len(), 1);
        fill_automation(&mut out, std::ptr::null(), 9, 64);
        assert!(out.is_empty());
    }

    #[test]
    fn state_blob_round_trips_and_rejects_damage() {
        let presets = vec![b"VST3 one".to_vec(), Vec::new(), vec![0u8; 300]];
        let blob = pack_state(&presets);
        let back: Vec<Vec<u8>> = unpack_state(&blob).unwrap().into_iter().map(<[u8]>::to_vec).collect();
        assert_eq!(back, presets);
        assert!(unpack_state(&blob[..blob.len() - 1]).is_err());     // truncated
        assert!(unpack_state(b"nope").is_err());
        let mut extra = blob.clone();
        extra.push(0);
        assert!(unpack_state(&extra).is_err());                       // trailing bytes
    }

    #[test]
    fn chain_job_has_its_slots_in_order_with_vst3_default() {
        let job: Job = serde_json::from_str(
            r#"{"slots":[{"bundle":"/a.vst3"},{"bundle":"/b.vst3","class_name":"B"}],"class_name":"chain","sr":48000,"block":4096}"#,
        ).unwrap();
        let slots = job.slots.unwrap();
        assert_eq!(slots.len(), 2);
        assert_eq!(slots[0].format, "vst3");
        assert_eq!(slots[1].class_name.as_deref(), Some("B"));
        assert!(!job.realtime);
    }
}
