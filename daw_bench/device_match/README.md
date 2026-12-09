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

## State (2026-12-08)

Fitted to recordings of Live 12.4.16 at 44.1 kHz (`RESULTS.md` has every take):

| Device | Against Live | In the 25 surveyed sets |
|---|---|---|
| Utility | 24 swept takes null at -47 dB or better (median -139); the 12 recorded settings from the sets at -123 dB or better | 47 of 47 play |
| EQ Eight (stereo mode) | 74 swept takes null at -92 dB or better. The sets' own settings: 73 of 75 at -116 dB or better; the other two use the oversampled mode, which is not copied (-28 and -45 dB) | 166 of 225 play; mid/side mode (22) and Live 8 shelf scaling (14) do not |
| Compressor (peak and RMS, Log envelope) | 21 swept takes null at -46 dB or better (median -70); the sets' settings, imported as a set would be, at -89 dB or better | 345 of 356; the other 11 are keyed from another track |
| Saturator (Analog Clip, Soft Sine, Medium Curve, Hard Curve, Sinoid Fold, Digital Clip) | With Live's oversampling off: -46 to -115 dB (Hard Curve -109 or better, Analog Clip -61 or better up to 25 dB of drive). With it on: about -50 dB below 4 kHz, -12 dB over the whole band, because Live delays the top octave by up to 1.8 samples | 113 of 157; the rest have a Colour amount set |
| GMaudio Ducker (Max for Live) | With no key routed it passes the audio (75 recorded settings, -130 dB or exact). Keyed (13 recordings at the sets' settings, a 1 kHz tone ducked by a test key): -39 dB on kick-like hits and short bursts, -42 dB on single-sample clicks; -16 dB on held tones and -5 dB on 250 ms bursts of noise, where Live triggers again and the stand-in does not | 296 of 300 (122 with no key, 174 keyed from a track's output); the other 4 sit inside racks with parallel chains, which are not imported yet |
| Meters | Pass the audio through | 20 |

**979 of the 1,591 devices the engine could not play now play** (279 before fitting; the cut line is 1,352).

What the recordings showed that the plan did not expect:

- 305 of the 356 Compressors do nothing in those sets: 230 are keyed from "No Input" and 75 are
  legacy ones at a 0 dB threshold. Live passes the audio unchanged in both cases (measured).
- The Max for Live devices are mostly a volume ducker (300 of 331), 178 of them keyed from other
  tracks. The engine's own devices can now take another track's output as a key (`sidechain` on
  a device record; groups cannot be key sources), and the ducker was recorded with a key routed
  in ("Ducker keyed", key signal in `match_signal.key`). What it does: every hit of the key,
  whatever its level from 0 to -30 dBFS, fades the track to silence over the 10 ms before the hit,
  holds for Hold, and lets go over Release along x - 0.05 sin(2 pi x). All its settings in the
  sets are Amount 100 %, Hold 40 ms, Curve 0; Release is 125 ms on all but two.
- What Live's ducker counts as a hit is not found. One hit per kick, burst or click is right. On a
  key that stays loud Live hits again: 140 to 170 ms into most 250 ms bursts of noise, once 322 ms
  into a held 1 kHz tone, at the end of a held 60 Hz tone. No fast-against-slow envelope rule
  reproduces those (35 of 41 hits at best), so a long noisy key (a snare with a long tail) may
  duck once in the engine where Live ducks twice.
- The ducker stores its key track's name and routes itself to a track of that name when loaded:
  23 of the 36 recorded settings took the scratch set's own (silent) "Kick" or "Snare" track as
  their key instead of the test key, so they recorded as unity. Their knob values are the same as
  the 13 that were scored.
- A device's saved state loads into Live as a preset file once its `Id` attribute is removed
  (`set_presets.py`). That is how the sets' own settings were recorded, how settings with no
  parameter are reached (`write_variants`), and the route for delivering devices with state.
- The Saturator's Colour stage does nothing while the curve is a straight line: it lifts the
  signal before the curve (Base is a first-order shelf centred on 400 Hz, Depth a bell at Freq,
  read to 0.1 dB in `saturator_colour_shape`) and takes the lift out after. Lift, curve, inverse
  lift nulls single tones to -75 dB but noise only to -16 dB, so Live recombines them some other
  way. Not found yet; those devices stay placeholders.
- An importer mistake hid behind the swept takes: EQ Eight's Adaptive Q switch was read from the
  wrong place and came out off. The sets' own settings caught it (median -38 dB before, -126 after).

Live API answers (`live_probes.py`, 12.4.16): a track created at an index inside a group joins it
(one just after the last child does not); a duplicate stays in its group; a stock device insert
changes nothing of the user's; creating a track moves the selection, and the restore puts it
back; new tracks, clips, notes and names share one undo step, but a mute or a fader move is a
step of its own, so a delivery that sets levels takes two undos; a 19-track set reads in 0.3 s.
The set's file path is still unconfirmed (an unsaved scratch set has none).

Open, each needing Live on a scratch set:

- Record a keyed Compressor (11 in the sets; needs a Remote Script command that sets the
  Compressor's sidechain input, then a reinstall), and a dense level ramp for Glue Compressor and
  Multiband Dynamics (their curves cannot be read from ten stepped tones).
- The ducker at other Curve, Envelope Mode and Invert settings (none used in the sets), whether it
  delays the audio by its 10 ms look-ahead (a steady tone cannot show it), and its re-trigger rule.
- Not started: Glue Compressor, Multiband Dynamics, Auto Filter, Reverb, Echo, Amp, Roar, the two
  delays, Simpler. Recordings of each exist at the sets' settings (Roar: 50 settings, all active).
- Unverified in the fitted devices: the Compressor's peak level for out-of-phase sides and its
  Output with Dry/Wet below 100 %; whether the Saturator's Output comes before its output clip;
  EQ Eight's "Adaptive Q affects shelves" switch; Utility's Output below -17.5 dB.
