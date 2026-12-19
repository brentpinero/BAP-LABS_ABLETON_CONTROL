"""gates.py: what must be true of a batch of parts before any judge ranks it or Live sees it.

The first delivery into a real set was three lines through one sound that was already
playing, stacked on a role thirteen tracks were filling. No score caught that, because
none looked. These are rules, not scores: a part that breaks one is not offered, and a
batch in which nothing passes delivers nothing.

    one sound         every option of a batch plays through the same sound
    sound playing     the option's sound is borrowed from a track that plays in the same bars
    role full         it sounds on top of FULL_ROLE or more tracks of its own role and replaces none
                      (a part offered instead of a track is heard, and judged, without that track)
    silent            it makes no sound in the section
    off the section   under TONES of its sounding time is on pitch classes the section plays
    unchanged         it replaces a track and under CHANGED of what sounds (which sixteenths, on which tones) differs
    generic           the fitted judge puts it under the bar that 60% of real parts reach (judge.bar)

check() takes what has been measured; for_tracks() measures it for part tracks of a project
(stems through ears.Stems, cards, the judge) and is what the delivery to Live calls.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit  # noqa: E402
import judge as jd  # noqa: E402
from project import Project, ProjectError  # noqa: E402

FULL_ROLE = 3
ON_TOP = 0.75
TONES = 0.9
CHANGED = 0.25
WRITTEN = 8                   # pitched notes written in the section; under this its key is heard from the audio


def check(batch: List[dict], playing: Optional[set] = None, generic: Optional[float] = None) -> dict:
    """`batch`: [{"name", "sound" (the track its sound is borrowed from, or None), "replaces": [track ids],
    "card" (ears.part_card), "with_section", "judged"}]; `playing`: the tracks that play in the section.
    Returns {"pass": [names], "blocked": {name: [reasons]}, "deliver": bool}."""
    playing = playing or set()
    generic = jd.bar() if generic is None else generic
    blocked = {item["name"]: [] for item in batch}
    sounds = {item.get("sound") for item in batch}
    if len(batch) > 1 and len(sounds) == 1 and None not in sounds:
        for item in batch:
            blocked[item["name"]].append("every option uses the same sound")
    for item in batch:
        why, card = blocked[item["name"]], item.get("card") or {}
        if item.get("sound") in playing and item.get("sound") not in (item.get("replaces") or []):
            why.append("its sound is already playing in these bars on the track it was borrowed from")
        if card.get("silent"):
            why.append("it makes no sound in the section")
        elif not item.get("replaces") and card.get("on_top", 0.0) >= ON_TOP and len(card.get("role_mates", [])) >= FULL_ROLE:
            why.append(f"it sounds on top of {len(card['role_mates'])} {card.get('role', '')} tracks and replaces none")
        if item.get("with_section") is not None and item["with_section"] < TONES:
            why.append(f"only {item['with_section']:.0%} of it is on tones the section plays")
        if item.get("changed") is not None and item["changed"] < CHANGED:
            why.append(f"only {item['changed']:.0%} of it differs from the track it replaces")
        if item.get("judged") is not None and item["judged"] < generic:
            why.append(f"the judge puts it at {item['judged']:.2f} over a generic line, under the {generic:.2f} that real parts reach")
    passed = [item["name"] for item in batch if not blocked[item["name"]]]
    return {"pass": passed, "blocked": {name: why for name, why in blocked.items() if why}, "deliver": bool(passed)}


def changed(a: List[tuple], b: List[tuple]) -> float:
    """The share of what sounds that differs between two parts' notes (pitch, start, length, velocity): sixteenths
    sounding on a pitch class in one and not the other, over those sounding in either. 0 the same, 1 nothing shared."""
    def cells(notes):
        return {(s, int(p) % 12) for p, at, length, _ in notes for s in range(int(round(at * 4)), max(int(round(at * 4)) + 1, int(round((at + length) * 4))))}
    ca, cb = cells(a), cells(b)
    return round(len(ca ^ cb) / len(ca | cb), 3) if ca | cb else 0.0


def for_tracks(project: Project, directory: str | Path, tracks: List[str]) -> dict:
    """check() for part tracks of a project (as song.add_part writes them): the section is where their clips
    are, the context is every other playing track rendered alone. Adds {"start", "end", "cards", "seconds"}."""
    import ears                                             # late: ears reaches the engine
    clips = [c for t in tracks for c in project.query("clip", track=t, type="midi")]
    if not clips:
        raise ProjectError("the tracks to judge hold no MIDI clips")
    start, end = min(c["start"] for c in clips), max(c["start"] + c["length"] for c in clips)
    stems = ears.Stems(project, directory, start, end)
    heard = ears.listen(project, stems.all(), stems.rate, start, end)
    weights = jd.load()
    import grid as gr
    written = sum(len(row["events"]) for row in gr.grid(project, start, end)["rows"])
    in_key = None if written >= WRITTEN else ears.heard_key(heard, {t: a for t, a in stems.all().items()})   # samples, not notes: the key is heard
    names = {t["id"] for t in ears.playing(project, start, end)}
    batch, cases = [], {}

    def notes_of(tid):
        return [(n["pitch"], c["start"] + n["start"] - start, n["length"], n.get("velocity", 100))
                for c in project.query("clip", track=tid, type="midi") if not c.get("mute")
                for n in project.query("note", clip=c["id"]) if start <= c["start"] + n["start"] < end]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=stems.workers) as pool:  # the parts' own stems, several at a time
        own = dict(zip(tracks, pool.map(stems.one, tracks)))
    for tid in tracks:
        track = project.get(tid)
        notes = notes_of(tid)
        role = "bass" if notes and sum(n[0] for n in notes) / len(notes) <= fit.BASS_TOP else "any"
        replaces = [t for t in track.get("replaces", []) if t in project.records]
        key = (role, tuple(sorted(replaces)))
        if key not in cases:                                # judged in the section as it would be: without the tracks it replaces
            without = Project.loads(project.dumps())
            if replaces:
                with without.transaction("gates", "without the replaced tracks"):
                    for t in replaces:
                        without.set(t, mute=True)
            cases[key] = jd.case_for(without, start, end, role, [1.0] * fit.STEPS, stems.search.beats_per_bar)
        case = cases[key]
        scores = fit.score_notes(notes, case["context"], case["weights"], role, case["bars"], case["beats_per_bar"]) if notes else {}
        if in_key is not None and notes:                       # against the heard key, and no note judge: it was fitted on written context
            scores = {"with_section": round(sum(n[2] for n in notes if int(n[0]) % 12 in in_key["scale"]) / sum(n[2] for n in notes), 3)}
        source = track.get("sound_from")
        batch.append({"name": track.get("name", tid), "sound": track.get("sound_from"), "replaces": replaces,
                      # a part fills the role of the track its sound came from; its own spectrum decides only when it borrowed none
                      "card": ears.part_card(heard, own[tid], track.get("name", tid), role=ears.role_as(heard, project, source, own[tid]) if source in project.records else None, replaces=replaces),
                      "with_section": scores.get("with_section"),
                      "changed": changed(notes, [n for t in replaces for n in notes_of(t)]) if replaces else None,
                      "judged": jd.over_generic(notes, case, weights) if weights is not None and notes and in_key is None else None})
    found = check(batch, names)
    return {**found, "start": start, "end": end, "heard_key": in_key, "judge": "used" if in_key is None else "skipped: the section has too few written notes to judge against", "cards": {item["name"]: item["card"] for item in batch},
            "scores": {item["name"]: {"with_section": item["with_section"], "judged": item["judged"], "changed": item["changed"]} for item in batch},
            "seconds": stems.timings["seconds"]}
