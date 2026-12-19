"""
fit.py — how well a candidate part fits the set it is written for.

Everything is measured against the set itself, not a genre table:

    harmony(project, start, end)   the key and scale the set's own notes are in, and each bar's root
    groove(audio, rate, ...)       where in the bar the set's rendered audio has its hits (16 steps)
    score_notes(notes, ...)        a candidate's notes against those: in key, on the roots, on the
                                   groove, in the register its role asks for, neither empty nor crammed
    score_audio(part, mix, rate)   the candidate's rendered track against the rendered context: its
                                   level under the mix, and how much it sits in the bands the mix fills
    variety(a, b)                  how different two candidates are (so options are not three of one idea)

Scores run from 0 to 1 and come with the numbers they were made from. The weights in TOTAL are a
first version, to be replaced by what the owner keeps and discards (plan, Stage 5).

Notes are (pitch, start beat, length in beats, velocity), starts counted from the section's start.
"""
from __future__ import annotations

import math
import re
from typing import Iterable, List, Optional, Sequence

import numpy as np

from project import Project

# Krumhansl-Kessler key profiles (Krumhansl 1990): how strongly each scale degree belongs to a key
MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)
MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)
SCALES = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10)}
NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
DRUM_NAME = re.compile(r"kick|snare|clap|hat|perc|drum|tom|cymbal|crash|ride|rim|shaker|fill", re.I)
STEPS = 16                                                # the groove is read on sixteenths of a 4/4 bar
# where a part of each role sits (MIDI note numbers) and how many notes a bar it usually has
ROLES = {"bass": {"range": (24, 55), "density": (1, 12)}, "lead": {"range": (55, 96), "density": (1, 16)},
         "chords": {"range": (43, 84), "density": (1, 24)}, "pad": {"range": (40, 84), "density": (0.25, 8)},
         "arp": {"range": (48, 96), "density": (4, 32)}, "any": {"range": (24, 108), "density": (0.25, 32)}}
# "level" is reported but not counted: the search sets a candidate's fader itself, so the level
# it happened to be rendered at says nothing about the idea
TOTAL = {"in_key": 0.1, "with_section": 0.2, "on_roots": 0.1, "on_groove": 0.25, "register": 0.1, "density": 0.05, "clear": 0.2}
BASS_TOP = 52                                             # notes up to here count as the section's bass
HEARD = 0.04                                              # a pitch class with this share of a section's sounding time belongs to it
LEVEL_UNDER_MIX = (-14.0, -3.0)                           # LU under the context where a single part usually sits


def is_drums(project: Project, track: dict) -> bool:
    """A track that plays hits, not pitches: by its name, or because a sampler makes its sound."""
    if DRUM_NAME.search(track.get("name", "")):
        return True
    return any(d["plugin"].get("kind") == "sampler" for d in project.query("device", track=track["id"]))


def notes_in(project: Project, start: float, end: float, pitched: bool = True) -> list:
    """The set's notes that sound between two beats, as (pitch, start beat in the song, length, velocity),
    from pitched tracks (or, with pitched=False, from every track). Muted tracks and clips are left out."""
    found = []
    for track in project.query("track"):
        if track.get("mute") or track.get("sound_from") or (pitched and is_drums(project, track)):   # the search's own earlier parts are not the song
            continue
        for clip in project.query("clip", track=track["id"], type="midi"):
            if clip.get("mute") or clip["start"] >= end or clip["start"] + clip["length"] <= start:
                continue
            for n in project.query("note", clip=clip["id"]):
                at = clip["start"] + n["start"]
                if at < end and at + n["length"] > start:
                    found.append((n["pitch"], at, n["length"], n["velocity"]))
    return found


def key_of(notes: Iterable) -> dict:
    """The key a set of notes is in (Krumhansl-Schmuckler: the profile its pitch classes, weighted
    by how long they sound, correlate with best): {"tonic", "mode", "name", "scale", "confidence"}.
    Confidence is the gap to the runner-up key that is not its relative, 0 with too little to go on.
    A key and its relative (A minor, C major) share a scale and are often told apart wrongly on a
    short loop; what scoring uses is the scale, which is the same either way."""
    weight = np.zeros(12)
    for pitch, _, length, _ in notes:
        weight[pitch % 12] += max(length, 0.05)
    if np.count_nonzero(weight) < 3:
        return {"tonic": None, "mode": None, "name": None, "scale": tuple(range(12)), "confidence": 0.0}
    ranked = sorted(((float(np.corrcoef(weight, np.roll(profile, tonic))[0, 1]), tonic, mode)
                     for mode, profile in (("major", MAJOR), ("minor", MINOR)) for tonic in range(12)), reverse=True)
    best, tonic, mode = ranked[0]
    scale = tuple(sorted((tonic + step) % 12 for step in SCALES[mode]))
    other = next(r for r, t, m in ranked[1:] if tuple(sorted((t + s) % 12 for s in SCALES[m])) != scale)
    return {"tonic": tonic, "mode": mode, "name": f"{NAMES[tonic]} {mode}", "scale": scale, "confidence": round(best - other, 3)}


