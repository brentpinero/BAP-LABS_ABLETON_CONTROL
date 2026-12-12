"""
project.py — the native project document (plan section 9, Phase 2).

A project is a directory:
    project.jsonl      one entity per line, canonical order, UTF-8
    history.jsonl      the undo/redo stacks (who changed what), so undo survives a restart
    blobs/<sha256>     plugin state and other binary data, named by content hash

Why JSON Lines: Tracktion's own edit XML changes 48 of 100 lines on a no-op load -> save and
49 lines for one added note (bridge_bench.py --only edit_format, 2026-11-21), and keeps
plugin state inline as base64.
Here every entity is one line with a stable ID, so a one-note edit is a one-line diff, and
there is exactly one way to write a project, so load -> save is byte-identical.

Entities (`kind`), each with a unique `id`; times are in beats:
    project  tempo, time_sig, sample_rate, master_volume_db?, pan_law? "-3" (default: -3 dB
             at centre) | "0+3" (Live's: 0 dB at centre)          (exactly one, id "project")
    track    name, order, volume_db, pan, mute, solo?, type? "group" | "return" (absent: a
             normal track), parent? (the group track it sits in)
    send     track, to (a return track), level_db                 (post-fader)
    device   track (a track, or "project" for the master chain), order, plugin {format, bundle,
             class_name}, state "sha256:<hex>"? (its native preset), params {title or "#id":
             0..1}? (applied on top of the state), enabled?
    clip     track, start, length, type "midi" | "audio", mute?; audio: file, offset? (seconds
             into the file), gain_db?, pitch? (semitones), source_bpm? (the file's tempo: the clip
             then follows the song's)
    note     clip, start, length, pitch, velocity
    point    target (a track, send, device or "project"), param, time, value: one automation
             point. A parameter that has points follows them (straight lines between points,
             held before the first and after the last) instead of its plain field. Params: a
             track's volume_db and pan, a send's level_db, the project's master_volume_db, and
             a device's plugin parameters by title or "#id" (0..1).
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
from typing import Any, Dict, Iterator, List, NamedTuple, Optional

FORMAT = 1
FILE = "project.jsonl"
NATIVE_KINDS = ("passthrough", "utility", "eq", "compressor", "saturator", "ducker", "sampler")     # the engine's own devices (daw_engine/devices.h)
KEYED_KINDS = ("compressor", "ducker")       # devices whose "sidechain" names the track that keys them (tapped after its fader)
HISTORY = "history.jsonl"       # undo/redo stacks; local working state, safe to delete or gitignore
HISTORY_LIMIT = 200
# what automation points may drive, per kind of target (a device: any parameter of its plugin)
AUTOMATABLE = {"track": ("volume_db", "pan"), "send": ("level_db",), "project": ("master_volume_db",)}
TRACK_TYPES = ("audio", "group", "return")     # "audio" (the default, may be absent) holds clips
HISTORY_RECORDS = 30_000        # about 5 MB; the file is read on every load, so it stays small

class Kind(NamedTuple):
    rank: int            # file order of the kind
    prefix: str          # of generated ids
    required: dict       # field -> type
    refs: dict           # reference field -> the kinds it may point to (optional unless required)
    order_by: tuple      # fields that order its lines within the kind
    defaults: dict = {}  # fields a new record gets unless given


_NUM = (int, float)
SCHEMA: Dict[str, Kind] = {
    "project": Kind(0, "", {"format": int, "tempo": _NUM, "time_sig": list}, {}, ()),
    "track":   Kind(1, "t", {"name": str, "order": _NUM}, {"parent": ("track",)}, ("order",),
                    {"volume_db": 0.0, "pan": 0.0, "mute": False}),
    "device":  Kind(2, "d", {"track": str, "order": _NUM, "plugin": dict},
                    {"track": ("track", "project"), "sidechain": ("track",)}, ("track", "order")),
    "clip":    Kind(3, "c", {"track": str, "start": _NUM, "length": _NUM, "type": str}, {"track": ("track",)},
                    ("track", "start")),
    "note":    Kind(4, "n", {"clip": str, "start": _NUM, "length": _NUM, "pitch": int, "velocity": int},
                    {"clip": ("clip",)}, ("clip", "start", "pitch")),
    "send":    Kind(5, "s", {"track": str, "to": str, "level_db": _NUM}, {"track": ("track",), "to": ("track",)},
                    ("track", "to")),
    "point":   Kind(6, "p", {"target": str, "param": str, "time": _NUM, "value": _NUM},
                    {"target": ("track", "device", "send", "project")}, ("target", "param", "time")),
}
# kinds something else can refer to: only removing one of these can orphan other records
_REFERENCED = {target for kind in SCHEMA.values() for targets in kind.refs.values() for target in targets}


class ProjectError(ValueError):
    """The document is not a valid project (bad line, missing field, dangling reference)."""


def _line(record: dict) -> str:
    """The one canonical spelling of a record: kind and id first, the rest sorted."""
    rest = {k: record[k] for k in sorted(record) if k not in ("kind", "id")}
    return json.dumps({"kind": record["kind"], "id": record["id"], **rest},
                      ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _sort_key(record: dict) -> tuple:
    kind = SCHEMA[record["kind"]]
    return (kind.rank, *(record[f] for f in kind.order_by), record["id"])


def _check(record: dict, records: Dict[str, dict]) -> None:
    kind, rid = record.get("kind"), record.get("id")
    if kind not in SCHEMA or not isinstance(rid, str) or not rid:
        raise ProjectError(f"record needs a known kind and an id: {record!r}")
    for name, types in SCHEMA[kind].required.items():
        value = record.get(name)
        if not isinstance(value, types) or isinstance(value, bool):
            raise ProjectError(f"{rid}: field {name!r} missing or not {types}")
        if isinstance(value, float) and not math.isfinite(value):
            raise ProjectError(f"{rid}: field {name!r} is not finite")
    for name, targets in SCHEMA[kind].refs.items():
        if record.get(name) is None and name not in SCHEMA[kind].required:
            continue
        if records.get(record[name], {}).get("kind") not in targets:
            raise ProjectError(f"{rid}: {name} {record[name]!r} is not a {' or '.join(targets)}")
    if kind == "track" and record.get("type", "audio") not in TRACK_TYPES:
        raise ProjectError(f"{rid}: track type {record['type']!r} is not one of {TRACK_TYPES}")
    # what a reference may point at, beyond its kind
    if kind == "track" and record.get("parent") is not None:
        seen, up = {rid}, record["parent"]
        while up is not None:                              # groups nest, but never in a circle
            if up in seen or records[up].get("type") != "group":
                raise ProjectError(f"{rid}: parent {record['parent']!r} is not a group above it")
            seen.add(up)
            up = records[up].get("parent")
    if kind == "point":
        allowed = AUTOMATABLE.get(records[record["target"]]["kind"])      # None: a device, any of its plugin's parameters
        if allowed is not None and record["param"] not in allowed:
            raise ProjectError(f"{rid}: {record['param']!r} cannot be automated on a {records[record['target']]['kind']}; {allowed} can")
    if kind == "device" and record.get("sidechain") is not None:
        key = records[record["sidechain"]]
        if record["plugin"].get("kind") not in KEYED_KINDS or key.get("type") == "group" or key["id"] == record["track"]:
            raise ProjectError(f"{rid}: only a built-in {' or '.join(KEYED_KINDS)} takes a key, from an audio or return track other than its own")
    if kind == "send" and (records[record["to"]].get("type") != "return" or record["to"] == record["track"]):
        raise ProjectError(f"{rid}: a send goes to a return track other than its own")


@dataclass
class Change:
    """One committed (or dry-run) transaction: who, why, and each touched record before/after."""
    author: str
    label: str
    before: Dict[str, Optional[dict]] = field(default_factory=dict)
    after: Dict[str, Optional[dict]] = field(default_factory=dict)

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
        project = cls.loads((Path(directory) / FILE).read_text(encoding="utf-8"))
        history = Path(directory) / HISTORY
        if history.exists():
            project.loads_history(history.read_text(encoding="utf-8"))
        return project

    def save(self, directory: str | Path) -> Path:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / FILE
        path.write_text(self.dumps(), encoding="utf-8")
        (directory / HISTORY).write_text(self.dumps_history(), encoding="utf-8")
        return path

    def dumps_history(self) -> str:
        """The undo and redo stacks, one change per line. Only the newest undos are kept: at most
        HISTORY_LIMIT changes and about HISTORY_RECORDS touched records (the newest always stays)."""
        kept, records = [], 0
        for change in reversed(self.undo_stack[-HISTORY_LIMIT:]):
            records += len(change.before)
            if kept and records > HISTORY_RECORDS:
                break
            kept.append(change)
        lines = [json.dumps({"stack": stack, "author": c.author, "label": c.label, "before": c.before, "after": c.after},
                            ensure_ascii=False, separators=(",", ":"))
                 for stack, changes in (("undo", reversed(kept)), ("redo", self.redo_stack))
                 for c in changes]
        return "".join(line + "\n" for line in lines)

    def loads_history(self, text: str) -> None:
        self.undo_stack, self.redo_stack = [], []
        for line in text.splitlines():
            entry = json.loads(line)
            stack = self.undo_stack if entry["stack"] == "undo" else self.redo_stack
            stack.append(Change(entry["author"], entry["label"], entry["before"], entry["after"]))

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
        found = sorted((r for r in self.records.values()
                        if (kind is None or r["kind"] == kind) and all(r.get(k) == v for k, v in where.items())),
                       key=_sort_key)
        return [dict(r) for r in found[:limit]]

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
        if "order" in SCHEMA[kind].required and "order" not in fields:
            fields["order"] = self._next_order(kind, fields)
        self.records[rid] = {"kind": kind, "id": rid, **SCHEMA[kind].defaults, **fields}
        return rid

    def set(self, rid: str, **fields: Any) -> None:
        self._writable()
        if "kind" in fields or "id" in fields:
            raise ProjectError("kind and id never change")
        self.records[rid] = {**self.records[rid], **fields}

    def unset(self, rid: str, *names: str) -> None:
        """Drops optional fields from a record (its line gets shorter; nothing is set to null)."""
        self._writable()
        self.records[rid] = {k: v for k, v in self.records[rid].items() if k not in names or k in ("kind", "id")}

    def remove(self, rid: str) -> None:
        """Removes a record and everything that refers to it (a track's clips, a clip's notes)."""
        self._writable()
        if rid == "project":
            raise ProjectError("the project record cannot be removed")
        doomed, grew = {rid}, self.records[rid]["kind"] in _REFERENCED
        while grew:
            grew = False
            for r in self.records.values():
                if r["id"] not in doomed and any(r.get(f) in doomed for f in SCHEMA[r["kind"]].refs):
                    doomed.add(r["id"])
                    grew = True
        for d in doomed:
            del self.records[d]

    def _new_id(self, kind: str) -> str:
        # random, so two people (or agents) adding in parallel branches never collide or
        # touch a shared counter line
        while True:
            rid = SCHEMA[kind].prefix + secrets.token_hex(4)
            if rid not in self.records:
                return rid

    def _next_order(self, kind: str, fields: dict) -> float:
        scope = SCHEMA[kind].order_by[:-1]                     # e.g. a device is ordered within its track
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
        change = Change(author, label)
        try:
            yield change
            # records are replaced, never mutated, so identity finds what was touched. Checking
            # only those is enough: removal cascades, and a changed reference is a touched record.
            touched = [rid for rid in self._open.keys() | self.records.keys()
                       if self._open.get(rid) is not self.records.get(rid)]
            for rid in sorted(touched):
                old, new = self._open.get(rid), self.records.get(rid)
                if old != new:
                    change.before[rid], change.after[rid] = old, new
                    if new is not None:
                        _check(new, self.records)
        except BaseException:
            self.records = self._open
            raise
        finally:
            before, self._open = self._open, None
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

    def _step(self, source: List[Change], target: List[Change], side: str) -> Optional[Change]:
        if self._open is not None:
            raise ProjectError("undo and redo cannot run inside an open transaction")
        if not source:
            return None
        change = source.pop()
        self._apply(getattr(change, side))
        target.append(change)
        return change

    def undo(self) -> Optional[Change]:
        return self._step(self.undo_stack, self.redo_stack, "before")

    def redo(self) -> Optional[Change]:
        return self._step(self.redo_stack, self.undo_stack, "after")

    def adopt(self, other: "Project", author: str, label: str = "") -> Change:
        """Takes `other`'s records as one change on this project's history. For a document that
        was edited elsewhere (a sandboxed script): whatever differs is recorded, however it was made."""
        change = Change(author, label)
        for rid in self.records.keys() | other.records.keys():
            old, new = self.records.get(rid), other.records.get(rid)
            if old != new:
                change.before[rid], change.after[rid] = old, new
        if change.before:
            self.records = dict(other.records)
            self.undo_stack.append(change)
            self.redo_stack.clear()
        return change


# ---- blobs: binary data beside the text, named by content ------------------------------
def put_blob(directory: str | Path, data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    path = Path(directory) / "blobs" / digest
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return f"sha256:{digest}"


def blob_path(directory: str | Path, ref: str) -> Path:
    scheme, _, digest = ref.partition(":")
    if scheme != "sha256" or len(digest) != 64 or not all(c in "0123456789abcdef" for c in digest):
        raise ProjectError(f"not a blob reference: {ref!r}")
    return Path(directory) / "blobs" / digest


def get_blob(directory: str | Path, ref: str) -> bytes:
    path = blob_path(directory, ref)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != path.name:
        raise ProjectError(f"blob {path.name[:12]} is damaged")
    return data
