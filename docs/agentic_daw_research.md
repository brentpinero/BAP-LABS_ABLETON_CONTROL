# Agent-Native DAW: Research and Production Plan

Date: 2026-10-04. Not legal advice; have an IP attorney review sections 2 and 10 before any commercial release.

## How to read this document

Every claim carries an evidence tag:

| Tag | Meaning |
|---|---|
| **[V3]** | Verified by the deep-research harness: fetched from the source and confirmed by three independent adversarial verifiers (3-0 vote) |
| **[V1]** | Fetched and read by a single research agent this session; not adversarially verified |
| **[B]** | Standard published literature or common industry knowledge, cited from background knowledge; **not fetched this session** |
| **[I]** | Inference or design judgement made in this report |
| **[BENCH]** | Unknown until measured; a benchmark in section 12 resolves it |

Research volume: three deep-research runs (325 agents, 74 claims verified, 0 refuted) plus eight targeted research agents. The harness verifies only its top ~25 claims per run, so coverage is uneven. Section 15 lists what remains unverified. Where evidence is missing, this plan substitutes a measured acceptance test for a claim.

---

## 0. Executive summary

1. **The lane is open.** No shipped DAW has an agent API as its primary interface [V1]. Mozart AI, Suno Studio and FL Studio 2026's Gopher are chat layered on a GUI. Ableton's Extensions SDK (beta, June 2026) only runs from a right-click and has no headless mode [V1].
2. **Reverse engineering is mostly unnecessary, and the risky kind should be avoided.** Functionality, workflows and file formats are not copyrightable (SAS v. WPL [V1]). Ableton's EULA §5(1) bans decompiling [V1] and *Bowers v. Baystate* makes such clauses enforceable in the US [V1]. The clean path is black-box measurement of Live's behaviour, which section 3 turns into a spec.
3. **"DAWs sound different" is mostly defaults, not summing magic.** The one cross-DAW difference verified by measurement is pan law: up to 3 dB at centre between DAWs at identical settings [V3]. Live's own fact sheet documents the rest of its non-neutral operations (sample-rate conversion, Complex warp, clip-edge fades, delay-compensation gaps) [V3]. Each becomes a selectable, tested behaviour in our engine.
4. **The engine choice was made from measurement, not published data.** Public numbers for Tracktion Engine did not exist [V1], so Phase 0 measured it with the same probes as Live: byte-identical renders, per-sample automation, exact delay compensation, 21x offline render, bit-transparent 1:1 playback; two small engine gaps (sinc resampler not bypassed at 1:1, 32-bit mix bus). Recommendation: build on a Tracktion Engine fork (section 11, Phase 0 outcome).
5. **Competitive stock devices are buildable from published DSP**, but most high-quality open implementations are GPL [V3]. For a closed product, devices must be implemented from the papers, with a parity harness measuring them against commercial references.
6. **Agent-authored devices are a differentiator nobody ships.** A proof of concept exists (natural language → Faust → JIT → hot-swap into a live plugin) [V1]. Building this into the DAW gives agents the ability to write new effects and MIDI tools, not only turn knobs.

**Decisions taken 2026-10-05:** the project is **open source under GPLv3**, and the UI follows Live's general shape at the idea level only (session grid, arrangement, racks, device chain), never its pixels. The method is a **measured feedback loop**: the same probes run against the reference (Live, plus reference plugins for devices) and against the candidate, and the gap is the work list. GPLv3 makes Tracktion Engine, JUCE, chowdsp, Surge's DSP, Rubber Band and the FDN toolbox directly usable, which shortens Phase 4 by months [I].

Estimated effort for a solo developer with AI coding agents: roughly 18 to 24 months to a credible beta [I]. Section 11 breaks this down with acceptance criteria per phase.

---

**Goal corrected by the owner, 2026-12-05.** This document plans a standalone DAW. What the DAW is for is narrower and comes first: it is a **live copy of the Ableton set the producer has open**, in which an LLM tries many ideas in parallel (Live cannot) without interrupting them, and then hands its best options back into the real set as a group called **Recs**, built from Live's stock devices and third-party plugins, to listen to, tweak or accept. The harness exists to generate the training data for a very small local model that uses it well. Ableton is the first DAW; others follow. Order of work from that date:

| Stage | What | State |
|---|---|---|
| 0 | One sitting with Live on a scratch set: reference recordings of the stock devices, and the open API questions (`daw_bench/device_match/README.md`) | Run on Live 12.4.16. Recorded: 11 devices over a spread of settings, and 15 at the settings the saved sets use. Answered: a track created at an index inside a group joins it; a stock device insert leaves the user's state alone; a device's saved state loads as a preset file; tracks, clips and notes share one undo step but a mute or fader move adds a second. Still to record: keyed ducking and compression |
| 1 | Stand-ins for Live's stock devices in the engine, matched by measurement (the owner chose this to come first). His 25 imported sets hold 1,591 devices the engine could not play: Compressor 356, a Max for Live volume ducker 300, EQ Eight 225, Saturator 159, Roar 120, Reverb 60, Utility 47, Amp 47, Echo 36 | Utility, EQ Eight, Compressor and Saturator are fitted to Live and null against it (`daw_bench/device_match/RESULTS.md`), the engine's own devices can take another track as a key, and the volume ducker is fitted to recordings keyed by a saved set's own kick pattern and snare track (-32 dB, all 78 of Live's hits found; its trigger rule read with a probe key); one-shot Simpler and Drum Cell are played by an engine sampler fitted to Live (single notes -124 dB, the sets' settings at a median of -40 dB), which makes 155 of the 174 keyed duckers' keys sound; **999 of the 1,591 now play** (25 of 25 sets still intact). The cut line is 1,352. The whole-set check on the one song with Live stems on disk (69 tracks and groups): where every device plays, the copy is a median 0.5 LU and 2.1 dB in the worst band from Live (34 stems, 30 within 1 LU); where one does not, 2.7 LU and 8.8 dB (34 stems), Roar, Reverb, Auto Filter and the delays being the devices most often missing there. Next: Roar, Reverb and Auto Filter as approximations alongside Stage 2, then Glue, Multiband Dynamics, Reverb, Amp, Echo, Roar (120), and the 11 keyed Compressors |
| 2 | The copy follows the open set (Remote Script snapshot + the saved `.als`) | `daw_project/live_mirror.py` built: follows tempo, mixer, sends, device on/off and MIDI clips and notes as transactions authored `live`, and lists what needs a save. On a scratch set in Live 12.4.16: copy built in 0.3 s, 0.3 s per look, a note edit in the copy 0.5 s later (pass mark 5 s), Live left untouched. On one real saved set open in Live (81 tracks, 365 devices, read commands only): built in 1.4 s, 0.4 s per look, and Live agrees with the import of its own file on every track, clip, note and level; 7 on/off switches differ, all automated. The check exposed and fixed an import error (devices switched by a rack macro). Open: on/off and macro automation in the copy, dropouts while polling in playback |
| 3 | Many candidates in parallel, scored against the set's own key, chords and groove, with a rule for when to stop | First cut built: `daw_project/search.py` (candidates rendered alone, four engine processes at a time, the section's mix rendered once and kept) and `fit.py` (scale and each bar's root from the set's notes, hit positions from the rendered mix, register, density, band overlap with the mix, variety between options), reachable through the two tools as `song.section`, `song.try_parts`, `song.add_part`. On the copy of a real 81-track set, 8 bars: 53 candidates a minute (aim was 20) after a one-off 47 s for the context; lines written in key score 0.88 on average against 0.56 for lines moved a semitone out. The stop rule (best three unchanged for 10 tries and leading by 0.02) is uncalibrated. Found on the way: of the four hosted plugins on that set's master, one outputs silence in the plugin host and one cannot be loaded; renders now leave such plugins out and name them. Open: the sound palette (Serum presets, stock presets), key detection on audio-only sets, weights set from what the producer keeps |
| 4 | Recs delivered with no change to the producer's selection, transport or focus; group badge, status line, device light | `daw_project/recs.py` built and tested against a stand-in for Live only: parts arrive as muted tracks inside a group whose name starts with "Recs" (best on top), with clip, notes, fader and the borrowed track's own device chain loaded as preset files from the saved set; the group is renamed "Recs (n new)", one status bar line is shown, and every delivery compares selection, transport, armed and soloed tracks and every other track before and after. Run on a scratch set in Live 12.4.17: two parts inside the group in 2.0 s, muted, with clips, notes and levels, and no side effects (a stopped set's playhead moves to a new clip, so the Remote Script puts it back). A part with a borrowed sound arrives in 7.0 s, with no side effects (a stopped set's playhead included), with one Instrument Rack holding the whole chain from the saved set (Serum 2, EQ Eight, two Saturators, Roar, an effect rack with two Max for Live devices); a plugin goes in as the `Vst3Preset` node its device carries, which is how Live keeps a plugin with its state (a plugin written as a device preset froze Live). The delivered Serum 2 in Live and the same state in the engine differ by 0.04 LU (bands within 0.1 dB), and a macro-held rack arrives with its devices off. The device light is built (`harness/build_recs_light.py`, "BAP Labs Recs Light"): dragged once onto the Recs group, it watches the group's name and shows the count; in Live its count read 3, 0, 12 and 1 as the group was renamed. Open: drum racks and racks with returns, parts whose sound is not a track of the set, the light's look checked by eye |
| 5 | Every run and what the producer did with each option recorded as training data | First cut (`daw_project/trajectory.py`): each script with its code, result, diff and engine calls, each Recs delivery, and each part's outcome read back from Live (kept, edited, deleted, untouched) as one JSON line beside the project. Run in Live 12.4.17 on a scratch set: a part unmuted reads as kept, a deleted one as deleted. Open: watching Recs automatically instead of on request, and a real corpus |

Sections 3 to 12 stay as the engine's reference; phases 6 (GUI) and the DAWproject export drop behind the stages above.

## 1. The problem, measured in this repo

| Evidence | Value | Source |
|---|---|---|
| Separate access layers needed to control Live | 6 (Remote Script socket, M4L devices, OSC ports, AppleScript GUI automation, `.als` parsing, Extensions SDK) | Repo sweep |
| MCP tools exposed | 77 across 13 categories; 16 are GUI keystroke wrappers | `harness/unified_mcp_bridge.py` |
| Programmatic full-mix render | None; worked around with real-time resampling, 3–5 s per track after load | `docs/sandbox_research_brief.md` |
| Headless render fidelity | Serum renders 5–15 dB different in 20–250 Hz vs. in-Live | `docs/sandbox_research_brief.md` |
| Remote Script threading | Main thread only, ~100 ms tick | [V1] AbletonOSC paper (NIME 2023) |
| Extensions SDK autonomy | Right-click launch only; no events, no long-running process | [V1] Ableton docs |

Design consequence [I]: one write path, one read path, one render path. Sections 9 and 11 hold the target numbers.

---

## 2. Legal and ethical boundary

### 2.1 What the law protects

| Point | Evidence |
|---|---|
| Program functionality, programming languages and data file formats are not protected by copyright in the EU | [V1] SAS Institute v. World Programming (CJEU 2012) |
| Reverse engineering for compatibility can be fair use when the final product contains none of the original code | [V1] Sega v. Accolade (9th Cir. 1992); Sony v. Connectix (9th Cir. 2000) |
| These cases concern interoperability, not building a competitor; they are not a general licence | [I] |
| Ableton EULA §5(1): "You may not translate, reverse engineer, decompile, disassemble, or create derivative works from the Ableton Product" | [V1] ableton.com/en/eula |
| Anti-reverse-engineering clauses are enforceable as contract in the US even where fair use would excuse copyright | [V1] Bowers v. Baystate (Fed. Cir. 2003) |
| EU decompilation rights (Directive 2009/24/EC Art. 6) cannot be contracted away, but cover only interoperability and bar building a substantially similar program | [V1] |
| DMCA §1201(f) permits circumvention only for interoperability analysis of elements not otherwise available | [V1] |
| Ableton's listed patents are all Push hardware (US 8,822,803; 10,248,151; 10,840,041; 10,418,011; 11,727,905; D803,814) | [V1] ableton.com/en/legal/patents ("may not be all-inclusive") |
| No Ableton software patents on clip launching or warping were found | [V1] limited search; not a freedom-to-operate opinion |
| Bitwig was founded by ex-Ableton engineers who wrote all-new code; no legal dispute found | [V1] |
| Bitwig imports Live sets directly | [V1] bitwig.com |

