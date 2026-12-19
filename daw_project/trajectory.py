"""Every run as training data (Stage 5).

One JSON line per event in <project folder>/trajectories/runs.jsonl:

    step      a script the agent ran: its code, label, result, the diff it made, and every
              engine operation it called with what came back (try_parts replies hold each
              candidate's scores)
    delivery  what was put in the Recs group of the open Live set: the request, and each part
              as Live was given it (name, notes, fader)
    outcome   what the producer did with each delivered part, read from Live later:
              kept (unmuted, or moved out of Recs), edited, deleted or untouched, and the
              preference that follows (kept over deleted)

The file sits beside the project, never in the repository: it holds the producer's own music.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, List, Optional

from project import Project

SCHEMA = "recs-trajectory.v1"
LONG = 2000            # a string longer than this is not kept; nor is the project's own document


def summary(project: Project) -> dict:
    """The set in counts: enough to tell runs apart without holding its contents."""
    kinds: dict = {}
    for record in project.records.values():
        kinds[record["kind"]] = kinds.get(record["kind"], 0) + 1
    setup = project.query("project")
    return {"tempo": setup[0].get("tempo") if setup else None, **{k: kinds.get(k, 0) for k in ("track", "clip", "note", "device", "point")}}


def brief(value: Any) -> Any:
    """`value` for the log: long strings (documents) as their length."""
    if isinstance(value, str) and (len(value) > LONG or value.startswith('{"kind":')):       # a document, however short
        return f"<{len(value)} characters>"
    if isinstance(value, (list, tuple)):
        return [brief(v) for v in value]
    if isinstance(value, dict):
        return {k: brief(v) for k, v in value.items()}
    return value


class Recorder:
    def __init__(self, directory: str | Path):
        self.file = Path(directory) / "trajectories" / "runs.jsonl"

    def write(self, kind: str, **fields: Any) -> dict:
        event = {"schema": SCHEMA, "kind": kind, "at": round(time.time(), 3), **fields}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.open("a", encoding="utf-8") as out:
            out.write(json.dumps(event, default=str) + "\n")
        return event

    def events(self, kind: Optional[str] = None) -> List[dict]:
        if not self.file.exists():
            return []
        events = [json.loads(line) for line in self.file.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [e for e in events if kind is None or e["kind"] == kind]


def _key(note: dict) -> tuple:
    return (int(note["pitch"]), round(float(note["start"]), 4), round(float(note["length"]), 4), int(round(float(note["velocity"]))))


def _notes(clips: list) -> set:
    return {(round(float(c["start"]), 4),) + _key(n) for c in clips for n in c.get("notes", [])}


def outcomes(delivery: dict, snapshot: dict) -> dict:
    """What became of each part of one delivery event, given the set as Live reports it now:
    {"parts": [{"name", "outcome", "changes"}], "preferred", "rejected", "undecided"}."""
    tracks = snapshot["tracks"]
    recs = {t["index"] for t in tracks if t["kind"] == "group" and t["name"].strip().lower().startswith("recs")}
    grouped = delivery.get("grouped", True) and bool(recs)  # without a Recs group nothing can be moved out of it
    taken, matched, parts = set(), {}, []
    for n, part in enumerate(delivery["parts"]):            # by name first, for every part: an earlier delivery may
        same = [t for t in tracks if t["index"] not in taken and t["kind"] != "group" and t["name"] == part["name"]]   # have left the same names
        sent = _notes(part["clips"])
        same.sort(key=lambda t: (t["index"] != part.get("index"), _notes(t.get("clips", [])) != sent, -t["index"]))
        if same:
            matched[n] = (same[0], False)
            taken.add(same[0]["index"])
    for n, part in enumerate(delivery["parts"]):            # then the renamed: the same notes under another name, still in Recs
        sent = _notes(part["clips"])
        if n not in matched and sent:
            other = next((t for t in tracks if t["index"] not in taken and t.get("group", -1) in recs and _notes(t.get("clips", [])) == sent), None)
            if other is not None:
                matched[n] = (other, True)
                taken.add(other["index"])
    for n, part in enumerate(delivery["parts"]):
        if n not in matched:
            parts.append({"name": part["name"], "outcome": "deleted", "changes": []})
            continue
        found, renamed = matched[n]
        sent, now = _notes(part["clips"]), _notes(found.get("clips", []))
        changes = []
        if renamed:
            changes.append({"what": "renamed", "to": found["name"]})
        if not found.get("mute", False):
            changes.append({"what": "unmuted"})
        if grouped and found.get("group", -1) not in recs:
            changes.append({"what": "moved out of Recs"})
        if now != sent:
            changes.append({"what": "notes edited", "added": len(now - sent), "removed": len(sent - now)})
        if abs(found.get("mixer", {}).get("volume", part["volume"]) - part["volume"]) > 1e-3:
            changes.append({"what": "fader moved", "from": part["volume"], "to": found["mixer"]["volume"]})
        kinds = {c["what"] for c in changes}
        outcome = "kept" if kinds & {"unmuted", "moved out of Recs"} else "edited" if changes else "untouched"
        parts.append({"name": part["name"], "outcome": outcome, "changes": changes})
    named = lambda *which: [p["name"] for p in parts if p["outcome"] in which]
    return {"parts": parts, "preferred": named("kept"), "rejected": named("deleted"), "undecided": named("edited", "untouched")}
