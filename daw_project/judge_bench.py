"""judge_bench.py: how well a judge tells a real part from a wrong one, measured on real sets.

A judge that ranks candidate parts has to be right about the one case where the answer is
known: the part the producer actually wrote. For each 8-bar window of a set and each pitched
MIDI part playing in it, the part is taken out, the rest is the context, and the judge ranks
the real part against wrong versions of it:

    transpose   the real part moved up 1, 2, 3 and 6 semitones
    shift       the real part moved a sixteenth and an eighth later
    scramble    the real rhythm with pitches drawn at random around the real ones
    foreign     a part from another set (or, with one set, from another track and place in it) moved
                to the same register; never one that is the real part again under another name
    template    generic lines in the real part's register: roots on the beat, root and fifth, a walk up the scale

Reported: how often the real part comes first and in the first three, its mean reciprocal
rank, and against each kind of wrong version how often the real part wins (0.5 = a coin).
A judge passes for use in the search when the real part is first in at least half the cases
and beats every kind at least 80% of the time; chance is 1 in 14.

    python daw_project/judge_bench.py <project dir> [<project dir> ...]

Notes only: no audio is rendered, so this measures the part of a judge that reads notes.
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit  # noqa: E402
import judge as jd  # noqa: E402
from project import Project  # noqa: E402

WINDOW_BARS = 8
MIN_NOTES = 4                 # in the part, for it to be a case
MIN_CONTEXT = 8               # pitched notes left in the window once the part is out
PER_SET = 60                  # cases taken from one set
PASS_FIRST, PASS_KIND = 0.5, 0.8
DIFFERENT = 0.3               # fit.variety from the real part, for another part to count as a different one


def read(project: Project) -> dict:
    """A set's notes by track, once: {"tracks": {id: {"name", "drums", "notes": [(pitch, beat, length, velocity)]}}, "beats_per_bar", "end"}."""
    head = project.query("project")[0]
    sig = head.get("time_sig", [4, 4])
    clips: Dict[str, list] = {}
    notes: Dict[str, list] = {}
    for r in project.records.values():
        if r["kind"] == "clip" and r.get("type") == "midi" and not r.get("mute"):
            clips.setdefault(r["track"], []).append(r)
        elif r["kind"] == "note":
            notes.setdefault(r["clip"], []).append(r)
    tracks = {}
    for t in project.query("track"):
        if t.get("mute") or t.get("sound_from"):
            continue
        found = sorted((n["pitch"], c["start"] + n["start"], n["length"], n.get("velocity", 100))
                       for c in clips.get(t["id"], []) for n in notes.get(c["id"], []) if n["start"] < c["length"])
        if found:
            tracks[t["id"]] = {"name": t.get("name", ""), "drums": fit.is_drums(project, t), "notes": found}
    end = max((at + length for t in tracks.values() for _, at, length, _ in t["notes"]), default=0.0)
    return {"tracks": tracks, "beats_per_bar": sig[0] * 4.0 / sig[1], "end": end}


def onset_weights(onsets: list, beats_per_bar: float) -> list:
    """Where in the bar the context's notes start: 16 weights, the busiest 1.0 (flat when there are none)."""
    step = beats_per_bar / fit.STEPS
    w = np.zeros(fit.STEPS)
    for at in onsets:
        w[int(round(at / step)) % fit.STEPS] += 1
    return [float(x / w.max()) for x in w] if w.max() else [1.0] * fit.STEPS


def role_of(notes: list) -> str:
    mean = sum(n[0] for n in notes) / len(notes)
    return "bass" if mean <= fit.BASS_TOP else "lead" if mean >= 72 else "any"


