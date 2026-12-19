"""
match.py — plays the test signal through one of the engine's own devices and measures it, so a
clone can be compared with the recording of the Live device it stands in for.

    through(kind, params, workdir)       the signal through a built-in device, as rendered by the engine
    response_db(dry, wet)                frequency response from the sweep, at RESPONSE_HZ
    step_levels_db(audio)                level of each of the ten stepped tones (a compressor's static curve)
    null_dbfs(a, b)                      how far two recordings are from identical
    lag(recording, reference)            samples by which a recording trails the signal

    against_live(device, take)           one Live recording against the clone given the same input and settings

    python daw_bench/device_match/match.py [device ...]      # scores every take; writes RESULTS.md

Scoring against Live uses the references made by capture_refs.py (refs/, not committed). Each
take is compared with the clone fed the dry track Live recorded in the same pass, at Live's
sample rate, so the two can null. FROM_LIVE turns the text Live shows for each parameter into
the clone's params; a device without an entry there has no clone to score yet.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, correlate, sosfilt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "daw_project"))

import render as rd  # noqa: E402
import match_signal as signals  # noqa: E402
from als_import import CHANNEL_MODES, EQ_TYPES, ducker_params, stand_in  # noqa: E402
from project import Project  # noqa: E402

RESPONSE_HZ = np.geomspace(25.0, 18000.0, 96)
BEATS = signals.SECONDS * 2                      # at 120 BPM


def through(kind: str | None, params: dict | None, workdir: str | Path, name: str = "out", chain=None,
            source: str | Path | None = None, key: str | Path | None = None, notes: list | None = None,
            rate: int | None = None) -> np.ndarray:
    """The test signal rendered through one built-in device (`kind` None: no device), or through
    `chain`, a list of device `plugin`/`params` fields. Unity gain apart from the devices.
    `source`: another recording to play instead of the signal, at its own sample rate.
    `key`: a recording on a second track that every device takes as its key; it is taken back out
    of the result, so what returns is the first track alone, as the key moved it.
    `notes`: [(pitch, start beat, length, velocity)] played into the devices in place of the
    signal (an instrument), rendered at `rate`."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    rate, seconds, file = rate or signals.RATE, signals.SECONDS, "signal.wav"
    if source is not None:
        info = sf.info(str(source))
        rate, seconds, file = info.samplerate, info.frames / info.samplerate, f"source_{Path(source).parent.name}_{Path(source).name}"
        shutil.copy(source, workdir / file)                    # always: a re-recorded take keeps its name
    elif notes is None and not (workdir / file).exists():
        signals.write(workdir / file)
    p = Project.new(tempo=120, sample_rate=rate)
    with p.transaction("device_match", name):
        p.set("project", pan_law="0+3")                      # a centred track passes at unity
        track = p.add("track", name="signal")
        if notes is None:
            p.add("clip", track=track, start=0, length=seconds * 2, type="audio", file=file)
        else:
            clip = p.add("clip", track=track, start=0, length=seconds * 2, type="midi")
            for pitch, start, length, velocity in notes:
                p.add("note", clip=clip, pitch=pitch, start=start, length=length, velocity=velocity)
        devices = chain if chain is not None else ([] if kind is None else
                                                    [{"plugin": {"format": "native", "kind": kind}, "params": params or {}}])
        keyed = {}
        if key is not None:
            shutil.copy(key, workdir / f"key_{Path(key).parent.name}_{Path(key).name}")
            keyed = {"sidechain": p.add("track", name="key")}
            p.add("clip", track=keyed["sidechain"], start=0, length=seconds * 2, type="audio", file=f"key_{Path(key).parent.name}_{Path(key).name}")
        for device in devices:
            p.add("device", track=track, **device, **keyed)
    r = rd.render_project(p, workdir, workdir / f"{name}.wav", seconds=seconds)
    if not r["ok"]:
        raise RuntimeError(r["error"])
    if not r.get("output"):                                # the engine writes no file for a render that is all silence
        return np.zeros((int(seconds * rate), 2))
    out = sf.read(r["output"], dtype="float64")[0]
    if key is not None:
        alone = sf.read(key, dtype="float64")[0]
        n = min(len(out), len(alone))
        out[:n] -= alone[:n]                                   # the key track plays at unity
    return out


def null_dbfs(a: np.ndarray, b: np.ndarray) -> float:
    n = min(len(a), len(b))
    return float(20 * np.log10(np.max(np.abs(a[:n] - b[:n])) + 1e-30))


