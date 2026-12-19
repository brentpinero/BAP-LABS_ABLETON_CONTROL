"""
test_whole_set.py — the whole-set check's measuring and bookkeeping (no engine, no Live).

    pytest daw_bench/device_match/test_whole_set.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))

import whole_set as ws  # noqa: E402
from project import Project  # noqa: E402

RATE = 48000


def bursts(seconds=6.0, seed=3) -> np.ndarray:
    """Noise bursts of uneven length and level: a level over time that lines up in one place only."""
    rng = np.random.default_rng(seed)
    x = np.zeros(int(seconds * RATE))
    at = 0.2
    while at < seconds - 0.5:
        n = int(rng.uniform(0.05, 0.3) * RATE)
        x[int(at * RATE):int(at * RATE) + n] = rng.uniform(0.05, 0.5) * rng.standard_normal(n) * 0.3
        at += rng.uniform(0.3, 0.8)
    return np.stack([x, x], axis=1).astype("float32")


def test_band_levels_are_in_db_re_full_scale_and_land_in_the_right_band():
    t = np.arange(RATE * 2) / RATE
    tone = 0.5 * np.sin(2 * np.pi * 1000 * t)
    levels = ws.band_levels_db(np.stack([tone, tone], axis=1), RATE)
    edges = ws.bands.band_edges()
    home = next(i for i, (low, high) in enumerate(edges) if low <= 1000 < high)
    assert levels[home] == pytest.approx(20 * np.log10(0.5 / np.sqrt(2)), abs=0.05)
    assert all(level < levels[home] - 60 for i, level in enumerate(levels) if i != home)


def test_a_recording_is_found_where_it_starts_before_or_after_our_renders_beginning():
    ours = bursts()
    ours_db = ws.level_frames_db(ours, RATE)
    later = ours[int(1.0 * RATE):int(5.0 * RATE)]                       # Live started 1 s into the song
    assert ws.offset_frames(ws.level_frames_db(later, RATE), ours_db, -100, 200) == (50, pytest.approx(1.0))
    earlier = np.concatenate([np.zeros((int(0.26 * RATE), 2), dtype="float32"), ours[:int(4.0 * RATE)]])   # or 0.26 s before it
    at, r = ws.offset_frames(ws.level_frames_db(earlier, RATE), ours_db, -100, 200)
    assert at == -13 and r > 0.99
    assert np.array_equal(ws.shifted(ours, -int(0.26 * RATE), len(earlier)), earlier)
    assert ws.shifted(ours, len(ours) - 10, 30)[10:].max() == 0.0       # past the end: silence
    assert ws.offset_frames(np.full(100, -90.0), ours_db, -10, 10) == (-10, -1.0)       # silence lines up nowhere


def test_two_stems_are_compared_in_loudness_bands_and_shape():
    stem = bursts()
    same = ws.compare(stem, stem.copy(), RATE)
    assert same["lufs"] == 0.0 and same["shape"] == 1.0 and set(same["bands"].values()) == {0.0}
    louder = ws.compare(stem, 2 * stem, RATE)
    assert louder["lufs"] == pytest.approx(6.02, abs=0.02) and all(v == pytest.approx(6.02, abs=0.02) for v in louder["bands"].values())
    assert ws.worst_band(louder) == pytest.approx(6.02, abs=0.02)
    t = np.arange(len(stem)) / RATE
    low = (0.3 * np.sin(2 * np.pi * 80 * t))[:, None].repeat(2, axis=1).astype("float32")
    assert len(ws.compare(low, low, RATE)["bands"]) == 1                 # only the band it sounds in is compared
    hot = ws.compare(np.clip(4 * stem, -1, 1), 4 * stem, RATE)           # Live's files stop at full scale: ours is cut there too
    assert abs(hot["lufs"]) < 0.01
    silent = np.zeros_like(stem)
    assert ws.compare(silent, stem, RATE) == {"silent": {"live": True, "ours": False}}
    assert ws.compare(stem, silent, RATE) == {"silent": {"live": False, "ours": True}}


def test_the_corpus_is_read_and_effects_are_switched_off_as_it_had_them(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "manifest.json").write_text(json.dumps({"start_bar": 4, "bars": 2, "nodes": [
        {"ref": 0, "name": "Lead", "kind": "regular"}, {"ref": 1, "name": "Pad", "kind": "regular"}, {"ref": 2, "name": "Gone", "kind": "regular"}]}))
    for name in ("regular_0_Lead__rung00_baseline_all_on", "regular_0_Lead__rung01_all_off", "regular_1_Pad__rung00_no_devices"):
        sf.write(corpus / f"{name}.wav", np.zeros((10, 2)), RATE)
    (corpus / "regular_0_Lead__rung01_all_off.json").write_text(json.dumps({"devices": [{"enabled": True}, {"enabled": False}, {"enabled": False}]}))
    stems = ws.corpus_stems(corpus)
    assert set(stems) == {("regular", 0), ("regular", 1)}                # a node with no recording is not there
    assert stems[("regular", 0)]["flags"] == [True, False, False] and stems[("regular", 0)]["all_off"].name.endswith("all_off.wav")
    assert stems[("regular", 1)]["all_off"] is None and stems[("regular", 1)]["baseline"].name.endswith("no_devices.wav")

    song = tmp_path / "song"
    p = Project.new()
    with p.transaction("test", "song"):
        lead = p.add("track", id="lead", name="Lead")
        clip = p.add("clip", track=lead, start=0, length=4, type="midi")
        p.add("note", clip=clip, pitch=60, start=0, length=1, velocity=100)
        p.add("device", id="fx0", track=lead, plugin={"format": "native", "kind": "utility"}, params={})
        p.add("device", id="synth", track=lead, plugin={"format": "native", "kind": "sampler"}, params={"file": "a.wav"})
        p.add("device", id="fx1", track=lead, plugin={"format": "native", "kind": "eq"}, params={"bands": []})
    p.save(song)

    def on(project):
        return [d.get("enabled", True) for d in project.query("device", track="lead")]

    forked, how = ws.effects_off(song, "lead", [True, False, False])
    assert how == "by corpus" and on(forked) == [True, False, False]
    forked, how = ws.effects_off(song, "lead", [True, False])            # the chain has changed since: by rule
    assert how == "by rule" and on(forked) == [True, True, False]        # up to the first device that makes sound stays on
    assert on(Project.load(song)) == [True, True, True]                  # the saved project is not touched
    assert ws.describe(p, "lead") == {"source": "sampler", "missing": [], "stand_ins": ["eq", "sampler", "utility"]}


def test_the_summary_counts_stems_by_source_and_by_what_is_missing():
    def result(lufs, band, shape=0.99):
        return {"lufs": lufs, "bands": {"low": band}, "shape": shape}
    rows = [{"source": "audio clips", "missing": [], "all_off": result(0.2, 0.5), "baseline": result(0.4, 0.8)},
            {"source": "audio clips", "missing": ["Roar"], "all_off": result(-0.4, 0.3), "baseline": result(-4.0, 9.0)},
            {"source": "Serum2", "missing": ["Roar", "Reverb"], "all_off": result(2.0, 5.0), "baseline": result(5.0, 6.0)},
            {"source": "group", "missing": [], "baseline": {"silent": {"live": True, "ours": False}}},
            {"source": "Serum2", "missing": [], "all_off": result(9.0, 30.0, shape=-0.02), "baseline": result(0.1, 0.2)},   # Live's take is other audio
            {"source": "audio clips", "missing": [], "error": "could not render"}]
    text = "\n".join(ws.summary(rows))
    assert "| audio clips | 2 | 0.3 | 2 / 2 | 0.4 | 0.99 |" in text
    assert "| Serum2 | 1 | 2.0 | 0 / 1 | 5.0 | 0.99 |" in text
    assert "| every device on the track plays | 2 | 0.2 | 2 / 2 | 0.5 | 0.99 |" in text
    assert "| a device that was on does not play yet | 2 | 4.5 | 0 / 0 | 7.5 | 0.99 |" in text
    assert "| Roar | 1 | 4.0 | 0 / 0 | 9.0 | 0.99 |" in text and "| Reverb |" not in text       # only tracks missing one kind
    assert "1 failed to render" in text and "1 Live silent (baseline)" in text and "same passage (sound at different moments): 1 (all_off)" in text