def wrong_versions(real: list, length: float, context: dict, others: list, rng: random.Random, beats_per_bar: float) -> Dict[str, list]:
    """The wrong versions of one real part: {kind: [notes, ...]}."""
    low = min(n[0] for n in real)
    mean = sum(n[0] for n in real) / len(real)
    made = {"transpose": [[(min(127, p + k), at, ln, v) for p, at, ln, v in real] for k in (1, 2, 3, 6)],
            "shift": [sorted((p, (at + d) % length, ln, v) for p, at, ln, v in real) for d in (beats_per_bar / 16, beats_per_bar / 8)],
            "scramble": [[(max(0, min(127, p + rng.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5]))), at, ln, v) for p, at, ln, v in real] for _ in range(2)],
            "foreign": [], "template": []}
    for notes in rng.sample(others, len(others)):
        if len(made["foreign"]) == 2:
            break
        octaves = round((mean - sum(n[0] for n in notes) / len(notes)) / 12.0)
        moved = [(max(0, min(127, p + 12 * octaves)), at % length, ln, v) for p, at, ln, v in notes]
        if fit.variety(real, moved, beats_per_bar) >= DIFFERENT:      # a doubling of the real part is not a wrong version
            made["foreign"].append(moved)
    bars = int(round(length / beats_per_bar))
    scale = context.get("scale") or list(range(12))
    def near(pc):                                           # the pitch of that class nearest the part's lowest note, not below it
        return low + (pc - low) % 12
    roots = [r if r is not None else context.get("tonic", 0) for r in (context.get("roots") or [context.get("tonic", 0)] * bars)][:bars]
    made["template"] = [
        [(near(r), b * beats_per_bar + beat, 0.75, 100) for b, r in enumerate(roots) for beat in range(int(beats_per_bar))],
        [(near(r) + (7 if beat % 2 else 0), b * beats_per_bar + beat, 0.5, 100) for b, r in enumerate(roots) for beat in range(int(beats_per_bar))],
        [(near(scale[(scale.index(r) + beat) % len(scale)] if r in scale else r), b * beats_per_bar + beat, 0.9, 100)
         for b, r in enumerate(roots) for beat in range(int(beats_per_bar))]]
    return made


def default_judge(notes: list, case: dict) -> float:
    """The hand-weighted note scores of fit.py, as the search totalled them."""
    return fit.total(fit.score_notes(notes, case["context"], case["weights"], case["role"], case["bars"], case["beats_per_bar"]))


def parts_of(project: Project) -> list:
    """Every part of a set that could stand in as a foreign one: the note lists of its pitched tracks, window by window."""
    data = read(project)
    length = WINDOW_BARS * data["beats_per_bar"]
    found = []
    for t in data["tracks"].values():
        if not t["drums"]:
            for w in range(int(math.ceil(data["end"] / length))):
                notes = [(p, at - w * length, ln, v) for p, at, ln, v in t["notes"] if w * length <= at < (w + 1) * length]
                if len(notes) >= MIN_NOTES:
                    found.append(notes)
    return found


def cases(project: Project, rng: random.Random, per_set: int = PER_SET, elsewhere: Optional[list] = None) -> List[dict]:
    """The held-out cases of one set: each {"real", "wrong": {kind: [...]}, "context", "weights", "role", "bars", "beats_per_bar"}.
    `elsewhere`: parts of other sets to draw the foreign versions from (this set's own otherwise)."""
    data = read(project)
    bpb = data["beats_per_bar"]
    length = WINDOW_BARS * bpb
    pitched = {tid: t for tid, t in data["tracks"].items() if not t["drums"]}
    def within(notes, start):
        return [(p, at - start, ln, v) for p, at, ln, v in notes if start <= at < start + length]
    windows = [w * length for w in range(int(math.ceil(data["end"] / length)))]
    pool = [(tid, start, within(t["notes"], start)) for tid, t in pitched.items() for start in windows]
    pool = [x for x in pool if len(x[2]) >= MIN_NOTES]
    at_start: Dict[float, list] = {}
    for other, at, notes in pool:
        at_start.setdefault(at, []).append((other, notes))
    written = {id(notes): jd.describe(notes, WINDOW_BARS, bpb) for _, _, notes in pool}     # each part described once
    found = []
    for tid, start, real in rng.sample(pool, len(pool)):
        if len(found) >= per_set:
            break
        # the real part's layers (other tracks playing nearly the same notes here) are hidden with it:
        # a judge must not win by finding the answer still sitting in the context
        hidden = {tid} | {other for other, notes in at_start[start] if other != tid and fit.variety(real, notes, bpb) < DIFFERENT}
        rest = [n for other, t in pitched.items() if other not in hidden for n in t["notes"]]
        here = [n for n in rest if n[1] < start + length and n[1] + n[2] > start]
        if len(here) < MIN_CONTEXT:
            continue
        context = fit.harmony_of(rest, here, start, start + length, bpb)
        onsets = [at - start for other, t in data["tracks"].items() if other not in hidden for _, at, _, _ in t["notes"] if start <= at < start + length]
        drums = [at - start for t in data["tracks"].values() if t["drums"] for _, at, _, _ in t["notes"] if start <= at < start + length]
        others = elsewhere if elsewhere else [notes for other, at, notes in pool if other not in hidden and at != start]
        peers = [written[id(notes)] for other, at, notes in pool if other not in hidden]
        found.append({"real": real, "wrong": wrong_versions(real, length, context, others, rng, bpb), "context": context,
                      "weights": onset_weights(onsets, bpb), "role": role_of(real), "bars": WINDOW_BARS, "beats_per_bar": bpb,
                      "here": [(p, at - start, ln, v) for p, at, ln, v in here], "drums": drums,
                      "style": jd.style_of(peers), "layers_hidden": len(hidden) - 1})
    return found


