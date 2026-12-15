"""palette.py: a sound heard on one phrase becomes numbers, and a set's own sound is found among others'."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import palette as pal  # noqa: E402
from project import Project  # noqa: E402

RATE, TEMPO = 48000, 120.0
BEAT = int(60.0 / TEMPO * RATE)


def phrase(hz, bright=0.0, wobble=0.0, decay=0.0, wide=False, attack=0.001):
    """The phrase on a made-up sound: a sine with an overtone, a moving overtone, a decay and an attack."""
    out = np.zeros(int(pal.BEATS * BEAT))
    for at, length in pal.PHRASE:
        t = np.arange(int(length * BEAT)) / RATE
        tone = np.sin(2 * np.pi * hz * t) + bright * (1.0 + wobble * np.sin(2 * np.pi * 4 * t)) * np.sin(2 * np.pi * hz * 8 * t)
        tone *= np.minimum(1.0, t / attack) * np.exp(-decay * t)
        out[int(at * BEAT):int(at * BEAT) + len(tone)] += 0.3 * tone
    return np.stack([out, -out if wide else out], axis=1).astype(np.float32)


def test_a_sound_is_described_by_what_is_heard():
    d = dict(zip(pal.DIMS, pal.describe(phrase(55.0), RATE, TEMPO)))
    assert d["sub"] > 0.95 and d["wide"] < 1e-6 and d["hold"] > -0.05 and d["moves"] < 0.05
    b = dict(zip(pal.DIMS, pal.describe(phrase(55.0, bright=1.0), RATE, TEMPO)))
    assert b["bright"] > d["bright"] + 1.0 and b["mid"] > 0.5
    assert dict(zip(pal.DIMS, pal.describe(phrase(55.0, bright=1.0, wobble=0.9), RATE, TEMPO)))["moves"] > b["moves"] + 0.05
    assert dict(zip(pal.DIMS, pal.describe(phrase(55.0, decay=6.0), RATE, TEMPO)))["hold"] < -0.5
    assert dict(zip(pal.DIMS, pal.describe(phrase(55.0, attack=0.3), RATE, TEMPO)))["attack"] > d["attack"] + 1.0
    assert dict(zip(pal.DIMS, pal.describe(phrase(55.0, wide=True), RATE, TEMPO)))["wide"] > 0.99
    assert pal.describe(np.zeros((RATE, 2), dtype=np.float32), RATE, TEMPO) is None and len(d) == len(pal.DIMS)


def test_a_sets_own_sound_is_found_among_other_sets_when_sets_sound_alike():
    rng = np.random.default_rng(0)
    index = [{"set": s, "sound": f"s{s}-{k}", "track": "t", "pitch": 40, "vector": centre + rng.normal(0, 0.15, len(pal.DIMS))}
             for s, centre in enumerate(rng.normal(0, 1.0, (12, len(pal.DIMS)))) for k in range(5)]
    found = pal.hidden(index, among=50)
    assert found["cases"] == 60 and found["among"] == 50 and found["top1"] > 0.9 and found["passes"] and found["chance_top5"] == 0.1
    mixed = [{**e, "vector": rng.normal(0, 1.0, len(pal.DIMS))} for e in index]             # sets with nothing in common: no better than chance
    assert pal.hidden(mixed, among=50)["top5"] < 0.3 and pal.hidden(index[:5]) == {"cases": 0}
    assert pal.rank(np.zeros((2, 3)), np.array([[2.0, 0, 0], [0.1, 0, 0], [1.0, 0, 0]])) == [1, 2, 0]


def test_the_sounds_of_a_project_are_its_pitched_playable_tracks_once_each():
    p = Project.new(tempo=120)
    with p.transaction("test", "two tracks on one sound, one on another, one with no notes, drums"):
        for name, state, pitch in (("a", "sha256:aaaaaa11", 30), ("a2", "sha256:aaaaaa11", 60), ("b", "sha256:bbbbbb22", 50), ("empty", "sha256:cccccc33", None)):
            t = p.add("track", name=name)
            p.add("device", track=t, plugin={"format": "vst3", "bundle": "/x/Serum2.vst3", "class_name": "Serum 2"}, state=state)
            c = p.add("clip", track=t, start=0.0, length=4.0, type="midi")
            if pitch:
                p.add("note", clip=c, pitch=pitch, start=0.0, length=1.0, velocity=100)
        k = p.add("track", name="Kick")
        p.add("note", clip=p.add("clip", track=k, start=0.0, length=4.0, type="midi"), pitch=36, start=0.0, length=0.25, velocity=110)
    found = pal.sounds(p)
    assert [(e["sound"], e["pitch"]) for e in found] == [("Serum 2 aaaaaa", 30), ("Serum 2 bbbbbb", 50)]
