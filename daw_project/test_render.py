"""Tests for rendering a native project through the engine.

The compile tests need nothing built. The engine tests run Tracktion + plughost and are
skipped unless bridge_probe, the plughost helper and the two Kilohearts plugins exist.
    python -m pytest daw_project/test_render.py -v
"""
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project as pj  # noqa: E402
import render as rd  # noqa: E402
from project import Project, ProjectError  # noqa: E402

KHS = "/Library/Audio/Plug-Ins/VST3/Kilohearts"
DISTORTION = {"format": "vst3", "bundle": f"{KHS}/kHs Distortion.vst3"}
DELAY = {"format": "vst3", "bundle": f"{KHS}/kHs Delay.vst3"}


def write_loop(path: Path, sr: int = 48000, seconds: float = 2.0) -> Path:
    """A decaying 110 Hz hit twice a second, peaking at -12 dBFS."""
    t = np.arange(int(sr * seconds)) / sr
    x = 0.25 * np.sin(2 * np.pi * 110 * t) * np.exp(-(t % 0.5) * 10)
    sf.write(path, np.stack([x, x], axis=1).astype(np.float32), sr, subtype="FLOAT")
    return path


def two_track_project(directory: Path, drive: float = 0.9) -> Project:
    """Track A: the loop through Distortion -> Delay. Track B: the loop, dry, panned, -6 dB."""
    write_loop(directory / "loop.wav")
    p = Project.new(tempo=120, sample_rate=48000)
    with p.transaction("test", "build"):
        a = p.add("track", id="ta", name="Wet")
        p.add("device", id="d1", track=a, plugin=DISTORTION, params={"Drive": drive, "Bias": 0.8})
        p.add("device", id="d2", track=a, plugin=DELAY, params={"Feedback": 0.6})
        p.add("clip", id="ca", track=a, start=0, length=4, type="audio", file="loop.wav")
        b = p.add("track", id="tb", name="Dry", volume_db=-6.0, pan=-0.5)
        p.add("clip", id="cb", track=b, start=2, length=2, type="audio", file="loop.wav")
    p.save(directory)
    return p


# ---- compile (no engine) -----------------------------------------------------------------
def test_compile_job_carries_tracks_devices_clips_and_notes(tmp_path):
    p = two_track_project(tmp_path)
    ref = pj.put_blob(tmp_path, b"VST3 preset bytes")
    with p.transaction("test", "midi + state"):
        p.set("d2", state=ref)
        clip = p.add("clip", id="cm", track="tb", start=0, length=1, type="midi")
        p.add("note", clip=clip, start=0.5, length=0.25, pitch=60, velocity=90)
        p.add("note", clip=clip, start=0.0, length=0.25, pitch=48, velocity=100)
    job = rd.compile_job(p, tmp_path)
    wet, dry = job["project_tracks"]
    assert (job["tempo"], job["sample_rate"], job["sum_64bit"]) == (120.0, 48000, True)
    assert job["seconds"] == 4 * 60 / 120 + rd.TAIL_S                  # last clip end + tail
    assert [s["bundle"] for s in wet["chain"]] == [DISTORTION["bundle"], DELAY["bundle"]]
    assert wet["chain"][0]["params"] == {"Drive": 0.9, "Bias": 0.8} and "preset" not in wet["chain"][0]
    assert wet["chain"][1]["preset"] == str(tmp_path / "blobs" / ref.split(":")[1])
    assert wet["clips"][0]["file"] == str(tmp_path / "loop.wav")       # relative to the project
    assert (dry["volume_db"], dry["pan"], dry["chain"]) == (-6.0, -0.5, [])
    midi = next(c for c in dry["clips"] if c["type"] == "midi")
    assert midi["notes"] == [[48, 0.0, 0.25, 100], [60, 0.5, 0.25, 90]]


def test_compile_job_refuses_a_missing_state_blob(tmp_path):
    p = two_track_project(tmp_path)
    with p.transaction("test"):
        p.set("d1", state="sha256:" + "0" * 64)
    with pytest.raises((ProjectError, FileNotFoundError)):
        rd.compile_job(p, tmp_path)


def test_analysis_reports_loudness_peak_and_spectrum():
    sr = 48000
    t = np.arange(sr * 3) / sr
    tone = 0.5 * np.sin(2 * np.pi * 100 * t)
    a = rd.analyze(np.stack([tone, tone], axis=1), sr)
    assert a["seconds"] == 3.0 and abs(a["sample_peak_dbfs"] + 6.02) < 0.05
    assert -12 < a["lufs_integrated"] < -6 and abs(a["true_peak_dbtp"] + 6.02) < 0.1
    fractions = a["band_energy_fractions"]
    assert abs(sum(fractions.values()) - 1) < 1e-3 and max(fractions.values()) > 0.99   # one band holds it


# ---- through the engine ------------------------------------------------------------------
engine_ready = rd.ENGINE.exists() and rd.HELPER.exists() and all(Path(d["bundle"]).exists() for d in (DISTORTION, DELAY))
needs_engine = pytest.mark.skipif(not engine_ready, reason="engine / plughost helper not built, or Kilohearts plugins missing")


@needs_engine
def test_project_renders_and_returns_analysis(tmp_path):
    two_track_project(tmp_path)
    r = rd.render(tmp_path, tmp_path / "out" / "mix.wav")
    assert r["ok"], r
    a = r["analysis"]
    assert r["tracks"] == 2 and r["sample_rate"] == 48000 and a["seconds"] == 4.0
    assert -40 < a["lufs_integrated"] < 0 and -30 < a["true_peak_dbtp"] < 6
    x, _ = sf.read(tmp_path / "out" / "mix.wav")
    assert np.abs(x[:, 0]).max() > 0.01 and not np.allclose(x[:, 0], x[:, 1])   # the dry track is panned


@needs_engine
def test_a_parameter_edit_in_the_document_changes_the_render_and_undo_restores_it(tmp_path):
    p = two_track_project(tmp_path, drive=0.9)
    first = sf.read(Path(rd.render(tmp_path, tmp_path / "a.wav")["output"]))[0]
    with p.transaction("agent:test", "less drive") as tx:
        p.set("d1", params={"Drive": 0.1, "Bias": 0.8})
    assert tx.diff().count("\n") == 1                                   # one line out, one line in
    p.save(tmp_path)
    edited = sf.read(Path(rd.render(tmp_path, tmp_path / "b.wav")["output"]))[0]
    p.undo()
    p.save(tmp_path)
    again = sf.read(Path(rd.render(tmp_path, tmp_path / "c.wav")["output"]))[0]
    assert np.abs(edited - first).max() > 1e-3                          # the edit is audible
    assert np.array_equal(again, first)                                 # undo: the same samples


@needs_engine
def test_unknown_parameter_fails_the_render(tmp_path):
    p = two_track_project(tmp_path)
    with p.transaction("test"):
        p.set("d1", params={"No Such Knob": 0.5})
    p.save(tmp_path)
    r = rd.render(tmp_path, tmp_path / "x.wav")
    assert not r["ok"] and "No Such Knob" in r["error"]
