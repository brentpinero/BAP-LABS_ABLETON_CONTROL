"""palette.py: the producer's own sounds, each heard on the same phrase, and ranked against a song's palette.

A candidate part needs a sound that belongs in the song. Guessing one from a preset's name or its
parameters does not work (docs/research); hearing it does. So every sound a set uses (a pitched
track's device chain) plays one fixed phrase in the sandbox, at the pitch that track is played at,
and is described by measured numbers. A song's palette is the sounds it already uses.

    sounds()      the pitched, playable sounds of a project: [{"track", "sound", "pitch"}]
    probe()       one sound on the phrase, rendered alone (kept by ears.Stems under its fingerprint)
    describe()    audio -> a vector: where its energy sits, how bright, how fast it speaks, how long
                  it holds, how wide, how much it moves, how noisy
    build()       an index over project folders: one entry per sound
    rank()        candidates ordered by closeness to a palette (the nearest of its sounds)
    hidden()      the test: a set's own sound among others' sounds, ranked against the rest of its set

The index is built from the producer's sets and stays out of the repository.
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))   # bands.py: the band scheme
import fit  # noqa: E402
import render as rd  # noqa: E402
from project import Project  # noqa: E402

PHRASE = ((0.0, 0.25), (1.0, 0.25), (2.0, 0.5), (4.0, 3.0))     # (start beat, length): three hits, one held note
BEATS = 8.0
FRAME, HOP = 2048, 512
DIMS = ("sub", "low", "low_mid", "mid", "hi_mid", "presence", "air", "bright", "attack", "hold", "wide", "moves", "noisy")
PASS_TOP5 = 0.4                                                # the real sound in the first 5 of 50


def sounds(project: Project) -> List[dict]:
    """The pitched tracks with notes and a device that plays, one entry per different sound."""
    found: Dict[str, dict] = {}
    for track in project.query("track"):
        if track.get("sound_from") or fit.is_drums(project, track):
            continue
        if not any("plugin" in d and rd.playable(d) for d in project.query("device", track=track["id"])):
            continue
        pitches = [n["pitch"] for c in project.query("clip", track=track["id"], type="midi") for n in project.query("note", clip=c["id"])]
        if pitches:
            found.setdefault(fit._sound(project, track), {"track": track["id"], "sound": fit._sound(project, track), "pitch": int(np.median(pitches))})
    return list(found.values())


def probe(project: Project, directory: str | Path, track: str, pitch: int) -> np.ndarray:
    """The sound of `track` on the phrase at `pitch`, alone, from beat 0 of a fork (the project is not changed)."""
    import ears
    import search
    fork = Project.loads(project.dumps())
    with fork.transaction("palette", "the phrase"):
        new = search.write_part(fork, {"name": "probe", "notes": [(pitch, at, length, 100) for at, length in PHRASE], "sound": {"like": track}}, 0.0, BEATS)
    return ears.Stems(fork, directory, 0.0, BEATS).one(new)


def describe(audio: np.ndarray, rate: int, tempo: float) -> Optional[np.ndarray]:
    """The phrase as numbers (DIMS), or None for silence."""
    import bands as _bands
    mono = audio.mean(axis=1).astype(np.float64) if audio.ndim == 2 else audio.astype(np.float64)
    if audio.ndim == 2 and float(np.mean(mono ** 2)) < 0.01 * float(np.mean(audio[:, 0].astype(np.float64) ** 2)):
        mono = audio[:, 0].astype(np.float64)                     # the two sides cancel: one side is the sound
    if len(mono) < FRAME or float(np.sqrt(np.mean(mono ** 2))) < 1e-5:
        return None
    energy = np.sqrt(np.maximum(np.asarray(_bands.band_energies(audio, rate), dtype=np.float64), 0.0))
    window = np.hanning(FRAME)
    frames = np.stack([mono[i:i + FRAME] * window for i in range(0, len(mono) - FRAME, HOP)])
    spectrum = np.abs(np.fft.rfft(frames, axis=1)) + 1e-12
    hz = np.fft.rfftfreq(FRAME, 1.0 / rate)
    power = spectrum ** 2
    loud = power.sum(axis=1)
    centroid = (power * hz).sum(axis=1) / loud
    heard = loud > loud.max() * 1e-4
    bright = math.log2(max(20.0, float(np.average(centroid[heard], weights=loud[heard]))))
    flat = float(np.mean(np.exp(np.mean(np.log(spectrum[heard]), axis=1)) / np.mean(spectrum[heard], axis=1)))
    beat = int(round(60.0 / tempo * rate))
    held = mono[4 * beat:7 * beat]                                # the held note
    envelope = np.sqrt(np.convolve(held ** 2, np.ones(480) / 480.0, mode="same")) if len(held) > 480 else np.zeros(1)
    peak = float(envelope.max())
    attack = math.log10(max(1.0, 1000.0 * int(np.argmax(envelope >= 0.9 * peak)) / rate)) if peak > 1e-6 else 0.0
    late = float(np.mean(envelope[int(len(envelope) * 0.6):int(len(envelope) * 0.9)])) if peak > 1e-6 else 0.0
    hold = max(-60.0, 20.0 * math.log10(max(late, 1e-9) / peak)) / 60.0 if peak > 1e-6 else -1.0
    first, last = int(4 * beat / HOP), min(len(centroid), int(7 * beat / HOP))
    during = np.log2(np.maximum(centroid[first:last][heard[first:last]], 20.0))
    moves = float(np.std(during)) if len(during) > 2 else 0.0
    if audio.ndim == 2 and audio.shape[1] == 2:
        mid, side = float(np.mean(((audio[:, 0] + audio[:, 1]) / 2) ** 2)), float(np.mean(((audio[:, 0] - audio[:, 1]) / 2) ** 2))
        wide = side / (mid + side) if mid + side > 0 else 0.0
    else:
        wide = 0.0
    return np.array([*energy, bright, attack, hold, wide, moves, flat], dtype=np.float64)


def build(directories: Sequence[str | Path], log=lambda *a: None) -> List[dict]:
    """One entry per sound of every project folder: {"set", "track", "sound", "pitch", "vector"}. Sounds that
    will not render or stay silent are left out and counted in the log."""
    index = []
    for number, directory in enumerate(directories):
        directory = Path(directory).resolve()
        try:
            project = Project.load(directory)
            tempo, rate = float(project.get("project")["tempo"]), project.get("project").get("sample_rate", 48000)
            mine = sounds(project)
        except Exception as e:  # noqa: BLE001  (a set that cannot be read is said, the rest are indexed)
            log(f"set {number}: not read ({type(e).__name__})")
            continue
        kept = 0
        for entry in mine:
            try:
                vector = describe(probe(project, directory, entry["track"], entry["pitch"]), rate, tempo)
            except Exception:  # noqa: BLE001
                vector = None
            if vector is not None:
                index.append({"set": number, **entry, "vector": vector})
                kept += 1
        log(f"set {number}: {kept} of {len(mine)} sounds heard")
    return index


def _scaled(index: List[dict]) -> np.ndarray:
    """The vectors with each number on a common scale (its spread over the index)."""
    vectors = np.stack([e["vector"] for e in index])
    middle = np.median(vectors, axis=0)
    spread = np.median(np.abs(vectors - middle), axis=0) * 1.4826
    return (vectors - middle) / np.where(spread > 1e-9, spread, 1.0)


def rank(palette: np.ndarray, candidates: np.ndarray, nearest: int = 1) -> List[int]:
    """Candidate rows ordered by closeness to the palette: the mean distance to its `nearest` closest sounds."""
    distance = np.sqrt(((candidates[:, None, :] - palette[None, :, :]) ** 2).sum(axis=2))
    score = np.sort(distance, axis=1)[:, :max(1, min(nearest, palette.shape[0]))].mean(axis=1)
    return [int(i) for i in np.argsort(score, kind="stable")]


def hidden(index: List[dict], among: int = 50, seed: int = 0, nearest: int = 1, least: int = 3) -> dict:
    """The test: each sound of a set with `least` or more others is hidden among sounds of other sets (`among` in
    all, or as many as there are) and ranked against the rest of its own set.
    Returns {"cases", "among", "top1", "top5", "chance_top5", "median_rank", "passes"}."""
    rng, scaled = random.Random(seed), _scaled(index)
    ranks, sizes = [], []
    for i, entry in enumerate(index):
        own = [j for j, e in enumerate(index) if e["set"] == entry["set"] and j != i and e["sound"] != entry["sound"]]
        others = [j for j, e in enumerate(index) if e["set"] != entry["set"] and e["sound"] != entry["sound"]]
        if len(own) < least or len(others) < 4:
            continue
        drawn = rng.sample(others, min(among - 1, len(others)))
        order = rank(scaled[own], scaled[[i] + drawn], nearest)
        ranks.append(order.index(0) + 1)
        sizes.append(len(drawn) + 1)
    if not ranks:
        return {"cases": 0}
    top5 = float(np.mean([r <= 5 for r in ranks]))
    return {"cases": len(ranks), "among": int(np.median(sizes)), "top1": round(float(np.mean([r == 1 for r in ranks])), 3), "top5": round(top5, 3),
            "chance_top5": round(float(np.mean([min(1.0, 5.0 / s) for s in sizes])), 3), "median_rank": float(np.median(ranks)), "passes": top5 >= PASS_TOP5}
