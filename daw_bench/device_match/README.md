# device_match: making the sandbox's devices sound like Live's

The sandbox copies the Ableton set that is open, so Live's stock devices need stand-ins in the
engine (`daw_engine/devices.h`). This folder measures how close each stand-in is, against
recordings of the real device. Only audio in and out is measured; no Ableton code is read.

## The sitting with Live (about an hour, scratch set only)

Both scripts refuse to run on a saved project. Nothing here touches a real set.

1. Quit Live, then install the Remote Script from this branch and start Live again:
   `sh harness/install_remote_script.sh`
2. In Live: a new empty set. Make one MIDI track, select it, press Cmd+G (the probes need one group).
3. Ask Live the open API questions (a few seconds; prints a table):
   `python daw_bench/device_match/live_probes.py`
4. Record the test signal through the stock devices (real time, sound muted at the master):
   `python daw_bench/device_match/capture_refs.py`
   or a few at a time: `python daw_bench/device_match/capture_refs.py Utility "EQ Eight"`

Results land in `refs/` (not committed): `live_probes.json`, and per device `parameters.json`
(every parameter with the text Live shows for it), `NNN.wav` and `NNN.json` (what was set).

## Files

| File | What it does |
|---|---|
| `match_signal.py` | The 34 s test signal and where each part sits (sweep, noise, stepped tones, burst, drums, bass, one-sided noise, silence) |
| `capture_refs.py` | Drives Live: reads each device's parameters, records it at a spread of settings |
| `live_probes.py` | File path, one-step undo, tracks into a group, selection left alone, stock device insert, snapshot time |
| `match.py` | Plays the signal through an engine device and measures it (response, step levels, null) |
| `test_device_match.py`, `test_native_devices.py` | Tests, without Live: the signal, the settings spread, the probes against a stand-in, and the engine devices against filter maths |

## State (2026-12-07)

Fitted to recordings of Live 12.4.16 at 44.1 kHz (`RESULTS.md` has every take):

| Device | Against Live | In the 25 surveyed sets |
|---|---|---|
| Utility | 24 swept takes null at -47 dB or better (median -139); the 12 recorded settings from the sets at -123 dB or better | 47 of 47 play |
| EQ Eight (stereo mode) | 74 takes null at -92 dB or better (median about -129) | 166 of 225 play; mid/side mode (22) and Live 8 shelf scaling (14) do not. The sets' own settings are not recorded yet |
| Compressor (peak and RMS, Log envelope) | 21 swept takes null at -46 dB or better (median -70); the sets' settings, imported as a set would be, at -89 dB or better | 345 of 356; the other 11 are keyed from another track |
| Saturator (Analog Clip, Soft Sine, Medium Curve, Sinoid Fold, Digital Clip) | With Live's oversampling off: -46 to -106 dB. With it on: about -50 dB below 4 kHz, -12 dB over the whole band, because Live delays the top octave by up to 1.8 samples | 113 of 157; Colour with an amount set (24) and Hard Curve (20) do not |
| Meters | Pass the audio through | 20 |

**683 of the 1,591 devices the engine could not play now play** (it was 279 before fitting).

What the recordings showed that the plan did not expect:

- 305 of the 356 Compressors do nothing in those sets: 230 are keyed from "No Input" and 75 are
  legacy ones at a 0 dB threshold. Live passes the audio unchanged in both cases (measured).
- The Max for Live devices are mostly a volume ducker (300 of 331), keyed from other tracks. It
  needs sidechain routing in the engine and recordings with a key signal; neither exists yet.
- A device's saved state loads into Live as a preset file once its `Id` attribute is removed
  (`set_presets.py`). That is how the sets' own settings were recorded, how settings with no
  parameter are reached (`write_variants`), and the route for delivering devices with state.

Open, each needing Live on a scratch set:

- Record: EQ Eight and Roar at the sets' settings, `Saturator curves` and `Saturator colour`
  (written, not run), the ducker and a keyed Compressor, and a dense level ramp for Glue
  Compressor and Multiband Dynamics (their curves cannot be read from ten stepped tones).
- Reinstall the Remote Script (`sh harness/install_remote_script.sh`, Live closed) and rerun
  `live_probes.py`: the one-undo-step and selection-restore changes are not loaded yet.
- Not started: Glue Compressor, Multiband Dynamics, Auto Filter, Reverb, Echo, Amp, Roar, the two
  delays, Simpler. Recordings of each exist at the sets' settings except Roar.
- Unverified in the fitted devices: the Compressor's peak level for out-of-phase sides and its
  Output with Dry/Wet below 100 %; whether the Saturator's Output comes before its output clip;
  EQ Eight's "Adaptive Q affects shelves" switch; Utility's Output below -17.5 dB.
