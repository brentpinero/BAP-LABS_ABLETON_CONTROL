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

## State (2026-12-05)

- Built and checked against theory only: `passthrough`, `utility`, `eq`. They are first versions:
  the width, balance and bass-mono laws of the utility and the EQ's filter shapes still have to
  be fitted to the Live recordings.
- The importer (`daw_project/als_import.py`, `stand_in`) maps Utility, EQ Eight in stereo mode and
  meters onto them: 279 of the 1,591 unplayable devices in the 25 surveyed sets now play.
- Not recorded yet: nothing has been run against Live. Simpler (an instrument) is not in the capture.
- The Max for Live devices in those sets are mostly a volume ducker (300 of 331), which needs a
  stand-in of its own and is not in `capture_refs.py` yet; only the meters (20) pass through.
- The capture uses a generic spread of settings. The settings actually used in imported sets
  are checked later, once the importer maps Live's stored values to these devices.
