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
import math
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, List, Optional

from project import NATIVE_KINDS, Change, Project, ProjectError

PLUGIN_DIRS = ("/Library/Audio/Plug-Ins/VST3", "~/Library/Audio/Plug-Ins/VST3")
_FROZEN_OFF = {"clip": ("mute", True), "device": ("enabled", False)}       # how freeze() switches a record off
PRESET_DIRS = ("/Library/Audio/Presets", "~/Library/Audio/Presets")       # <vendor>/<plugin>/**/*.vstpreset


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
        """Track id for a track id or name (case-insensitive); raises if missing or ambiguous. "master" gives the master chain's owner (for devices on the master)."""
        if self.project.records.get(track, {}).get("kind") == "track" or track == "project":
            return track
        if str(track).lower() == "master":
            return "project"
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
        """Set fields on any record: set(track, volume_db=-6, pan=0.2, mute=True, solo=False, name="Bass"), set(clip, start=8, mute=True), set(audio_clip, gain_db=-3, pitch=-2, source_bpm=100), set(device, enabled=False), set("project", master_volume_db=-1)."""
        self._edit().set(id, **fields)

    def remove(self, id: str) -> None:
        """Delete a record and what belongs to it (a track's devices, clips and sends; a clip's notes; a group's tracks, so use ungroup() to keep them)."""
        self._edit().remove(id)

    def add_track(self, name: str, index: Optional[int] = None, **fields: Any) -> str:
        """Add a track (audio and MIDI clips both fit) at `index` (default last); returns its id. type="return" makes a return track, type="group" a group, parent=<group id> puts it in a group."""
        return self._edit().add("track", name=name, **self._order_at("track", index), **fields)

    def group(self, tracks: Iterable[str], name: str = "Group") -> str:
        """Put tracks in a new group track (a submix with its own fader, pan and devices), placed where the first one is; returns the group's id."""
        ids = [self.find(t) for t in tracks]
        order = [t["id"] for t in self.project.query("track")]
        project = self._edit()
        group = project.add("track", name=name, type="group", **self._order_at("track", min(order.index(i) for i in ids)),
                            **{k: v for k, v in project.get(ids[0]).items() if k == "parent"})
        for tid in ids:
            project.set(tid, parent=group)
        return group

    def ungroup(self, group: str) -> None:
        """Dissolve a group: its tracks move up to where the group was and the group track (with its devices) is removed."""
        gid, project = self.find(group), self._edit()
        outer = project.get(gid).get("parent")
        for track in project.query("track", parent=gid):
            if outer:
                project.set(track["id"], parent=outer)
            else:
                project.unset(track["id"], "parent")
        project.remove(gid)

    def send(self, track: str, to: str, level_db: Optional[float] = 0.0) -> Optional[str]:
        """Set how much of a track (post-fader) goes to a return track, in dB; level_db=None removes the send. Returns the send's id."""
        source, target, project = self.find(track), self.find(to), self._edit()
        existing = project.query("send", track=source, to=target)
        if level_db is None:
            for send in existing:
                project.remove(send["id"])
            return None
        if existing:
            project.set(existing[0]["id"], level_db=float(level_db))
            return existing[0]["id"]
        return project.add("send", track=source, to=target, level_db=float(level_db))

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

    def join_clips(self, clips: Iterable[str]) -> str:
        """Merge MIDI clips on one track into the earliest of them (it grows to cover all, notes keep their song positions); returns its id. For audio, use flatten()."""
        parts = sorted((self.project.get(c) for c in clips), key=lambda c: c["start"])
        if len({c["track"] for c in parts}) != 1 or any(c["type"] != "midi" for c in parts):
            raise ProjectError("join_clips needs MIDI clips on one track")
        project, first = self._edit(), parts[0]
        for part in parts[1:]:
            for note in project.query("note", clip=part["id"]):
                project.set(note["id"], clip=first["id"], start=note["start"] + part["start"] - first["start"])
            project.remove(part["id"])
        project.set(first["id"], length=max(c["start"] + c["length"] for c in parts) - first["start"])
        return first["id"]

    def reverse_clip(self, clip: str) -> None:
        """Reverse an audio clip: the part of the file it plays is written backwards to a new file in the project, and the clip plays that."""
        record = self.project.get(clip)
        if record["type"] != "audio":
            raise ProjectError("reverse_clip needs an audio clip")
        seconds = record["length"] * 60.0 / self.project.get("project")["tempo"]
        file = self.host.reverse_audio(record["file"], record.get("offset", 0.0), seconds)
        self._edit().set(clip, file=file, offset=0.0)

    def freeze(self, track: str) -> str:
        """Render a track's clips through its devices to one audio clip on that track; the originals stay, muted and switched off, for unfreeze(). The fader, pan and sends keep working. Returns the frozen clip's id."""
        tid = self.find(track)
        if self.project.get(tid).get("frozen"):
            raise ProjectError(f"track {tid} is already frozen")
        audio = self.host.freeze_audio(self.project.dumps(), tid)
        project = self._edit()
        # switch off what was playing, marked so unfreeze puts back exactly these, exactly as they were
        for kind, (field, off) in _FROZEN_OFF.items():
            for record in project.query(kind, track=tid):
                if record.get(field, not off) != off:
                    was = {"frozen_was": record[field]} if field in record else {}
                    project.set(record["id"], **{field: off}, frozen_by=tid, **was)
        project.set(tid, frozen=True)
        beats = audio["seconds"] * project.get("project")["tempo"] / 60.0
        return project.add("clip", track=tid, start=0.0, length=beats, type="audio", file=audio["file"], frozen=True)

    def unfreeze(self, track: str) -> None:
        """Undo freeze(): remove the frozen clip and bring the original clips and devices back."""
        tid, project = self.find(track), self._edit()
        for clip in project.query("clip", track=tid, frozen=True):
            project.remove(clip["id"])
        for record in project.query(frozen_by=tid):
            field = _FROZEN_OFF[record["kind"]][0]
            if "frozen_was" in record:
                project.set(record["id"], **{field: record["frozen_was"]})
            else:
                project.unset(record["id"], field)
            project.unset(record["id"], "frozen_by", "frozen_was")
        project.unset(tid, "frozen")

    def flatten(self, track: str) -> str:
        """Replace a track's clips and devices with the one audio clip they render to (freezes first if needed); returns that clip's id."""
        tid = self.find(track)
        frozen = self.project.query("clip", track=tid, frozen=True)
        clip = frozen[0]["id"] if frozen else self.freeze(tid)
        project = self._edit()
        for record in project.query("clip", track=tid) + project.query("device", track=tid):
            if record["id"] != clip:                       # everything else on the track, muted originals included
                project.remove(record["id"])
        project.unset(clip, "frozen")
        project.unset(tid, "frozen")
        return clip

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

    def presets(self, plugin: str = "", query: str = "", limit: int = 200) -> List[dict]:
        """Installed VST3 presets, filtered by plugin name and preset name: [{name, plugin, vendor, file}]; pass `file` to add_device(preset_file=...)."""
        found = []
        for root in PRESET_DIRS:
            base = Path(root).expanduser()
            for file in sorted(base.rglob("*.vstpreset")):
                vendor, owner = (file.relative_to(base).parts[:-1] + ("", ""))[:2]
                if plugin.lower() in owner.lower() and query.lower() in file.stem.lower():
                    found.append({"name": file.stem, "plugin": owner, "vendor": vendor, "file": str(file)})
                    if len(found) >= limit:
                        return found
        return found

    def add_device(self, track: str, plugin: str, params: Optional[dict] = None, preset_file: Optional[str] = None,
                   index: Optional[int] = None) -> str:
        """Add a plugin (name from plugins(), or a .vst3 path) to a track's chain, with params {title: 0..1} and a preset file; returns the device id. "builtin:<kind>" adds an engine device (eq, utility, sampler {"file"}...; params in real units)."""
        if plugin.startswith("builtin:"):
            kind, tid = plugin.split(":", 1)[1], self.find(track)
            if kind not in NATIVE_KINDS or preset_file:
                raise ProjectError(f"built-in devices are {NATIVE_KINDS} and take params only")
            return self._edit().add("device", track=tid, plugin={"format": "native", "kind": kind},
                                    params=dict(params or {}), **self._order_at("device", index, track=tid))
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

    # ---- trying parts for a section -------------------------------------------------------
    def section(self, start: float, end: float) -> dict:
        """What a new part from `start` to `end` beats must fit, read from the song: {name (key), scale, roots (pitch class per bar), groove (16 weights: where the mix hits), sounds (tracks to borrow a sound from), left_out}. Rendered once, then reused."""
        return self.host.section_context(self.project.dumps(), start, end)

    def try_parts(self, start: float, end: float, candidates: Iterable[dict], keep: int = 3) -> dict:
        """Render and score up to 64 candidate parts without changing the song. Candidate: {name, role, notes: [(pitch, start in section, length, velocity)], sound: {like: track} or {devices}}. Returns {results, offered (indices), settled, per_minute}."""
        candidates = [self._by_id(c) for c in candidates]
        found = self.host.try_parts(self.project.dumps(), start, end, candidates, keep)
        for result, candidate in zip(found["results"], candidates):
            result["candidate"] = candidate
        return found

    def _by_id(self, candidate: dict) -> dict:
        """A candidate whose borrowed sound names its track by id (scripts may give a name)."""
        sound = candidate.get("sound") if isinstance(candidate, dict) else None
        if isinstance(sound, dict) and isinstance(sound.get("like"), str):
            return {**candidate, "sound": {**sound, "like": self.find(sound["like"])}}
        return dict(candidate) if isinstance(candidate, dict) else candidate

    def add_part(self, candidate: dict, start: float, end: float, volume_db: Optional[float] = None) -> str:
        """Write a candidate (as given to try_parts) into the song as a new track with its sound and one clip from `start` to `end` beats; `volume_db`: its fader, e.g. a result's suggested_volume_db. Returns the track id."""
        import search                                      # here, not at the top: it brings the renderer with it
        start, end = float(start), float(end)
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
            raise ProjectError("a part runs from a start beat to a later end beat")
        candidate = search.checked([self._by_id(candidate)], end - start)[0]
        if volume_db is not None:
            candidate["volume_db"] = max(-120.0, min(12.0, float(volume_db)))
        return search.write_part(self._edit(), candidate, start, end)

    # ---- automation -----------------------------------------------------------------------
    def _automated(self, target: str) -> str:
        """The record automation belongs to: a device or send id as given, else a track or "master"."""
        return target if self.project.records.get(target, {}).get("kind") in ("device", "send") else self.find(target)

    def automate(self, target: str, param: str, points: Iterable) -> List[str]:
        """Replace a parameter's automation with points [(beat, value)]: straight lines between them, held outside; [] removes it. target: a track (volume_db, pan), a send id (level_db), "master" (master_volume_db) or a device id (plugin parameter title or "#id", 0..1)."""
        owner, project = self._automated(target), self._edit()
        for point in project.query("point", target=owner, param=param):
            project.remove(point["id"])
        try:
            curve = [(float(time), float(value)) for time, value in points]
        except (OverflowError, TypeError, ValueError) as e:
            raise ProjectError(f"automation points are (beat, value) numbers: {e}") from None
        if not all(math.isfinite(number) for point in curve for number in point):
            raise ProjectError("automation points must be finite numbers")
        # ids that keep the order given: two points at one time are a step, and its direction is their order
        stem = project._new_id("point")
        return [project.add("point", id=f"{stem}_{n:05d}", target=owner, param=param, time=time, value=value)
                for n, (time, value) in enumerate(curve)]

    def automation(self, target: str) -> dict:
        """A track's, send's, device's or "master"'s automation: {param: [(beat, value)]}."""
        found: dict = {}
        for point in self.project.query("point", target=self._automated(target)):
            found.setdefault(point["param"], []).append((point["time"], point["value"]))
        return found

    # ---- real-time playback ---------------------------------------------------------------
    def play(self, start: Optional[float] = None) -> dict:
        """Play the song in real time as it is now (uncommitted edits included) from `start` beats (default: where it is); returns {beats, seconds, playing}."""
        return self.host.play(self.project.dumps(), None if start is None else float(start))

    def stop(self) -> dict:
        """Stop real-time playback; returns {beats, seconds, playing}."""
        return self.host.stop()

    def seek(self, beats: float) -> dict:
        """Move the playhead to `beats` (playing or stopped); returns {beats, seconds, playing}."""
        return self.host.seek(self.project.dumps(), float(beats))

    def position(self) -> dict:
        """Where the playhead is: {beats, seconds, playing}."""
        return self.host.position()

    # ---- handing off to a DAW -------------------------------------------------------------
    def export_midi(self, tracks: Optional[Iterable[str]] = None) -> dict:
        """Write MIDI files of the song as it is now (all tracks with notes, or the ones named): {song: path, tracks: {name: path}, notes}. They open in any DAW."""
        return self.host.export_midi(self.project.dumps(), None if tracks is None else list(tracks))

    def push_to_live(self, tracks: Optional[Iterable[str]] = None) -> dict:
        """Add the song's MIDI tracks (all, or the ones named) to the set open in Ableton Live as new tracks named "AI ..."; nothing already there is changed. Only where the user has switched pushing on."""
        return self.host.push_to_live(self.project.dumps(), None if tracks is None else list(tracks))

    def recommend(self, tracks: Iterable[str], request: str) -> dict:
        """Put the named tracks (best first) into the "Recs" group of the set open in Ableton Live, muted, each with its notes, fader and borrowed sound; nothing else there is touched. `request`: the producer's ask, used for the names."""
        return self.host.recommend(self.project.dumps(), [self.find(t) for t in tracks], request)

    def recs_outcomes(self) -> dict:
        """What the producer did with the parts last put in Recs: each kept, edited, deleted or untouched, read from Live."""
        return self.host.recs_outcomes()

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
