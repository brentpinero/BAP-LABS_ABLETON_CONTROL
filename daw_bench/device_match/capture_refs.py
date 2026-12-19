"""
capture_refs.py — records the test signal through Live's own devices, as the reference the
sandbox clones are matched against.

    python daw_bench/device_match/capture_refs.py                 # every device in DEVICES
    python daw_bench/device_match/capture_refs.py "EQ Eight" Utility
    python daw_bench/device_match/capture_refs.py --table         # only rebuild live_parameters.json from refs/

Run it with Live open on an EMPTY, UNSAVED scratch set (it refuses anything else): it adds
tracks, plays and records. Sound is muted at the master while it runs. Needs the Remote
Script from this branch (sh harness/install_remote_script.sh).

For each device it reads every parameter with the text Live shows for it (parameters.json:
the units the importer needs), then records the signal through the device at a spread of
settings: as loaded, a base setting that makes the device do something, and the focus
parameters moved one at a time. Each recording gets a .json beside it saying what was set.
Output: daw_bench/device_match/refs/<device>/ (not committed).
"""
from __future__ import annotations

import gzip
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "harness"))

import match_signal as signals  # noqa: E402
import set_presets  # noqa: E402

REFS = HERE / "refs"
PER_PASS = 12                       # devices recorded at once (one more track carries the dry signal)
BARS = 18                           # 36 s at 120 BPM: the 34 s signal and a little room
TRACK_PREFIX = "DM "

# What to move on each device. `base` and the sweeps are fractions of each parameter's range
# (0 = its minimum, 1 = its maximum), so nothing here assumes Live's units; a name this Live
# does not have is skipped and reported. `budget` caps the recordings per device. An entry may
# name its `device` to record the same one again around a different base, and may list `takes`
# outright ({name: fraction, or the choice's number for a switch}) instead of a focus.
# "<device> in sets" entries (added below) record the settings saved sets actually use, loaded
# from the preset files set_presets.py wrote. An entry with `variants` ([{field: value}], fields
# as a saved set names them) records presets written at exactly those values, which reaches
# settings Live has no parameter for.
def _eq_band_takes() -> list:
    """Band 3 alone (the others sit at 0 dB and pass the sound untouched): every filter type at
    several gains and Qs, with and without Adaptive Q, so each one's exact rule can be solved."""
    g, q, f, kind, adaptive = "3 Gain A", "3 Q A", "3 Frequency A", "3 Filter Type A", "Adaptive Q"
    takes = [{g: x} for x in (0.55, 0.6, 0.65, 0.7, 0.9, 1.0, 0.4, 0.1)]                        # bell: +1.5 to +15, -3, -12 dB
    takes += [{g: 0.9, q: 0.15}, {g: 0.9, q: 0.7}, {g: 0.6, q: 0.7}, {g: 0.9, adaptive: 0}, {g: 0.9, f: 0.9}, {g: 0.9, f: 0.97}]
    for shelf in (2, 5):
        takes += [{kind: shelf, g: 0.9}, {kind: shelf, g: 0.9, q: 0.5}, {kind: shelf, g: 0.2, q: 0.7}]
    takes += [{kind: 2, g: 0.2}, {kind: 2, g: 0.9, q: 0.15}, {kind: 2, g: 0.9, q: 0.85}, {kind: 2, g: 0.6, q: 0.5},
              {kind: 2, g: 0.9, q: 0.5, adaptive: 0}]
    for cut in (1, 0, 6, 7, 4):                                                                  # high and low cuts, notch
        takes += [{kind: cut}, {kind: cut, q: 0.15}, {kind: cut, q: 0.7}]
    takes += [{kind: 1, q: 0.5}, {kind: 0, q: 0.5}, {kind: 1, q: 0.7, adaptive: 0}, {kind: 6, f: 0.9}, {kind: 7, f: 0.9}]
    return takes