def harmony(project: Project, start: float, end: float, beats_per_bar: float = 4.0) -> dict:
    """What a new part has to agree with between two beats: the key (read from the whole set's
    pitched notes, so a short section does not mislead) and each bar's root (the pitch class of
    the lowest notes sounding in it, None for a bar with none)."""
    return harmony_of(notes_in(project, 0.0, float("inf")), notes_in(project, start, end), start, end, beats_per_bar)


def harmony_of(everything: list, here: list, start: float, end: float, beats_per_bar: float = 4.0) -> dict:
    """harmony() from note lists: `everything` the set's pitched notes, `here` those sounding in the section."""
    roots = []
    bar = start
    while bar < end - 1e-9:
        low = [(p, min(at + length, bar + beats_per_bar) - max(at, bar)) for p, at, length, _ in here
               if at < bar + beats_per_bar and at + length > bar]
        if low:
            floor = min(p for p, _ in low)
            weight = np.zeros(12)
            for p, sounding in low:
                if p <= floor + 7:                         # the bass register of this bar
                    weight[p % 12] += sounding
            roots.append(int(np.argmax(weight)))
        else:
            roots.append(None)
        bar += beats_per_bar
    weight = np.zeros(12)                                  # what the section itself plays, whatever the set's key
    for p, at, length, _ in here:
        weight[p % 12] += min(at + length, end) - max(at, start)
    tones = [[int(pc), round(float(weight[pc] / weight.sum()), 3)] for pc in np.argsort(-weight) if weight[pc] > 0] if weight.sum() else []
    return {**key_of(everything), "roots": roots, "tones": tones, "notes": len(here), "notes_in_set": len(everything)}


def _sound(project: Project, track: dict) -> Optional[str]:
    """The instrument on a track and which of its saved states it holds: "Serum 2 064e85"."""
    for device in sorted(project.query("device", track=track["id"]), key=lambda d: d.get("order", 0.0)):
        plugin = device.get("plugin") or {}
        if plugin.get("format") not in (None, "native") or plugin.get("kind") == "sampler":
            state = str(device.get("state", ""))
            return f"{plugin.get('class_name') or plugin.get('kind')} {state.split(':')[-1][:6]}".strip()
    return None


