"""
live_mirror.py — keeps the project a copy of the set that is open in Live.

The copy starts from the set's saved file (als_import: plugin state, device settings, audio
clips, automation) and is then kept in step with what Live reports about the open set
(the Remote Script's `get_set_snapshot`): tempo, each track's name, mute, solo, fader, pan and
sends, which devices are switched on, and every MIDI clip with its notes. Differences are
applied as ordinary transactions authored "live", so the project's history shows what was
changed in Live and when.

What Live cannot report (a plugin's state, a device added since the last save, audio clips that
were moved) is not guessed: `sync` lists it under "stale", meaning "not in the copy until the set
is saved". A set that was never saved has no file, so its copy is built from the snapshot alone:
tracks, mixer, MIDI clips and notes, with every device a placeholder.

The mirror only reads from Live. It never saves, selects or changes anything there.

    python daw_project/live_mirror.py <project dir> [--every 2.0] [--once]
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import als_import  # noqa: E402
from als_import import FADER_FLOOR_DB  # noqa: E402
from project import Project  # noqa: E402

AUTHOR = "live"
DB_STEP = 0.05                    # Live shows levels to 0.1 dB: a smaller difference is not a change
PAN_STEP = 0.005
BEAT_STEP = 1e-6


def level_db(text: Optional[str]) -> Optional[float]:
    """The level in a fader's or send's display text ("-6.0 dB", "-inf dB"), or None if it holds none."""
    if not text:
        return None
    if "inf" in text.lower():
        return FADER_FLOOR_DB
    found = re.search(r"[-+]?\d+(?:\.\d+)?", text.replace("−", "-"))
    return max(FADER_FLOOR_DB, float(found.group())) if found else None


def flat_devices(devices: list, on: bool = True) -> list:
    """A track's devices as the importer lays them out: a rack with one chain is just its devices,
    and they are off when the rack is."""
    out = []
    for device in devices:
        chains = device.get("chains")
        if chains is not None and len(chains) == 1:
            out += flat_devices(chains[0]["devices"], on and bool(device["enabled"]))
        else:
            out.append({**device, "enabled": on and bool(device["enabled"])})
    return out


def midi_clips(track: dict) -> dict:
    """A snapshot track's MIDI clips as the project holds them: {(start, length): (muted, notes)},
    the notes as sorted (start, pitch, length, velocity) with the clip's loop played out."""
    out = {}
    for clip in track.get("clips", []):
        if clip.get("type") != "midi":
            continue
        start, length = float(clip["start"]), float(clip["end"]) - float(clip["start"])
        loop_start = float(clip.get("loop_start") or 0.0)
        relative = float(clip.get("start_marker") or loop_start) - loop_start
        notes = []
        for at, content, span in als_import._passes(length, bool(clip.get("looping")), loop_start,
                                                    float(clip.get("loop_end") or 0.0), relative):
            for n in clip.get("notes", []):
                if not n.get("mute") and content <= n["start"] < content + span:
                    begin = at + n["start"] - content
                    notes.append((round(begin, 6), int(n["pitch"]), round(min(n["length"], length - begin), 6),
                                  max(1, min(127, round(n["velocity"])))))
        out[(round(start, 6), round(length, 6))] = (bool(clip.get("muted")), sorted(notes))
    return out


def _pairs(project: Project, snapshot: dict) -> tuple:
    """Which project track is which track of the open set: ([(record, snapshot track)], [stale]).
    By place when the two hold the same tracks in the same order, else by a name only one track has."""
    ours = project.query("track")
    regular = [t for t in ours if t.get("type", "audio") != "return"]
    returns = [t for t in ours if t.get("type", "audio") == "return"]
    stale, pairs = [], []

    def kind(record):
        return "group" if record.get("type", "audio") == "group" else "regular"

    for mine, theirs, what in ((regular, snapshot.get("tracks", []), "tracks"), (returns, snapshot.get("returns", []), "return tracks")):
        if len(mine) == len(theirs) and all(what != "tracks" or kind(m) == t["kind"] for m, t in zip(mine, theirs)):
            pairs += list(zip(mine, theirs))
            continue
        stale.append(f"{what} were added, removed or moved ({len(theirs)} in Live, {len(mine)} in the copy)")
        by_name: dict = {}
        for m in mine:
            by_name.setdefault(m["name"], []).append(m)
        names = [t["name"] for t in theirs]
        pairs += [(by_name[t["name"]][0], t) for t in theirs if names.count(t["name"]) == 1 and len(by_name.get(t["name"], [])) == 1]
    return pairs, stale


