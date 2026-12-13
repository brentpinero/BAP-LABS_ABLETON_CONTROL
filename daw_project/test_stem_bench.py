"""stem_bench.py: the signal judges hear what they are named for, and the held-out test is right about a perfect judge."""
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stem_bench as sb  # noqa: E402


def tone(hz, seconds=2.0, harmonics=4):
    t = np.arange(int(seconds * sb.RATE)) / sb.RATE
    return sum(np.sin(2 * np.pi * hz * k * t) / k for k in range(1, harmonics + 1)).astype(np.float32) * 0.2


def clicks(every_s, offset_s=0.0, seconds=4.0):
    audio = np.zeros(int(seconds * sb.RATE), dtype=np.float32)
    for at in np.arange(offset_s, seconds - 0.05, every_s):
        i = int(at * sb.RATE)
        audio[i:i + 400] += np.hanning(400).astype(np.float32) * np.sin(np.arange(400) * 0.9).astype(np.float32)
    return audio


def test_the_signal_judges_hear_tuning_and_timing():
    context = sb.heard(tone(110.0))
    octave, semitone = sb.heard(tone(220.0)), sb.heard(tone(220.0 * 2 ** (1 / 12)))
    assert sb.smooth(octave, context) > sb.smooth(semitone, context)          # a semitone off beats against the context
    assert sb.roughness(octave["partials"], context["partials"]) < 0.02 < sb.roughness(semitone["partials"], context["partials"])
    assert sb.in_tune(octave, context) > 0.9 > sb.in_tune(semitone, context)
    beat = sb.heard(clicks(0.5))
    assert sb.in_time(sb.heard(clicks(0.5)), beat) > 0.9 > sb.in_time(sb.heard(clicks(0.5, offset_s=0.19)), beat)
    assert sb.in_time(sb.heard(np.zeros(sb.RATE, dtype=np.float32)), beat) == 0.0


def test_the_held_out_test_knows_a_perfect_judge_from_a_blind_one():
    n = sb.RATE * 4
    song = {"stems": {"a": np.tile(tone(110.0), 4)[:n * 2], "b": np.tile(tone(165.0), 4)[:n * 2], "c": np.tile(clicks(0.5), 2)[:n * 2],
                      "silent": np.zeros(n * 2, dtype=np.float32)}, "drums": {"c"}, "window": n, "sixteenth_s": 0.125}
    found = sb.cases(song, random.Random(0))
    assert len(found) == 6 and {c["track"] for c in found} == {"a", "b", "c"} and sum(c["drums"] for c in found) == 2
    assert all({k: len(v) for k, v in c["wrong"].items()} == {"transpose": 4, "shift": 2, "foreign": 2} for c in found)
    real = {id(c["real"]) for c in found}
    assert sb.run(found, lambda stem, context: 1.0 if id(stem) in real else 0.0) == {"cases": 6, "first": 1.0, "mrr": 1.0, "wins": {"foreign": 1.0, "shift": 1.0, "transpose": 1.0}}
    blind = sb.run(found, lambda stem, context: 0.0)
    assert blind["first"] == 0.0 and set(blind["wins"].values()) == {0.5} and sb.run([], sb.smooth)["cases"] == 0
    pitched = sb.run([c for c in found if not c["drums"]], sb.in_tune)
    assert pitched["wins"]["transpose"] >= 0.75                                 # a transposed tone is heard as out of tune with the other