def lag(recording: np.ndarray, reference: np.ndarray, within_s: float = 3.0) -> int:
    """Samples by which `recording` trails `reference` (negative: it leads), from the first seconds.
    (sandbox/fidelity.align does the same job for whole files, with the opposite sign.)"""
    n = int(within_s * signals.RATE)
    a, b = recording[:n].mean(axis=-1) if recording.ndim > 1 else recording[:n], \
        reference[:n].mean(axis=-1) if reference.ndim > 1 else reference[:n]
    return int(np.argmax(correlate(a, b, mode="full")) - (len(b) - 1))


def response_db(dry: np.ndarray, wet: np.ndarray, channel: int = 0) -> np.ndarray:
    """|wet / dry| in dB at RESPONSE_HZ, from the sweep section (a twelfth of an octave around each)."""
    d, w = (np.fft.rfft(signals.cut(x, "sweep")[:, channel]) for x in (dry, wet))
    hz = np.fft.rfftfreq(len(signals.cut(dry, "sweep")), 1 / signals.RATE)
    out = []
    for f in RESPONSE_HZ:
        band = (hz >= f * 2 ** (-1 / 24)) & (hz <= f * 2 ** (1 / 24))
        out.append(10 * np.log10(np.sum(np.abs(w[band]) ** 2) / np.sum(np.abs(d[band]) ** 2)))
    return np.array(out)


