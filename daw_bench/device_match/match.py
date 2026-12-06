"""
match.py — plays the test signal through one of the engine's own devices and measures it, so a
clone can be compared with the recording of the Live device it stands in for.

    through(kind, params, workdir)       the signal through a built-in device, as rendered by the engine
    response_db(dry, wet)                frequency response from the sweep, at RESPONSE_HZ
    step_levels_db(audio)                level of each of the ten stepped tones (a compressor's static curve)
    null_dbfs(a, b)                      how far two recordings are from identical
    lag(recording, reference)            samples by which a recording trails the signal

Scoring against the Live references (daw_bench/device_match/refs/, made by capture_refs.py)
is added per device as each clone is fitted.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import correlate

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "daw_project"))

import render as rd  # noqa: E402
import match_signal as signals  # noqa: E402
from project import Project  # noqa: E402

RESPONSE_HZ = np.geomspace(25.0, 18000.0, 96)
BEATS = signals.SECONDS * 2                      # at 120 BPM


def through(kind: str | None, params: dict | None, workdir: str | Path, name: str = "out", chain=None) -> np.ndarray:
    """The test signal rendered through one built-in device (`kind` None: no device), or through
    `chain`, a list of device `plugin`/`params` fields. Unity gain apart from the devices."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    if not (workdir / "signal.wav").exists():
        signals.write(workdir / "signal.wav")
    p = Project.new(tempo=120, sample_rate=signals.RATE)
    with p.transaction("device_match", name):
        p.set("project", pan_law="0+3")                      # a centred track passes at unity
        track = p.add("track", name="signal")
        p.add("clip", track=track, start=0, length=BEATS, type="audio", file="signal.wav")
        devices = chain if chain is not None else ([] if kind is None else
                                                    [{"plugin": {"format": "native", "kind": kind}, "params": params or {}}])
        for device in devices:
            p.add("device", track=track, **device)
    r = rd.render_project(p, workdir, workdir / f"{name}.wav", seconds=signals.SECONDS)
    if not r["ok"]:
        raise RuntimeError(r["error"])
    return sf.read(r["output"], dtype="float64")[0]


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