DEVICES = {     # names as Live 12.4 shows them (read on 2026-12-06)
    "Utility": {"focus": ["Output", "Stereo Width", "Balance", "Mono", "Bass Mono", "Bass Freq", "Channel Mode",
                          "Left Inv", "DC Filter"]},
    "EQ Eight": {"base": {"1 Gain A": 0.8, "2 Gain A": 0.25, "3 Gain A": 0.7},
                 "focus": ["1 Filter Type A", "1 Frequency A", "1 Q A", "2 Frequency A", "2 Q A", "3 Frequency A",
                           "4 Frequency A", "4 Gain A", "Output", "Scale", "Adaptive Q"], "budget": 30},
    "EQ Eight bands": {"device": "EQ Eight", "takes": _eq_band_takes()},
    "Compressor": {"base": {"Threshold": 0.45},             # the ratio stays at its 4:1
                   "focus": ["Threshold", "Ratio", "Attack", "Release", "Knee", "Model", "Env Mode", "Makeup",
                             "Auto Release On/Off", "LookAhead", "Dry/Wet", "Output", "Expansion Ratio"],
                   "budget": 24},
    "Glue Compressor": {"base": {"Threshold": 0.4},
                        "focus": ["Threshold", "Ratio", "Attack", "Release", "Output", "Range", "Dry/Wet", "Peak Clip In"],
                        "budget": 20},
    "Saturator": {"base": {"Drive": 0.6},
                  "focus": ["Drive", "Type", "Color On", "Output", "Dry/Wet", "Post Clip Mode", "Pre Dc Filter"],
                  "budget": 20},
    # as loaded its ratios are 1:1 and it does nothing, so the base moves them
    "Multiband Dynamics": {"base": {"Above Ratio (Low)": 0.7, "Above Ratio (Mid)": 0.7, "Above Ratio (High)": 0.7},
                           "focus": ["Amount", "Above Threshold (Low)", "Above Threshold (Mid)", "Above Threshold (High)",
                                     "Above Ratio (Mid)", "Below Threshold (Mid)", "Below Ratio (Mid)", "Low-Mid Crossover",
                                     "Mid-High Crossover", "Time Scaling", "Soft Knee On/Off", "Peak/RMS Mode"],
                           "budget": 22},
    "Auto Filter": {"base": {"Frequency": 0.5},
                    "focus": ["Frequency", "Resonance", "Filter Type", "Filter Slope", "Circuit", "Drive", "Filter Morph",
                              "Output", "Dry/Wet"], "budget": 22},
    "Reverb": {"focus": ["Decay Time", "Room Size", "Predelay", "Dry/Wet", "Diffusion", "Stereo Image", "Diff. Hi Freq",
                         "Input Freq", "Reflect Level", "Diffuse Level", "Density", "Chorus On"], "budget": 22},
    "Echo": {"focus": ["L Synced", "Feedback", "Dry Wet", "Filter On", "HP Freq", "LP Freq", "Reverb Level",
                       "Stereo Width", "Channel Mode", "Input Gain", "L Sync Mode"], "budget": 20},
    "Amp": {"focus": ["Amp Type", "Input Gain", "Bass", "Middle", "Treble", "Presence", "Volume", "Dual Mono", "Dry/Wet"],
            "budget": 22},
    "Roar": {"base": {"Drive": 0.5, "Shaper 1 Amt": 0.5},
             "focus": ["Drive", "Shaper 1 Type", "Shaper 1 Amt", "Shaper 1 Bias", "Tone Amt", "Tone Freq", "Flt 1 On",
                       "Flt 1 Freq", "Feedback", "Blend", "Comp Amt", "Dry/Wet"], "budget": 24},
    "Utility bass mono": {"device": "Utility", "base": {"Bass Mono": 1.0}, "focus": ["Bass Freq", "Stereo Width", "Output"],
                          "budget": 8},
    "Grain Delay": {"focus": ["Frequency", "Pitch", "Spray", "Random", "Feedback", "DryWet", "Beat Delay"], "budget": 12},
    "Filter Delay": {"focus": ["1 Filter Freq", "1 Feedback", "2 Filter Freq", "2 Feedback", "3 Feedback", "Dry"], "budget": 12},
}


DEVICES.update({f"{name} in sets": {"device": name, "presets": cls} for cls, name in set_presets.CLASSES.items()})