def step_levels_db(audio: np.ndarray, channel: int = 0) -> np.ndarray:
    """Peak level in dBFS of each stepped tone, from the settled second half of each step."""
    steps = signals.cut(audio, "steps")[:, channel]
    half = signals.RATE // 2
    return np.array([20 * np.log10(np.sqrt(2 * np.mean(steps[i * half + half // 2:(i + 1) * half - 1000] ** 2)) + 1e-30)
                     for i in range(len(signals.STEP_DB))])


# ---- against the recordings of Live ---------------------------------------------------------------
REFS = HERE / "refs"
PER_PASS = 12                                    # as in capture_refs: take n rode with dry_{n // 12}
FULL_SCALE = 1.0 - 2.0 ** -23


def unit(shown: str) -> float:
    """The number in the text Live shows for a parameter, in Hz, dB, a plain ratio for %, or
    -1..1 for a balance ("35L", "C", "50R")."""
    shown = shown.strip()
    if shown == "C":
        return 0.0
    if m := re.fullmatch(r"(\d+)([LR])", shown):
        return (-1 if m.group(2) == "L" else 1) * int(m.group(1)) / 50.0
    if shown.startswith("-inf"):
        return -200.0
    number = float(re.match(r"[-+]?[\d.]+", shown).group(0))
    return number * 1000 if "kHz" in shown else number / 100 if shown.endswith("%") else number


def utility_from_live(p: dict) -> dict:
    """Output from its raw value v (-1..1) where the law is known (35 dB * v down to v = -0.5);
    below that only the text Live shows, which is rounded to 0.1 dB (so about -45 dB is left)."""
    on = lambda name: p[name][0] > 0.5                                    # noqa: E731
    v = p["Output"][0]
    gain_db = 35.0 * v if v >= -0.5 else unit(p["Output"][1])
    return {"channel_mode": CHANNEL_MODES[int(p["Channel Mode"][0])], "invert_left": on("Left Inv"),
            "invert_right": on("Right Inv"), "width": unit(p["Stereo Width"][1]), "mono": on("Mono"),
            "bass_mono": on("Bass Mono"), "bass_mono_hz": unit(p["Bass Freq"][1]), "balance": unit(p["Balance"][1]),
            "gain_db": float(gain_db), "mute": on("Mute"), "dc_filter": on("DC Filter")}


def eq_from_live(p: dict) -> dict:
    """From the raw values, not the rounded text: frequency is 10 Hz * 2200^v and Q is 0.1 * 180^v."""
    bands = [{"type": EQ_TYPES[int(p[f"{i} Filter Type A"][0])], "hz": 10.0 * 2200.0 ** p[f"{i} Frequency A"][0],
              "gain_db": p[f"{i} Gain A"][0], "q": 0.1 * 180.0 ** p[f"{i} Q A"][0]}
             for i in range(1, 9) if p[f"{i} Filter On A"][0] > 0.5]
    return {"bands": bands, "output_gain_db": p["Output"][0], "scale": p["Scale"][0], "adaptive_q": p["Adaptive Q"][0] > 0.5}


def compressor_from_live(p: dict) -> dict:
    """Live's Compressor parameters ({name: [value, shown]}) as the engine's compressor params."""
    def shown(name: str) -> float:
        number, _, suffix = p[name][1].partition(" ")
        return float(number) * (1000.0 if suffix.startswith("kHz") or suffix == "s" else 1.0)
    if p["Model"][1] == "Expand" or p["Env Mode"][1] != "Log" or p["Auto Release On/Off"][1] == "On":
        return None                                          # the clone does not have these yet
    ratio = p["Ratio"][1].split()[0]
    params = {"threshold_db": shown("Threshold"), "ratio": 1e6 if ratio == "inf" else float(ratio),
              "attack_ms": shown("Attack"), "release_ms": shown("Release"), "knee_db": shown("Knee"),
              "model": p["Model"][1].lower(), "lookahead_ms": shown("LookAhead"), "output_db": shown("Output"),
              "makeup": p["Makeup"][1] == "On", "mix": p["Dry/Wet"][0]}
    if p["S/C EQ On"][1] == "On":
        params["sidechain_eq"] = {"type": p["S/C EQ Type"][1].lower().replace(" ", ""), "hz": shown("S/C EQ Freq"),
                                  "q": shown("S/C EQ Q"), "gain_db": shown("S/C EQ Gain")}
    return params


def saturator_from_live(p: dict) -> dict:
    """Live's Saturator parameters as the engine's, or None where the clone has no such curve or the
    Colour stage is doing something."""
    curve = {"Analog Clip": "analog_clip", "Soft Sine": "soft_sine", "Medium Curve": "medium_curve", "Hard Curve": "hard_curve",
             "Sinoid Fold": "sinoid_fold", "Digital Clip": "digital_clip"}.get(p["Type"][1])
    if curve is None or (p["Color On"][1] == "On" and (p["Color Amt Low"][0] != 0.5 or p["Color Amt Hi"][0] != 0.5)):
        return None
    shown = lambda name: float(p[name][1].split()[0])
    return {"type": curve, "drive_db": shown("Drive"), "dc_filter": p["Pre Dc Filter"][1] == "On",
            "output_clip": p["Post Clip Mode"][1].split()[0].lower().replace("no", "none"), "output_db": shown("Output"), "mix": p["Dry/Wet"][0]}


FROM_LIVE = {"Compressor": ("compressor", compressor_from_live), "Saturator": ("saturator", saturator_from_live), "Utility": ("utility", utility_from_live), "EQ Eight": ("eq", eq_from_live)}


def against_live(recorded: str, take: int, workdir: str | Path) -> dict:
    """How far the clone is from one Live recording: what is left of (Live - clone), relative to
    the recording (dB, lower is closer) and as a peak (dBFS), after the first half second.
    `recorded` is the capture's name in capture_refs.DEVICES ("EQ Eight", "EQ Eight bands", ...)."""
    folder = REFS / recorded.lower().replace(" ", "_")
    meta = json.loads((folder / f"{take:03d}.json").read_text())
    key = folder / f"key_{take // PER_PASS:02d}.wav"
    key = key if key.exists() else None
    if meta.get("preset"):                                   # a setting from a saved set: through the importer, as a set would be
        import gzip
        import xml.etree.ElementTree as ET
        device = ET.fromstring(gzip.open(REFS / "set_presets" / f"{meta['class_name']} {meta['preset']['signature']}.adv").read())[0]
        stood = stand_in(device, meta["device"])
        kind, params = (stood["kind"], stood["params"]) if stood else (None, None)
        if key is not None:                                  # recorded with our key routed in, whatever the set had routed
            kind, params = "ducker", ducker_params(device)
    else:
        kind, convert = FROM_LIVE[meta["device"]]
        params = convert(meta["params"])
    if params is None:
        return {"take": take, "set": {k: meta["params"][k][1] for k in meta["set"]}, "preset": meta.get("preset"), "left_db": None,
                "low_db": None, "peak_dbfs": None}
    live, rate = sf.read(folder / f"{take:03d}.wav", dtype="float64")
    dry = folder / f"dry_{take // PER_PASS:02d}.wav"
    if key is not None and null_dbfs(live, sf.read(dry, dtype="float64")[0][:len(live)]) < -100.0:
        # the device stores its key track's name and re-routed itself to the scratch set's own track of that name, which is silent
        return {"take": take, "set": {}, "preset": meta.get("preset"), "left_db": None, "low_db": None, "peak_dbfs": None,
                "why": "not keyed in the recording (it took a silent track of the stored name as its key)"}
    if kind == "sampler":                                    # played with notes: lined up by the click of the dry track
        zero = int(np.argmax(np.abs(sf.read(dry, dtype="float64")[0][:, 0]) > 0.05)) - int(signals.SECTIONS["click"][0] * rate)
        played = through(kind, params, workdir, f"{kind}_{folder.name}_{take:03d}", notes=signals.midi_pattern(), rate=rate)
        clone = np.zeros_like(live)
        m = min(len(live) - zero, len(played))
        clone[zero:zero + m] = played[:m]
        # Live starts a note on a whole sample of its own clock: the nearest of a few either way
        clone = min((np.roll(clone, k, axis=0) for k in range(-3, 4)), key=lambda c: float(np.sum((live - np.clip(c, -FULL_SCALE, FULL_SCALE)) ** 2)))
    else:
        clone = through(kind, params, workdir, f"{kind}_{take:03d}", source=dry, key=key)
    clone = np.clip(clone, -FULL_SCALE, FULL_SCALE)          # Live recorded to 24-bit files, which stop at full scale
    n, skip = min(len(live), len(clone)), rate // 2
    left = live[skip:n] - clone[skip:n]
    low = sosfilt(butter(6, LOW, fs=rate, output="sos"), np.stack([left, live[skip:n]]), axis=1)
    return {"take": take, "set": {k: meta["params"][k][1] for k in meta["set"]}, "preset": meta.get("preset"),
            "low_db": float(20 * np.log10(np.sqrt(np.mean(low[0] ** 2)) / (np.sqrt(np.mean(low[1] ** 2)) + 1e-30) + 1e-30)),
            "left_db": float(20 * np.log10(np.sqrt(np.mean(left ** 2)) / (np.sqrt(np.mean(live[skip:n] ** 2)) + 1e-30) + 1e-30)),
            "peak_dbfs": float(20 * np.log10(np.max(np.abs(left)) + 1e-30))}


SCORED = ("Utility", "Utility bass mono", "EQ Eight", "EQ Eight bands", "Compressor", "Utility in sets", "EQ Eight in sets",
          "Compressor in sets", "Saturator", "Saturator in sets", "Saturator curves", "Ducker keyed", "Ducker real key",
          "Drum Cell in sets", "Drum Cell shape", "Simpler in sets", "Simpler shape")
LOW = 4000.0                                                 # Hz; below it Live's oversampled devices add no delay


def label(row: dict) -> str:
    if row["preset"] and "changes" in row["preset"]:
        return ", ".join(f"{k} {v}" for k, v in row["preset"]["changes"].items())
    if row["preset"]:
        return f"a setting used {row['preset']['count']} times in the saved sets ({row['preset']['signature']})"
    return ", ".join(f"{k} {v}" for k, v in row["set"].items()) or "as loaded"


def main(argv: list) -> int:
    work = REFS / "_work"
    lines = ["# Clones against Live", "",
             "What is left of (Live's recording - the clone's render of the same input), relative to the recording,",
             "over the whole band and below 4 kHz (Live's oversampled devices shift the phase of the top octave,",
             "which leaves a large full-band figure for a difference that is a delay of under two samples).",
             "Made by `python daw_bench/device_match/match.py`; the recordings themselves are not committed.", ""]
    for device in argv or sorted(SCORED):
        folder = REFS / device.lower().replace(" ", "_")
        rows = [against_live(device, int(f.stem), work) for f in sorted(folder.glob("[0-9]*.json")) if f.with_suffix(".wav").exists()]
        if not rows:
            continue
        done = [r["left_db"] for r in rows if r["left_db"] is not None]
        uses = [(r["preset"] or {}).get("count", 0) for r in rows]
        covered = sum(u for u, r in zip(uses, rows) if r["left_db"] is not None)
        lines += [f"## {device}: {len(done)} of {len(rows)} takes scored, worst {max(done):.1f} dB, median {float(np.median(done)):.1f} dB"
                  + (f"; they cover {covered} of the {sum(uses)} devices in the saved sets" if sum(uses) else ""), "",
                  "| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |", "|---|---|---|---|---|"]
        lines += [f"| {r['take']:03d} | {label(r)} | "
                  + (f"{r.get('why', 'no stand-in yet')} | | |" if r["left_db"] is None else f"{r['left_db']:.1f} | {r['low_db']:.1f} | {r['peak_dbfs']:.1f} |")
                  for r in rows] + [""]
    (HERE / "RESULTS.md").write_text("\n".join(lines))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
