"""judge.py: a judge of candidate parts whose weights are fitted and tested, not chosen.

fit.py scores a part with hand-set weights. judge_bench.py showed those weights cannot tell a
part the producer wrote from a generic line. This judge reads more of the context and takes
its weights from the one place the right answer is known: real parts held out of real sets.

What it reads, for a candidate's notes in a section (a "case" from judge_bench.cases):

    fit.score_notes   the section's tones, the set's key, bar roots, the groove, register, density
    doubled           how much of the part sounds a pitch class that is sounding in the context then
    consonant         how the part's notes sit against what sounds at the same time (by interval)
    alone             how much of the part sounds over nothing pitched
    with_onsets       how many of its notes start where a pitched context note starts
    with_drums        how many start on a drum hit
    idiom (10)        how like the set's other parts it is written: notes per bar, note length and
                      its spread, pitch classes used, span, on the beat, on odd sixteenths, variety
                      of gaps, bars played in, leap size; each 1.0 at the set's median, falling away

Weights: logistic regression on (real part minus wrong version) feature differences.
validate() fits on all sets but one and tests on the one left out, for every set; and again
with one kind of wrong version never seen in fitting, so a judge that only learned to spot
the benchmark's own distractors shows up as such.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit  # noqa: E402

CONSONANCE = (1.0, 0.0, 0.35, 0.75, 0.8, 0.9, 0.1)     # by interval class 0..6: unison .. tritone
NEAR = 0.13                                             # beats: two starts this close are together
DESCRIPTORS = ("per_bar", "length", "length_spread", "classes", "span", "on_beat", "off_eighth", "gap_variety", "bars_used", "leap")
SCORES = ("with_section", "in_key", "on_roots", "on_groove", "register", "density")
FEATURES = SCORES + ("doubled", "consonant", "alone", "with_onsets", "with_drums") + tuple("like_" + d for d in DESCRIPTORS)
WEIGHTS = Path(__file__).resolve().parent / "judge_weights.json"
PASS_FIRST, PASS_KIND = 0.5, 0.8


def describe(notes: Sequence, bars: float, beats_per_bar: float = 4.0) -> np.ndarray:
    """How a part is written, as the DESCRIPTORS numbers."""
    notes = sorted(notes, key=lambda n: n[1])
    starts = np.array([n[1] for n in notes])
    lengths = np.array([max(n[2], 0.01) for n in notes])
    pitches = np.array([n[0] for n in notes])
    sixteenth = beats_per_bar / fit.STEPS
    grid = np.round(starts / sixteenth).astype(int)
    gaps = np.diff(np.unique(grid))
    if len(gaps):
        _, counts = np.unique(np.minimum(gaps, 32), return_counts=True)
        share = counts / counts.sum()
        variety = float(-(share * np.log2(share)).sum())
    else:
        variety = 0.0
    return np.array([len(notes) / bars, float(lengths.mean()), float(lengths.std() / lengths.mean()),
                     float(len(set(pitches % 12))), float(pitches.max() - pitches.min()),
                     float(np.mean(grid % 4 == 0)), float(np.mean(grid % 2 == 1)), variety,
                     len(set((starts // beats_per_bar).astype(int))) / bars,
                     float(np.abs(np.diff(pitches)).mean()) if len(notes) > 1 else 0.0])


def style(parts: Sequence, bars: float, beats_per_bar: float = 4.0) -> Optional[dict]:
    """How a set's parts are written: the median of each descriptor and its spread. None for under three parts."""
    return style_of([describe(p, bars, beats_per_bar) for p in parts])


def style_of(described: Sequence) -> Optional[dict]:
    """style() from parts already described."""
    if len(described) < 3:
        return None
    table = np.array(described)
    median = np.median(table, axis=0)
    spread = np.median(np.abs(table - median), axis=0) * 1.4826
    return {"median": median.tolist(), "spread": np.maximum(spread, 0.1 * np.abs(median) + 0.05).tolist()}