_PLAIN = {"ColorOn": False, "PreDcFilter": False, "Oversampling": False, "PostClip": 0, "PostDrive": 0, "DryWet": 1, "BaseDrive": 0, "ColorDepth": 0}
_COLOUR = {**_PLAIN, "Type": 6, "PreDrive": -20, "ColorOn": True, "ColorFrequency": 1000, "ColorWidth": 0.3}     # Digital Clip: a straight line here
DEVICES.update({
    # each curve read cleanly: no colour, no oversampling (which smears a sample-by-sample reading)
    "Saturator curves": {"device": "Saturator", "presets": "Saturator", "variants":
                         [{**_PLAIN, "Type": kind, "PreDrive": drive} for kind in (4, 0, 2) for drive in (-12, 0, 7.2, 15, 25)]},
    # the Colour stage alone, on a signal the curve leaves untouched
    "Saturator colour": {"device": "Saturator", "presets": "Saturator", "variants": [
        _COLOUR, {**_COLOUR, "BaseDrive": 9}, {**_COLOUR, "BaseDrive": -18}, {**_COLOUR, "BaseDrive": 18},
        {**_COLOUR, "ColorDepth": 12}, {**_COLOUR, "ColorDepth": -12},
        {**_COLOUR, "ColorDepth": 12, "ColorFrequency": 300}, {**_COLOUR, "ColorDepth": 12, "ColorFrequency": 4000},
        {**_COLOUR, "ColorDepth": 12, "ColorWidth": 0.1}, {**_COLOUR, "ColorDepth": 12, "ColorWidth": 1},
        {**_COLOUR, "BaseDrive": 9, "ColorFrequency": 4000}, {**_COLOUR, "BaseDrive": 9, "ColorDepth": 12},
        {**_COLOUR, "BaseDrive": 9, "ColorDepth": 12, "Oversampling": True}]},
})
# "key": the device takes a key from another track. A key track plays match_signal.key(), each
# device's input `io` is pointed at it (`channel`: the tap), the programme is the steady tone,
# and the key is recorded beside the takes as key_NN.wav. "contains" keeps only the presets
# whose file mentions the text (one Max for Live device among several).
DEVICES["Ducker keyed"] = {"device": "Max Audio Effect", "presets": "MxDeviceAudioEffect", "contains": "GMaudio-Ducker",
                           "key": {"io": 1, "channel": "Post Mixer"}}
# The same with a key made of a saved set's own kick pattern and snare track (refs/real_key/key.wav,
# built outside the repo from the owner's sets, so not committed): hits as close as a 16th note.
DEVICES["Ducker real key"] = {**DEVICES["Ducker keyed"], "key": {"io": 1, "channel": "Post Mixer", "file": "real_key/key.wav"}}
# What the ducker counts as a hit: match_signal.key_probe as the key, at the one setting used most.
# One thing changed at a time on a sampler, to read its level, velocity, fade and slice rules.
_CELL = {"Voice_VelocityToVolume": 0}
DEVICES["Drum Cell shape"] = {"device": "Drum Cell", "presets": "DrumCell", "variants": [
    _CELL, {"Voice_VelocityToVolume": 1}, {**_CELL, "Voice_Gain": 0.5}, {**_CELL, "Volume": -6},
    {**_CELL, "Voice_PlaybackLength": 1}, {**_CELL, "Voice_PlaybackLength": 1, "Voice_Envelope_Hold": 0.05, "Voice_Envelope_Decay": 0.1},
    {**_CELL, "Voice_PlaybackStart": 0.1, "Voice_PlaybackLength": 0.5}, {**_CELL, "Voice_Envelope_Mode": 1}]}
_VEL, _VOL, _ONE = "VolumeAndPan/VolumeVelScale", "VolumeAndPan/Volume", "VolumeAndPan/OneShotEnvelope/"
DEVICES["Simpler shape"] = {"device": "Simpler", "presets": "OriginalSimpler", "variants": [
    {_VEL: 0.1825}, {_VEL: 0.35}, {_VEL: 1}, {_VOL: -12}, {_VOL: 6}, {_ONE + "FadeInTime": 6.86}, {_ONE + "FadeInTime": 50},
    {_ONE + "FadeOutTime": 50}, {"Player/MultiSampleMap/SampleParts/MultiSamplePart/SampleStart": 490},
    {"Globals/PlaybackMode": 0}, {_ONE + "SustainMode": 1}, {"Globals/PlaybackMode": 0, _VEL: 0.35, _VOL: -12}]}
DEVICES["Ducker probe"] = {**DEVICES["Ducker keyed"], "limit": 1, "key": {"io": 1, "channel": "Post Mixer", "probe": True}}

# Measured: the Colour stage is invisible while the curve is a straight line (it lifts before the
# curve and takes the same lift out after). So its shape is read through Soft Sine, where the
# sweep's level at each frequency says how hard the curve was driven there.
DEVICES["Saturator colour shape"] = {"device": "Saturator", "presets": "Saturator", "variants": [
    {**v, "Type": 1, "PreDrive": drive} for drive in (-12, 3) for v in DEVICES["Saturator colour"]["variants"][:12]]}


