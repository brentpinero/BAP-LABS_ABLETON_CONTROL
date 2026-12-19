"""
search.py — try many candidate parts for a section of the set, and rank them.

A candidate is a part that is not in the set yet: notes, plus the sound that plays them. The
section's context (the set as it is, between two beats) is rendered once and kept; each
candidate is then written into a private copy of the project and only its own track is rendered,
several at a time in separate engine processes. Each is scored against the set (fit.py), the
best few are picked so that they differ from each other, and `settled` says when trying more
has stopped changing the answer.

    search = Search(project, directory, start_beat, end_beat)
    results = search.run([{"name": "a", "notes": [(36, 0, 0.5, 100), ...], "sound": {"like": track_id}, "role": "bass"}, ...])
    best = pick(results, keep=3)

A candidate's sound is {"like": a track of the set} (a copy of that track's devices) or
{"devices": [device fields]} (plugin, params, state as a project device holds them).
Nothing here changes the project it is given.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional, Sequence

import numpy as np
import soundfile as sf

import fit
import judge as jd
import render as rd
from project import Project, ProjectError

DEVICE_FIELDS = ("plugin", "params", "state", "enabled", "sidechain")
TARGET_UNDER_MIX = -8.0           # LU under the context a new part is offered at
VARIETY_WEIGHT = 0.25             # how much being different from the options already picked counts
MAX_CANDIDATES, MAX_NOTES = 64, 4000   # what one call may ask for
MAX_SECTION_BEATS = 256.0              # 64 bars of 4/4
KEPT_CONTEXTS = 4                      # rendered sections kept on disk


class Search:
    def __init__(self, project: Project, directory: str | Path, start: float, end: float, workers: int = 4,
                 preroll: float = 4.0):
        """`start`, `end`: the section in beats. `preroll`: beats rendered before it and thrown
        away, so that what rings into the section (tails, compressors already working) is there."""
        if not 0 < end - start <= MAX_SECTION_BEATS:
            raise ProjectError(f"a section ends after it starts and is at most {MAX_SECTION_BEATS} beats long")
        self.project, self.directory = project, Path(directory).resolve()
        self.start, self.end, self.workers = float(start), float(end), workers
        head = project.get("project")
        self.tempo, self.rate = head["tempo"], head.get("sample_rate", 48000)
        sig = head.get("time_sig", [4, 4])
        if not (isinstance(sig, (list, tuple)) and len(sig) == 2 and all(isinstance(v, int) and 1 <= v <= 64 for v in sig)):
            raise ProjectError(f"cannot read bars from the time signature {sig!r}")
        if not (isinstance(self.tempo, (int, float)) and 20 <= self.tempo <= 999):
            raise ProjectError(f"cannot read time from the tempo {self.tempo!r}")
        self.beats_per_bar = sig[0] * 4.0 / sig[1]
        self.preroll = min(float(preroll), self.start)
        self.text = project.dumps()
        self.work = self.directory / "renders" / "search"
        self._context: Optional[dict] = None
        self._cases: dict = {}             # the judge's case for this section, by role
        self.left_out: set = set()         # devices the plugin host could not load: rendered without, and said so
        self.timings = {"context_s": 0.0, "candidates": 0, "candidates_s": 0.0}

    def _seconds(self, beats: float) -> float:
        return beats * 60.0 / self.tempo

    def _render(self, project: Project, name: str, solo: Optional[str] = None) -> np.ndarray:
        """The section of `project` (one track alone with `solo`), without the pre-roll."""
        out = self.work / f"{name}.wav"
        result = rd.render_project(project, self.directory, out, self._seconds(self.end - self.start + self.preroll),
                                   solo=solo, start=self._seconds(self.start - self.preroll), tolerate=True)
        if not result["ok"]:
            raise ProjectError(f"could not render {name}: {result['error'][-300:]}")
        self.left_out.update(result.get("left_out", []))
        length = int(round(self._seconds(self.end - self.start) * self.rate))
        if result["silent"]:
            return np.zeros((length, 2), dtype="float32")
        audio = sf.read(out, dtype="float32", always_2d=True)[0]
        return audio[int(round(self._seconds(self.preroll) * self.rate)):][:length]

    def context(self) -> dict:
        """The section as the set has it, rendered once: {"audio", "harmony", "groove"}."""
        if self._context is None:
            began = time.time()
            key = hashlib.sha256(f"{self.text}|{self.start}|{self.end}|{self.preroll}".encode()).hexdigest()[:16]
            cached, note = self.work / f"context_{key}.npy", self.work / f"context_{key}.json"
            if cached.exists() and note.exists():
                audio = np.load(cached)
                self.left_out.update(json.loads(note.read_text())["left_out"])
            else:
                audio = self._render(self.project, f"context_{key}")
                np.save(cached, audio)
                note.write_text(json.dumps({"left_out": sorted(self.left_out)}))
                for old in sorted(self.work.glob("context_*.npy"), key=lambda f: f.stat().st_mtime)[:-KEPT_CONTEXTS]:
                    for file in self.work.glob(old.stem + ".*"):
                        file.unlink(missing_ok=True)
            self._context = {"audio": audio, "left_out": sorted(self.left_out), "harmony": fit.harmony(self.project, self.start, self.end, self.beats_per_bar),
                             "groove": fit.groove(audio, self.rate, self.tempo, self.beats_per_bar)}
            self.timings["context_s"] = round(time.time() - began, 2)
        return self._context

    def score(self, candidate: dict, index: int = 0) -> dict:
        """One candidate, rendered alone and scored against the context."""
        context = self.context()
        notes = [tuple(n) for n in candidate["notes"]]
        role = candidate.get("role", "any")
        scores = fit.score_notes(notes, context["harmony"], context["groove"], role,
                                 (self.end - self.start) / self.beats_per_bar, self.beats_per_bar)
        result = {"name": candidate.get("name", f"candidate {index}"), "candidate": candidate}
        weights = jd.load()
        if weights is not None and notes:                   # the fitted judge, where its weights are there (judge_bench.py --save)
            if role not in self._cases:
                self._cases[role] = jd.case_for(self.project, self.start, self.end, role, context["groove"], self.beats_per_bar)
            scores["judged"] = jd.over_generic(notes, self._cases[role], weights)
        try:
            fork = Project.loads(self.text)
            with fork.transaction("search", result["name"]):
                track = write_part(fork, candidate, self.start, self.end)
            audio = self._render(fork, f"candidate_{index:04d}", solo=track)
            heard = fit.score_audio(audio, context["audio"], self.rate)
            scores.update(heard)
            if heard.get("lu_under_mix") is not None:      # the fader that would put it at the level a part is offered at
                result["suggested_volume_db"] = round(fork.get(track).get("volume_db", 0.0) + TARGET_UNDER_MIX - heard["lu_under_mix"], 1)
        except Exception as e:  # noqa: BLE001  (one bad candidate is a result, never the end of the search)
            result["error"] = f"{type(e).__name__}: {e}"[:300]
        result.update(scores=scores, total=0.0 if "error" in result or scores.get("silent") else scores.get("judged", fit.total(scores)))
        return result

    def run(self, candidates: Sequence[dict]) -> List[dict]:
        """Every candidate scored, several at a time; in the order given."""
        self.context()
        began = time.time()
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            results = list(pool.map(lambda pair: self.score(pair[1], pair[0]), enumerate(candidates)))
        self.timings["candidates"] += len(candidates)
        self.timings["candidates_s"] = round(self.timings["candidates_s"] + time.time() - began, 2)
        return results

    def per_minute(self) -> float:
        return round(60.0 * self.timings["candidates"] / self.timings["candidates_s"], 1) if self.timings["candidates_s"] else 0.0


def checked(candidates: Sequence, length: float) -> List[dict]:
    """The candidates as plain, bounded data (they come from a script): raises ProjectError otherwise."""
    if not isinstance(candidates, (list, tuple)) or not 0 < len(candidates) <= MAX_CANDIDATES:
        raise ProjectError(f"between 1 and {MAX_CANDIDATES} candidates at a time")
    clean = []
    for i, c in enumerate(candidates):
        if not isinstance(c, dict) or not isinstance(c.get("notes"), (list, tuple)) or len(c["notes"]) > MAX_NOTES:
            raise ProjectError(f"candidate {i}: a dict with \"notes\" (at most {MAX_NOTES}) and \"sound\"")
        notes = []
        for n in c["notes"]:
            if not (isinstance(n, (list, tuple)) and len(n) == 4 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in n)):
                raise ProjectError(f"candidate {i}: a note is (pitch, start, length, velocity)")
            pitch, start, span, velocity = n
            if not (0 <= pitch <= 127 and 0 <= start < length and span > 0):
                raise ProjectError(f"candidate {i}: note {list(n)} is outside the section or the MIDI range")
            notes.append((int(pitch), float(start), float(span), float(velocity)))
        sound = c.get("sound")
        if isinstance(sound, dict) and isinstance(sound.get("devices"), list) and "like" not in sound:
            if not all(isinstance(d, dict) and isinstance(d.get("plugin"), dict) for d in sound["devices"]):
                raise ProjectError(f"candidate {i}: each device is a dict with a \"plugin\" dict")
        if not isinstance(sound, dict) or not (isinstance(sound.get("like"), str) or isinstance(sound.get("devices"), list)):
            raise ProjectError(f"candidate {i}: \"sound\" is {{\"like\": track}} or {{\"devices\": [...]}}")
        replaces = c.get("replaces", [])
        if not (isinstance(replaces, (list, tuple)) and len(replaces) <= 8 and all(isinstance(t, str) for t in replaces)):
            raise ProjectError(f"candidate {i}: \"replaces\" is a list of up to 8 track ids")
        clean.append({"name": str(c.get("name", f"candidate {i}"))[:80], "role": c.get("role", "any") if c.get("role") in fit.ROLES else "any",
                      "notes": notes, "sound": sound, **({"replaces": list(replaces)} if replaces else {}),
                      **({"volume_db": float(c["volume_db"])} if isinstance(c.get("volume_db"), (int, float)) else {})})
    return clean


def write_part(project: Project, candidate: dict, start: float, end: float) -> str:
    """Writes a candidate into `project` (inside a transaction the caller holds) as a new track
    with its sound and one clip from `start` to `end`; returns the track's id."""
    sound = candidate.get("sound", {})
    if "like" in sound:
        source = project.records.get(sound["like"], {})
        if source.get("kind") != "track":
            raise ProjectError(f"{candidate.get('name')!r}: no track {sound['like']!r} to take a sound from")
        devices = [{k: d[k] for k in DEVICE_FIELDS if k in d} for d in project.query("device", track=sound["like"])]
        volume = source.get("volume_db", 0.0)
    else:
        devices, volume = [{k: d[k] for k in DEVICE_FIELDS if k in d} for d in sound.get("devices", []) if isinstance(d, dict)], 0.0
    if not any("plugin" in d and rd.playable(d) for d in devices):
        raise ProjectError(f"{candidate.get('name')!r}: its sound holds no device that plays")
    borrowed = {"sound_from": sound["like"]} if "like" in sound else {}       # where recs.py finds the sound in the Live set
    if candidate.get("replaces"):                                             # the tracks this part is offered instead of
        missing = [t for t in candidate["replaces"] if project.records.get(t, {}).get("kind") != "track"]
        if missing:
            raise ProjectError(f"{candidate.get('name')!r}: no track {missing[0]!r} to replace")
        borrowed["replaces"] = list(candidate["replaces"])
    track = project.add("track", name=candidate.get("name", "candidate"), volume_db=candidate.get("volume_db", volume), pan=0.0, mute=False, **borrowed)
    for order, device in enumerate(devices):
        project.add("device", track=track, order=float(order), **device)
    clip = project.add("clip", track=track, start=start, length=end - start, type="midi")
    for pitch, at, length, velocity in candidate["notes"]:  # checked() has bounded them
        project.add("note", clip=clip, pitch=int(pitch), start=float(at), length=float(min(length, end - start - at)),
                    velocity=max(1, min(127, int(round(velocity)))))
    return track