def arrangement(project: Project, start: float, end: float, beats_per_bar: float = 4.0) -> dict:
    """The section as it is written, for whoever writes a part into it: every track that plays
    there ("parts": name, midi or audio, drums, and for MIDI its note count, range, pitch classes
    by weight, where in the bar it hits, the bars it plays in, its sound), the pitch classes of
    the bass register by share, where in the bar the bass already hits, each bar's pitch
    classes, and how many different sounds play the pitched parts."""
    step = beats_per_bar / STEPS
    bars = max(1, int(math.ceil((end - start) / beats_per_bar - 1e-9)))
    bass, bass_steps = np.zeros(12), np.zeros(STEPS)
    by_bar = [np.zeros(12) for _ in range(bars)]
    parts = []
    for track in project.query("track"):
        if track.get("mute") or track.get("sound_from"):   # the search's own earlier parts are not the song
            continue
        clips = [c for c in project.query("clip", track=track["id"])
                 if not c.get("mute") and c["start"] < end and c["start"] + c["length"] > start]
        if not clips:
            continue
        drums = is_drums(project, track)
        notes = [(n["pitch"], c["start"] + n["start"] - start, n["length"]) for c in clips if c.get("type") == "midi"
                 for n in project.query("note", clip=c["id"]) if start <= c["start"] + n["start"] < end]
        part = {"track": track["id"], "name": track.get("name", ""), "kind": "midi" if notes else "audio", "drums": drums, "clips": len(clips)}
        if notes:
            hits, tones = np.zeros(STEPS), np.zeros(12)
            for pitch, at, length in notes:
                hits[int(round(at / step)) % STEPS] += 1
                if not drums:
                    tones[pitch % 12] += max(length, 0.05)
                    by_bar[min(bars - 1, int(at // beats_per_bar))][pitch % 12] += max(length, 0.05)
                    if pitch <= BASS_TOP:
                        bass[pitch % 12] += max(length, 0.05)
                        bass_steps[int(round(at / step)) % STEPS] += 1
            part.update(notes=len(notes), low=min(n[0] for n in notes), high=max(n[0] for n in notes),
                        tones=[int(pc) for pc in np.argsort(-tones) if tones[pc] > 0][:4],
                        steps=[round(float(h / hits.max()), 2) for h in hits],
                        bars=sorted({int(at // beats_per_bar) + 1 for _, at, _ in notes}), sound=_sound(project, track))
        parts.append(part)
    share = lambda w: [[int(pc), round(float(w[pc] / w.sum()), 3)] for pc in np.argsort(-w) if w[pc] > 0] if w.sum() else []
    pitched = [p for p in parts if p["kind"] == "midi" and not p["drums"]]
    return {"parts": parts, "bass_tones": share(bass),
            "bass_steps": [round(float(h / bass_steps.max()), 2) for h in bass_steps] if bass_steps.max() else [0.0] * STEPS,
            "bars": [[int(pc) for pc in np.argsort(-w) if w[pc] > 0] for w in by_bar],
            "bass_parts": sum(1 for p in pitched if p["low"] <= BASS_TOP),
            "sounds_in_use": len({p["sound"] for p in pitched if p["sound"]})}


def groove(audio: np.ndarray, rate: int, tempo: float, beats_per_bar: float = 4.0) -> list:
    """Where in the bar the audio has its hits: 16 weights (sixteenths), the strongest 1.0. The
    hits are rises in level in 5 ms frames, summed over every bar. Flat (all 1.0) for silence."""
    mono = audio.mean(axis=1) if audio.ndim == 2 else audio
    frame = max(1, int(0.005 * rate))
    level = np.sqrt(np.mean(mono[:len(mono) // frame * frame].reshape(-1, frame) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(level)
    rise = np.maximum(0.0, np.diff(db, prepend=db[0])) * level   # louder hits count more; what is already sounding is no hit
    step_s = 60.0 / tempo * beats_per_bar / STEPS
    weights = np.zeros(STEPS)
    for i, value in enumerate(rise):
        weights[int(round(i * frame / rate / step_s)) % STEPS] += value
    return [1.0] * STEPS if weights.max() <= 1e-9 else [round(float(w), 3) for w in weights / weights.max()]


def _window(value: float, low: float, high: float, soft: float) -> float:
    """1 inside [low, high], falling to 0 over `soft` outside it."""
    return float(max(0.0, 1.0 - max(low - value, value - high, 0.0) / soft))


def score_notes(notes: Sequence, context: dict, weights: Optional[Sequence[float]] = None, role: str = "any",
                bars: Optional[float] = None, beats_per_bar: float = 4.0) -> dict:
    """A candidate's notes against the set: each score 0..1, with what it was made from.
    `context`: from harmony(); `weights`: from groove(); `bars`: the section's length."""
    if not notes:
        return {"in_key": 0.0, "on_roots": 0.0, "on_groove": 0.0, "register": 0.0, "density": 0.0, "notes": 0}
    bars = bars or max(1.0, math.ceil(max(at + length for _, at, length, _ in notes) / beats_per_bar))
    sounding = sum(max(length, 0.05) for _, _, length, _ in notes)
    in_key = sum(max(length, 0.05) for pitch, _, length, _ in notes if pitch % 12 in context["scale"]) / sounding
    # the note that starts each bar (the first within a beat of the bar line) against that bar's root, fifth or third
    agree = judged = 0
    for bar, root in enumerate(context.get("roots", [])):
        first = min((n for n in notes if bar * beats_per_bar <= n[1] < bar * beats_per_bar + 1.0), key=lambda n: n[1], default=None)
        if root is None or first is None:
            continue
        judged += 1
        agree += (first[0] - root) % 12 in (0, 7, 3, 4)
    step = beats_per_bar / STEPS
    weights = list(weights) if weights is not None else [1.0] * STEPS
    on_grid = [1.0 - abs(at / step - round(at / step)) * 2.0 for _, at, _, _ in notes]   # halfway between two sixteenths counts nothing
    hits = [weights[int(round(at / step)) % STEPS] for _, at, _, _ in notes]
    low, high = ROLES.get(role, ROLES["any"])["range"]
    per_bar = len(notes) / bars
    least, most = ROLES.get(role, ROLES["any"])["density"]
    section = {}
    if context.get("notes", 0) >= 8 and context.get("tones"):   # enough written here to say what belongs
        heard = {pc for pc, part in context["tones"] if part >= HEARD}
        section = {"with_section": round(sum(max(length, 0.05) for pitch, _, length, _ in notes if pitch % 12 in heard) / sounding, 3)}
    return {**section, "in_key": round(in_key, 3), "on_roots": round(agree / judged, 3) if judged else 0.5,
            "on_groove": round(float(np.mean(on_grid)) * (0.5 + 0.5 * float(np.mean(hits))), 3),
            "register": round(sum(low <= pitch <= high for pitch, _, _, _ in notes) / len(notes), 3),
            "density": round(per_bar / least if per_bar < least else _window(per_bar, least, most, max(1.0, most)), 3),
            "notes": len(notes), "notes_per_bar": round(per_bar, 2)}


def _lufs(audio: np.ndarray, rate: int) -> float:
    from harness import loudness
    return float(loudness.integrated_lufs(audio, rate))


def _bands(audio: np.ndarray, rate: int) -> np.ndarray:
    from harness import bands
    energy = np.asarray(bands.band_energies(audio, rate), dtype=float)
    return energy / energy.sum() if energy.sum() > 0 else energy


def score_audio(part: np.ndarray, mix: np.ndarray, rate: int) -> dict:
    """A candidate's rendered track against the rendered context (the section without it):
    "level": 1 when it sits LEVEL_UNDER_MIX below the mix, falling off over 6 LU outside;
    "clear": 1 minus the share of its band energy that lies where the mix already has as much
    (seven bands, each side's energy as a share of its own total)."""
    if float(np.max(np.abs(part))) < 1e-5:
        return {"level": 0.0, "clear": 0.0, "silent": True}
    under = _lufs(part, rate) - _lufs(mix, rate) if float(np.max(np.abs(mix))) > 1e-5 else None
    ours, theirs = _bands(part, rate), _bands(mix, rate)
    return {"level": 1.0 if under is None else round(_window(under, *LEVEL_UNDER_MIX, 6.0), 3),
            "clear": round(1.0 - float(np.sum(np.minimum(ours, theirs))), 3),
            "lu_under_mix": None if under is None else round(under, 2)}


def total(scores: dict) -> float:
    """One number for ranking: the weighted mean of the scores that are there."""
    have = {k: w for k, w in TOTAL.items() if k in scores}
    return round(sum(scores[k] * w for k, w in have.items()) / sum(have.values()), 4) if have else 0.0


def sounds(project: Project) -> list:
    """The tracks of the set whose devices can play notes, for a candidate to borrow a sound
    from: [{"track", "name", "drums", "notes", "mean_pitch"}], lowest first."""
    found = []
    for track in project.query("track"):
        import render as rd
        makes_sound = any(rd.playable(d) and (not rd.native(d) or d["plugin"].get("kind") == "sampler")
                          for d in project.query("device", track=track["id"]))
        pitches = [n["pitch"] for c in project.query("clip", track=track["id"], type="midi") for n in project.query("note", clip=c["id"])]
        if makes_sound and pitches:
            found.append({"track": track["id"], "name": track.get("name", ""), "drums": is_drums(project, track),
                          "notes": len(pitches), "mean_pitch": round(sum(pitches) / len(pitches), 1)})
    return sorted(found, key=lambda s: s["mean_pitch"])


def variety(a: Sequence, b: Sequence, beats_per_bar: float = 4.0) -> float:
    """How different two candidates' notes are, 0 (the same) to 1: half from which sixteenths they
    play on, half from which pitches they use there (transposing a line by an octave is not a new idea)."""
    def cells(notes):
        step = beats_per_bar / STEPS
        return {int(round(at / step)) for _, at, _, _ in notes}, {(int(round(at / step)), pitch % 12) for pitch, at, _, _ in notes}

    (ra, pa), (rb, pb) = cells(a), cells(b)
    if not ra and not rb:
        return 0.0
    rhythm = 1.0 - len(ra & rb) / len(ra | rb)
    pitches = 1.0 - len(pa & pb) / len(pa | pb)
    return round(0.5 * rhythm + 0.5 * pitches, 3)
