"""judge.py: what the judge reads from a case, and that its fitting and its left-out test do what they say."""
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge as jd  # noqa: E402
import judge_bench as jb  # noqa: E402
from test_judge_bench import a_set  # noqa: E402


def a_case(**over):
    here = [(48, float(b), 1.0, 100) for b in range(0, 16, 2)]            # a C on every other beat
    case = {"context": {"scale": [0, 2, 4, 5, 7, 9, 11], "tonic": 0, "roots": [0, 0, 0, 0], "tones": [[0, 1.0]], "notes": 8},
            "weights": [1.0] * 16, "role": "any", "bars": 4, "beats_per_bar": 4.0, "here": here, "drums": [0.0, 4.0, 8.0, 12.0], "style": None}
    return {**case, **over}


def test_a_part_is_read_against_what_sounds_with_it():
    f = lambda notes, case=a_case(): dict(zip(jd.FEATURES, jd.features(notes, case)))
    same = f([(60, 0.0, 1.0, 100), (60, 4.0, 1.0, 100)])                  # the context's own note, an octave up, where it sounds
    assert same["doubled"] == 1.0 and same["consonant"] == 1.0 and same["alone"] == 0.0 and same["with_onsets"] == 1.0 and same["with_drums"] == 1.0
    clash = f([(61, 0.0, 1.0, 100), (61, 4.0, 1.0, 100)])                 # a semitone above it
    assert clash["doubled"] == 0.0 and clash["consonant"] == 0.0 and clash["in_key"] == 0.0
    between = f([(60, 1.0, 1.0, 100), (60, 5.0, 1.0, 100)])               # in the gaps the context leaves
    assert between["alone"] == 1.0 and between["with_onsets"] == 0.0 and between["with_drums"] == 0.0 and between["consonant"] == 0.5
    assert f([(60, 0.0, 1.0, 100)], a_case(here=[], drums=[]))["alone"] == 1.0 and len(jd.FEATURES) == len(jd.features([(60, 0.0, 1.0, 100)], a_case()))


def test_a_part_is_read_against_how_the_set_is_written():
    stabs = [[(40 + i, bar * 4.0, 0.25, 100) for bar in range(4)] for i in range(4)]         # one short hit a bar
    written = jd.style(stabs, 4)
    assert written["median"][0] == 1.0 and jd.style(stabs[:2], 4) is None
    like = dict(zip(jd.FEATURES, jd.features(stabs[0], a_case(style=written))))
    busy = dict(zip(jd.FEATURES, jd.features([(40, b * 0.5, 0.5, 100) for b in range(32)], a_case(style=written))))
    assert like["like_per_bar"] == 1.0 and like["like_length"] == 1.0 and busy["like_per_bar"] < 0.1 and busy["like_length"] < like["like_length"]
    d = dict(zip(jd.DESCRIPTORS, jd.describe([(40, 0.0, 1.0, 100), (47, 1.25, 1.0, 100), (40, 4.0, 1.0, 100)], 2)))
    assert (d["per_bar"], d["classes"], d["span"], d["bars_used"], d["leap"]) == (1.5, 2.0, 7.0, 1.0, 7.0) and round(d["off_eighth"], 3) == 0.333


def test_weights_are_fitted_and_tested_on_sets_left_out():
    rng = np.random.default_rng(0)
    d = rng.normal(0, 1, (400, 3)) + np.array([1.5, 0.0, -1.5])            # real minus wrong: the first feature helps, the last hurts
    w = jd.fit_weights(d)
    assert w[0] > 0.5 and w[2] < -0.5 and abs(w[1]) < abs(w[0]) / 3 and np.mean(d @ w > 0) > 0.95
    found = []
    for n in range(3):
        got = jb.cases(a_set(), random.Random(n))
        for c in got:
            c["set"] = n
        found += got
    r = jd.validate(found)
    assert r["cases"] == len(found) and set(r["wins"]) == {"foreign", "scramble", "shift", "template", "transpose"} == set(r["wins_unseen"])
    assert set(r["weights"]) == set(jd.FEATURES) and 0.0 <= r["first"] <= 1.0 and isinstance(r["passes"], bool)
    assert jd.validate([c for c in found if c["set"] == 0])["cases"] == 0   # one set alone leaves nothing to fit on
    fa = jd.false_accepts(found)
    assert fa["cases"] == len(found) and 0.55 <= fa["real_admitted"] <= 0.7 and set(fa["wrong_admitted"]) == set(r["wins"])
    assert 0.0 <= fa["all_wrong_admitted"] <= 1.0 and 0.0 < fa["bar"] < 1.0 and jd.false_accepts([c for c in found if c["set"] == 0]) == {"cases": 0}


def test_a_section_becomes_a_case_and_a_part_is_measured_against_the_generic_line():
    p = a_set()
    case = jd.case_for(p, 0.0, 32.0, "bass", [1.0] * 16)
    assert case["bars"] == 8 and len(case["drums"]) == 32 and case["style"] and len(case["here"]) > 40
    line = jd.generic(case, 36)
    assert len(line) == 32 and all(36 <= n[0] < 48 for n in line) and [n[1] for n in line[:4]] == [0.0, 1.0, 2.0, 3.0]
    weights = np.zeros(len(jd.FEATURES)); weights[jd.FEATURES.index("alone")] = 4.0
    gaps = [(36, b + 0.6, 0.1, 100) for b in range(0, 32, 4)]
    assert jd.over_generic(line, case, weights) == 0.5 and 0.0 < jd.over_generic(gaps, case, weights) < 1.0
    assert jd.load(Path("/nonexistent/weights.json")) is None