def features(notes: Sequence, case: dict) -> np.ndarray:
    """A candidate's FEATURES in a case: {"context", "weights", "role", "bars", "beats_per_bar", "here", "drums", "style"}."""
    bpb = case["beats_per_bar"]
    s = fit.score_notes(notes, case["context"], case["weights"], case["role"], case["bars"], bpb)
    out = [s.get(k, 0.5) for k in SCORES]
    here = case.get("here") or []
    if here:
        cp = np.array([n[0] for n in here]); cs = np.array([n[1] for n in here]); ce = cs + np.array([n[2] for n in here])
        table = np.array(CONSONANCE)
        total = doubled = consonant = alone = together = 0.0
        for pitch, at, length, _ in notes:
            length = max(length, 0.05)
            over = np.minimum(ce, at + length) - np.maximum(cs, at)
            on = over > 0
            total += length
            if not on.any():
                alone += length
                consonant += 0.5 * length
            else:
                gap = np.abs(cp[on] - pitch) % 12
                consonant += length * float((over[on] * table[np.minimum(gap, 12 - gap)]).sum() / over[on].sum())
                doubled += min(length, float(over[on][gap == 0].sum()))
            together += bool((np.abs(cs - at) <= NEAR).any())
        out += [doubled / total, consonant / total, alone / total, together / len(notes)]
    else:
        out += [0.0, 0.5, 1.0, 0.0]
    drums = np.array(case.get("drums") or [])
    out.append(float(np.mean([bool((np.abs(drums - at) <= NEAR).any()) for _, at, _, _ in notes])) if len(drums) else 0.0)
    if case.get("style"):
        z = np.abs(describe(notes, case["bars"], bpb) - np.array(case["style"]["median"])) / np.array(case["style"]["spread"])
        out += np.exp(-z / 2.0).tolist()
    else:
        out += [0.5] * len(DESCRIPTORS)
    return np.array(out)


def fit_weights(differences: np.ndarray, l2: float = 0.01, steps: int = 600) -> np.ndarray:
    """Weights w such that w . (real - wrong) > 0 as often as can be: logistic regression on the differences, no intercept."""
    scale = differences.std(axis=0) + 1e-9
    x = differences / scale
    w = np.zeros(x.shape[1])
    for _ in range(steps):
        p = 1.0 / (1.0 + np.exp(np.clip(x @ w, -30, 30)))           # the chance given to the wrong one
        w += 0.5 * ((x * p[:, None]).mean(axis=0) - 2 * l2 * w)
    return w / scale


def table(found: List[dict]) -> list:
    """Every case's features once: [(set, real features, [(kind, features), ...])]."""
    return [(case.get("set", 0), features(case["real"], case),
             [(kind, features(notes, case)) for kind, versions in case["wrong"].items() for notes in versions]) for case in found]


def _differences(rows: list, without: Optional[str] = None) -> np.ndarray:
    return np.array([real - f for _, real, wrong in rows for kind, f in wrong if kind != without])


def _results(scored: list) -> dict:
    """From [(real score, [(kind, score)])]: how often the real part is first, in the first three, and beats each kind."""
    ranks, wins, tried = [], {}, {}
    for real, wrong in scored:
        better = sum(s > real + 1e-9 for _, s in wrong)
        equal = sum(abs(s - real) <= 1e-9 for _, s in wrong)
        ranks.append(1 + better + 0.5 * equal)
        for kind, s in wrong:
            wins[kind] = wins.get(kind, 0.0) + (1.0 if real > s + 1e-9 else 0.5 if abs(s - real) <= 1e-9 else 0.0)
            tried[kind] = tried.get(kind, 0) + 1
    if not ranks:
        return {"cases": 0, "first": 0.0, "top3": 0.0, "mrr": 0.0, "wins": {}}
    return {"cases": len(ranks), "first": round(sum(r <= 1.0 for r in ranks) / len(ranks), 3),
            "top3": round(sum(r <= 3.0 for r in ranks) / len(ranks), 3), "mrr": round(sum(1.0 / r for r in ranks) / len(ranks), 3),
            "wins": {k: round(wins[k] / tried[k], 3) for k in sorted(tried)}}


def validate(found: List[dict]) -> dict:
    """The judge tested on sets it was not fitted on: {"cases", "first", "top3", "mrr", "wins", "wins_unseen"
    (each kind when no version of that kind was in the fitting), "passes", "weights" (fitted on everything)}."""
    rows = table(found)
    sets = sorted({s for s, _, _ in rows})
    kinds = sorted({k for _, _, wrong in rows for k, _ in wrong})
    scored, unseen = [], {k: [] for k in kinds}
    for held in sets:
        train = [r for r in rows if r[0] != held]
        test = [r for r in rows if r[0] == held]
        if not train or not test:
            continue
        w = fit_weights(_differences(train))
        scored += [(float(real @ w), [(k, float(f @ w)) for k, f in wrong]) for _, real, wrong in test]
        for kind in kinds:
            wk = fit_weights(_differences(train, without=kind))
            unseen[kind] += [(float(real @ wk), [(k, float(f @ wk)) for k, f in wrong if k == kind]) for _, real, wrong in test]
    result = _results(scored)
    result["wins_unseen"] = {k: _results(v)["wins"].get(k, 0.0) for k, v in unseen.items()}
    result["passes"] = bool(result["cases"]) and result["first"] >= PASS_FIRST and all(v >= PASS_KIND for v in result["wins"].values())
    result["weights"] = dict(zip(FEATURES, (round(float(v), 4) for v in fit_weights(_differences(rows))))) if rows else {}
    return result