def sync(project: Project, snapshot: dict) -> dict:
    """Brings the project in step with a snapshot of the open set, in one transaction authored
    "live" (none when nothing differs): {"changes": [what was changed], "stale": [what could not be]}."""
    pairs, stale = _pairs(project, snapshot)
    returns = [t["id"] for t in project.query("track") if t.get("type", "audio") == "return"]
    changes, edits = [], []          # edits: callables run inside the transaction
    automated = {(point["target"], point["param"]) for point in project.query("point")}

    def setting(record: dict, field: str, value, label: str, step: float = 0.0) -> None:
        if (record["id"], field) in automated:             # Live shows where the curve is now, not a setting
            return
        now = record.get(field)
        same = now == value if step == 0.0 or now is None else abs(now - value) <= step
        if not same:
            edits.append(lambda: project.set(record["id"], **{field: value}))
            changes.append(f"{label}: {field} {now!r} -> {value!r}")

    head = project.get("project")
    setting(head, "tempo", float(snapshot["tempo"]), "project", 1e-6)
    master = level_db(snapshot.get("master", {}).get("mixer", {}).get("volume_text"))
    if master is not None:
        setting(head, "master_volume_db", master, "project", DB_STEP)

    for record, live in pairs:
        tid, label, mixer = record["id"], f"track {live['name']!r}", live["mixer"]
        setting(record, "name", live["name"], label)
        setting({**record, "mute": record.get("mute", False)}, "mute", bool(live["mute"]), label)
        setting({**record, "solo": record.get("solo", False)}, "solo", bool(live["solo"]), label)
        setting(record, "pan", float(mixer["pan"]), label, PAN_STEP)
        if (volume := level_db(mixer.get("volume_text"))) is not None:
            setting(record, "volume_db", volume, label, DB_STEP)

        # sends: one per return, in Live's order; a send that is off need not exist in the project
        existing = {s["to"]: s for s in project.query("send", track=tid)}
        for i, text in enumerate(mixer.get("send_texts") or []):
            level = level_db(text)
            if level is None or i >= len(returns) or returns[i] == tid:
                continue
            if returns[i] in existing:
                setting(existing[returns[i]], "level_db", level, f"{label} send {i + 1}", DB_STEP)
            elif level > FADER_FLOOR_DB + 1:
                edits.append(lambda tid=tid, to=returns[i], level=level: project.add("send", track=tid, to=to, level_db=level))
                changes.append(f"{label} send {i + 1}: on at {level} dB")

        # devices: Live says which are switched on; anything else about them needs the saved set
        devices, theirs = project.query("device", track=tid), flat_devices(live.get("devices", []))
        if len(devices) != len(theirs):
            stale.append(f"{label}: devices were added or removed ({len(theirs)} in Live, {len(devices)} in the copy)")
        else:
            for device, shown in zip(devices, theirs):
                field = "was_enabled" if "was_enabled" in device else "enabled"      # a placeholder stays off in the copy
                setting({**device, field: device.get(field, True)}, field, bool(shown["enabled"]),
                        f"{label} device {shown['name']!r}")

        if live["kind"] != "regular" or "clips" not in live:
            continue
        # MIDI clips: Live reports every note, so a clip that differs is written again
        wanted = midi_clips(live)
        have = {}
        for clip in project.query("clip", track=tid, type="midi"):
            notes = sorted((round(n["start"], 6), n["pitch"], round(n["length"], 6), n["velocity"]) for n in project.query("note", clip=clip["id"]))
            have[(round(clip["start"], 6), round(clip["length"], 6))] = (clip["id"], bool(clip.get("mute", False)), notes)
        for key, (cid, muted, notes) in have.items():
            if key not in wanted or wanted[key] != (muted, notes):
                edits.append(lambda cid=cid: project.remove(cid))
                if key not in wanted:
                    changes.append(f"{label}: MIDI clip at beat {key[0]:g} removed")
        for key, (muted, notes) in wanted.items():
            if key in have and have[key][1:] == (muted, notes):
                continue

            def write(tid=tid, key=key, muted=muted, notes=notes) -> None:
                cid = project.add("clip", track=tid, start=key[0], length=key[1], type="midi", **({"mute": True} if muted else {}))
                for begin, pitch, length, velocity in notes:
                    project.add("note", clip=cid, start=begin, pitch=pitch, length=length, velocity=velocity)

            edits.append(write)
            changes.append(f"{label}: MIDI clip at beat {key[0]:g} {'changed' if key in have else 'added'} ({len(notes)} notes)")

        # audio clips: Live gives their place but not their warp markers or fades
        audio = sorted((round(float(c["start"]), 3), round(float(c["end"]) - float(c["start"]), 3)) for c in live["clips"] if c.get("type") == "audio")
        mine = sorted((round(c["start"], 3), round(c["length"], 3)) for c in project.query("clip", track=tid, type="audio"))
        if not live.get("midi") and len(audio) != len(mine):
            stale.append(f"{label}: audio clips were added or removed ({len(audio)} in Live, {len(mine)} in the copy)")
        elif not live.get("midi") and any(abs(a[0] - b[0]) > 0.01 or abs(a[1] - b[1]) > 0.01 for a, b in zip(audio, mine)):
            stale.append(f"{label}: audio clips were moved or resized")

    if edits:
        with project.transaction(AUTHOR, f"{len(changes)} changes in Live"):
            for edit in edits:
                edit()
    return {"changes": changes, "stale": stale}


