"""ears.py: the sandbox hears stems as the Max for Live devices report tracks, and cards say what plays with what."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ears  # noqa: E402
from project import Project  # noqa: E402

RATE = 48000
BAR = int(4 * 60.0 / 120.0 * RATE)                                    # one bar at 120 bpm


def tone(hz, bars=4, level=0.2, only_bars=None, side=False):
    t = np.arange(BAR * bars) / RATE
    wave = (np.sin(2 * np.pi * hz * t) * level).astype(np.float32)
    if only_bars is not None:
        gate = np.zeros(BAR * bars, dtype=np.float32)
        for b in only_bars:
            gate[b * BAR:(b + 1) * BAR] = 1.0
        wave = wave * gate
    return np.stack([wave, -wave if side else wave], axis=1)


def a_song():
    p = Project.new(tempo=120)
    with p.transaction("test", "a sub, two basses in a group, a lead"):
        group = p.add("track", name="Bass group", type="group")
        ids = {"sub": p.add("track", name="SUB"), "one": p.add("track", name="one", parent=group),
               "two": p.add("track", name="two", parent=group), "lead": p.add("track", name="lead synth")}
        for tid in ids.values():
            p.add("clip", track=tid, start=0.0, length=16.0, type="midi")
    return p, ids


def test_a_stem_is_heard_as_the_device_reports_a_track():
    s = ears.state("t", "tone", "midi", "-1", tone(80.0, bars=1, level=0.5), RATE)
    assert abs(s.rms_db - (-9.03)) < 0.05 and abs(s.peak_l - (-6.02)) < 0.05 and s.correlation > 0.99 and s.side_energy < 1e-9
    assert s.bands[1] > 0.99 and len(s.bands) == 7                                   # 80 Hz sits in the 60-120 Hz band
    wide = ears.state("t", "tone", "midi", "-1", tone(80.0, bars=1, side=True), RATE)
    assert wide.correlation < -0.99 and wide.mid_energy < 1e-9
    quiet = ears.state("t", "none", "midi", "-1", np.zeros((BAR, 2), dtype=np.float32), RATE)
    assert quiet.bands == [] and quiet.rms_db == -120.0 and quiet.correlation == 0.0
    assert ears.state("t", "mono", "midi", "-1", tone(80.0, bars=1)[:, 0], RATE).bands[1] > 0.99


def test_a_section_is_heard_by_role_and_a_part_against_it():
    p, ids = a_song()
    stems = {ids["sub"]: tone(45.0), ids["one"]: tone(90.0, only_bars=[0, 1]), ids["two"]: tone(95.0, only_bars=[2, 3], level=0.1), ids["lead"]: tone(1000.0)}
    heard = ears.listen(p, stems, RATE, 0.0, 16.0)
    assert heard["roles"] == {ids["sub"]: "sub", ids["one"]: "bass", ids["two"]: "bass", ids["lead"]: "synth"}   # by own name, by group name
    assert len(heard["bars"]) == 4 and heard["first_bar"] == 1
    card = ears.section_card(heard)
    bass = {m["name"]: m for m in card["roles"]["bass"]}
    assert bass["one"]["bars"] == [1, 2] and bass["two"]["bars"] == [3, 4] and bass["one"]["level_db"] > bass["two"]["level_db"]
    assert [m["name"] for m in card["roles"]["bass"]] == ["one", "two"] and card["roles"]["sub"][0]["band"] == _band(45.0) and card["crowded"] == []
    on_top = ears.part_card(heard, tone(92.0, only_bars=[0, 1]), "more bass", role="bass")
    assert on_top["on_top"] == 1.0 and on_top["role_mates"] == ["one"] and abs(on_top["over_role_db"]) < 0.1 and on_top["bars"] == [1, 2]
    assert on_top["clashes"][0]["name"] == "one" and on_top["clashes"][0]["band"] == _band(92.0)
    instead = ears.part_card(heard, tone(92.0, only_bars=[0, 1]), "another bass", role="bass", replaces=[ids["one"]])
    assert instead["on_top"] == 0.0 and instead["role_mates"] == [] and all(c["name"] != "one" for c in instead["clashes"])
    assert ears.part_card(heard, np.zeros((BAR * 4, 2), dtype=np.float32), "nothing", role="bass")["silent"]
    crowd = ears.section_card(ears.listen(p, {**stems, ids["two"]: tone(95.0), ids["lead"]: tone(100.0)}, RATE, 0.0, 16.0))
    assert {(c["bar"], c["band"]) for c in crowd["crowded"]} == {(1, _band(92.0)), (2, _band(92.0))}   # three tracks in one band, where all three play


def _band(hz):
    import bands
    return next(name for name, (lo, hi) in zip(bands.band_names(), bands.band_edges()) if lo <= hz < hi)


def test_a_stem_is_kept_until_its_track_or_its_key_changes():
    p, ids = a_song()
    with p.transaction("test", "a ducker on one, keyed from the sub"):
        duck = p.add("device", track=ids["one"], plugin={"format": "native", "kind": "ducker"}, sidechain=ids["sub"])
    before = {k: ears.fingerprint(p, tid, 0.0, 16.0) for k, tid in ids.items()}
    with p.transaction("test", "a note on the sub"):
        p.add("note", clip=p.query("clip", track=ids["sub"])[0]["id"], pitch=36, start=0.0, length=1.0, velocity=100)
    after = {k: ears.fingerprint(p, tid, 0.0, 16.0) for k, tid in ids.items()}
    assert after["sub"] != before["sub"] and after["one"] != before["one"]            # the track, and the track it keys
    assert after["two"] == before["two"] and after["lead"] == before["lead"]
    assert ears.fingerprint(p, ids["two"], 0.0, 32.0) != after["two"] and duck
    assert [t["name"] for t in ears.playing(p, 0.0, 16.0)] == ["SUB", "one", "two", "lead synth"] and ears.playing(p, 16.0, 32.0) == []


def test_kept_stems_stay_under_a_size_and_the_least_recently_used_go_first(tmp_path):
    import os
    for i in range(4):
        np.save(tmp_path / f"stem_{i}.npy", np.zeros(1000, dtype=np.float32))
        os.utime(tmp_path / f"stem_{i}.npy", (1000 + i, 1000 + i))
    size = (tmp_path / "stem_0.npy").stat().st_size
    assert ears.prune(tmp_path, limit=size * 10) == 0 and ears.prune(tmp_path, limit=size * 2) == 2
    assert sorted(f.name for f in tmp_path.iterdir()) == ["stem_2.npy", "stem_3.npy"]


def test_audio_parts_give_their_tones_their_key_and_their_bass_notes():
    def note(midi, seconds=1.0, level=0.3):
        t = np.arange(int(RATE * seconds)) / RATE
        hz = 440.0 * 2 ** ((midi - 69) / 12)
        return (level * (np.sin(2 * np.pi * hz * t) + 0.3 * np.sin(2 * np.pi * 2 * hz * t))).astype(np.float32)
    scale = np.concatenate([note(m, 0.5) for m in (57, 59, 60, 62, 64, 65, 67, 69, 64, 60, 57, 64, 57)])       # A minor, resting on A, C and E
    share = ears.tones(np.stack([scale, scale], axis=1), RATE)
    assert abs(share.sum() - 1.0) < 1e-6 and set(np.argsort(share)[-3:]) == {9, 0, 4}
    key = ears.key_of(share)
    assert key["name"] in ("A minor", "C major") and key["scale"] == [0, 2, 4, 5, 7, 9, 11] and 0.0 <= key["confidence"] <= 1.0
    assert ears.tones(np.zeros((RATE, 2), dtype=np.float32), RATE) is None
    bass = np.concatenate([note(35), note(35), np.zeros(RATE, dtype=np.float32), note(30)])                     # B0, B0, nothing, F#0
    assert ears.roots(bass, RATE, RATE) == [35, 35, None, 30]