def pick(results: Sequence[dict], keep: int = 3, variety_weight: float = VARIETY_WEIGHT) -> List[dict]:
    """The options to offer: the best first, then each time the one that is both good and unlike
    those already picked (its total, less what it shares with the nearest pick)."""
    pool = [r for r in results if "error" not in r and r["total"] > 0]
    picked: List[dict] = []
    while pool and len(picked) < keep:
        def worth(r):
            if not picked:
                return r["total"]
            nearest = min(fit.variety(r["candidate"]["notes"], p["candidate"]["notes"]) for p in picked)
            return r["total"] - variety_weight * (1.0 - nearest)
        best = max(pool, key=worth)
        picked.append(best)
        pool.remove(best)
    return picked


def settled(results: Sequence[dict], keep: int = 3, patience: int = 10, margin: float = 0.02) -> dict:
    """Whether trying more candidates has stopped changing the answer: the `keep` best have been
    the same since at least `patience` candidates ago, and the last of them leads the next one
    by `margin`. `results` in the order tried. A first version, to be set from what is kept."""
    def top(some):
        return [r["name"] for r in sorted((r for r in some if "error" not in r), key=lambda r: -r["total"])[:keep]]

    now = top(results)
    stable = 0
    while stable < len(results) and top(results[:len(results) - stable - 1]) == now:
        stable += 1
    ranked = sorted((r["total"] for r in results if "error" not in r), reverse=True)
    lead = ranked[keep - 1] - ranked[keep] if len(ranked) > keep else 0.0
    return {"settled": len(now) == keep and stable >= patience and lead >= margin, "unchanged_for": stable,
            "lead": round(lead, 4), "tried": len(results), "best": now}