### 2.2 Operating rules

| Zone | Activity |
|---|---|
| **Safe** | Black-box measurement of Live (render test signals, analyse output); public manuals, fact sheet, LOM docs; parsing your own `.als` files; reimplementing concepts; "imports Ableton Live sets" as a nominative statement |
| **Gray, avoid by default** | Reading community-decompiled Remote Scripts; reusing Ableton feature names ("Session View", "Groove Pool", "Complex Pro"); close visual imitation |
| **Never** | Disassembling the Live binary; defeating authorization; porting decompiled code; shipping factory content, samples or presets; "Ableton", "Live", "Push", "Max for Live" in product naming; reading GPL source and then writing the closed equivalent from memory |

### 2.3 Clean-room protocol for this project [I]

1. Every behavioural spec item cites a public document or a black-box measurement stored in the repo with the test signal and script.
2. DSP is implemented from papers. Each device has a provenance note listing the papers used.
3. No GPL or AGPL source is opened by the person or agent writing the equivalent closed component.
4. A dated design log records the source for each decision.

### 2.4 Outstanding legal work

- Freedom-to-operate search on DSP patents (time-stretch, pitch correction, amp modelling) before commercial launch. No patent data survived verification in this research.
- Trademark search on the product name and on generic feature names.
- One research agent "recalled" Ableton warping patents without checking; the direct patent search found none. Treat as unresolved until counsel confirms.

---

## 3. Why DAWs sound different, and the audio-quality spec that follows

The honest headline: of ten suspected causes, only a few have verified evidence. The widely repeated claim that all DAWs null bit-for-bit once settings are matched was **neither confirmed nor refuted** by verified sources. The measured blog series that makes this claim (Admiral Bumblebee, "DAW v DAW") was fetched, but that specific claim was not among those put through verification. A claim that REAPER uses 64-bit processing with sample-accurate automation was **refuted** in verification (1-2 vote) and is not relied on here.

### 3.1 Evidence and resulting spec