class NotScratch(Exception):
    pass


def settings_for(parameters: list, spec: dict) -> tuple[list, list]:
    """The settings to record for one device: [{name: value}], each complete on top of the
    device as loaded. `parameters` is get_parameter_displays()["params"]. Also returns the
    names in the spec this Live does not have."""
    by_name = {p["name"]: p for p in parameters}
    named = list(spec.get("base", {})) + spec.get("focus", []) + [n for take in spec.get("takes", ()) for n in take]
    missing = sorted({n for n in named if n not in by_name})

    def at(name: str, fraction: float) -> float:
        p = by_name[name]
        value = p["min"] + fraction * (p["max"] - p["min"])
        return float(round(value)) if p["quantized"] else value

    base = {n: at(n, f) for n, f in spec.get("base", {}).items() if n in by_name}
    if "takes" in spec:
        return [{}] + [dict(base, **{n: float(v) if by_name[n]["quantized"] else at(n, v) for n, v in take.items() if n in by_name})
                       for take in spec["takes"]], missing
    moves = []                                              # one list of values per focus parameter
    for name in spec.get("focus", ()):
        if name not in by_name:
            continue
        p, now = by_name[name], base.get(name, by_name[name]["value"])
        if p["quantized"]:
            values = [float(v) for v in range(int(p["min"]), int(p["max"]) + 1)][:8]
        else:
            values = [at(name, 0.15), at(name, 0.85)]
        moves.append([(name, v) for v in values if abs(v - now) > 1e-9])
    out = [{}] + ([base] if base else [])
    for depth in range(max((len(m) for m in moves), default=0)):       # every parameter once before any twice
        for m in moves:
            if depth < len(m) and len(out) < spec.get("budget", 16):
                out.append(dict(base, **{m[depth][0]: m[depth][1]}))
    return out, missing


def require_scratch_set(client) -> None:
    """Stops unless Live has an unsaved (or 'scratch'-named) set with next to nothing in it."""
    snap = client.send("get_set_snapshot", {"params": "none", "notes": False})
    path = snap.get("file_path", "")
    if path and "scratch" not in Path(path).name.lower():
        raise NotScratch("the open set is a saved project; open a new empty set (or one named 'scratch')")
    clips = sum(len(t.get("clips", ())) for t in snap["tracks"])
    if snap["track_count"] > 40 or clips > 0:               # a template full of empty tracks is fine
        raise NotScratch(f"the open set has {snap['track_count']} tracks and {clips} clips; use an empty one")


def _add_source(client, name: str, signal: Path, device: str | None) -> int:
    track = int(client.send("create_track", {"kind": "audio", "index": -1, "name": name})["index"])
    client.send("create_arrangement_audio_clip", {"track_index": track, "file_path": str(signal), "position": 0.0})
    client.send("set_clip_warping", {"track_index": track, "clip_index": 0, "warping": False})
    if device:
        client.send("insert_device", {"track_index": track, "name": device})
    return track


INSTRUMENTS = ("OriginalSimpler", "DrumCell")              # preset classes that are played with notes, not fed audio


def _add_notes(client, name: str) -> int:
    """A MIDI track holding match_signal.midi_pattern from the start of the arrangement."""
    track = int(client.send("create_track", {"kind": "midi", "index": -1, "name": name})["index"])
    client.send("create_arrangement_clip", {"track_index": track, "start_time": 0.0, "length": signals.SECONDS * 2})
    clip = client.send("get_arrangement_clips", {"track_index": track})["clips"][0]["index"]
    client.send("add_notes_to_arrangement_clip", {"track_index": track, "clip_index": clip, "notes": [
        {"pitch": p, "start_time": start, "duration": length, "velocity": v} for p, start, length, v in signals.midi_pattern()]})
    return track


def _delete_tracks(client, prefix: str = TRACK_PREFIX) -> None:
    tracks = client.send("get_set_snapshot", {"params": "none", "clips": False})["tracks"]
    for t in sorted(tracks, key=lambda t: -t["index"]):
        if t["name"].startswith(prefix):
            client.send("delete_track", {"track_index": t["index"]})


