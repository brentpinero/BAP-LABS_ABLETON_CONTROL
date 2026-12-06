"""
capture_refs.py — records the test signal through Live's own devices, as the reference the
sandbox clones are matched against.

    python daw_bench/device_match/capture_refs.py                 # every device in DEVICES
    python daw_bench/device_match/capture_refs.py "EQ Eight" Utility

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

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "harness"))

import match_signal as signals  # noqa: E402

REFS = HERE / "refs"
PER_PASS = 12                       # devices recorded at once (one more track carries the dry signal)
BARS = 18                           # 36 s at 120 BPM: the 34 s signal and a little room
TRACK_PREFIX = "DM "

# What to move on each device. `base` and the sweeps are fractions of each parameter's range
# (0 = its minimum, 1 = its maximum), so nothing here assumes Live's units; a name this Live
# does not have is skipped and reported. `budget` caps the recordings per device.
DEVICES = {
    "Utility": {"focus": ["Gain", "Stereo Width", "Balance", "Mono", "Bass Mono", "Bass Freq", "Channel Mode",
                          "Left Inv", "DC Filter"]},
    "EQ Eight": {"base": {"1 Gain A": 0.8, "2 Gain A": 0.25, "3 Gain A": 0.7},
                 "focus": ["1 Filter Type A", "1 Frequency A", "1 Resonance A", "2 Frequency A", "2 Resonance A",
                           "2 Filter Type A", "3 Frequency A", "4 Filter Type A", "4 Frequency A", "4 Gain A",
                           "Output Gain", "Scale", "Adaptive Q"], "budget": 28},
    "Compressor": {"base": {"Threshold": 0.45, "Ratio": 0.3},
                   "focus": ["Threshold", "Ratio", "Attack", "Release", "Knee", "Model", "Env Mode", "Makeup",
                             "Auto Release On/Off", "LookAhead", "Dry/Wet", "Output Gain", "Expansion Ratio"],
                   "budget": 24},
    "Glue Compressor": {"base": {"Threshold": 0.4},
                        "focus": ["Threshold", "Ratio", "Attack", "Release", "Makeup", "Range", "Dry/Wet", "Peak Clip In"]},
    "Saturator": {"base": {"Drive": 0.6},
                  "focus": ["Drive", "Type", "Color On", "Output", "Dry/Wet", "Post Clip Mode", "Pre Dc Filter"],
                  "budget": 20},
    "Multiband Dynamics": {"focus": ["Amount", "Above Threshold (Low)", "Above Threshold (Mid)", "Above Threshold (High)",
                                     "Above Ratio (Mid)", "Below Threshold (Mid)", "Below Ratio (Mid)", "Low-Mid Crossover",
                                     "Mid-High Crossover", "Time Scaling", "Soft Knee On/Off", "Peak/RMS Mode"]},
    "Auto Filter": {"focus": ["Frequency", "Resonance", "Type", "Slope", "Circuit", "Drive", "Morph", "Output", "Dry/Wet"]},
    "Reverb": {"focus": ["Decay Time", "Room Size", "Predelay", "Dry/Wet", "Diffusion", "Stereo Image", "HiFilter Freq",
                         "Reflect Level", "Diffuse Level", "Density", "Chorus On"]},
    "Echo": {"focus": ["L Division", "Feedback", "Dry Wet", "Filter On", "HP Freq", "LP Freq", "Reverb Level",
                       "Stereo Width", "Channel Mode", "Input Gain"]},
    "Amp": {"focus": ["Amp Type", "Gain", "Bass", "Middle", "Treble", "Presence", "Volume", "Dual Mono", "Dry/Wet"],
            "budget": 20},
    "Roar": {"focus": ["Drive", "Shaper 1 Type", "Shaper 1 Amt", "Shaper 1 Bias", "Tone Amt", "Tone Freq", "Flt 1 On",
                       "Flt 1 Freq", "Fb Amt", "Blend"], "budget": 24},
}


class NotScratch(Exception):
    pass


def settings_for(parameters: list, spec: dict) -> tuple[list, list]:
    """The settings to record for one device: [{name: value}], each complete on top of the
    device as loaded. `parameters` is get_parameter_displays()["params"]. Also returns the
    names in the spec this Live does not have."""
    by_name = {p["name"]: p for p in parameters}
    missing = [n for n in list(spec.get("base", {})) + spec["focus"] if n not in by_name]

    def at(name: str, fraction: float) -> float:
        p = by_name[name]
        value = p["min"] + fraction * (p["max"] - p["min"])
        return float(round(value)) if p["quantized"] else value

    base = {n: at(n, f) for n, f in spec.get("base", {}).items() if n in by_name}
    moves = []                                              # one list of values per focus parameter
    for name in spec["focus"]:
        if name not in by_name:
            continue
        p, now = by_name[name], base.get(name, by_name[name]["value"])
        if p["quantized"]:
            values = [float(v) for v in range(int(p["min"]), int(p["max"]) + 1)][:6]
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
    if snap["track_count"] > 12 or clips > 0:
        raise NotScratch(f"the open set has {snap['track_count']} tracks and {clips} clips; use an empty one")


def _add_source(client, name: str, signal: Path, device: str | None) -> int:
    track = int(client.send("create_track", {"kind": "audio", "index": -1, "name": name})["index"])
    client.send("create_arrangement_audio_clip", {"track_index": track, "file_path": str(signal), "position": 0.0})
    client.send("set_clip_warping", {"track_index": track, "clip_index": 0, "warping": False})
    if device:
        client.send("insert_device", {"track_index": track, "name": device})
    return track


def _delete_tracks(client, prefix: str = TRACK_PREFIX) -> None:
    tracks = client.send("get_set_snapshot", {"params": "none", "clips": False})["tracks"]
    for t in sorted(tracks, key=lambda t: -t["index"]):
        if t["name"].startswith(prefix):
            client.send("delete_track", {"track_index": t["index"]})


def capture_device(client, device: str, spec: dict, signal: Path, out: Path, log=print) -> dict:
    """Reads the device's parameters, then records it at each of its settings."""
    from stem_ablation import capture_batch

    out.mkdir(parents=True, exist_ok=True)
    probe = int(client.send("create_track", {"kind": "audio", "index": -1, "name": TRACK_PREFIX + "probe"})["index"])
    client.send("insert_device", {"track_index": probe, "name": device})
    described = client.send("get_parameter_displays", {"track_index": probe, "device_index": 0, "points": 17})
    client.send("delete_track", {"track_index": probe})
    (out / "parameters.json").write_text(json.dumps(described, indent=1))
    settings, missing = settings_for(described["params"], spec)
    log(f"[{time.strftime('%H:%M:%S')}] {device}: {len(described['params'])} parameters, {len(settings)} settings"
        + (f", not in this Live: {missing}" if missing else ""))
    done = 0
    for first in range(0, len(settings), PER_PASS):
        chunk = list(enumerate(settings))[first:first + PER_PASS]
        specs = [(SimpleNamespace(kind="regular", name=TRACK_PREFIX + "dry"), out / f"dry_{first // PER_PASS:02d}.wav")]
        _add_source(client, TRACK_PREFIX + "dry", signal, None)
        for n, setting in chunk:
            name = f"{TRACK_PREFIX}{n:03d}"
            track = _add_source(client, name, signal, device)
            for param, value in setting.items():
                client.send("set_device_parameter_by_name",
                            {"track_index": track, "device_index": 0, "param_name": param, "value": value})
            shown = client.send("get_parameter_displays", {"track_index": track, "device_index": 0, "points": 2})
            (out / f"{n:03d}.json").write_text(json.dumps({
                "device": device, "class_name": shown["class_name"], "set": setting,
                "params": {p["name"]: [p["value"], p["display"]] for p in shown["params"]}}, indent=1))
            specs.append((SimpleNamespace(kind="regular", name=name), out / f"{n:03d}.wav"))
        results = capture_batch(client, specs, start_bar=1, bars=BARS)
        _delete_tracks(client)
        failed = [str(s[1].name) + ": " + r["error"] for s, r in zip(specs, results) if not r["ok"]]
        done += sum(r["ok"] for r in results[1:])
        log(f"[{time.strftime('%H:%M:%S')}] {device}: pass {first // PER_PASS + 1}, {done}/{len(settings)} recorded"
            + (f"; FAILED {failed}" if failed else ""))
    return {"device": device, "settings": len(settings), "recorded": done, "missing": missing}


def main(argv: list) -> int:
    from live_client import LiveClient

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
                report.append(capture_device(client, device, DEVICES[device], signal,
                                             REFS / device.lower().replace(" ", "_")))
        finally:
            _delete_tracks(client)
            client.send("set_master_volume", {"volume": master})
    (REFS / "capture_report.json").write_text(json.dumps(report, indent=1))
    short = [r for r in report if r["recorded"] < r["settings"]]
    print(f"done: {sum(r['recorded'] for r in report)} recordings of {len(report)} devices in {REFS}"
          + (f"; incomplete: {[r['device'] for r in short]}" if short else ""))
    return 1 if short else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
