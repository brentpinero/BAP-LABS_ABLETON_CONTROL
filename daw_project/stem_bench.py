"""stem_bench.py: how well an audio judge tells a stem that belongs in a mix from one that does not.

judge_bench.py's test, on sound: for windows of a song and each track's rendered stem in them,
the stem is taken out, the other tracks' stems summed are the context, and a judge ranks the
real stem against wrong versions of it at the same loudness:

    transpose   the stem pitch-shifted by +1, -1, +2 and +6 semitones
    shift       the stem a sixteenth and an eighth later
    foreign     another track's stem from another window

Judges here read the signal only (22.05 kHz mono), each returning higher for a better fit:

    smooth      minus the sensory roughness between the stem's partials and the context's
                (Plomp and Levelt's curve as fitted by Sethares; validated on house-music mixes
                by Gebhardt, Davies and Seeber 2016)
    in_tune     how alike the stem's and the context's pitch-class energy are, frame by frame
    in_time     how alike their onset envelopes are

    python daw_project/stem_bench.py <project dir> <stems dir> [--cases N]

Stems are files named <track id>_baseline.wav of equal length; groups are left out (their
stems hold their children's).
"""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List

import librosa
import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit  # noqa: E402
from project import Project  # noqa: E402

RATE = 22050
WINDOW_BARS = 8
QUIET = 1e-3                  # RMS under this in a window: the track is not playing there
FRAME, HOP, PEAKS = 4096, 2048, 10


def partials(audio: np.ndarray) -> list:
    """The strongest partials of each frame: [(frequencies, amplitudes)], amplitudes relative to the clip's loudest."""
    spec = np.abs(librosa.stft(audio, n_fft=FRAME, hop_length=HOP))
    freqs = librosa.fft_frequencies(sr=RATE, n_fft=FRAME)
    top = spec.max() + 1e-12
    found = []
    for frame in spec.T:
        peak = np.flatnonzero((frame[1:-1] > frame[:-2]) & (frame[1:-1] >= frame[2:]) & (frame[1:-1] > 0.01 * top)) + 1
        peak = peak[np.argsort(-frame[peak])[:PEAKS]]
        found.append((freqs[peak], frame[peak] / top))
    return found


def roughness(a: list, b: list) -> float:
    """Sensory roughness between two sounds' partials, frame by frame: 0 where they never beat against each other.
    Each pair of partials (one from each) adds the Plomp-Levelt curve at their distance, weighted by the quieter one."""
    total = weight = 0.0
    for (fa, aa), (fb, ab) in zip(a, b):
        if not len(fa) or not len(fb):
            continue
        low = np.minimum(fa[:, None], fb[None, :])
        gap = np.abs(fa[:, None] - fb[None, :]) * 0.24 / (0.021 * low + 19.0)
        amp = np.minimum(aa[:, None], ab[None, :])
        total += float((amp * (np.exp(-3.5 * gap) - np.exp(-5.75 * gap))).sum())
        weight += float(amp.sum())
    return total / weight if weight else 0.0


def heard(audio: np.ndarray) -> dict:
    """What the judges read from a clip, computed once: partials, pitch-class energy, onset envelope."""
    return {"partials": partials(audio),
            "chroma": librosa.feature.chroma_cqt(y=audio, sr=RATE, hop_length=HOP, fmin=librosa.note_to_hz("C1"), n_octaves=7),
            "onsets": librosa.onset.onset_strength(y=audio, sr=RATE, hop_length=512)}


def smooth(stem: dict, context: dict) -> float:
    return -roughness(stem["partials"], context["partials"])


def in_tune(stem: dict, context: dict) -> float:
    a, b = stem["chroma"], context["chroma"]
    n = min(a.shape[1], b.shape[1])
    loud = a[:, :n].sum(axis=0)
    alike = (a[:, :n] * b[:, :n]).sum(axis=0) / (np.linalg.norm(a[:, :n], axis=0) * np.linalg.norm(b[:, :n], axis=0) + 1e-9)
    return float((alike * loud).sum() / (loud.sum() + 1e-9))


def in_time(stem: dict, context: dict) -> float:
    a, b = stem["onsets"], context["onsets"]
    n = min(len(a), len(b))
    if a[:n].std() < 1e-9 or b[:n].std() < 1e-9:
        return 0.0
    return float(np.corrcoef(a[:n], b[:n])[0, 1])


JUDGES: Dict[str, Callable] = {"smooth": smooth, "in_tune": in_tune, "in_time": in_time}


def at_level(audio: np.ndarray, rms: float) -> np.ndarray:
    return audio * (rms / (np.sqrt((audio ** 2).mean()) + 1e-12))


