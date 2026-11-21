"""
project.py — the native project document (plan section 9, Phase 2).

A project is a directory:
    project.jsonl      one entity per line, canonical order, UTF-8
    blobs/<sha256>     plugin state and other binary data, named by content hash

Why JSON Lines: Tracktion's own edit XML changes 54 of 100 lines on a no-op load -> save and
55 lines for one added note (measured 2026-11-21), and keeps plugin state inline as base64.
Here every entity is one line with a stable ID, so a one-note edit is a one-line diff, and
there is exactly one way to write a project, so load -> save is byte-identical.

Entities (`kind`), each with a unique `id`; times are in beats:
    project  tempo, time_sig, sample_rate                         (exactly one, id "project")
    track    name, order, volume_db, pan, mute
    device   track, order, plugin {format, bundle, class_name}, state "sha256:<hex>"? (its
             native preset), params {title or "#id": 0..1}? (applied on top of the state)
    clip     track, start, length, type "midi" | "audio", file?, offset?
    note     clip, start, length, pitch, velocity
Unknown fields are kept as they are, so newer files survive older code.

Every change happens inside a transaction, which is attributed, validated as a whole, can be
a dry run, yields a line diff, and lands on one undo stack:

    p = Project.new(tempo=126)
    with p.transaction("agent:claude", "bass line") as tx:
        track = p.add("track", name="Bass")
        clip = p.add("clip", track=track, start=0, length=4, type="midi")
        p.add("note", clip=clip, start=0, length=0.5, pitch=36, velocity=100)
    print(tx.diff())
    p.undo()
"""
from __future__ import annotations

import hashlib
import json
import math
import secrets
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

FORMAT = 1
FILE = "project.jsonl"

# kind -> (file order, id prefix, {required field: type}, {reference field: kind it points to},
#          fields that order its lines within the kind)
_NUM = (int, float)
SCHEMA: Dict[str, tuple] = {
    "project": (0, "", {"format": int, "tempo": _NUM, "time_sig": list}, {}, ()),
    "track":   (1, "t", {"name": str, "order": _NUM}, {}, ("order",)),
    "device":  (2, "d", {"track": str, "order": _NUM, "plugin": dict}, {"track": "track"}, ("track", "order")),
    "clip":    (3, "c", {"track": str, "start": _NUM, "length": _NUM, "type": str}, {"track": "track"},
                ("track", "start")),
    "note":    (4, "n", {"clip": str, "start": _NUM, "length": _NUM, "pitch": int, "velocity": int},
                {"clip": "clip"}, ("clip", "start", "pitch")),
}
DEFAULTS = {"track": {"volume_db": 0.0, "pan": 0.0, "mute": False}}


class ProjectError(ValueError):
    """The document is not a valid project (bad line, missing field, dangling reference)."""