def from_snapshot(snapshot: dict) -> Project:
    """A project for a set that has no saved file: its tracks, groups and returns in Live's order
    with every device a placeholder. `sync` then fills in the mixer, clips and notes."""
    project = Project.new(tempo=float(snapshot["tempo"]))
    with project.transaction(AUTHOR, "the open set, never saved"):
        project.set("project", pan_law="0+3", time_sig=list(snapshot.get("time_sig", [4, 4])))
        ids = []
        for order, track in enumerate(snapshot.get("tracks", []) + snapshot.get("returns", [])):
            kind = {"group": "group", "return": "return"}.get(track["kind"])
            parent = track.get("group", -1)
            tid = project.add("track", name=track["name"], order=float(order), volume_db=0.0, pan=0.0, mute=False,
                              **({"type": kind} if kind else {}),
                              **({"parent": ids[parent]} if parent is not None and 0 <= parent < len(ids) else {}))
            ids.append(tid)
            for n, device in enumerate(flat_devices(track.get("devices", []))):
                project.add("device", track=tid, order=float(n), enabled=False, was_enabled=bool(device["enabled"]),
                            plugin={"format": "live", "name": device.get("class_name") or device["name"]})
    return project


class Mirror:
    """The copy of the open set in `directory`, kept in step through a Live client (harness/live_client.py)."""

    def __init__(self, client, directory: str | Path):
        self.client, self.directory = client, Path(directory)
        self.project: Optional[Project] = None
        self.source = ""

    def snapshot(self) -> dict:
        return self.client.send("get_set_snapshot", {"params": "none"})

    def start(self) -> dict:
        """Builds the copy (from the saved set, or from Live alone for a set never saved) and
        brings it in step: {"source", "changes", "stale"}."""
        snapshot = self.snapshot()
        self.source = snapshot.get("file_path") or ""
        if (self.directory / "project.jsonl").exists():
            self.project = Project.load(self.directory)
        elif self.source and Path(self.source).is_file():
            als_import.import_als(Path(self.source), self.directory)
            self.project = Project.load(self.directory)
        else:
            self.project = from_snapshot(snapshot)
        return {"source": self.source or "Live alone (the set was never saved)", **self.step(snapshot)}

    def step(self, snapshot: Optional[dict] = None) -> dict:
        """One look at Live: applies what differs and saves the project if anything did."""
        result = sync(self.project, snapshot or self.snapshot())
        if result["changes"] or not (self.directory / "project.jsonl").exists():
            self.project.save(self.directory)
        return result

    def watch(self, every: float = 2.0, rounds: Optional[int] = None, report=print) -> None:
        done = 0
        while rounds is None or done < rounds:
            began = time.time()
            result = self.step()
            for change in result["changes"]:
                report(f"[{time.strftime('%H:%M:%S')}] {change}")
            done += 1
            time.sleep(max(0.0, every - (time.time() - began)))


def main(argv: list) -> int:
    from harness.live_client import LiveClient
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("directory", type=Path)
    ap.add_argument("--every", type=float, default=2.0, help="seconds between looks at Live")
    ap.add_argument("--once", action="store_true", help="build the copy, bring it in step once, and stop")
    args = ap.parse_args(argv)
    with LiveClient(timeout=30) as client:
        mirror = Mirror(client, args.directory)
        first = mirror.start()
        print(f"copy of {first['source']}: {len(first['changes'])} differences applied, {len(first['stale'])} need the set saved")
        for line in first["stale"]:
            print(f"  not in the copy until the set is saved: {line}")
        if not args.once:
            mirror.watch(args.every)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