def preset_takes(client, cls: str, index: list | None = None, wait_s: float = 30.0) -> list:
    """The presets set_presets.py wrote for one class (or the given entries), each with the browser
    address Live gives it. Live takes a moment to notice files that were only just written."""
    if index is None:
        index = [e for e in json.loads((REFS / "set_presets.json").read_text()) if e["class"] == cls]
    until = time.time() + wait_s
    while True:
        listing = client.send("get_browser_items_at_path", {"path": "user_library/Presets/Audio Effects/" + set_presets.FOLDER_NAME})
        uris = {Path(item["name"]).stem: item["uri"] for item in listing["items"]}
        absent = [e["file"] for e in index if Path(e["file"]).stem not in uris]
        if not absent:
            return [dict(e, uri=uris[Path(e["file"]).stem]) for e in index]
        if time.time() > until:
            raise RuntimeError(f"Live's browser does not list {len(absent)} of the presets yet (first: {absent[0]}); "
                               "open the User Library in the browser once, or wait for it to rescan")
        time.sleep(2.0)


def capture_device(client, device: str, spec: dict, signal: Path, out: Path, log=print) -> dict:
    """Reads the device's parameters, then records it at each of its settings."""
    from stem_ablation import capture_batch

    out.mkdir(parents=True, exist_ok=True)
    if "presets" in spec:
        written = set_presets.write_variants(out.name, spec["presets"], spec["variants"]) if "variants" in spec else None
        if "contains" in spec:
            written = [e for e in json.loads((REFS / "set_presets.json").read_text()) if e["class"] == spec["presets"]
                       and spec["contains"].encode() in gzip.open(REFS / "set_presets" / e["file"]).read()]
        settings, missing = preset_takes(client, spec["presets"], written)[:spec.get("limit")], []
        log(f"[{time.strftime('%H:%M:%S')}] {device}: {len(settings)} settings from "
            + ("presets written here" if "variants" in spec else "saved sets"))
    else:
        probe = int(client.send("create_track", {"kind": "audio", "index": -1, "name": TRACK_PREFIX + "probe"})["index"])
        client.send("insert_device", {"track_index": probe, "name": device})
        described = client.send("get_parameter_displays", {"track_index": probe, "device_index": 0, "points": 17})
        client.send("delete_track", {"track_index": probe})
        (out / "parameters.json").write_text(json.dumps(described, indent=1))
        settings, missing = settings_for(described["params"], spec)
        log(f"[{time.strftime('%H:%M:%S')}] {device}: {len(described['params'])} parameters, {len(settings)} settings"
            + (f", not in this Live: {missing}" if missing else ""))
    keyed = spec.get("key")
    renamed = []
    if keyed:
        signal = signals.write(REFS / "steady_signal.wav", signals.steady())
        key_file = (REFS / keyed["file"] if "file" in keyed else signals.write(REFS / "key_probe.wav", signals.key_probe()) if keyed.get("probe")
                    else signals.write(REFS / "key_signal.wav", signals.key()))
        if not key_file.exists():
            raise RuntimeError(f"{key_file} is not there (a key built from the owner's sets; see DEVICES)")
        # the ducker stores its key track's name and takes a track of that name as its key when it
        # loads; the scratch set's own tracks are renamed while recording so it finds none
        for t in client.send("get_set_snapshot", {"params": "none", "clips": False})["tracks"]:
            if not t["name"].startswith(TRACK_PREFIX):
                client.send("set_track_name", {"track_index": t["index"], "name": "~" + t["name"]})
                renamed.append((t["index"], t["name"]))
    try:
        return _record(client, device, spec, signal, out, settings, missing, keyed, key_file if keyed else None, log)
    finally:
        for index, name in renamed:                          # our tracks are added after these and deleted again: the places hold
            client.send("set_track_name", {"track_index": index, "name": name})


