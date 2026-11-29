"""
song.py — the API agent code calls (plan section 9, requirement 3).

One `Song` wraps a project document. Reads return plain dicts. The first edit opens a
transaction that the caller commits (or drops) when the script ends, so a whole script is one
attributed, all-or-nothing change. Engine work (render, asking a plugin for its parameters) goes
through `host`, which lets sandboxed code use the engine without holding it.

Every public method's first docstring line is its entry in `search_api`, so keep them exact.
Times are beats from the start of the song unless a name says otherwise. A note is
(pitch, start, length, velocity) with start relative to its clip. `track` arguments take a
track id or its name.
"""
from __future__ import annotations

import base64
import hashlib
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, List, Optional

from project import Change, Project, ProjectError

PLUGIN_DIRS = ("/Library/Audio/Plug-Ins/VST3", "~/Library/Audio/Plug-Ins/VST3")


def _fields(record: dict, *drop: str) -> dict:
    """A record's fields for making a copy of it: everything but its identity and `drop`."""
    return {k: v for k, v in record.items() if k not in ("kind", "id", *drop)}


class Song:
    def __init__(self, project: Project, directory: str | Path, host, author: str = "agent", label: str = ""):
        self.project, self.directory, self.host = project, Path(directory), host
        self.author, self.label = author, label
        self.new_blobs: dict = {}            # ref -> bytes, for the caller to store
        self.steps: List[str] = []           # the "undo"/"redo" calls made, for the caller to replay
        self._tx = self._change = None

    # ---- transaction plumbing (not part of the API) ---------------------------------------
    def _edit(self) -> Project:
        if self._tx is None:
            self._tx = self.project.transaction(self.author, self.label)
            self._change = self._tx.__enter__()
        return self.project

    def _commit(self) -> Optional[Change]:
        """Validates and commits the open transaction, if any."""
        if self._tx is None:
            return None
        tx, self._tx = self._tx, None
        tx.__exit__(None, None, None)
        return self._change

    def _order_at(self, kind: str, index: Optional[int], skip: Optional[str] = None, **scope: Any) -> dict:
        """The `order` field that puts a record at position `index` among its peers without
        touching them. None: no field, so Project.add puts it last."""
        if index is None:
            return {}
        peers = [r["order"] for r in self.project.query(kind, **scope) if r["id"] != skip]   # query sorts by order
        if not peers:
            return {"order": 0.0}
        if index >= len(peers):
            return {"order": peers[-1] + 1.0}
        return {"order": peers[0] - 1.0 if index <= 0 else (peers[index - 1] + peers[index]) / 2.0}

    # ---- read -----------------------------------------------------------------------------
    def info(self) -> dict:
        """Song summary: tempo, time_sig, sample_rate, master_volume_db, length_beats, counts per kind."""
        head, records = self.project.get("project"), self.project.records.values()
        counts = Counter(r["kind"] for r in records)
        return {"tempo": head["tempo"], "time_sig": head["time_sig"], "sample_rate": head.get("sample_rate"),
                "master_volume_db": head.get("master_volume_db", 0.0),
                "length_beats": max((r["start"] + r["length"] for r in records if r["kind"] == "clip"), default=0.0),
                **{kind + "s": counts[kind] for kind in ("track", "device", "clip", "note")}}

    def tracks(self) -> List[dict]:
        """All tracks in order: id, name, volume_db, pan, mute, solo, and clip/device counts."""
        owned = Counter((r["kind"], r.get("track")) for r in self.project.records.values())
        return [{**t, "solo": t.get("solo", False), "clips": owned["clip", t["id"]], "devices": owned["device", t["id"]]}
                for t in self.project.query("track")]

    def find(self, track: str) -> str:
        """Track id for a track id or name (case-insensitive); raises if missing or ambiguous."""
        if self.project.records.get(track, {}).get("kind") == "track":
            return track
        hits = [t["id"] for t in self.project.query("track") if t["name"].lower() == str(track).lower()]
        if len(hits) != 1:
            raise ProjectError(f"{len(hits)} tracks named {track!r}; have {[t['name'] for t in self.project.query('track')]}")
        return hits[0]

    def get(self, id: str) -> dict:
        """One record by id (track, device, clip, note or "project")."""
        return self.project.get(id)

    def query(self, kind: Optional[str] = None, limit: Optional[int] = None, **where: Any) -> List[dict]:
        """Records of a kind ("track", "device", "clip", "note") whose fields equal `where`, in song order."""
        return self.project.query(kind, limit, **where)

    def clips(self, track: str) -> List[dict]:
        """A track's clips by start time."""
        return self.project.query("clip", track=self.find(track))

    def notes(self, clip: str) -> List[dict]:
        """A MIDI clip's notes by start: id, pitch, start, length, velocity."""
        return self.project.query("note", clip=clip)

    def devices(self, track: str) -> List[dict]:
        """A track's devices in chain order: id, plugin, params, enabled."""
        return self.project.query("device", track=self.find(track))

    # ---- edit: song, tracks ---------------------------------------------------------------
    def set_tempo(self, bpm: float) -> None:
        """Set the tempo in BPM."""
        self._edit().set("project", tempo=float(bpm))

    def set(self, id: str, **fields: Any) -> None:
        """Set fields on any record, e.g. set(track, volume_db=-6, pan=0.2, mute=True, solo=False, name="Bass"), set(clip, start=8, mute=True, gain_db=-3), set(device, enabled=False), set("project", master_volume_db=-1)."""
        self._edit().set(id, **fields)

    def remove(self, id: str) -> None:
        """Delete a record and what belongs to it (a track's devices and clips, a clip's notes)."""
        self._edit().remove(id)

    def add_track(self, name: str, index: Optional[int] = None, **fields: Any) -> str:
        """Add a track (audio and MIDI clips both fit) at `index` (default last); returns its id."""
        return self._edit().add("track", name=name, **self._order_at("track", index), **fields)

    def move_track(self, track: str, index: int) -> None:
        """Move a track to position `index` (0 = first)."""
        tid = self.find(track)
        self._edit().set(tid, **self._order_at("track", int(index), skip=tid))

    # ---- edit: clips, notes ---------------------------------------------------------------
    def add_midi_clip(self, track: str, start: float, length: float, notes: Iterable = ()) -> str:
        """Add a MIDI clip at `start` beats, optionally with notes [(pitch, start, length, velocity)]; returns its id."""
        clip = self._edit().add("clip", track=self.find(track), start=float(start), length=float(length), type="midi")
        self.add_notes(clip, notes)
        return clip

    def add_audio_clip(self, track: str, file: str, start: float, length: Optional[float] = None,
                       offset_s: float = 0.0, gain_db: float = 0.0) -> str:
        """Add an audio file as a clip at `start` beats (default length: the whole file); returns its id."""
        path = Path(file) if Path(file).is_absolute() else self.directory / file
        if not path.exists():
            raise ProjectError(f"no audio file {path}")
        if length is None:
            import soundfile as sf
            length = (sf.info(str(path)).duration - offset_s) * self.project.get("project")["tempo"] / 60.0
        return self._edit().add("clip", track=self.find(track), start=float(start), length=float(length), type="audio",
                                file=str(file), offset=float(offset_s), gain_db=float(gain_db))

    def add_notes(self, clip: str, notes: Iterable) -> List[str]:
        """Add notes [(pitch, start, length, velocity=100)] to a MIDI clip; returns their ids."""
        ids = []
        for note in notes:
            pitch, start, length, velocity = (*note, 100)[:4]
            ids.append(self._edit().add("note", clip=clip, pitch=int(pitch), start=float(start), length=float(length),
                                        velocity=int(velocity)))
        return ids

    def quantize(self, clip: str, grid: float = 0.25, strength: float = 1.0) -> int:
        """Pull a MIDI clip's note starts toward a grid (beats; 0.25 = 16ths); returns how many moved."""
        moved = 0
        for note in self.notes(clip):
            start = note["start"] + (round(note["start"] / grid) * grid - note["start"]) * strength
            if start != note["start"]:
                self._edit().set(note["id"], start=start)
                moved += 1
        return moved

    def split_clip(self, clip: str, at: float) -> str:
        """Split a clip at song position `at` beats; returns the id of the new right-hand clip."""
        left = self.project.get(clip)
        cut = at - left["start"]
        if not 0 < cut < left["length"]:
            raise ProjectError(f"{at} is not inside clip {clip}")
        project = self._edit()
        extra = _fields(left, "start", "length", "offset")
        if left["type"] == "audio":
            extra["offset"] = left.get("offset", 0.0) + cut * 60.0 / project.get("project")["tempo"]
        right = project.add("clip", start=float(at), length=left["length"] - cut, **extra)
        project.set(clip, length=cut)
        for note in self.notes(clip):
            if note["start"] >= cut:
                project.set(note["id"], clip=right, start=note["start"] - cut)
            elif note["start"] + note["length"] > cut:
                project.set(note["id"], length=cut - note["start"])
        return right

    def duplicate(self, id: str, **changes: Any) -> str:
        """Copy a clip (with its notes) or a track (with devices, clips, notes), applying `changes` to the copy (e.g. start=16); returns the new id."""
        project, source = self._edit(), self.project.get(id)
        fields = _fields(source)
        if source["kind"] == "track":
            after = [t["id"] for t in project.query("track")].index(id) + 1
            fields.update(name=source["name"] + " copy", **self._order_at("track", after))
        copy = project.add(source["kind"], **{**fields, **changes})
        if source["kind"] == "track":
            for device in project.query("device", track=id):
                project.add("device", **{**_fields(device), "track": copy})
            for clip in project.query("clip", track=id):
                self.duplicate(clip["id"], track=copy)
        elif source["kind"] == "clip":
            for note in project.query("note", clip=id):
                project.add("note", **{**_fields(note), "clip": copy})
        return copy

    # ---- edit: devices --------------------------------------------------------------------
    def plugins(self, query: str = "") -> List[dict]:
        """Installed VST3 plugins whose name contains `query`: [{name, bundle}]."""
        found = {}
        for root in PLUGIN_DIRS:
            for bundle in sorted(Path(root).expanduser().rglob("*.vst3")):
                if query.lower() in bundle.stem.lower():
                    found.setdefault(bundle.stem, {"name": bundle.stem, "bundle": str(bundle)})
        return list(found.values())

    def add_device(self, track: str, plugin: str, params: Optional[dict] = None, preset_file: Optional[str] = None,
                   index: Optional[int] = None) -> str:
        """Add a plugin (name from plugins(), or a .vst3 path) to a track's chain, with optional params {title: 0..1} and a native preset file; returns the device id."""
        if plugin.endswith(".vst3"):
            bundle = plugin
        else:
            names = self.plugins(plugin)
            exact = [p for p in names if p["name"].lower() == plugin.lower()]
            if len(exact) != 1 and len(names) != 1:
                raise ProjectError(f"{len(names)} plugins match {plugin!r}: {[p['name'] for p in names][:12]}")
            bundle = (exact or names)[0]["bundle"]
        tid = self.find(track)
        fields: dict = {"plugin": {"format": "vst3", "bundle": bundle}, **self._order_at("device", index, track=tid)}
        if params:
            fields["params"] = dict(params)
        if preset_file:
            data = Path(preset_file).read_bytes()
            fields["state"] = "sha256:" + hashlib.sha256(data).hexdigest()
            self.new_blobs[fields["state"]] = data
        return self._edit().add("device", track=tid, **fields)

    def device_params(self, device: str) -> List[dict]:
        """The parameters a device's plugin has: [{id, title, units, default, steps, value}], value = this device's setting or the plugin default (all 0..1)."""
        record = self.project.get(device)
        mine = record.get("params", {})
        return [{**p, "value": mine.get(p["title"], mine.get(f"#{p['id']}", p["value"]))}
                for p in self.host.plugin_parameters(record["plugin"])]

    def set_params(self, device: str, **params: float) -> None:
        """Set device parameters by title (0..1), e.g. set_params(d, Drive=0.8, **{"Mix": 0.5}); use "#<id>" keys for duplicate titles."""
        self._edit().set(device, params={**self.project.get(device).get("params", {}), **params})

    # ---- engine ---------------------------------------------------------------------------
    def render(self, stems: bool = False, seconds: Optional[float] = None) -> dict:
        """Render the song as it is now (uncommitted edits included): {ok, output, analysis: {lufs_integrated, true_peak_dbtp, band_energy_fractions, ...}, delta vs the previous render, stems per track if asked}."""
        return self.host.render(self.project.dumps(), stems, seconds)

    # ---- history --------------------------------------------------------------------------
    def history(self, limit: int = 10) -> List[dict]:
        """The latest committed changes, newest first: author, label, records touched."""
        return [{"author": c.author, "label": c.label, "records": len(c.before)}
                for c in reversed(self.project.undo_stack[-limit:])]

    def undo(self) -> Optional[str]:
        """Undo the latest committed change (not this script's own edits); returns its label."""
        return self._step("undo")

    def redo(self) -> Optional[str]:
        """Redo the change last undone; returns its label."""
        return self._step("redo")

    def _step(self, name: str) -> Optional[str]:
        if self._tx is not None:
            raise ProjectError(f"{name}() must come before this script's own edits")
        change = getattr(self.project, name)()
        if change is None:
            return None
        self.steps.append(name)
        return change.label


def blob_payload(blobs: dict) -> dict:
    """New blobs as JSON-safe text, for the sandboxed runner to hand to its parent."""
    return {ref: base64.b64encode(data).decode("ascii") for ref, data in blobs.items()}