def case_for(project, start: float, end: float, role: str, groove: Sequence[float], beats_per_bar: float = 4.0) -> dict:
    """The case a candidate for a section of a set is judged in: what sounds there, where the drums
    hit, and how the set's own parts are written over stretches of the same length."""
    length = end - start
    bars = length / beats_per_bar
    drums, parts = [], []
    for track in project.query("track"):
        if track.get("mute") or track.get("sound_from"):
            continue
        notes = sorted((n["pitch"], c["start"] + n["start"], n["length"], n.get("velocity", 100))
                       for c in project.query("clip", track=track["id"], type="midi") if not c.get("mute")
                       for n in project.query("note", clip=c["id"]))
        if fit.is_drums(project, track):
            drums += [at - start for _, at, _, _ in notes if start <= at < end]
            continue
        windows: Dict[int, list] = {}
        for pitch, at, ln, v in notes:
            windows.setdefault(int(at // length), []).append((pitch, at % length, ln, v))
        parts += [w for w in windows.values() if len(w) >= 4]
    here = [(p, at - start, ln, v) for p, at, ln, v in fit.notes_in(project, start, end)]
    return {"context": fit.harmony(project, start, end, beats_per_bar), "weights": list(groove), "role": role, "bars": bars,
            "beats_per_bar": beats_per_bar, "here": here, "drums": drums, "style": style(parts, bars, beats_per_bar)}


def generic(case: dict, low: int) -> list:
    """The line anyone would write without listening: the bar's root on every beat, from `low` up. What a judged part is measured against."""
    bpb = case["beats_per_bar"]
    tonic = case["context"].get("tonic", 0)
    roots = [r if r is not None else tonic for r in case["context"].get("roots") or []] or [tonic] * int(math.ceil(case["bars"]))
    return [(low + (r - low) % 12, b * bpb + beat, 0.75, 100) for b, r in enumerate(roots) for beat in range(int(bpb))]


def over_generic(notes: Sequence, case: dict, weights: np.ndarray) -> float:
    """The chance (0..1) the judge gives that these notes, not the generic line in the same register, are the part
    that belongs: 0.5 is "no better than what anyone would write without listening"."""
    gap = score(notes, case, weights) - score(generic(case, min(n[0] for n in notes)), case, weights)
    return round(1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, gap)))), 4)


def false_accepts(found: List[dict], admit: float = 0.6) -> dict:
    """How often the judge lets a wrong line through, at the bar that lets `admit` of real parts through.
    A line's margin is its score less the generic line's in the same case (what over_generic turns into a
    chance), with weights fitted on the other sets. Returns {"bar" (as a chance), "real_admitted",
    "wrong_admitted": {kind: share}, "all_wrong_admitted", "cases"}."""
    rows = []
    for case in found:
        low = min(n[0] for n in case["real"])
        rows.append((case.get("set", 0), features(case["real"], case), features(generic(case, low), case),
                     [(kind, features(notes, case), features(generic(case, min(n[0] for n in notes)), case))
                      for kind, versions in case["wrong"].items() for notes in versions]))
    real, wrong = [], []
    for held in sorted({r[0] for r in rows}):
        train = [(s, f, [(k, wf) for k, wf, _ in w]) for s, f, _, w in rows if s != held]
        if not train:
            continue
        weights = fit_weights(_differences(train))
        for s, f, g, w in rows:
            if s == held:
                real.append(float((f - g) @ weights))
                wrong += [(kind, float((wf - wg) @ weights)) for kind, wf, wg in w]
    if not real:
        return {"cases": 0}
    bar = float(np.quantile(real, 1.0 - admit))
    kinds = sorted({k for k, _ in wrong})
    return {"cases": len(real), "bar": round(1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, bar)))), 3),
            "real_admitted": round(float(np.mean([m >= bar for m in real])), 3),
            "wrong_admitted": {k: round(float(np.mean([m >= bar for kk, m in wrong if kk == k])), 3) for k in kinds},
            "all_wrong_admitted": round(float(np.mean([m >= bar for _, m in wrong])), 3)}


def load(path: Path = WEIGHTS) -> Optional[np.ndarray]:
    """The fitted weights in FEATURES order, or None when none have been fitted."""
    if not path.exists():
        return None
    saved = json.loads(path.read_text())["weights"]
    return np.array([saved.get(name, 0.0) for name in FEATURES])


def bar(path: Path = WEIGHTS) -> float:
    """The chance over the generic line a part must reach to be offered: the bar that admitted 60% of real
    parts on sets left out (false_accepts), or 0.5 where none has been measured."""
    return float(json.loads(path.read_text()).get("bar", 0.5)) if path.exists() else 0.5


def score(notes: Sequence, case: dict, weights: np.ndarray) -> float:
    """One number for a candidate in a case; higher fits better. Only differences within a case mean anything."""
    return float(features(notes, case) @ weights)