def _record(client, device: str, spec: dict, signal: Path, out: Path, settings: list, missing: list, keyed, key_file, log) -> dict:
    from stem_ablation import capture_batch

    done = 0
    for first in range(0, len(settings), PER_PASS):
        chunk = list(enumerate(settings))[first:first + PER_PASS]
        specs = [(SimpleNamespace(kind="regular", name=TRACK_PREFIX + "dry"), out / f"dry_{first // PER_PASS:02d}.wav")]
        _add_source(client, TRACK_PREFIX + "dry", signal, None)
        if keyed:
            key_track = _add_source(client, TRACK_PREFIX + "key", key_file, None)
            specs.append((SimpleNamespace(kind="regular", name=TRACK_PREFIX + "key"), out / f"key_{first // PER_PASS:02d}.wav"))
        for n, setting in chunk:
            name = f"{TRACK_PREFIX}{n:03d}"
            preset = setting if "presets" in spec else None
            track = (_add_notes(client, name) if spec.get("presets") in INSTRUMENTS
                     else _add_source(client, name, signal, None if preset else device))
            if preset:
                client.send("load_browser_item", {"track_index": track, "item_uri": preset["uri"]})
                if not client.send("get_set_snapshot", {"params": "none", "clips": False, "first": track, "count": 1})["tracks"][0]["devices"]:
                    log(f"[{time.strftime('%H:%M:%S')}] {device}: Live did not load {preset['file']}; skipped")
                    continue
            if keyed:
                client.send("set_device_audio_input", {"track_index": track, "device_index": 0, "io_index": keyed["io"],
                                                       "source_index": key_track, "channel": keyed["channel"]})
            for param, value in ({} if preset else setting).items():
                client.send("set_device_parameter_by_name",
                            {"track_index": track, "device_index": 0, "param_name": param, "value": value})
            shown = client.send("get_parameter_displays", {"track_index": track, "device_index": 0, "points": 2})
            (out / f"{n:03d}.json").write_text(json.dumps({
                "device": device, "class_name": shown["class_name"], "set": {} if preset else setting,
                "preset": {k: preset[k] for k in ("signature", "count", "on", "changes") if k in preset} if preset else None,
                "params": {p["name"]: [p["value"], p["display"]] for p in shown["params"]}}, indent=1))
            specs.append((SimpleNamespace(kind="regular", name=name), out / f"{n:03d}.wav"))
        results = capture_batch(client, specs, start_bar=1, bars=BARS)
        _delete_tracks(client)
        failed = [str(s[1].name) + ": " + r["error"] for s, r in zip(specs, results) if not r["ok"]]
        done += sum(r["ok"] for s, r in zip(specs, results) if s[1].name[0].isdigit())
        log(f"[{time.strftime('%H:%M:%S')}] {device}: pass {first // PER_PASS + 1}, {done}/{len(settings)} recorded"
            + (f"; FAILED {failed}" if failed else ""))
    return {"device": device, "settings": len(settings), "recorded": done, "missing": missing}


def parameter_table() -> Path:
    """Gathers what Live said about every device's parameters (refs/*/parameters.json) into the
    one committed file: names, ranges, choices, and the text shown along each range (the units)."""
    table = {}
    for file in sorted(REFS.glob("*/parameters.json")):
        d = json.loads(file.read_text())
        table[d["device"]] = {"class_name": d["class_name"], "params": [
            {k: p[k] for k in ("name", "value", "min", "max", "default", "quantized", "display", "items", "points") if k in p}
            for p in d["params"]]}
    out = HERE / "live_parameters.json"
    out.write_text(json.dumps(table, separators=(",", ":")))
    return out


def main(argv: list) -> int:
    from live_client import LiveClient

    if argv == ["--table"]:
        print(parameter_table())
        return 0

    wanted = argv or list(DEVICES)
    unknown = [d for d in wanted if d not in DEVICES]
    if unknown:
        raise SystemExit(f"not in DEVICES: {unknown}")
    signal = signals.write(REFS / "test_signal.wav")
    with LiveClient(timeout=60.0) as client:
        require_scratch_set(client)
        master = client.send("get_master_track").get("volume", 0.85)
        client.send("set_tempo", {"tempo": 120.0})
        client.send("set_master_volume", {"volume": 0.0})       # recordings tap before the master: silent to the room
        report = []
        try:
            for device in wanted:
                report.append(capture_device(client, DEVICES[device].get("device", device), DEVICES[device], signal,
                                             REFS / device.lower().replace(" ", "_")))
        finally:
            _delete_tracks(client)
            client.send("set_master_volume", {"volume": master})
    (REFS / "capture_report.json").write_text(json.dumps(report, indent=1))
    parameter_table()
    short = [r for r in report if r["recorded"] < r["settings"]]
    print(f"done: {sum(r['recorded'] for r in report)} recordings of {len(report)} devices in {REFS}"
          + (f"; incomplete: {[r['device'] for r in short]}" if short else ""))
    return 1 if short else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