| # | Factor | What is verified | Size of effect | Our spec | Acceptance test |
|---|---|---|---|---|---|
| 1 | **Pan law** | Three families at defaults (2019 versions, 1 kHz sine): centre cut 3 dB (Cubase, Pro Tools), centre unity with +3 dB at hard pan (Live, FL Studio, Logic), no compensation (Studio One) [V3, single author's measurement]. Live's law confirmed by its fact sheet: constant power, sinusoidal, 0 dB centre, +3 dB at sides [V3] | Up to 3 dB at centre | Selectable law per project: −3 dB centre constant-power default [I], plus 0/+3 dB (Live-compatible), −4.5, −6, linear. `.als` import selects the Live-compatible law | Pan sweep of 1 kHz sine; gain error ≤ 0.01 dB vs. analytic curve at 101 points |
| 2 | **Summing precision** | Live sums in 64-bit at each mix point; other processing is 32-bit, so chains of mix points incur "an extremely small amount of signal degradation" (unquantified) [V3, vendor statement] | Unquantified | 64-bit float end to end between devices; 32-bit only at plugin boundaries that require it | 100 tracks at −0.1 dBFS: residual vs. double-precision reference ≤ −140 dBFS |
| 3 | **Sample-rate conversion** | Live's SRC is non-neutral in playback and render; export uses the SoX resampler [V3]. REAPER offers selectable modes up to r8brain-free [V3]. Infinite Wave tests only 96→44.1 kHz with a −6 dBFS sweep on a 180 dB scale, so visible artefacts may be inaudible [V3]. No per-DAW results verified | Unverified per DAW | One high-quality SRC for both realtime and offline; no separate "Hi-Q" switch | Infinite Wave-style sweep at 96→44.1, 44.1→48 and 48→44.1: passband ripple ≤ 0.01 dB to 20 kHz, aliasing ≤ −120 dBFS [I thresholds] |
| 4 | **Warp at 1:1** | Live's Beats, Tones, Texture and Re-Pitch are neutral at original tempo; Complex and Complex Pro are never neutral [V3] | Mode-dependent | Stretcher bypassed at ratio 1.0 and zero transposition in every mode | Null test at 1:1: bit-identical to source |
| 5 | **Warp quality** | REAPER ships élastique 3.3 and 2.28, SoundTouch, Rubber Band and its own modes [V3]. Bungee's page compares 11 stretchers on frequency error, noise, transient response and onset displacement; vendor-run, rankings not citable [V3]. Tracktion Engine supports Élastique Pro, SoundTouch, Rubber Band [V1] | Unverified | Pluggable stretch backends; ship Signalsmith Stretch (MIT) and Bungee (MPL-2.0); élastique as an optional licensed upgrade | Re-implement Bungee's metric set (cents error, tone/noise dB, onset displacement ms) at ratios 0.5–2.0; publish our own table |
| 6 | **Clip-edge fades** | Live applies fades of up to 4 ms at clip edges and 4 ms crossfades between adjacent arrangement clips, as a preference [V3] | ≤ 4 ms | Default-on, defeatable edge fade; length and curve stored per clip in the document | Click test: discontinuity at clip edge ≤ −90 dBFS broadband with fade on; bit-exact edge with fade off |
| 7 | **Delay compensation** | Live compensates audio, automation and modulation, with documented exceptions: transport-synced device modulation after high-latency devices, and returns routed back into tracks with an active send [V3, vendor statement]. Ardour 6 claims sample-accurate compensation on every path [V1]. Tracktion fixed a rack-latency render bug recently (PR #442) [V1] | Up to the device latency | Compensation on every path including sends, sidechains, automation and synced modulation | Nested rack with a 2048-sample plugin on a send and a master plugin: sample-exact null vs. reference |
| 8 | **Automation resolution** | No verified data for any DAW. Pro Tools online-bounce variance (reported up to 100 ms) was extracted from the Admiral Bumblebee series but not verified | Unverified | Sample-accurate parameter events for internal devices; per-block ramps with sample offsets for plugins (CLAP and VST3 both carry sample offsets [B]) | Gain ramp vs. analytic reference: timing error < 1 sample |
| 9 | **Render vs. realtime** | Not verified for any DAW. Repo's own measurement: headless plugin host vs. Live differs 5–15 dB in the bass | Large in our own data | One engine for both; offline is the same graph run faster | Realtime capture vs. offline render of the same project: null ≤ −120 dBFS with deterministic plugins |
| 10 | **Dither, headroom, denormals, oversampling of stock devices** | Nothing verified | Unknown | Explicit: no clipping inside the float bus; TPDF dither only at fixed-point export, default on for 16-bit; flush-to-zero set identically in realtime and offline | Covered by tests 2, 9 and the device tests in section 6 |

### 3.1a Phase 0 measurements to date (2026-10-08)

Same probes (`daw_bench/profile.py`), three targets, all measured. Live 12 at 44.1 kHz on Brent's default template (master chain bypassed for the run, source fader at 0 dB).

| Probe | Reference engine (`ref_engine.py`, the spec) | Tracktion Engine as shipped | Tracktion with options (`sincBest`, −3 dB law, 4 ms fades) | Live 12 (measured 2026-10-08) |
|---|---|---|---|---|
| Pan law | `sin_-3_0`, fit error 0.000 dB | **`linear_0_+6`**: linear, 0 dB centre, +6 dB hard-panned, fit error 0.000 dB | `sin_-3_0`, fit error 0.000 dB | **`sin_0_+3`, fit error 0.000 dB** (matches the fact sheet exactly) |
| Unity playback (same-rate file) | latency 0, gain 0.000 dB, residual −104 dBFS (edge fades on) / < −140 off | latency 0, gain 0.000 dB, **residual −172 dBFS** (bit-transparent) | latency 0, **residual −35 dBFS**: the sinc resampler stays in the path at ratio 1:1 | gain 0.000 dB, **residual −149 dBFS** (bit-transparent); capture offset 8704–9216 samples varies by one 512 buffer between runs (record path, not playback) |
| Clip-edge fade | 4 ms raised-cosine (reads 3.3 ms) | **0.02 ms: none** | 3.7 ms (linear) | **0.02 ms: none** on an API-created clip in this template (the fade preference is off, or does not apply to API-created clips) |
| SRC, 96 kHz file in 48 kHz project | ripple 0.001 dB, alias −122 dB | ripple 0.001 dB, **alias 0 dB**: no anti-alias filtering on the direct-read path (Lagrange); enabling proxies changed nothing for an unwarped clip | ripple 0.001 dB, **alias −142 to −145 dB** (libsamplerate best) | 88.2→44.1 kHz: ripple 0.004 dB, **alias −69.2 dB**, level-independent, deterministic (5 levels × repeats) |

What this says, measured rather than assumed [I from the numbers above]:

0. Live's pan law and 1:1 playback transparency match its documentation exactly; the first black-box measurements agree with the fact sheet, which validates the harness against a known reference.
1. Tracktion's playback path is bit-transparent at 1:1 with its defaults, which is the property that matters most for a render oracle.
2. Its defaults fail three spec items (pan law, edge fades, SRC aliasing), and all three are fixable with existing per-clip/per-track settings, so these are configuration gaps, not engine gaps.
3. One engine gap: with sinc resampling selected, the resampler is not bypassed at 1:1 (residual −35 dBFS, +0.05 dB gain). The spec requires bypass at ratio 1.0; this is the first item for a Tracktion fork or a fix upstream.
4. Live's real-time SRC sits at −69 dB aliasing: audibly fine, but 50–70 dB short of the reference engine and of Tracktion's sinc option. The spec's −120 dB target is therefore an improvement over Live, not parity.
5. The gate for Phase 1 therefore becomes: Tracktion configured to the spec must null against `ref_engine.py` at ≤ −120 dBFS on the unity probe. Today it does not, by 85 dB.

### 3.1b Warp at ratio 1:1, measured 2026-10-08

Probe: `daw_bench/profile.py::probe_warp`. A 3 s noise clip warped with clip tempo equal to the set tempo (stretch ratio exactly 1.0), one capture per stretch mode; residual after alignment and gain match against the source.

| Target | Mode | Residual (dBFS) | Null depth (dB) | Note |
|---|---|---|---|---|
| Live 12 | Beats, Tones, Texture, Re-Pitch | −149 | 120 (bit-transparent) | matches the fact sheet: neutral at original tempo |
| Live 12 | Complex | **−68** | 48 | never neutral, as documented; output also lands 1,025 samples earlier than the other modes |
| Live 12 | Complex Pro | **−70** | 50 | never neutral, as documented |
| Tracktion Engine + Signalsmith Stretch (MIT) | signalsmithDefault, signalsmithCheaper | −150 | 120 (bit-transparent) | stretcher is bypassed or exact at ratio 1.0 |
| Reference engine | bypass | −104 (edge fades) / < −140 with fades off | — | the spec |

Reading [I]: Live's two highest-quality modes alter audio even when they have nothing to do; the spec's "bypass the stretcher at ratio 1.0 in every mode" is already met by Tracktion with Signalsmith and is a measurable improvement over Live. Signalsmith Stretch is MIT and header-only, so it is the default stretcher for the engine; élastique stays an optional upgrade.

### 3.1c Delay compensation and automation, measured 2026-10-08

Probe: `probe_pdc` plays one clip on two tracks, the second through a latency-reporting device, and compares the sum with the device-free sum.

| Target | Device | Device latency | Sum vs device-free sum | Strategy |
|---|---|---|---|---|
| Live 12 | FabFilter Pro-L 2 | 1,851 samples (42 ms at 44.1 kHz) | identical after a 1,851-sample shift (residual −400 dBFS) | **delay-all**: every other track is delayed to the slowest, as the FAQ states |
| Live 12 | Live Limiter, lookahead setting 2 | 0 samples | identical | the stock Limiter reports no latency (or the lookahead write did not apply; same ambiguity as section 4.2a) |
| Tracktion | Latency Tester 10–400 ms, clips starting at 1.0 s | as set | **byte-identical at every latency** | **advance**: the latent track is rendered early, the sum is not shifted |
| Tracktion | same, clips starting at 0.0 s | as set | residual −72 to −134 dBFS, not monotonic in latency | the advance strategy has no room before the timeline start, so the first `latency` samples of the latent track are lost |
| Reference engine | 20 ms | | exact | spec |

Reading [I]: both engines compensate correctly in the body of the timeline. The strategies differ in a way an agent-native engine must choose deliberately: delay-all keeps the timeline origin exact at the cost of global latency; advance keeps zero added latency but needs pre-roll before clip starts (or must fall back at t = 0). The spec adopts advance with an explicit pre-roll, and the acceptance test now places clips at ≥ 1 s or asserts the fallback.

**Automation resolution (Tracktion, `engine_bench.py::bench_automation`):** a 1 s linear pan ramp on an fs/4 tone under the −3 dB law changes gain on **every sample** (19,199 changes in 19,200 samples); the worst deviation from the analytic curve is 1.4 dB, which comes from the two-point curve being interpolated per sample in pan-position units while the law is non-linear at the extremes and the fs/4 peak envelope carries up to one sample of jitter. Automation is sample-accurate, not block-based: the [BENCH] in section 5.1 is resolved.

**Live SRC, repeated and swept in level:** 88.2→44.1 kHz, sweep at −1, −6, −12, −24 and −40 dBFS: aliasing **−69.2 dB relative to the sweep at every level**, ripple 0.004 dB, identical across repeats. The conversion is linear and deterministic. (The earlier −81 dB reading was an artefact of the first run's −12 dB track fader, which the analysis did not know about.)

### 3.2 Measuring the incumbents ourselves [I]

Because public data is thin, Phase 0 includes a black-box characterisation of Live (which Brent owns) using the same harness: pan curve, SRC sweep, 1:1 warp null, fade shape, delay-compensation alignment, limiter overshoot. This is legal black-box observation and produces the "Live-compatible" profile.

### 3.3 What has to be owned [I]

Only Live is required. Most targets in this plan are absolute (analytic pan curves, ITU and AES standards, a double-precision summing reference, an exact automation ramp) and need no other DAW.

| Item | Needed for | Status |
|---|---|---|
| Ableton Live | "Live-compatible" profile so imported `.als` sets sound right; stock-device parity baseline | Owned; **required** |
| REAPER | External render check during development | Free evaluation, low-cost licence; **recommended** |
| FabFilter Pro-L 2, Pro-Q | Limiter and EQ parity references; run inside any host, including ours | Trial, then buy the ones kept as permanent references; **recommended** |
| Logic, Cubase, Studio One, Bitwig, FL Studio, Pro Tools | Extra comparison points only | Optional; trial or free tiers where their terms allow rendering (terms not verified this session) |

Hard parity gates in this plan reference Live's stock devices plus the reference plugins above. No gate depends on a DAW other than Live.

---

## 4. Master bus and limiter spec

### 4.1 Verified evidence

| Item | Finding |
|---|---|
| Loudness measurement | ITU-R BS.1770-5: 400 ms blocks, 75% overlap, absolute gate −70 LKFS, relative gate −10 dB [V3] |
| True-peak reference | 4x oversampling, FIR low-pass, absolute value [V3] |
| Meter under-read by oversampling ratio | 4x: up to 0.69 dB; 8x: 0.17 dB; 16x: 0.04 dB; 32x: 0.01 dB (worst case, recomputed by a verifier) [V3] |
| Delivery ceiling | AES TD1008: ≤ −1 dBTP at the codec input for lossy streams; high-bitrate codecs may tolerate −0.5 dBTP; insufficient headroom can cause up to 3 dB of decode-side limiting [V3] |
| Loudness targets | AES TD1008: −16 LUFS for track-normalised music; −14 LUFS for the loudest album track [V3]. These are distributor normalisation targets, not mastering targets |
| FabFilter Pro-L 2 | Two-pass true-peak design; vendor states ~0.1 dB inter-sample overshoot at 4x oversampling with ≥ 0.1 ms lookahead "in most cases" [V3, vendor figure] |
| Live 12 Limiter | Lookahead 1.5/3/6 ms; ceiling modes Standard, Soft Clip, True Peak; true-peak protection is opt-in; no published oversampling or overshoot figure [V3] |
| Other stock limiters (Logic, FL, Studio One, Cubase, Pro Tools, REAPER, Bitwig), Ozone, Oxford, Limitless | **Nothing verified.** Platform targets for Spotify, Apple Music and YouTube also unverified |

### 4.2 Spec [I]

| Parameter | Target | Rationale |
|---|---|---|
| Default ceiling mode | True peak, −1.0 dBTP | TD1008; Live makes this opt-in, so default-on is a concrete improvement |
| Detection oversampling | ≥ 8x | 4x can under-read 0.69 dB |
| True-peak overshoot | ≤ 0.1 dBTP measured with a 16x meter | Matches Pro-L 2's stated figure, measured more strictly |
| Lookahead | Continuous 0.1–10 ms plus presets | Live offers three fixed values |
| Modes | Transparent, punchy, soft-clip, clip-then-limit | Parity with Live's three, plus a clipper stage |
| Built-in metering | Integrated, short-term, momentary LUFS; true peak; loudness range | Returned as data to the agent on every render |

### 4.2a Measured 2026-10-08: Live 12 Limiter vs FabFilter Pro-L 2

Probe: `daw_bench/profile.py::probe_limiter`, 16x true-peak meter, self-calibrated ceiling (a 0 dBFS steady sine reads back as the ceiling). Signals: fs/4 inter-sample stress tone (true peak 3.01 dB above its samples) and a −6 dB RMS noise burst. Live 12 at 44.1 kHz, device defaults except the mode switch.

| Device | Ceiling read back | Stress-tone overshoot (dBTP above ceiling) | Noise-burst overshoot |
|---|---|---|---|
| Live Limiter, mode 0 (Standard) | −0.30 dBFS | **+2.93 dB** | +1.82 dB |
| Live Limiter, mode 1 (Soft Clip) | −1.32 dBFS | +2.85 dB | +3.15 dB |
| Live Limiter, mode 2 (True Peak) | −0.30 dBFS | +0.02 dB | **+0.66 dB** |
| Live Limiter, mode 2, lookahead setting 2 | −0.30 dBFS | +0.02 dB | +0.66 dB (no change; the lookahead parameter write may not have applied) |
| FabFilter Pro-L 2, defaults | −0.02 dBFS | +0.01 dB | **+0.13 dB** |

Reading [I]: Live's default mode is a sample-peak limiter and lets the full 3 dB inter-sample overshoot through, as the manual implies. Its True Peak mode holds the synthetic stress tone but still overshoots a noise burst by 0.66 dB; Pro-L 2 holds both to within its stated ~0.1 dB. The spec target (≤ 0.1 dBTP overshoot, true-peak mode on by default) therefore sits at Pro-L 2's level and is an improvement over Live's stock device on both counts (default mode and worst-case overshoot). The Soft Clip mode's lower read-back ceiling is the clipper shaving the steady sine, not a different ceiling setting.

### 4.3 Limiter acceptance tests

1. Inter-sample stress signals (fs/4 phase-shifted sine, clipped square, dense EDM master): overshoot ≤ 0.1 dBTP at 16x metering.
2. THD and IMD at 3, 6 and 9 dB gain reduction on a 50 Hz + 7 kHz pair; must be at or below the same measurement on Pro-L 2 and Live 12 Limiter run through the same harness.
3. Blind ABX against Pro-L 2 at matched loudness, 6 dB gain reduction (protocol in section 12.3).

---

## 5. Engine foundation

### 5.1 What is known

| Topic | Finding |
|---|---|
| Tracktion Engine scope | High-level DAW data model as a JUCE module, C++20, GPLv3-or-commercial, separate JUCE licence needed [V3] |
| Tracktion graph | Static node graph, lock-free multithreaded player, latency nodes at sum points [V1] |
| Tracktion published benchmarks | A benchmarks page exists but returned no numbers; "primarily for internal use" [V1] |
| Tracktion pricing 2026 | Not published on the page fetched [V1]. 2018 tiers (free under ~$50k revenue, then ~$35–50/month) are unconfirmed |
| Tracktion automation resolution, 64-bit summing, headless use, crash isolation | Not found [BENCH] |
| JUCE licence | JUCE modules including `juce_dsp` are AGPLv3 or commercial [V3]. JUCE 8 tiers: free under $20k revenue, Indie $40/month to $300k, Pro $175/month [V1] |
| Rust | Dropseed is AGPL and archived; `plugin_host` crate's VST3/CLAP bridges are stubs [V3]. `clack` is a real CLAP host library [V1]. No proven Rust path for Audio Unit hosting [I] |
| VST3 SDK | MIT since 3.8.0, October 2025 [V1] |
| CLAP | MIT [V1] |
| REAPER as engine | Mature and scriptable with CLI render, but closed, not embeddable, and not Live-like [V1] |

### 5.2 Architecture worth adopting from each DAW

| Source | Technique | Evidence |
|---|---|---|
| Ableton | Work-stealing task scheduling across the audio graph | [V1] ADC 2025 talk (Susser); no numbers extracted |
| Bitwig | Five plugin sandbox modes, from in-process to one process per plugin | [V1] Bitwig user guide |
| REAPER | Anticipative processing: render non-live tracks ahead on large buffers | [V1] Cockos forum |
| Cubase | ASIO-Guard: large pre-processing buffer for non-monitored tracks, small buffer for live ones | [V1] Steinberg help centre |
| Ardour 6 | Sample-accurate latency compensation on every signal path | [V1] ardour.org |
| Apple | Realtime threads must join the device's audio workgroup on Apple silicon | [V1] Apple developer docs |

### 5.3 Decision matrix

| Criterion | Weight | Tracktion Engine | Custom C++ core | Rust core + C++ plugin host | REAPER-backed |
|---|---|---|---|---|---|
| Delay compensation on all paths | 3 | Present, recent fixes [V1] | Build | Build | Mature [I] |
| Multicore scheduling | 3 | Present, unmeasured [BENCH] | Build | Build | Mature [V1] |
| Sample-accurate automation | 3 | **Yes, per-sample (measured, section 3.1c)** | By design | By design | Unverified |
| 64-bit summing | 2 | Unknown [BENCH] | By design | By design | Unverified |
| Deterministic offline render | 3 | Unknown [BENCH] | By design | By design | [BENCH] |
| Headless | 3 | No evidence [BENCH] | By design | By design | CLI only |
| Plugin crash isolation | 2 | None built in [I] | Build | Build | Available |
| Clip launcher and warp ready | 2 | Yes (v3) [V1] | Build | Build | No |
| Control over pan law, SRC, fades (section 3) | 3 | Requires engine modification | Full | Full | None |
| Licence cost for closed source | 1 | Tracktion + JUCE | JUCE only, or none | None | Per-user REAPER |
| Time to first sound | 2 | Weeks | Months | Months+ | Days |

### 5.4 Recommendation [I]

Do not commit before Phase 0. The quality spec in section 3 needs control over summing, pan law, SRC, fades and automation timing. Tracktion Engine supplies the most features soonest, but those exact properties are its unknowns. So:

1. **Fixed regardless of engine:** the project document model, the agent API, the out-of-process plugin host (C++ on the MIT VST3 SDK, CLAP, and AudioToolbox), the test harness, and a small **Python reference engine** (`daw_bench/ref_engine.py`) that is the audio-quality spec made executable: selectable pan law, flat SRC, 64-bit summing, defeatable edge fades. The real engine must null against it.
2. **Phase 0 loop:** run the same probes against Live and against Tracktion Engine, and the twelve benchmarks in section 12.1 against Tracktion Engine. GPLv3 removes the licence cost, so the question is only whether its measured gaps (delay compensation null, automation timing, determinism, headless) can be closed in a fork we maintain. If they can, build on it; if not, build a custom C++ graph on JUCE and keep Tracktion as a measured reference.
3. **REAPER** serves as an external render oracle during development, not as a foundation.
4. **Rust** is deferred: the plugin-hosting gap is the dominant risk.

---

## 6. Competitive stock audio effects and instruments

### 6.1 Licensing reality

| Source | Licence | Usable in a closed product? | Evidence |
|---|---|---|---|
| chowdsp_utils effect modules (compressor, EQ, filters, reverb, waveshapers) | GPLv3 | No, unless separately licensed from the author | [V3] |
| chowdsp_wdf (wave digital filters) | BSD-3-Clause | Yes | [V3] |
| RTNeural (realtime neural inference) | BSD-3-Clause | Yes | [V3] |
| Signalsmith DSP (delays, interpolators, envelopes, FFT/STFT) | MIT | Yes | [V3] |
| Surge XT | GPLv3 | No (sst-* sub-libraries unverified) | [V3] |
| Schlecht's FDN Toolbox | GPL-3.0 | No; implement from the paper | [V3] |
| JUCE `juce_dsp` | AGPLv3 or commercial | Only with a JUCE licence | [V3] |
| Faust compiler | Generated code generally carries the licence of the DSP source [V1]; per-library licences must be checked | Case by case | [V1] |
| Cmajor | Licence page fetched; terms not verified | Unverified | — |
| Airwindows, DaisySP, HIIR, STK, Cycfi Q, KFR, Vital, Dragonfly, Calf, LSP, x42, ZL plugins | **Unverified this session** | Check each before use | — |

Consequence: the project is GPLv3 (section 14), so chowdsp, Surge's DSP, the FDN toolbox and Rubber Band are directly usable; the "closed-source OK" column above is kept only so a later relicensing decision can see what it would cost. The loop in section 12.2 measures each adopted component against the reference device and decides whether to tune, swap or rewrite it [I].

### 6.2 Algorithm plan per device class

| Device | Algorithm | Evidence | Measurable target |
|---|---|---|---|
| **EQ** | Vicanek matched biquads: poles by impulse invariance, numerator fitted to the analog response; closed-form, cheaper than Orfanidis/Massberg, no oversampling | [V3] Vicanek 2016 (self-published, widely adopted) | Magnitude error vs. analog prototype ≤ 0.1 dB to 20 kHz at 44.1 kHz for a +12 dB bell at 16 kHz |
| EQ modulation | TPT/state-variable structures for click-free fast modulation | [B] Zavalishin, *The Art of VA Filter Design*; Simper (Cytomic) SVF notes | No audible zipper on a 20 Hz–20 kHz sweep in 10 ms |
| EQ phase modes | Minimum phase default; linear phase via FFT/FIR; dynamic bands | [B] | Linear-phase mode: phase deviation ≤ 1° in passband; latency reported to the host |
| **Compressor** | Feedforward, log-domain detector with smooth decoupled peak detection; lookahead; program-dependent release; sidechain filter | [B] Giannoulis, Massberg & Reiss, JAES 2012. Fetch failed this session | Static curve error ≤ 0.1 dB; attack/release within 5% of setting; THD at 10 dB reduction ≤ reference device |
| **Limiter** | Section 4 | [V3] for targets | Section 4.3 |
| **Saturation, waveshaping** | Antiderivative anti-aliasing (ADAA) plus 2x oversampling. Holters' stateful ADAA at 2x gives low-frequency aliasing comparable to 5x unmitigated on a diode clipper and a Tube Screamer-style circuit | [V3] Holters, DAFx-19 (qualitative spectra, one tone, two circuits) | 1244.5 Hz sine, +24 dB drive: aliasing components ≤ −90 dBFS below 20 kHz |
| ADAA caveat | In feedback loops the scheme adds a half-sample delay; response above fs/3 degrades, so ~2x oversampling is still needed | [V3] | Included in the test above |
| Memoryless ADAA | First- and second-order ADAA for static waveshapers | [B] Parker, Zavalishin & Le Bivic, DAFx-16 | Same aliasing test |
| **Reverb, algorithmic** | Feedback delay network with graphic-EQ-class attenuation filters for accurate per-band decay; one-pole shelves are cheaper but miss the specified T60 | [V3] Schlecht, DAFx-20 | Per-band T60 error ≤ 5%; echo density and modal density reported; no metallic ringing in MUSHRA |
| Reverb, plate | Dattorro plate: 4 input diffusers into a figure-eight tank; published values are for 29,761 Hz and must be rescaled; modulate tank all-passes ~1 Hz with user-controllable depth; all-pass interpolation preferred | [V3] Dattorro, JAES 1997 | Decay matches setting ≤ 5%; no pitch wobble on piano at default depth |
| Reverb, convolution | Partitioned convolution with non-uniform partitions for zero latency | [B] Gardner 1995; Wefers 2014 | Null vs. direct convolution ≤ −120 dBFS; latency 0 samples |
| **Analog delay, chorus, flanger** | Holters–Parker bucket-brigade model running at the BBD clock rate with input/output filters folded in | [V3] Holters & Parker, DAFx-18 (abstract only) | Aliasing and clock-noise behaviour matches a measured hardware reference qualitatively; no zipper under delay-time modulation |
| Delay-line interpolation | Lagrange, polyphase and Kaiser-sinc interpolators | [V3] available in Signalsmith DSP (MIT) | THD of a modulated 1 kHz tone ≤ −80 dB |
| **Virtual-analog filters** | Zero-delay-feedback ladder, Sallen-Key, diode and state-variable with nonlinear solve | [B] Zavalishin; Huovilainen; D'Angelo & Välimäki | Self-oscillation tuning error ≤ 3 cents 20 Hz–10 kHz; stable under audio-rate cutoff modulation |
| **Circuit models** | Wave digital filters for white-box models | [V3] chowdsp_wdf, BSD-3 | Frequency response within 0.5 dB of SPICE reference |
| **Neural effects** | RTNeural for inference. NAM A2 vendor figures: ~64 full or ~200 lite instances on an M-series MacBook (conditions unstated) | [V3] licence; [V3, vendor figure] performance | ≤ 2% of one core per instance at 48 kHz for the lite model on M4 Max [BENCH] |
| **Oscillators, wavetable synth** | Mip-mapped wavetables with high-order interpolation; BLEP/minBLEP for classic shapes | [B] Välimäki & Huovilainen; nothing verified | Sweep 20 Hz–20 kHz saw: aliasing ≤ −90 dBFS below 18 kHz |
| **Sampler** | Windowed-sinc interpolation, selectable length | [B] | Transposition ±24 semitones: aliasing ≤ −100 dBFS with the high-quality kernel |
| **FM, granular, physical modelling** | Not researched in depth | — | Defined in Phase 3 |

### 6.3 What the incumbents' devices actually do

Nothing verified. No claim survived about EQ Eight's oversampling mode, Pro-Q's natural phase, Logic's Channel EQ, Live's Wavetable/Operator, or Vital/Serum interpolation. The plan therefore measures the references directly with the parity harness (section 12.2) instead of relying on descriptions.

### 6.4 Proving parity

| Method | Use | Evidence |
|---|---|---|
| Signal measurements (null depth, THD+N, aliasing sweep, impulse and step response, latency, CPU) | Primary gate | [I] |
| Perceptual metrics (PEAQ, ViSQOL, 2f-model) | Supporting only. Such measures are often used outside their validated domain; in one study the 2f-model outperformed PEAQ, POLQA, PEMO-Q and ViSQOLAudio on coding and separation tasks | [V3] Torcoli et al., IEEE/ACM TASLP 2021 (authors developed the 2f-model) |
| Listening tests (MUSHRA per ITU-R BS.1534, ABX) | Final confirmation | [B] standard not fetched |
| pluginval, Plugin Doctor | Host-compliance and curve inspection | [B] |

### 6.5 Agent-authored devices

A working proof of concept exists: natural language → Faust → validated → JIT-compiled through libfaust/LLVM → hot-swapped into a live VST3 without stopping playback [V1, `Losera/incant-audio`]. Plan [I]:

- Embed a DSP language with a JIT (Faust first; Cmajor if its licence permits) as a first-class device type.
- The agent writes source text; the engine compiles, runs the device test suite (stability, DC, denormals, CPU budget, aliasing), and only then inserts it.
- Device source lives in the project document, so it diffs and versions like everything else.

---

## 7. MIDI engine and MIDI effects

### 7.1 The bar to match

| Reference | What it does | Evidence |
|---|---|---|
| Live 12 MIDI Tools | Clip-level Transformations (Arpeggiate, Chop, Connect, Glissando, LFO, Ornament, Quantize, Recombine, Span, Strum, Time Warp, Velocity Shaper) and Generators (Rhythm, Seed, Shape, Stacks, Euclidean). Native tools closed; user tools via Max for Live patching | [V3] Live 12 manual |
| Bitwig Operators | Per-event properties: Chance, Repeats (2–128 or rate 1/2–1/128, with curve and velocity target), Occurrence (11 conditions incl. fill and first/previous), Recurrence. Apply to audio events too | [V3] Bitwig user guide |
| Logic Scripter | User-authored JavaScript MIDI effect; processes once per audio block, so not sample-accurate by design | [V1] Apple docs |
| REAPER JSFX | Text files, hot-reload, sample-offset MIDI send and receive | [I] |
| Cubase Logical Editor | Declarative filter-then-act rule engine with presets | [I] |
| Realtime MIDI devices in Live, Bitwig, Logic, FL, Studio One, Reason | Arpeggiators, chord, scale, random, velocity, note length, echo, strum, humanise | [I] not verified |

### 7.2 Protocol facts

| Topic | Finding |
|---|---|
| VST3 | Carries no raw MIDI. Host translates notes to Events, controllers to parameters via `IMidiMapping`, per-note data to NoteExpression; the plugin declares CC assignments | [V3] Steinberg developer portal |
| VST 3.8 | Adds `IMidiMapping2`/`IMidiLearn2` for MIDI 2.0; a UMP-carrying extension is not yet in the SDK | [V1] Steinberg forum |
| CLAP | Note events carry port, channel, key and `note_id`; note expressions for volume, pan, tuning, vibrato, expression, brightness, pressure; dialects MIDI, MPE, MIDI2 | [V1] CLAP headers |
| Windows MIDI Services | Generally available February 2026 with UMP as the internal format | [V1] Microsoft |
| DAW-level MIDI 2.0 support | Only one low-reliability blog; treat as unknown | — |
| MTS-ESP | One master plugin defines tuning for unlimited clients; licence not fetched | [V1] |
| Live 12 tuning systems, PPQ per DAW, groove pool details, MPE support per DAW | Background knowledge only | [I] |

### 7.3 Design [I]

| Element | Decision | Rationale |
|---|---|---|
| Time base | Rational beat positions plus sample offsets resolved at render; no fixed PPQ exposed | Avoids tick quantisation; sample-accurate delivery |
| Note identity | Stable note IDs; per-note expression lanes (pitch, pressure, timbre, volume, pan) at 32-bit | Maps cleanly to CLAP, VST3 NoteExpression, MPE and MIDI 2.0 |
| Pitch | Continuous pitch resolved through a tuning table at note-on; import Scala `.scl/.kbm`; MTS-ESP client and master | Microtonality without per-device hacks |
| Per-event operators | Chance, repeats, occurrence and recurrence stored on the note | Parity with Bitwig, declarative, diffable |
| Clip-level tools | Transform and generate functions over note lists, covering every Live 12 tool | Parity with Live |
| Groove | Per-subdivision timing and velocity offset vectors, swing ratio, humanise term; extraction from audio or MIDI. Reuse `sandbox/groove.py` | Feel as a first-class object |
| Scriptable note effects, tier 1 | Declarative ruleset (filter → action), validated before run | Safe target for agents; Logical Editor model |
| Scriptable note effects, tier 2 | `process(events_in, block_ctx) → events_out` with sample offsets, compiled to WASM with an instruction budget, deterministic seeded RNG, hot-reload at block boundaries | Sample-accurate, sandboxed, unlike Scripter's per-block model |
| Agent note format | Compact JSON note lists over the lossless model. ABC notation uses ~38% of the tokens of MIDI-like sequences but loses micro-timing and per-note dynamics [V1, ChatMusician and MIDI-LLM papers] | Offer an ABC-like summary view for reasoning, JSON for edits |

### 7.4 MIDI acceptance tests

1. Note onset delivered to an internal test device within ±0 samples of its document position at 44.1, 48 and 96 kHz.
2. Each of Live 12's 17 MIDI tools and Bitwig's 4 operators has an equivalent with a documented behavioural test.
3. MPE round trip: record, edit, play to a CLAP and a VST3 instrument with per-note pitch error ≤ 1 cent.
4. A tier-2 script that exceeds its instruction budget is stopped without an audio dropout.
5. Seeded generative tools produce identical output across 10 runs.

---

## 8. Best of all DAWs

The strengths below are common knowledge [I]; no reviews or manuals were fetched for this matrix. Copying functionality is legally fine; the names are trademarks and are not reused.

| Rank | Capability to adopt | From | Why (agent value × human value ÷ cost) |
|---|---|---|---|
| 1 | Text-serialisable project and open action list | REAPER | Agents read and write everything declaratively |
| 2 | Clip launcher plus arrangement on one timeline model | Live | Core human workflow; the reason for the project |
| 3 | Racks with macros | Live | One control surface for many parameters |
| 4 | Unified modulation of any parameter | Bitwig | Movement as data an agent can author |
| 5 | Plugin sandboxing with selectable granularity | Bitwig | Long agent runs survive plugin crashes |
| 6 | Declarative note-rule engine | Cubase | Safe agent-authored MIDI transforms |
| 7 | Routing matrix and per-clip effects | REAPER | Simple to describe programmatically |
| 8 | Anticipative large-buffer processing for non-live tracks | REAPER, Cubase | Headroom for agent-heavy sessions |
| 9 | Chord track and arranger sections | Cubase, Studio One | Harmonic and structural spine for agents |
| 10 | Scratch pads | Studio One | Branch-and-compare for agent experiments |
| 11 | Clip gain and comping playlists | Pro Tools | High human value |
| 12 | Expression maps | Cubase | Separates notes from articulation |
| 13 | Groove extraction | Live | Feel as a parameter |
| 14 | Clip aliases and hybrid audio/MIDI tracks | Bitwig | Reuse without duplication |
| 15 | Per-note effect commands | Renoise | Compact text-friendly note control |

Deferred: generative session players (Logic) are costly to do well and overlap with the agent itself.

---

## 9. Agent-native architecture

| # | Requirement | Evidence |
|---|---|---|
| 1 | One canonical, text-serialisable project document; the GUI is a view | Zoo code-CAD, Remotion `Clip[]` [V1] |
| 2 | Git-diffable: line-oriented, stable IDs, plugin state as referenced blobs | Ardour XML and REAPER `.rpp` diff complaints [V1] |
| 3 | Code-mode API: `search_api` + `execute` in a sandbox, typed bindings, a few high-level tools | Cloudflare (2 tools ≈ 1,000 tokens vs. >1M for one tool per endpoint), Anthropic code-execution write-up [V1]; DAWZY uses 3 MCP tools over REAPER [V1] |
| 4 | Transactions: atomic, dry-run, diff preview, one undo stack shared with the human, attribution per change | DAWZY [V1] |
| 5 | Query-first reads with filtering and pagination | Blender MCP reports [V1] |
| 6 | Headless, deterministic, faster-than-realtime render as a first-class call | Repo's own need |
| 7 | Analysis as return values: LUFS, true peak, spectrum, stem deltas. Deterministic measures lead; audio LLMs are secondary | Multimodal models are near ceiling on MIDI but unreliable on audio [V1, arXiv 2510.22455] |
| 8 | Symbolic-first: notes, automation, parameters as data | Same |
| 9 | Out-of-process plugin hosting | Bitwig [V1] |
| 10 | Agent-authored devices and MIDI tools (sections 6.5, 7.3) | incant-audio [V1] |
| 11 | Project format: own native text model; DAWproject (MIT spec; Bitwig, Studio One, Cubase 14) as export; `.als` as import | [V1] |

Determinism contract [I, from V1 sources]: identical output on the same machine, same plugin versions and same seeds. Requires a fixed summing topology, explicit flush-to-zero in both realtime and offline paths, pinned floating-point flags (no implicit FMA contraction), and seeded RNG in every internal device. Third-party plugins are flagged deterministic or not by a ten-render test.

Headless constraints on macOS [V1, weak sources]: Audio Units need a pumped main-thread run loop; many plugins need a logged-in GUI session; licence dialogs cannot be suppressed generically. The plugin host process therefore runs with a hidden window and a main-thread loop.

### Reuse from this repo

| Asset | Role |
|---|---|
| `daw_translation/als_parser.py` | `.als` import bridge |
| `daw_translation/render_host.py`, `render_pool.py`, `render_worker.py` | Warm plugin host; becomes an external render oracle |
| `harness/stem_analysis.py`, `harness/enrich_sidecars.py`, `sandbox/audio_metrics.py`, `sandbox/midi_metrics.py` | Analysis-as-return-value library |
| `sandbox/fidelity.py`, `eval_fidelity.py`, `compare_frozen.py` | Seed of the parity harness |
| `sandbox/groove.py` | Groove model |
| `harness/perception_recorder.py` | Observation trajectories for training |
| `harness/unified_mcp_bridge.py` | The 77-tool surface to collapse; also the migration test list |

---

## 10. Dependency licence register

| Component | Licence | Closed-source OK | Evidence |
|---|---|---|---|
| VST3 SDK 3.8 | MIT | Yes | [V1] |
| CLAP | MIT | Yes | [V1] |
| Audio Unit hosting (AudioToolbox) | Apple SDK | Yes | [B] |
| JUCE | AGPLv3 or commercial | With licence | [V3] |
| Tracktion Engine | GPLv3 or commercial | With licence | [V3] |
| Signalsmith DSP | MIT | Yes | [V3] |
| Signalsmith Stretch | MIT | Yes | [V1] |
| Bungee | MPL-2.0 (Ableton maintains a fork) | Yes, file-level copyleft | [V1] |
| Rubber Band | GPL or commercial | With licence | [V1] |
| zplane élastique | Commercial | With licence | [V1] |
| chowdsp_wdf | BSD-3 | Yes | [V3] |
| RTNeural | BSD-3 (Eigen MPL-2.0, xsimd BSD-3) | Yes | [V3] |
| chowdsp_utils DSP modules, Surge XT, FDN Toolbox | GPLv3 | No | [V3] |
| beat_this (beat tracking) | MIT code and weights | Yes; check training-data terms | [V1] |
| madmom models, Essentia models | Non-commercial | No | [V1] |
| Ableton Link | GPLv2+ or proprietary licence from Ableton | With licence | [V1] |
| DAWproject | MIT spec | Yes | [V1] |
| Faust, Cmajor, libebur128, r8brain-free, HIIR, MTS-ESP | **Verify before use** | — | Not verified |
| Pedalboard, DawDreamer | GPLv3 | Only as a separate test-time process, never linked | [V1] |

---

## 11. Production roadmap

Effort figures are estimates for one developer on an M4 Max with AI coding agents [I]. Every phase ends at a gate; a failed gate blocks the next phase.

### Phase 0: Measure before building (4 weeks)

| Deliverable | Gate |
|---|---|
| Test and benchmark harness (section 12) with BS.1770-5 meter at 16x | Meter matches EBU reference signals within ±0.1 LU and ±0.1 dBTP |
| Black-box profile of Live: pan curve, SRC sweep, 1:1 warp null, fade shape, delay-compensation alignment, limiter overshoot | Profile stored with signals and scripts in the repo |
| Python reference engine passes the section 3 probes (executable spec) | Pan law fit exact, SRC alias ≤ −120 dB, fade 4 ms ± 0.3, unity residual ≤ −140 dBFS |
| Tracktion Engine through the same probes plus the twelve benchmarks in 12.1 | **Probes done 2026-10-08 (sections 3.1a, 3.1b, 4.2a)**; benchmarks pending. Go/no-go with numbers: gap to the reference engine per probe |
| Acquire references per section 3.3: REAPER, Pro-L 2 and Pro-Q trials | Installed and rendering through the harness |
| Counsel review of section 2; product name search | No blocking issue |
| Go-to-market decision (section 14) | **Decided 2026-10-05: open source, GPLv3** |

### Phase 0 outcome (2026-10-08)

| Deliverable | Status |
|---|---|
| Measurement harness with 16x true-peak meter | **Done**: `daw_bench/`, 30 tests; meter within 0.04 dB on reference tones |
| Black-box profile of Live | **Done**: pan law, 1:1 transparency, edge fades, SRC, six warp modes, limiter modes, delay compensation; all match Live's documentation where it documents them (sections 3.1a–c, 4.2a) |
| Python reference engine (executable spec) | **Done**: `ref_engine.py` passes every probe |
| Tracktion Engine through the probes and benchmarks | **Done** for the offline set; realtime set deferred to Phase 1 |
| References acquired | Live (owned), Pro-L 2 (owned, on the master chain); REAPER and Pro-Q not yet needed |
| Counsel review, product name | Not started |
| Go-to-market | Decided: GPLv3 |

**Engine decision, recommended: build on Tracktion Engine, in a fork.** Measured against the hard gates: delay compensation exact (with pre-roll), renders byte-identical, automation per-sample, headless offline render at 21x realtime, 1:1 playback bit-transparent, Signalsmith stretch bypassed at 1:1. Measured gaps, all engine-level and all small: (1) the sinc resampler is not bypassed at ratio 1.0; (2) the mix bus is 32-bit float (−126 dB re sum vs the −140 dB gate); (3) compensation by advancing has no pre-roll at t = 0. Configuration gaps (pan law, edge fades, SRC quality) are per-clip settings. Nothing measured points to a custom C++ graph being worth its 12+ months. Phase 1 therefore starts from a Tracktion fork; the realtime benchmarks (track ramp, sandbox overhead, crash isolation, clip-launch timing) run in Phase 1 once an audio device path and the out-of-process host exist, and remain exit criteria for it.

What Phase 0 changed in the spec, from measurement rather than assumption: the delay-compensation strategy is now explicit (advance with pre-roll; Live uses delay-all); the SRC target (−120 dB aliasing) is a 50 dB improvement over Live (−69 dB), not parity; the limiter target (true-peak default, ≤ 0.1 dB overshoot) is Pro-L 2's measured level and 0.5 dB better than Live's True Peak mode on noise; warp bypass at 1:1 is a measured advantage over Live's Complex modes.

### Phase 1: Engine core and plugin host (3–4 months)

| Deliverable | Gate |
|---|---|
| Audio graph, 64-bit bus, selectable pan law, SRC, fades | Section 3 tests 1, 2, 3, 6 pass |
| Delay compensation on all paths | Test 7 passes (sample-exact null) |
| Sample-accurate automation | Test 8 passes (< 1 sample) |
| Out-of-process VST3/AU/CLAP host | ≥ 95% of a 50-plugin compatibility list load, process and restore state; killing a plugin process does not stop the engine |
| Sandbox overhead | ≤ 0.3 ms added round trip and ≤ 10% CPU vs. in-process [BENCH threshold] |
| Offline render | ≥ 20x realtime on a 64-track, 5-minute project; 10 renders byte-identical with deterministic plugins |
| Realtime | ≥ 300 tracks of a fixed 6-plugin chain at 128 samples with zero dropouts [BENCH threshold; one unverified blog reports Logic at ~405] |
| Headless | Full render with AU and VST3 instruments, unattended |
| Serum fidelity | Gap vs. in-Live render ≤ 1 dB in 20–250 Hz (repo baseline: 5–15 dB) |

**Phase 1 spike, plugin-host bake-off (2026-11-08), `daw_bench/host_bakeoff/RESULTS.md`.** The same probe ran on 50 plugins through a JUCE in-process host (C++) and through plughost 0.2.1 (Rust, out-of-process).
- **Probe completion (load, process, save, restore):** plughost 48/48, JUCE 47/48 (Pro-Q 3 AU segfaults).
- **Restore nulls for deterministic plugins:** plughost 26/27, JUCE 22/22.
- **Kill test:** plughost recovered from a SIGKILL'd helper in 123 ms and finished the render.
- **Added time per block:** median 0.013 ms (gate 0.3 ms).
- **Decision: the plugin host is Rust (plughost) behind the Tracktion C++ engine.**
- **Serum fidelity gate PASSED (2026-11-08):** the "headless Serum is bassier" gap was missing tempo. With a playing transport at the set's tempo, both hosts land **+0.27 dB flat across all bands** against a fresh Live freeze (+0.6 dB against the July freeze), down from 6–14 dB. Every engine and render path must therefore send a transport. pedalboard (the sandbox renderer) cannot.
- **Bridge spike (2026-11-08, `daw_bench/plughost_bridge/RESULTS.md`):** Tracktion hosts plugins through plughost via a custom JUCE plugin format and a Rust C ABI.
  - Offline renders through the bridge are **bit-identical** to in-process, with delay compensation exact.
  - At 128 samples: **0 dropouts after warm-up up to 64 Serum tracks** (2 quanta of latency, +5.8 ms). In-process Tracktion drops out from 1 track (97 overruns at 32).
  - Killing every helper mid-playback costs **0 engine overruns**; tracks are back in 0.71 s.
  - Memory: Serum is ~3.2 GB per instance either way; the bridge adds ~0.25 GB per track.
- **Track-ramp gate on a real CoreAudio device (2026-11-09): NOT MET** (`daw_bench/plughost_bridge/RESULTS.md`, second part).
  - **Bridged vs in process:** Tracktion with bridged chains runs 64 tracks of a heavy 6-plugin mix chain (in process: 16) and 128 tracks of a light chain (in process: 16; beyond that, Kilohearts goes silent in process).
  - **Two fixable blockers before 300:**
    - every plughost helper creates its own CoreAudio workgroup interval, so startup grows past an hour at 256 tracks; removing it breaks helper deadlines;
    - the engine pays ~4–8 µs per bridged track per callback, which overruns the 2.9 ms period at 300.
  - **Fixes:** one shared device workgroup joined by all helpers, and batched helper wake-ups.
  - **The heavy chain itself caps any host near 255 tracks on this machine** (0.137 ms per block), so the gate needs the chain fixed, plus a Live baseline on that chain.
- **Shared device workgroup BUILT (2026-11-09):** helpers join the engine's CoreAudio device workgroup over a Mach rendezvous. Startup now takes under a second at 300 tracks, with zero missed quanta at any size. **256 tracks × 6 plugins now play clean at 128 samples**; 300 fails only on the engine's ~4.7 µs per bridged track.
- **Realtime gate parked at 256 × 6 (decided 2026-11-21):** Brent chose to move on to the engine core and Phase 2 rather than chase 300 first. Batching the per-track wake-ups, the 64-sample ramp and a Live baseline on the same chain stay open.
- **Engine-core gaps closed on the fork (2026-11-21, section 12.1b):** sinc bypass at 1:1, delay compensation exact from t = 0, 64-bit summing at mix points. All three gates pass.
- **Plugin state through the bridge (2026-11-21, `bridge_bench.py --only state`):** the bridged plugin now implements `getStateInformation`/`setStateInformation` (each chain slot's native preset) and exposes parameters (`ph_parameters_json`, `ph_set_parameter`).
  - Parameter edits on two bridged plugins, saved in Tracktion's own edit file and loaded in a fresh process: the render is **bit-identical** to the edited one (edit vs default: −0.9 dBFS apart).
  - **10 renders of the loaded edit are sample-identical.** Only two WAV header bytes differ (the embedded render time), so file-level byte identity needs that stamp fixed.
  - State also carries across a sample-rate reopen of the helper.
  - Gotcha: bridged plugins must be resolved from their identifier through `EngineBehaviour::findDescriptionForFileOrID`. Without that hook Tracktion falls back to matching by name against its persisted plugin list and can load a different chain.
- **Still open in Phase 1:** Tracktion automation of bridged parameters (today they are set from the control thread only); the three realtime items above.

### Phase 2: Document model and agent API (2–3 months, overlaps Phase 1)

| Deliverable | Gate |
|---|---|
| Native text project format with stable IDs | Round trip load→save is byte-identical; a one-note edit yields a ≤ 3-line diff |
| Code-mode API with transactions, dry-run, undo | The 77 existing tool behaviours are reproducible through ≤ 5 tools; API description ≤ 2,000 tokens |
| Analysis return values on every render | LUFS, true peak, spectrum and stem deltas returned in one call |
| `.als` import, DAWproject export | 20 of Brent's own sets import with tracks, clips, tempo and stock-mappable devices intact |

**Phase 2 first cut (2026-11-21), `daw_project/`.**
- **Why a native format, measured:** Tracktion's own edit XML changes **48 of 100 lines** on a no-op load → save, **49 lines** for one added note (`bridge_bench.py --only edit_format`), and holds plugin state inline as base64 (one 1,875-character line). Gate: byte-identical, ≤ 3 lines.
- **Format (`project.py`):** a directory with `project.jsonl` (one entity per line: project, track, device, clip, note; stable random IDs; one canonical order) and `blobs/<sha256>` for plugin presets. Device parameters are plain data (`params: {"Drive": 0.9}`).
  - **Round trip: byte-identical. One-note edit: 1 changed line** (moving a note: 2). Both gates pass.
- **Transactions:** every change is attributed and all-or-nothing, with dry-run, a line diff, and one undo/redo stack.
- **Engine binding (`render.py`):** a project compiles to one engine job and renders offline through the patched Tracktion with each track's devices in a plughost helper, returning integrated LUFS, true peak and the 7-band spectrum in the same call.
  - A parameter edit in the document is one line out, one line in, and changes the render; undo gives back the **same samples**.
- **Code-mode API (2026-11-29), `daw_project/agent.py`, `song.py`, `mcp_server.py`.**
  - **Two tools:** `search_api` and `execute`. What a model is given up front is **under 400 tokens** (gate ≤ 2,000). `search_api` is generated from the docstrings of the `song` methods.
  - **`execute`** runs the agent's Python in a child process under macOS `sandbox-exec` (no network, no file writes, a time limit). One script is one attributed transaction with dry-run and the changed project lines in the reply. Undo history is saved in the project, so undo works across calls.
  - **The engine stays outside the sandbox:** the script asks the trusted parent to render over a pipe, so one script can edit, render the uncommitted edit, and read LUFS, true peak, spectrum, per-track stems, and the delta from the previous render.
  - **What the parent trusts from a script is one thing: the new document,** and only once it loads and every preset reference resolves to a stored blob. The parent derives the undo history itself (it replays the script's undo/redo steps and records whatever else differs), and it only lets the engine load plugins from the system plugin folders.
  - **Cost at song scale (42,771 records, 4.3 MB):** a call takes 0.75–1 s (process start plus loading the song); quantizing all 420 clips in one script takes 6 s. The history file is capped at about 5 MB.
  - **Gotcha:** Tracktion writes no file when a render is completely silent; `render.py` reports that as a successful silent render (`silent: true`), which matters for stems of tracks with no sound.
  - **Migration list (`migration.py`), the gate's "77 behaviours":** the catalog has 75 distinct tools. Each reproduced one is a script the tests run through `execute`.

    | Date | Reproduced | Obsolete by design | Waiting on a feature |
    |---|---|---|---|
    | 2026-11-29, first cut | 40 | 7 | 28 |
    | 2026-11-29, mixing structure and clip tools | 57 | 7 | 11 |
    | 2026-11-29, real-time transport | 61 | 7 | 7 |
    | 2026-11-30, transposing audio clips | **62** | 7 | **6** |

    The 6 left: warp modes, warp markers and looping on audio clips (3, Phase 3), clip launching (2, needs a session view, Phase 3), plugin windows (1, Phase 6).
  - **Gate status:** tool count (2 of ≤ 5) and description size (about 400 tokens for 40 methods) pass; behaviour coverage is 69 of 75, and every remaining tool belongs to a later phase.
- **Mixing structure (2026-11-29), measured against flat equivalents (`test_render.py`):** group tracks, return tracks with sends, and devices on the master.

  | Check | Null (dBFS) |
  |---|---|
  | Group fader at −6 dB vs each member at −6 dB | −156.5 |
  | Muted group vs the remaining track alone | exact |
  | Send at 0 dB / −6 dB to an empty return vs the track +6.02 / +3.53 dB louder | −147.0 / −150.5 |
  | A delay on the master vs the same delay on the only track | −156.5 |
  | Master volume −6 dB vs the track at −6 dB | −162.6 |

  - **In the document:** `track.type` ("group", "return"), `track.parent`, one `send` record per track-and-return pair, and devices whose `track` is `"project"` for the master chain. Removing a group or a return removes what hangs off it.
  - **Decision [I]: groups and returns are transparent at centre.** The −3 dB pan law applies to every fader in Tracktion, so a bus would drop already-panned signal by 3 dB. Buses get 3.01 dB of make-up (0 dB centre, +3 dB hard-panned).
  - **Gotchas:** Tracktion's renderer skips master plugins unless `useMasterPlugins` is set. Solo keeps the groups above a soloed track and every return audible.
- **Freeze, flatten, join, reverse, presets (2026-11-29):** a frozen or flattened track nulls against the live one below −100 dBFS with its fader, pan and sends still working, and unfreeze restores the project file byte for byte. MIDI clips join in the document; audio reverses into a new file in the project's `audio/` folder; installed `.vstpreset` files are listed for `add_device`.
- **The engine binary and real-time transport (2026-11-29), `daw_engine/`.** The hosting code shared with the bridge benchmark moved to `daw_engine/engine_host.h`; `daw_engine` is the product's own binary with three jobs: `render`, `params`, and `session`.
  - **Session:** a live engine that takes `load`, `play`, `stop`, `seek`, `position` on stdin. The MCP server owns one and starts it on the first `song.play()`. Measured on the virtual device: 1.8 s to start, 0.5 s to load a song, and playback advances 0.992 s per second of wall time; the same on the real CoreAudio device (1.48 s after 1.5 s).
  - **The playing song follows the document:** after a committed `execute`, the engine is given the new song and carries on from the same position (a reload of about 0.5 s, so audible as a gap).
  - **Not in the session yet:** offline renders (each render still starts its own process), recovery of a crashed helper, the shared device workgroup from the bridge benchmark, and incremental edits without a reload.
- **`.als` import (2026-11-30), `daw_project/als_import.py`.** Gate: 20 of Brent's own sets import with tracks, clips, tempo and stock-mappable devices intact.
  - **Survey:** the newest set from each of the 25 most recently used project folders (Live 12.4), each import checked against counts taken straight from the set's XML (track names, kinds and nesting; tempo; clip counts and start times; notes; devices). `python daw_project/als_import.py --survey list.txt out_dir`.

    | | Result |
    |---|---|
    | Sets imported intact | **25 of 25** |
    | Tracks / MIDI clips / audio clips / notes / sends | 1,084 / 2,005 / 6,258 / 11,715 / 97 |
    | Third-party VST3 devices imported as playable devices with state | 340 |
    | Devices kept as switched-off placeholders | 1,591 |
    | Audio clips that play correctly as they are | 3,464 (55%) |
    | Audio clips that need time-stretch (constant ratio) | 2,583 (41%) |
    | Audio clips that need warp markers (varying ratio) | 164 (3%) |
    | Audio clips transposed | 485 |
    | Audio files no longer on disk | 450 |
    | Automation envelopes imported / not imported | 62 / 60 (see automation below) |

  - **Gate status:** tracks, clips and tempo are intact for 25 of 25. "Stock-mappable devices" cannot be met yet: the placeholders are almost all Live's own devices (Max for Live 331, Compressor 313, EQ Eight 202, Saturator 159, Roar 120), which need Phase 4's stock devices to map onto. The other placeholders are VST2 and AU plugins and plugins not installed here.
  - **Imported sets play:** a 26-track set rendered its first 30 s in 4.5 s (−17.2 LUFS). Of 14 imported plugin states sampled (Pro-L 2, Serum 2, Auto-Tune Pro, ValhallaRoom, Little AlterBoy, MSED), all 14 load and 13 move parameters off their defaults.
  - **What the survey showed about the sets themselves:** 45% of audio clips depend on warping or transposition (see time-stretch below, built the same day for the constant-ratio 41%). Loops are unrolled on import (looped MIDI into notes, looped audio into clips). No set in the sample has tempo changes or session-view clips.
  - **Decision [I]: a project-level pan law.** `pan_law: "0+3"` is Live's law (0 dB at centre), which imports use so faders mean what they meant in Live; the default stays the spec's −3 dB.
  - **Gotchas:** 5 of the first 25 sets picked were 0-byte cloud placeholders (never downloaded), which the importer now reports as such; a plugin's name in a set may lack the vendor ("Pro-L 2" is installed as "FabFilter Pro-L 2").
- **Time-stretch and transposition (2026-11-30), needed by 41% of the imported audio clips.** An audio clip's `source_bpm` (the file's tempo) makes it follow the song's tempo, and `pitch` transposes it in semitones, both through Signalsmith Stretch in the engine. Measured with pitched bursts on every beat (`test_render.py`):

    | Check | Upstream Tracktion | Fork (patch 0003) |
    |---|---|---|
    | Drift of a stretched clip, file 1.3% off the song's tempo | +55.7 ms per minute | **0.0 ms per minute** |
    | Start offset of a stretched clip at 1.2× / 1.013× / 0.8× | +15.8 / +1.2 / −25.5 ms | **0.0 / 0.0 / −0.2 ms** |
    | Transposition by +12 / −2 / +7 semitones | | +1.1 / +3.4 / −0.2 cents, same length and level |
    | An unstretched clip against its file | | −147 dBFS (untouched) |

  - **Two upstream bugs, one patch:** the reader fed the stretcher a rounded number of input frames per block, which changes the ratio (the drift), and it primed the stretcher at speed 1 before the clip's speed was known, so the content lagged by the output latency times the change in speed (the offset).
  - **Not measured yet:** the sound quality of the stretch itself (transients, artefacts), which is Phase 3's gate. Varying-ratio clips (`warp_markers`, 3% of the imported clips) still play at file speed.
- **Automation (2026-12-05), in the document, the engine and the importer.**
  - **In the document:** one `point` record per automation point (`target`, `param`, `time` in beats, `value`), so moving a point is a one-line diff. A parameter with points follows them in straight lines, held before the first and after the last. Targets: a track's `volume_db` and `pan`, a send's `level_db`, the master volume, and any parameter of a device's plugin. `song.automate(target, param, points)` replaces a curve.
  - **Volumes ramp in straight lines of dB.** Tracktion ramps in fader position, so the compiler adds a point per dB of change (0.006 dB off at most).
  - **Measured (`test_render.py`):**

    | Check | Upstream Tracktion | Now |
    |---|---|---|
    | Track, group and master fader ramps against a straight line in dB | 0.12 to 0.29 dB off (trailing by 15 ms) | **0.004 to 0.019 dB** along the ramps |
    | Pan sweep against the pan law | 0.53 dB off | **0.002 dB** |
    | Send level ramp into an empty return | | 0.04 dB |
    | A plugin parameter step: where the change begins | | **within 64 samples (0.8 ms)**, settled 1.3 ms later; exact against static renders on both sides |

  - **Fork patch 0004:** Tracktion's fader takes the automated value at the start of each block and glides to it over 15 ms, so every ramp trails by that much. An automated fader or pan now reads its curve directly in 32-sample pieces.
  - **Plugin parameters** are automated in the bridged plugin itself (Tracktion cannot see its parameters): curves are evaluated every 64 samples and sent to the helper as timed changes through two new arguments on `ph_process` and `ph_rt_process`. Offline, an automated chain is processed in 64-sample pieces, because many plugins apply a change only at a block boundary.
  - **Gotchas:** JUCE reports a sample rate of 0 for the bridged processor, so the instance uses the rate it opened at. The playhead a plugin is given trails the audio it is processing by the plugin's reported latency; the curves are read that far ahead.
  - **Import:** the 25 surveyed sets hold 122 automation envelopes besides the tempo and time-signature ones every set carries. **62 import** (25 send levels, 5 faders, 2 pans, 30 plugin parameters); 60 do not: 50 aim at Live's own devices and racks (one of them an AU plugin), 7 are plugin on/off or mode switches, and 3 aim at plugins that did not import.
  - **Not measured or built yet:** send automation still goes through Tracktion's own glide (the 0.04 dB is on the sum, a weak test); realtime resolution for plugin parameters is the device block; curves between points are always straight lines.
- **Not yet built:** the 6 behaviours above, warp markers, DAWproject export, stems for groups and returns, renders inside the live session, and restricting what sandboxed code can read (it can read any file the user can).

### Phase 3: Musical model (3 months)

| Deliverable | Gate |
|---|---|
| Clip launcher, scenes, follow actions, arrangement | 64 clips launched on a bar boundary start within 1 sample |
| Warp markers, stretch backends, auto-warp via beat tracking | 1:1 null passes; stretch metric table published; auto-warp downbeat error ≤ 20 ms on a 50-track test set [I threshold] |
| Racks, macros, unified modulation | Modulation is sample-accurate on internal devices |

### Phase 4: Stock devices v1 (4–6 months)

| Deliverable | Gate |
|---|---|
| EQ, compressor, limiter, saturator, delay, chorus/flanger/phaser, algorithmic and convolution reverb, filter, utility | Each passes its section 6.2 target and is at or better than Live's equivalent on the measured axes |
| Wavetable synth, sampler, drum sampler | Aliasing targets in 6.2 |
| Listening tests | No device rated significantly below its reference in MUSHRA (≥ 12 listeners) |
| Agent-authored device pipeline | An agent-written Faust effect compiles, passes the safety suite and loads without a dropout |

### Phase 5: MIDI engine and tools (2 months, overlaps Phase 4)

Gate: the five tests in section 7.4.

### Phase 6: Human GUI (4–6 months)

| Deliverable | Gate |
|---|---|
| GUI as a view of the document, sharing undo and selection with the agent | Every GUI action produces the same document diff as its API call |
| Performance | 60 fps with 100 tracks; GUI process crash does not stop audio |

### Phase 7: Beta (2 months)

Gate: 10 external producers complete a track; crash-free session rate ≥ 99%; plugin compatibility list ≥ 200 plugins at ≥ 95%.

---

## 12. Test and benchmark harness

### 12.1 Engine benchmarks (Phase 0 bake-off and Phase 1 gates)

| # | Benchmark | Workload | Pass threshold |
|---|---|---|---|
| 1 | Track ramp | N tracks × fixed 6-plugin chain, 64 and 128 samples | ≥ 300 tracks, zero dropouts |
| 2 | Graph topology | 100-plugin serial chain; 200 parallel tracks; fan-in to a bus | Near-linear scaling to performance-core count |
| 3 | Delay compensation | Nested rack, 2048-sample plugin on a send, master plugins | Sample-exact null |
| 4 | Automation timing | Gain ramp vs. analytic reference | Error < 1 sample |
| 5 | Offline speed | 64 tracks, 5 minutes | ≥ 20x realtime |
| 6 | Determinism | 10 renders, varied thread counts | Byte-identical |
| 7 | Summing precision | 100 tracks at −0.1 dBFS | Residual ≤ −140 dBFS |
| 8 | Sandbox overhead | Same chain in-process vs. per-plugin process | ≤ 0.3 ms, ≤ 10% CPU |
| 9 | Crash isolation | Kill a plugin process mid-render | Engine continues |
| 10 | Time-stretch load | 32 warped tracks at 128 samples | No dropouts |
| 11 | Headless | No GUI interaction, AU + VST3 instruments | Completes unattended |
| 12 | Clip launch | 64 clips quantised to the bar | All within 1 sample |

Thresholds are proposals [I]; Phase 0 replaces them with measured baselines from Live (and REAPER if installed) on the same machine.

### 12.1a Measured on Tracktion Engine, 2026-10-08 (`daw_bench/engine_bench.py`, M4 Max, 48 kHz, plain clips, no plugins)

| # | Benchmark | Result | Gate |
|---|---|---|---|
| 5 | Offline speed | 64 tracks × 30 s in 1.40 s wall = **21x realtime** including ~0.8 s fixed engine start-up per job; 16 tracks × 60 s = 48x; the render itself runs at roughly 3,000 track-seconds per second | ≥ 20x: **pass** (with no plugins) |
| 6 | Determinism | 16 tracks × 10 s rendered 5 times: **byte-identical** (one SHA-256) | pass |
| 7 | Summing precision | 100 identical tracks at −0.1 dBFS: residual **−126 dB relative to the sum**, exactly where 100 single-precision additions land; a 64-bit bus would sit near −150 dB | ≤ −140: **fail**; Tracktion mixes in 32-bit float |
| 3 | Delay compensation | byte-identical at 10–400 ms when clips start ≥ 1 s; degraded only for clips at t = 0 (no pre-roll room) | pass; see 3.1c |
| 4 | Automation resolution | gain changes every sample on a pan ramp | pass (section 3.1c) |
| 1, 2, 8–12 | track ramp, topology, sandbox, crash, stretch load, headless, clip launch | not yet run (headless rendering itself is proven by every probe above) | — |

### 12.1b Engine-core gaps closed on the fork, 2026-11-21 (`daw_bench/tracktion_patches/`, `engine_bench.py`)

The fork is upstream commit `e42d82f` plus two patches. Same machine, 48 kHz, before → after:

| Gap | Upstream | Fork | Gate | How |
|---|---|---|---|---|
| Sinc resampling at 1:1 (`unity_src`) | residual −21 to −27 dBFS on noise (sincFast…sincBest) | **−164 dBFS**, the float32 file floor, for every quality | < −140: **pass** | Patch 0001: the sinc reader hands the source through when the ratio is exactly 1 |
| Delay compensation at t = 0 (`pdc_t0`, 250 ms plugin latency) | −28 dBFS over the first 250 ms (−164 after 1 s) | **−164 dBFS from sample 0** | < −140: **pass** | Patch 0002. The cause was not missing pre-roll but an upstream bug: `NodeRenderContext::writeAudioBlock` dropped the frame offset of its view, so the wrong slice of one block was written whenever the latency was not a multiple of the block size (512 and 5,120 samples were exact; 100, 600 and 12,000 were not) |
| Summing precision (`summing_64bit`, 100 tracks) | −126 dB re the sum | **−151.4 dB re the sum** | ≤ −140: **pass** | No patch. Tracktion already has double-precision summing at its mix points (`SettingID::use64Bit`, off as shipped), the design Live documents; the engine turns it on |

Unchanged on the fork: offline speed 21.9x realtime (64 tracks × 30 s), 5 renders byte-identical, sincBest 96→48 kHz alias −141.8 dB. Both patches are upstream candidates; patch 0002 is a plain bug fix.

Reading [I]: Tracktion is deterministic and fast enough offline. Its mix bus is 32-bit float, which is inaudible at −126 dB but below the spec, so the spec's 64-bit summing is a fork item alongside the sinc-at-1:1 bypass (section 3.1a). The 250 ms compensation residual turned out to be a start-of-timeline effect (section 3.1c).

### 12.2 Device parity harness

This is the feedback loop the project runs on: reference and candidate go through identical signals, and the difference per metric is the work list. One runner drives any plugin or internal device through: swept-sine linear and harmonic analysis, THD+N vs. level and frequency, two-tone IMD, aliasing sweep, impulse and step response, latency, null against a reference, CPU per instance. References (Live stock devices via black-box render, FabFilter and others as plugins) run through the identical signals. Built on `sandbox/fidelity.py` and `sandbox/audio_metrics.py`.

### 12.3 Listening tests

MUSHRA for multi-condition quality comparisons and ABX for transparency claims, with hidden reference and anchor, loudness-matched to 0.1 LU. Listener counts and statistics follow ITU-R BS.1534 [B, not fetched].

### 12.4 Continuous integration

Every commit: document round-trip, determinism, summing, pan, delay-compensation and automation tests. Nightly: full device parity suite and plugin compatibility list.

---

## 13. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Third-party plugin hosting edge cases (state restore, threading, licence dialogs) consume the schedule | High | High | Out-of-process host first; compatibility list in CI from Phase 1 |
| Tracktion Engine fails a hard gate | Medium | High | Phase 0 bake-off before any commitment; document model and API are engine-independent |
| Stock devices measure well but sound worse | Medium | High | MUSHRA gates; agent-authored devices and third-party plugins cover gaps |
| GPL contamination of a closed product | Medium | High | Section 2.3 protocol; licence register in CI |
| A DSP patent covers a chosen algorithm | Low–Medium | High | Freedom-to-operate search before launch; stretch backends are swappable |
| Ableton ships a real agent API | Medium | Medium | Differentiate on headless render, determinism, agent-authored devices, open document |
| Headless macOS plugin behaviour blocks unattended rendering | Medium | Medium | Hidden-window host with main-thread loop; flag non-compliant plugins |
| Scope: GUI competitive with 20-year-old products | High | Medium | Agent-first release with a minimal GUI; GUI phase last |
| Solo-developer bus factor | High | High | Text formats, tests as spec, open-source option |

---

## 14. Go-to-market and licensing

**Decided 2026-10-05: open source under GPLv3.**

| Consequence | Detail |
|---|---|
| Usable at no cost | Tracktion Engine, JUCE, chowdsp_utils, Surge XT DSP, Rubber Band, FDN Toolbox, Ableton Link (GPLv2+), Pedalboard and DawDreamer as in-process tools |
| Still to license or negotiate | zplane élastique (optional stretch upgrade); none required |
| Revenue options | Hosted or cloud rendering, support, content, a later dual licence if the project owns its copyright (requires a contributor licence agreement from day one) |
| Keep open regardless | The project document format and the agent API specification: they are what makes the product agent-native for third parties |
| Trademark | Still needs a product-name search; GPL does not change section 2 |

Alternatives considered and set aside: closed commercial (needs JUCE and Tracktion licences and in-house devices from papers; longer Phase 4) and open core (needs a CLA and GPL-free closed parts).

---

## 15. What remains unverified

| Area | Gap | How the plan covers it |
|---|---|---|
| Cross-DAW null tests | Neither confirmed nor refuted | Our own null tests in Phase 0 |
| Per-DAW SRC, automation resolution, bounce determinism, fade curves, dither, denormals | No verified data | Black-box profile of Live; spec set by our own targets |
| Stretch algorithms in Logic, Pro Tools, Cubase, Studio One, FL, Bitwig; any listening comparison | No verified data | Own metric table |
| All stock limiters except Live's; Ozone, Oxford, Limitless; measured overshoot or distortion for any limiter | No verified data | Section 4.3 measures references directly |
| Spotify, Apple Music, YouTube loudness targets; EBU R128 | Not verified | AES TD1008 used instead |
| Compressors, VA filters, oscillators, samplers, convolution | Literature cited from background only | Acceptance tests carry the weight |
| What EQ Eight, Pro-Q, Channel EQ, Wavetable, Vital, Serum implement | Nothing verified | Parity harness measures them |
| DSP patents in force | Not researched to a usable standard | Counsel |
| Engine performance numbers for any candidate | Not public | Phase 0 |
| Tracktion and élastique commercial pricing in 2026 | Not published | Request quotes in Phase 0 |
| Best-of-DAWs matrix, PPQ values, per-DAW MIDI 2.0 and MPE support | Background knowledge | Low risk; verify when each feature is specified |
| Repo docs say the LOM cannot write arrangement clips; current LOM docs list `Track.create_audio_clip` | Conflict | Re-test on Live 12.4.x |

---

## 16. Sources

### Standards and primary papers
- ITU-R BS.1770-5: https://www.itu.int/dms_pubrec/itu-r/rec/bs/R-REC-BS.1770-5-202311-I!!PDF-E.pdf
- AES TD1008 v3.13: https://aes2.org/wp-content/uploads/2024/01/20210924_TD1008_v3.13.pdf
- Vicanek, matched biquads: https://vicanek.de/articles/BiquadFits.pdf
- Holters, stateful ADAA (DAFx-19): https://www.hsu-hh.de/ant/wp-content/uploads/sites/699/2020/10/DAFx2019_paper_4.pdf
- Schlecht, FDN Toolbox (DAFx-20): https://dafx2020.mdw.ac.at/proceedings/papers/DAFx2020_paper_53.pdf
- Dattorro, Effect Design Part 1: https://ccrma.stanford.edu/~dattorro/EffectDesignPart1.pdf
- Holters & Parker, BBD model (DAFx-18): https://www.dafx.de/paper-archive/details/KbFTgvcTMmHQ2bHZvOUekw
- Torcoli et al., objective measures of perceptual audio quality: https://arxiv.org/pdf/2110.11438
- Multimodal models on MIDI vs. audio: https://arxiv.org/abs/2510.22455
- DAWZY: https://arxiv.org/abs/2512.03289
- ChatMusician: https://arxiv.org/html/2402.16153v1
- MIDI-LLM: https://arxiv.org/html/2511.03942
- Gareus, latency compensation thesis: https://gareus.org/misc/thesis-p8/2017-12-Gareus-Lat.pdf

### DAW behaviour
- Ableton Audio Fact Sheet: https://www.ableton.com/en/manual/audio-fact-sheet/
- Ableton Delay Compensation FAQ: https://help.ableton.com/hc/en-us/articles/209072409-Delay-Compensation-FAQ
- Ableton clip-edge fades: https://help.ableton.com/hc/en-us/articles/209069969-Create-Fades-on-Clip-Edges-to-avoid-clicks
- Live audio effect reference: https://www.ableton.com/en/manual/live-audio-effect-reference/
- Live limiter in Max: https://docs.cycling74.com/reference/abl.device.limiter~
- Live 12 MIDI Tools: https://www.ableton.com/en/live-manual/12/midi-tools/
- Ableton Extensions SDK: https://ableton.github.io/extensions-sdk/ and https://www.ableton.com/en/blog/introducing-extensions-sdk/
- Admiral Bumblebee, pan curves: https://www.admiralbumblebee.com/music/2019/12/08/Daw-V-Daw-Pan-Curves.html
- Admiral Bumblebee, DAW v DAW part 1: https://www.admiralbumblebee.com/music/2019/02/17/Daw-V-Daw-Differ.html
- Admiral Bumblebee, automation part 4: https://www.admiralbumblebee.com/music/2019/06/22/Daw-V-Daw-Automation-Part-4.html
- Infinite Wave SRC methodology: https://src.infinitewave.ca/help.html
- REAPER feature list: https://www.reaper.fm/about.php
- REAPER anticipative FX: https://forum-amz.cockos.com/showthread.php?t=191452
- Bitwig Operators: https://www.bitwig.com/userguide/latest/operators/
- Bitwig plugin hosting modes: https://www.bitwig.com/userguide/latest/vst_plug-in_handling_and_options/
- Steinberg ASIO-Guard: https://helpcenter.steinberg.de/hc/en-us/articles/206103564-Details-on-ASIO-Guard-in-Cubase-and-Nuendo
- Ardour 6: https://ardour.org/news/6.0.html
- Ableton ADC 2025 scheduling talk: https://conference.audio.dev/efficient-task-scheduling-in-a-multithreaded-audio-engine-rachel-susser-adc-2025
- Apple audio workgroups: https://developer.apple.com/documentation/audiotoolbox/adding-parallel-real-time-threads-to-audio-workgroups
- FabFilter Pro-L 2 true-peak limiting: https://www.fabfilter.com/help/pro-l/using/truepeaklimiting
- Bungee stretch comparison: https://bungee.parabolaresearch.com/compare-audio-stretch-tempo-pitch-change
- Logic Scripter: https://support.apple.com/guide/logicpro/processmidi-function-lgce225e4d89/mac

### Engines, libraries, licences
- Tracktion Engine: https://github.com/Tracktion/tracktion_engine and https://github.com/Tracktion/tracktion_engine/blob/develop/LICENSE.md
- Tracktion benchmarks page: https://tracktion.github.io/tracktion_engine/benchmarks.html
- Tracktion graph discussion: https://forum.juce.com/t/node-graph-clarifications/56170
- JUCE licence: https://github.com/juce-framework/JUCE/blob/master/LICENSE.md and https://juce.com/get-juce/
- VST3 licensing: https://steinbergmedia.github.io/vst3_dev_portal/pages/VST+3+Licensing/VST3+License.html
- VST3 and MIDI: https://steinbergmedia.github.io/vst3_dev_portal/pages/Technical+Documentation/About+MIDI/Index.html
- VST 3.8 release: https://forums.steinberg.net/t/vst-3-8-0-sdk-released/1011988
- CLAP note ports: https://github.com/free-audio/clap/blob/main/include/clap/ext/note-ports.h
- clack (Rust CLAP host): https://github.com/prokopyl/clack
- Dropseed: https://github.com/MeadowlarkDAW/Dropseed
- plugin_host crate: https://lib.rs/crates/plugin_host
- chowdsp_utils: https://github.com/Chowdhury-DSP/chowdsp_utils
- chowdsp_wdf: https://github.com/Chowdhury-DSP/chowdsp_wdf
- RTNeural: https://github.com/jatinchowdhury18/RTNeural
- NAM Architecture 2: https://www.tone3000.com/blog/introducing-neural-amp-modeler-nam-architecture-2-a2
- Signalsmith DSP: https://signalsmith-audio.co.uk/code/dsp/
- Signalsmith Stretch: https://github.com/Signalsmith-Audio/signalsmith-stretch
- Bungee: https://github.com/bungee-audio-stretch/bungee and https://github.com/Ableton/bungee
- Rubber Band: https://breakfastquay.com/rubberband/
- Surge XT FAQ: https://surge-synthesizer.github.io/faq/
- beat_this: https://github.com/CPJKU/beat_this
- Ableton Link: https://github.com/ableton/link
- DAWproject: https://github.com/bitwig/dawproject
- MTS-ESP: https://github.com/ODDSound/MTS-ESP
- Faust: https://github.com/grame-cncm/faust
- Cmajor licence: https://cmajor.dev/docs/Licence
- incant-audio: https://github.com/Losera/incant-audio
- yabridge: https://github.com/robbert-vdh/yabridge
- Windows MIDI Services: https://blogs.windows.com/windowsexperience/2026/02/17/making-music-with-midi-just-got-a-real-boost-in-windows-11/

### Legal
- Ableton EULA: https://www.ableton.com/en/eula/
- Ableton patents: https://www.ableton.com/en/legal/patents/
- 17 USC §1201: https://www.law.cornell.edu/uscode/text/17/1201
- Directive 2009/24/EC: https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32009L0024
- SAS v. WPL: https://www.wipo.int/wipolex/en/judgments/details/1728
- Bowers v. Baystate: https://caselaw.findlaw.com/court/us-federal-circuit/1202776.html
- Sega v. Accolade: https://copyright.gov/fair-use/summaries/segaenters-accolade-9thcir1992.pdf
- Sony v. Connectix: https://law.justia.com/cases/federal/appellate-courts/F3/203/596/474793/
- Google v. Oracle: https://supreme.justia.com/cases/federal/us/593/18-956/
- Interfaces after Google v. Oracle: https://texaslawreview.org/interfaces-and-interoperability-after-google-v-oracle/

### Agent-native design and landscape
- Anthropic, code execution with MCP: https://www.anthropic.com/engineering/code-execution-with-mcp
- Cloudflare Code Mode: https://blog.cloudflare.com/code-mode-mcp/
- Zoo text-to-CAD: https://zoo.dev/research/introducing-text-to-cad
- Remotion OTIO export: https://www.remotion.dev/docs/export-opentimeline
- Figma canvas for agents: https://www.figma.com/blog/the-figma-canvas-is-now-open-to-agents/
- Suno acquires WavTool: https://suno.com/blog/suno-acquires-wavtool
- MCP in audio survey: https://sonicfield.org/ai-agents-enter-the-studio-the-mcp-turn-in-audio
- AbletonOSC paper (NIME 2023): https://nime.org/proceedings/2023/nime2023_60.pdf
