"""grid.py: a section as rows of events, one row per sound, and parts written as edits of those rows.

In the music this is built for, a "bass line" is often a dozen sounds trading short hits on one
or two notes: the part is which sound speaks in which slot. A note list per track hides that. The
grid shows it: each pitched MIDI track playing in a section is a row of events on sixteenth slots,
and the slots where no row sounds are the room there is.

    grid()        rows [{"track", "name", "sound", "events": [(slot, length, pitch, velocity)]}],
                  "busy" (rows sounding per slot), "free" (slots where none does), "tones"
    EDITS         small changes to one row that keep its sound and most of what it plays
    variations()  every row through every edit, as candidates for search.py: each plays through its
                  row's own sound and is offered INSTEAD of that row ("replaces"), never on top

Edits are deterministic: the same section gives the same candidates.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit  # noqa: E402
from project import Project  # noqa: E402

STEP = 0.25                                                 # beats: a sixteenth in 4/4


def grid(project: Project, start: float, end: float, top: Optional[int] = None) -> dict:
    """The pitched MIDI tracks playing between two beats as rows of events. `top`: only rows whose notes
    lie at or under this pitch (fit.BASS_TOP for the bass rows)."""
    slots = int(round((end - start) / STEP))
    rows = []
    for track in project.query("track"):
        if track.get("mute") or track.get("sound_from") or fit.is_drums(project, track):
            continue
        events = sorted((int(round((c["start"] + n["start"] - start) / STEP)), max(1, int(round(n["length"] / STEP))), n["pitch"], n.get("velocity", 100))
                        for c in project.query("clip", track=track["id"], type="midi") if not c.get("mute")
                        for n in project.query("note", clip=c["id"]) if start <= c["start"] + n["start"] < end)
        if events and (top is None or max(e[2] for e in events) <= top):
            rows.append({"track": track["id"], "name": track.get("name", ""), "sound": fit._sound(project, track), "events": events})
    busy = [0] * slots
    for row in rows:
        for slot, length, _, _ in row["events"]:
            for s in range(slot, min(slots, slot + length)):
                busy[s] += 1
    return {"rows": rows, "slots": slots, "busy": busy, "free": [s for s, n in enumerate(busy) if n == 0],
            "tones": sorted({e[2] % 12 for row in rows for e in row["events"]}), "start": start, "end": end}


def notes_of(events: List[tuple]) -> List[tuple]:
    """Events as the notes search.py takes: (pitch, start beat in the section, length in beats, velocity)."""
    return [(pitch, slot * STEP, length * STEP, velocity) for slot, length, pitch, velocity in sorted(events)]


def _free_after(g: dict, slot: int, own: set) -> Optional[int]:
    """The first slot at or after `slot` where no other row sounds (the row's own slots count as free)."""
    for s in range(slot, g["slots"]):
        if g["busy"][s] == 0 or (g["busy"][s] == 1 and s in own):
            return s
    return None


def _own(row: dict) -> set:
    return {s for slot, length, _, _ in row["events"] for s in range(slot, slot + length)}


def answer(row: dict, g: dict) -> Optional[list]:
    """Each hit moved to the next slot no other row is using: the row answers the others instead of speaking over them."""
    own, moved, taken = _own(row), [], set()
    for slot, length, pitch, velocity in row["events"]:
        at = _free_after(g, slot, own)
        while at is not None and at in taken:
            at = _free_after(g, at + 1, own)
        if at is None:
            return None
        taken.add(at)
        moved.append((at, min(length, g["slots"] - at), pitch, velocity))
    return moved


def late(row: dict, g: dict) -> Optional[list]:
    """The whole row an eighth later."""
    return [(slot + 2, length, pitch, velocity) for slot, length, pitch, velocity in row["events"] if slot + 2 < g["slots"]]


def thin(row: dict, g: dict) -> Optional[list]:
    """Every other hit left out (rows of four hits or more)."""
    return row["events"][::2] if len(row["events"]) >= 4 else None


def short(row: dict, g: dict) -> Optional[list]:
    """Each hit at half its length: more air between the sounds."""
    return [(slot, max(1, length // 2), pitch, velocity) for slot, length, pitch, velocity in row["events"]] if any(e[1] > 1 for e in row["events"]) else None


def turn(row: dict, g: dict) -> Optional[list]:
    """The last hit of every second bar moved to the section's other tone nearest it (a one-note row gets the riff's turn)."""
    tones = g["tones"]
    if len(tones) < 2 or not row["events"]:
        return None
    last: Dict[int, int] = {}
    for i, (slot, _, _, _) in enumerate(row["events"]):
        last[slot // 16] = i
    turned = [i for bar, i in last.items() if bar % 2 == 1] or [len(row["events"]) - 1]
    out = list(row["events"])
    for i in turned:
        slot, length, pitch, velocity = out[i]
        near = min((p for p in range(pitch - 6, pitch + 7) if p % 12 in tones and p != pitch), key=lambda p: abs(p - pitch), default=None)
        if near is None:
            return None
        out[i] = (slot, length, near, velocity)
    return out


def borrow(row: dict, g: dict) -> Optional[list]:
    """The rhythm of the next row down the grid, on this row's own pitches in turn."""
    others = [r for r in g["rows"] if r["track"] != row["track"] and len(r["events"]) >= 2]
    if not others:
        return None
    index = [r["track"] for r in g["rows"]].index(row["track"])
    other = others[index % len(others)]
    pitches = [e[2] for e in row["events"]]
    return [(slot, length, pitches[i % len(pitches)], velocity) for i, (slot, length, _, velocity) in enumerate(other["events"])]


EDITS: Dict[str, Callable] = {"answer": answer, "late": late, "thin": thin, "short": short, "turn": turn, "borrow": borrow}


def variations(project: Project, start: float, end: float, top: Optional[int] = None, role: str = "any") -> List[dict]:
    """Every row of the section through every edit: candidates for search.py, each through its row's own sound
    and offered instead of that row. An edit that changes nothing, empties the row or does not apply is left out."""
    g = grid(project, start, end, top)
    found = []
    for row in g["rows"]:
        for name, edit in EDITS.items():
            events = edit(row, g)
            if not events:
                continue
            events = sorted((s, l, p, v) for s, l, p, v in events if 0 <= s < g["slots"])
            if not events or events == row["events"]:
                continue
            found.append({"name": f"{row['name']}: {name}"[:80], "role": role, "notes": notes_of(events), "sound": {"like": row["track"]},
                          "replaces": [row["track"]], "edit": name, "row": row["track"]})
    return found
