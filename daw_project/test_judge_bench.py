"""judge_bench.py: the held-out-part test of a judge is itself right about a perfect judge and a blind one."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge_bench as jb  # noqa: E402
from project import Project  # noqa: E402


def a_set():
    p = Project.new(tempo=120)
    with p.transaction("test", "four pitched parts and drums over 16 bars"):
        for name, pitches, step in (("pad", (48, 52, 55), 1.5), ("keys", (62, 65, 69, 60), 1.0), ("bass", (36, 36, 43), 0.75), ("lead", (71, 74, 77, 79, 76), 0.5)):
            t = p.add("track", name=name)                                 # four parts that are not each other's layers
            c = p.add("clip", track=t, start=0.0, length=64.0, type="midi")
            for bar in range(16):
                for i, pitch in enumerate(pitches):
                    p.add("note", clip=c, pitch=pitch + (2 if bar % 4 == 3 else 0), start=bar * 4.0 + i * step, length=step, velocity=100)
        layer = p.add("track", name="pad layer")                          # the pad again, an octave up: hidden with it, never a case's context
        c = p.add("clip", track=layer, start=0.0, length=64.0, type="midi")
        for bar in range(16):
            for i, pitch in enumerate((60, 64, 67)):
                p.add("note", clip=c, pitch=pitch + (2 if bar % 4 == 3 else 0), start=bar * 4.0 + i * 1.5, length=1.5, velocity=100)
        k = p.add("track", name="Kick")
        c = p.add("clip", track=k, start=0.0, length=64.0, type="midi")
        for beat in range(64):
            p.add("note", clip=c, pitch=36, start=float(beat), length=0.25, velocity=110)
        m = p.add("track", name="muted", mute=True)
        p.add("note", clip=p.add("clip", track=m, start=0.0, length=64.0, type="midi"), pitch=61, start=0.0, length=60.0, velocity=100)
    return p


def test_cases_hide_one_real_part_and_offer_every_kind_of_wrong_version():
    found = jb.cases(a_set(), random.Random(1))
    assert len(found) == 10                                             # five pitched parts in two 8-bar windows; not the drums, not the muted
    assert sorted(c["layers_hidden"] for c in found) == [0] * 6 + [1] * 4   # the pad and its layer hide each other
    assert all(c["style"] and len(c["here"]) >= jb.MIN_CONTEXT and len(c["drums"]) == 32 for c in found)
    for case in found:
        assert {k: len(v) for k, v in case["wrong"].items() if k != "foreign"} == {"transpose": 4, "shift": 2, "scramble": 2, "template": 3}
        assert all(jb.fit.variety(case["real"], notes) >= jb.DIFFERENT for notes in case["wrong"]["foreign"])   # no doubling passed off as wrong
        assert all(0.0 <= at < 32.0 for kind in case["wrong"].values() for notes in kind for _, at, _, _ in notes)
        assert case["real"] not in [notes for kind in case["wrong"].values() for notes in kind]
        assert case["context"]["notes"] >= jb.MIN_CONTEXT and len(case["weights"]) == 16 and case["weights"][0] == 1.0
        assert case["wrong"]["transpose"][0][0][0] == case["real"][0][0] + 1
    assert {c["role"] for c in found} == {"bass", "any", "lead"}


def test_a_judge_that_knows_the_real_part_passes_and_a_blind_one_does_not():
    found = jb.cases(a_set(), random.Random(1))
    knows = jb.run(found, lambda notes, case: 1.0 if notes == case["real"] else 0.0)
    assert knows["first"] == 1.0 and knows["mrr"] == 1.0 and set(knows["wins"].values()) == {1.0} and knows["passes"]
    blind = jb.run(found, lambda notes, case: 0.5)
    assert blind["first"] == 0.0 and set(blind["wins"].values()) == {0.5} and not blind["passes"]     # every tie is half a place
    wrong = jb.run(found, lambda notes, case: 0.0 if notes == case["real"] else 1.0)
    assert wrong["mrr"] < 0.1 and set(wrong["wins"].values()) == {0.0}
    other = Project.new()
    with other.transaction("test", "another set"):
        c = other.add("clip", track=other.add("track", name="riff"), start=0.0, length=32.0, type="midi")
        for i in range(12):
            other.add("note", clip=c, pitch=41 + i % 5, start=i * 2.25, length=0.5, velocity=90)
    pool = jb.parts_of(other)
    assert len(pool) == 1 and len(pool[0]) == 12
    drawn = jb.cases(a_set(), random.Random(1), elsewhere=pool)
    assert all(len(c["wrong"]["foreign"]) == 1 and {n[1] for n in c["wrong"]["foreign"][0]} == {n[1] for n in pool[0]} for c in drawn)
    assert jb.run([])["cases"] == 0 and isinstance(jb.run(found)["first"], float)                       # the search's own judge runs on it