def _line(record: dict) -> str:
    """The one canonical spelling of a record: kind and id first, the rest sorted."""
    rest = {k: record[k] for k in sorted(record) if k not in ("kind", "id")}
    return json.dumps({"kind": record["kind"], "id": record["id"], **rest},
                      ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _sort_key(record: dict) -> tuple:
    rank, _, _, _, order_by = SCHEMA[record["kind"]]
    return (rank, *(record[f] for f in order_by), record["id"])


def _check(record: dict, records: Dict[str, dict]) -> None:
    kind, rid = record.get("kind"), record.get("id")
    if kind not in SCHEMA or not isinstance(rid, str) or not rid:
        raise ProjectError(f"record needs a known kind and an id: {record!r}")
    _, _, required, refs, _ = SCHEMA[kind]
    for name, types in required.items():
        value = record.get(name)
        if not isinstance(value, types) or isinstance(value, bool):
            raise ProjectError(f"{rid}: field {name!r} missing or not {types}")
        if isinstance(value, float) and not math.isfinite(value):
            raise ProjectError(f"{rid}: field {name!r} is not finite")
    for name, target in refs.items():
        if records.get(record[name], {}).get("kind") != target:
            raise ProjectError(f"{rid}: {name} {record[name]!r} is not a {target}")


@dataclass
class Change:
    """One committed (or dry-run) transaction: who, why, and each touched record before/after."""
    author: str
    label: str
    before: Dict[str, Optional[dict]] = field(default_factory=dict)
    after: Dict[str, Optional[dict]] = field(default_factory=dict)
    dry_run: bool = False

    def diff(self) -> str:
        """The change as it will appear in the file: '-' old lines, '+' new lines."""
        out = [f"-{_line(r)}" for r in self.before.values() if r is not None]
        out += [f"+{_line(r)}" for r in self.after.values() if r is not None]
        return "\n".join(out)


class Project:
    def __init__(self, records: Optional[Dict[str, dict]] = None):
        self.records: Dict[str, dict] = records or {}
        self.undo_stack: List[Change] = []
        self.redo_stack: List[Change] = []
        self._open: Optional[Dict[str, dict]] = None      # records as they were when the transaction opened

    # ---- create, load, save -------------------------------------------------------------
    @classmethod
    def new(cls, tempo: float = 120.0, time_sig=(4, 4), sample_rate: int = 48000) -> "Project":
        head = {"kind": "project", "id": "project", "format": FORMAT, "tempo": float(tempo),
                "time_sig": list(time_sig), "sample_rate": int(sample_rate)}
        return cls({"project": head})

    @classmethod
    def loads(cls, text: str) -> "Project":
        records: Dict[str, dict] = {}
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as e:
                raise ProjectError(f"line {number}: {e}") from None
            if not isinstance(record, dict) or record.get("id") in records:
                raise ProjectError(f"line {number}: not an object, or a repeated id")
            records[record.get("id")] = record
        project = cls(records)
        project.validate()
        if records["project"]["format"] > FORMAT:
            raise ProjectError(f"project format {records['project']['format']} is newer than {FORMAT}")
        return project

    def dumps(self) -> str:
        return "".join(_line(r) + "\n" for r in sorted(self.records.values(), key=_sort_key))

    @classmethod
    def load(cls, directory: str | Path) -> "Project":
        return cls.loads((Path(directory) / FILE).read_text(encoding="utf-8"))

    def save(self, directory: str | Path) -> Path:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / FILE
        path.write_text(self.dumps(), encoding="utf-8")
        return path

    def validate(self) -> None:
        if self.records.get("project", {}).get("kind") != "project":
            raise ProjectError("no project record")
        for record in self.records.values():
            _check(record, self.records)

    # ---- read ---------------------------------------------------------------------------
    def get(self, rid: str) -> dict:
        return dict(self.records[rid])

    def query(self, kind: Optional[str] = None, limit: Optional[int] = None, **where: Any) -> List[dict]:
        """Records of `kind` whose fields equal `where`, in file order (copies)."""
        found = (dict(r) for r in sorted(self.records.values(), key=_sort_key)
                 if (kind is None or r["kind"] == kind) and all(r.get(k) == v for k, v in where.items()))
        return list(found) if limit is None else [r for _, r in zip(range(limit), found)]

    # ---- change (inside a transaction) --------------------------------------------------
    def _writable(self) -> None:
        if self._open is None:
            raise ProjectError("changes need a transaction: `with project.transaction(author, label):`")

    def add(self, kind: str, id: Optional[str] = None, **fields: Any) -> str:
        self._writable()
        if kind not in SCHEMA or kind == "project":
            raise ProjectError(f"cannot add a {kind!r}")
        rid = id or self._new_id(kind)
        if rid in self.records:
            raise ProjectError(f"id {rid!r} already exists")
        if "order" in SCHEMA[kind][2] and "order" not in fields:
            fields["order"] = self._next_order(kind, fields)
        self.records[rid] = {"kind": kind, "id": rid, **DEFAULTS.get(kind, {}), **fields}
        return rid

    def set(self, rid: str, **fields: Any) -> None:
        self._writable()
        if "kind" in fields or "id" in fields:
            raise ProjectError("kind and id never change")
        self.records[rid] = {**self.records[rid], **fields}

    def remove(self, rid: str) -> None:
        """Removes a record and everything that refers to it (a track's clips, a clip's notes)."""
        self._writable()
        if rid == "project":
            raise ProjectError("the project record cannot be removed")
        doomed, grew = {rid}, True
        while grew:
            grew = False
            for r in self.records.values():
                refs = SCHEMA[r["kind"]][3]
                if r["id"] not in doomed and any(r[f] in doomed for f in refs):
                    doomed.add(r["id"])
                    grew = True
        for d in doomed:
            del self.records[d]

    def _new_id(self, kind: str) -> str:
        # random, so two people (or agents) adding in parallel branches never collide or
        # touch a shared counter line
        while True:
            rid = SCHEMA[kind][1] + secrets.token_hex(4)
            if rid not in self.records:
                return rid

    def _next_order(self, kind: str, fields: dict) -> float:
        scope = SCHEMA[kind][4][:-1]                       # e.g. a device is ordered within its track
        peers = [r["order"] for r in self.records.values()
                 if r["kind"] == kind and all(r.get(f) == fields.get(f) for f in scope)]
        return float(max(peers) + 1) if peers else 0.0

    # ---- transactions, undo -------------------------------------------------------------
    @contextmanager
    def transaction(self, author: str, label: str = "", dry_run: bool = False) -> Iterator[Change]:
        """All-or-nothing changes. Invalid result or an exception: nothing changes. `dry_run`:
        the change is computed (see `diff()`) and then rolled back."""
        if self._open is not None:
            raise ProjectError("a transaction is already open")
        self._open = dict(self.records)                    # records are replaced, never mutated
        change = Change(author, label, dry_run=dry_run)
        try:
            yield change
            self.validate()
        except BaseException:
            self.records = self._open
            raise
        finally:
            before, self._open = self._open, None
        for rid in sorted(before.keys() | self.records.keys()):
            old, new = before.get(rid), self.records.get(rid)
            if old != new:
                change.before[rid], change.after[rid] = old, new
        if dry_run:
            self.records = before
        elif change.before:
            self.undo_stack.append(change)
            self.redo_stack.clear()

    def _apply(self, state: Dict[str, Optional[dict]]) -> None:
        for rid, record in state.items():
            if record is None:
                self.records.pop(rid, None)
            else:
                self.records[rid] = record

    def undo(self) -> Optional[Change]:
        if not self.undo_stack:
            return None
        change = self.undo_stack.pop()
        self._apply(change.before)
        self.redo_stack.append(change)
        return change

    def redo(self) -> Optional[Change]:
        if not self.redo_stack:
            return None
        change = self.redo_stack.pop()
        self._apply(change.after)
        self.undo_stack.append(change)
        return change


# ---- blobs: binary data beside the text, named by content ------------------------------
def put_blob(directory: str | Path, data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    path = Path(directory) / "blobs" / digest
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return f"sha256:{digest}"


def get_blob(directory: str | Path, ref: str) -> bytes:
    scheme, _, digest = ref.partition(":")
    if scheme != "sha256" or len(digest) != 64 or not all(c in "0123456789abcdef" for c in digest):
        raise ProjectError(f"not a blob reference: {ref!r}")
    data = (Path(directory) / "blobs" / digest).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ProjectError(f"blob {digest[:12]} is damaged")
    return data