def run(found: List[dict], judge: Callable = default_judge) -> dict:
    """The judge's results over cases: {"cases", "first", "top3", "mrr", "wins": {kind: share}, "passes"}."""
    ranks, wins, tried = [], {}, {}
    for case in found:
        real = judge(case["real"], case)
        better = equal = 0
        for kind, versions in case["wrong"].items():
            for notes in versions:
                score = judge(notes, case)
                better += score > real + 1e-9
                equal += abs(score - real) <= 1e-9
                wins[kind] = wins.get(kind, 0.0) + (1.0 if real > score + 1e-9 else 0.5 if abs(score - real) <= 1e-9 else 0.0)
                tried[kind] = tried.get(kind, 0) + 1
        ranks.append(1 + better + 0.5 * equal)              # a tie is half a place
    if not ranks:
        return {"cases": 0, "first": 0.0, "top3": 0.0, "mrr": 0.0, "wins": {}, "passes": False}
    share = {k: round(wins[k] / tried[k], 3) for k in sorted(tried)}
    first = sum(r <= 1.0 for r in ranks) / len(ranks)
    return {"cases": len(ranks), "first": round(first, 3), "top3": round(sum(r <= 3.0 for r in ranks) / len(ranks), 3),
            "mrr": round(sum(1.0 / r for r in ranks) / len(ranks), 3), "wins": share,
            "passes": first >= PASS_FIRST and all(v >= PASS_KIND for v in share.values())}


def main(argv: list) -> int:
    rng = random.Random(0)
    projects = []
    for directory in [a for a in argv if not a.startswith("--")]:
        try:
            projects.append(Project.load(Path(directory)))
        except Exception as e:                              # a set that will not load is said, the rest go on
            print(f"skipped one set: {type(e).__name__}")
    pools = [parts_of(p) for p in projects]
    found, sets = [], 0
    for n, project in enumerate(projects):
        got = cases(project, rng, elsewhere=[part for m, pool in enumerate(pools) if m != n for part in pool])
        sets += bool(got)
        for case in got:
            case["set"] = n
        found += got
    result = run(found)
    print(f"sets with cases: {sets} of {len(projects)} | cases: {result['cases']} | chance of first: {1 / 14:.3f}")
    print(f"real part first: {result['first']:.3f} | in the first three: {result['top3']:.3f} | mean reciprocal rank: {result['mrr']:.3f}")
    print("real part beats:", "  ".join(f"{k} {v:.2f}" for k, v in result["wins"].items()))
    print("hand-weighted judge:", "passes" if result["passes"] else f"FAILS (needs first >= {PASS_FIRST} and every kind >= {PASS_KIND})")
    fitted = jd.validate(found)
    print(f"fitted judge, tested on sets left out of the fitting: first {fitted['first']:.3f} | first three {fitted['top3']:.3f} | mean reciprocal rank {fitted['mrr']:.3f}")
    print("  real part beats:", "  ".join(f"{k} {v:.2f}" for k, v in fitted["wins"].items()))
    print("  and a kind it never saw:", "  ".join(f"{k} {v:.2f}" for k, v in fitted["wins_unseen"].items()))
    print("  weights:", "  ".join(f"{k} {v:+.2f}" for k, v in sorted(fitted["weights"].items(), key=lambda kv: -abs(kv[1]))[:12]))
    print("fitted judge:", "passes" if fitted["passes"] else "FAILS")
    if "--save" in sys.argv:
        jd.WEIGHTS.write_text(json.dumps({"weights": fitted["weights"], "cases": fitted["cases"], "sets": sets,
                                          "left_out_first": fitted["first"], "left_out_wins": fitted["wins"], "unseen_kind_wins": fitted["wins_unseen"]}, indent=1) + "\n")
        print("saved", jd.WEIGHTS.name)
    return 0 if fitted["passes"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