def wrong_versions(stem: np.ndarray, others: list, sixteenth_s: float, rng: random.Random) -> Dict[str, list]:
    rms = float(np.sqrt((stem ** 2).mean()))
    made = {"transpose": [at_level(librosa.effects.pitch_shift(stem, sr=RATE, n_steps=k), rms) for k in (1, -1, 2, 6)],
            "shift": [np.roll(stem, int(round(k * sixteenth_s * RATE))) for k in (1, 2)],
            "foreign": [at_level(o, rms) for o in rng.sample(others, min(2, len(others)))]}
    return made


def load(project: Project, stems: Path) -> dict:
    """The song's leaf-track stems at RATE mono: {"stems": {track id: audio}, "drums": {ids}, "window": samples, "sixteenth_s"}."""
    head = project.query("project")[0]
    tracks = project.query("track")
    groups = {t.get("group") for t in tracks if t.get("group")}
    found, drums = {}, set()
    for t in tracks:
        path = stems / f"{t['id']}_baseline.wav"
        if t["id"] in groups or t.get("sound_from") or not path.exists():
            continue
        audio, rate = sf.read(str(path), dtype="float32", always_2d=True)
        found[t["id"]] = librosa.resample(audio.mean(axis=1), orig_sr=rate, target_sr=RATE)
        if fit.is_drums(project, t):
            drums.add(t["id"])
    beat_s = 60.0 / float(head["tempo"])
    sig = head.get("time_sig", [4, 4])
    return {"stems": found, "drums": drums, "window": int(WINDOW_BARS * sig[0] * 4.0 / sig[1] * beat_s * RATE), "sixteenth_s": beat_s / 4.0}


def cases(song: dict, rng: random.Random, limit: int = 120) -> List[dict]:
    """Held-out cases: each {"track", "drums", "real": heard, "wrong": {kind: [heard]}, "context": heard}."""
    stems, window = song["stems"], song["window"]
    n = min(len(a) for a in stems.values())
    spans = [(s, s + window) for s in range(0, n - window + 1, window)]
    playing = [(tid, span) for tid, audio in stems.items() for span in spans if np.sqrt((audio[span[0]:span[1]] ** 2).mean()) > QUIET]
    found = []
    for tid, (s, e) in rng.sample(playing, min(limit, len(playing))):
        context = sum(audio[s:e] for other, audio in stems.items() if other != tid)
        if np.sqrt((context ** 2).mean()) < QUIET:
            continue
        others = [stems[o][a:b] for o, (a, b) in playing if o != tid and a != s]
        wrong = wrong_versions(stems[tid][s:e], others, song["sixteenth_s"], rng)
        found.append({"track": tid, "drums": tid in song["drums"], "real": heard(stems[tid][s:e]), "context": heard(context),
                      "wrong": {kind: [heard(v) for v in versions] for kind, versions in wrong.items()}})
    return found


def run(found: List[dict], judge: Callable) -> dict:
    """{"cases", "first", "mrr", "wins": {kind: share}}, ties counted as half."""
    ranks, wins, tried = [], {}, {}
    for case in found:
        real = judge(case["real"], case["context"])
        better = equal = 0
        for kind, versions in case["wrong"].items():
            for v in versions:
                s = judge(v, case["context"])
                better += s > real + 1e-12
                equal += abs(s - real) <= 1e-12
                wins[kind] = wins.get(kind, 0.0) + (1.0 if real > s + 1e-12 else 0.5 if abs(s - real) <= 1e-12 else 0.0)
                tried[kind] = tried.get(kind, 0) + 1
        ranks.append(1 + better + 0.5 * equal)
    if not ranks:
        return {"cases": 0, "first": 0.0, "mrr": 0.0, "wins": {}}
    return {"cases": len(ranks), "first": round(sum(r <= 1.0 for r in ranks) / len(ranks), 3),
            "mrr": round(sum(1.0 / r for r in ranks) / len(ranks), 3), "wins": {k: round(wins[k] / tried[k], 3) for k in sorted(tried)}}


def main(argv: list) -> int:
    limit = int(argv[argv.index("--cases") + 1]) if "--cases" in argv else 120
    print(f"[{time.strftime('%H:%M:%S')}] reading stems", flush=True)
    song = load(Project.load(Path(argv[0])), Path(argv[1]))
    print(f"[{time.strftime('%H:%M:%S')}] {len(song['stems'])} leaf stems ({len(song['drums'])} drums); building cases", flush=True)
    found = cases(song, random.Random(0), limit)
    print(f"[{time.strftime('%H:%M:%S')}] cases: {len(found)} | chance of first: {1 / 9:.3f}", flush=True)
    for name, some in (("all", found), ("pitched", [c for c in found if not c["drums"]]), ("drums", [c for c in found if c["drums"]])):
        for judge_name, judge in JUDGES.items():
            r = run(some, judge)
            print(f"  {name:8s} {judge_name:8s} cases {r['cases']:3d} first {r['first']:.3f} mrr {r['mrr']:.3f} | " + "  ".join(f"{k} {v:.2f}" for k, v in r["wins"].items()), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
