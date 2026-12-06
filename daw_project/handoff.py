"""
handoff.py — getting a project's music out of the sandbox and into a DAW.

    export_midi(project, out_dir)       standard MIDI files: one per track with notes, and song.mid
    push_to_live(project, live)         adds the tracks to the set open in Ableton Live

    python daw_project/handoff.py midi <project dir> <out dir>
    python daw_project/handoff.py live <project dir> [track name ...]     # asks before it sends

MIDI files work with any DAW and need nothing running. The push goes through the repo's Live
Remote Script (harness/live_client.LiveClient, or anything with the same `send(command, params)`).
It only ever ADDS: new tracks at the end of the set, named with a prefix, holding the project's
MIDI clips and notes with the fader, pan and mute they had here. Nothing already in the set is
edited or removed, and the set's tempo is left alone unless asked. Devices are not sent: the
sound is made in Live, with Live's instruments.

This is the first adapter of its kind; other DAWs get their own (DAWproject covers three).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterable, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from project import Project, ProjectError  # noqa: E402

TICKS_PER_BEAT = 960
NOTES_PER_CALL = 400          # notes sent to Live in one command


def _midi_tracks(project: Project, only: Optional[Iterable[str]] = None) -> List[dict]:
    """The tracks worth handing off: those with unmuted MIDI clips, as
    {"track": record, "clips": [{"clip": record, "notes": [...]}]}; `only` picks by id or name."""
    wanted = None if only is None else {str(w).lower() for w in only}
    found = []
    for track in project.query("track"):
        if wanted is not None and track["id"].lower() not in wanted and track["name"].lower() not in wanted:
            continue
        clips = [{"clip": c, "notes": project.query("note", clip=c["id"])}
                 for c in project.query("clip", track=track["id"], type="midi") if not c.get("mute", False)]
        if clips:
            found.append({"track": track, "clips": clips})
    have = {f["track"]["id"].lower() for f in found} | {f["track"]["name"].lower() for f in found}
    if wanted is not None and wanted - have:
        raise ProjectError(f"no MIDI to hand off on: {sorted(wanted - have)}")
    return found


# ---- MIDI files ------------------------------------------------------------------------------
def export_midi(project: Project, out_dir: str | Path, only: Optional[Iterable[str]] = None) -> dict:
    """Writes each track's notes as a MIDI file, and all of them as song.mid (one MIDI track
    each, with the tempo and time signature). Returns {"song": path, "tracks": {name: path}}."""
    import mido

    head = project.get("project")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    def conductor() -> "mido.MidiTrack":
        track = mido.MidiTrack()
        track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(head["tempo"]), time=0))
        track.append(mido.MetaMessage("time_signature", numerator=head["time_sig"][0], denominator=head["time_sig"][1], time=0))
        return track

    def part(entry: dict) -> "mido.MidiTrack":
        events = []                                         # (tick, 0 for note-off first, message)
        for item in entry["clips"]:
            clip = item["clip"]
            for note in item["notes"]:
                start = clip["start"] + note["start"]
                end = min(start + note["length"], clip["start"] + clip["length"])   # a clip cuts its last notes
                if end > start:
                    events.append((round(start * TICKS_PER_BEAT), 1, mido.Message("note_on", note=note["pitch"], velocity=note["velocity"])))
                    events.append((round(end * TICKS_PER_BEAT), 0, mido.Message("note_off", note=note["pitch"], velocity=0)))
        track = mido.MidiTrack()
        track.append(mido.MetaMessage("track_name", name=entry["track"]["name"], time=0))
        now = 0
        for tick, _, message in sorted(events, key=lambda e: e[:2]):
            track.append(message.copy(time=tick - now))
            now = tick
        return track

    entries = _midi_tracks(project, only)
    parts = [part(entry) for entry in entries]
    written = {}
    for n, entry in enumerate(entries):
        file = mido.MidiFile(type=1, ticks_per_beat=TICKS_PER_BEAT)
        file.tracks += [conductor(), parts[n]]
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in entry["track"]["name"]).strip() or "track"
        path = out_dir / f"{n + 1:02d} {safe}.mid"
        file.save(str(path))
        written[entry["track"]["name"]] = str(path)
    song = mido.MidiFile(type=1, ticks_per_beat=TICKS_PER_BEAT)
    song.tracks += [conductor(), *parts]
    song.save(str(out_dir / "song.mid"))
    return {"song": str(out_dir / "song.mid"), "tracks": written,
            "notes": sum(len(item["notes"]) for entry in entries for item in entry["clips"])}


# ---- Ableton Live ----------------------------------------------------------------------------
def live_fader(db: float) -> float:
    """Live's 0..1 fader value for a level in dB: 0.85 is 0 dB, 1.0 is +6 dB, 40 dB per unit
    down to -18 dB (0.4). Below that Live's fader steepens and this is an approximation
    (to be calibrated against Live): a straight line from -18 dB to silence at -70 dB."""
    if db >= -18.0:
        return min(1.0, 0.85 + db / 40.0)
    return max(0.0, 0.4 * (db + 70.0) / 52.0)


def push_to_live(project: Project, live, only: Optional[Iterable[str]] = None, prefix: str = "AI ",
                 set_tempo: bool = False) -> dict:
    """Adds the project's MIDI tracks to the set open in Live, as new tracks at the end.
    `live.send(command, params)` is the Remote Script client. Returns what was added:
    {"tracks": [{"name", "index", "clips", "notes"}], "commands": n}."""
    entries = _midi_tracks(project, only)
    commands = 0

    def send(command: str, **params) -> dict:
        nonlocal commands
        commands += 1
        return live.send(command, params)

    if set_tempo:
        send("set_tempo", tempo=project.get("project")["tempo"])
    added = []
    for entry in entries:
        track = entry["track"]
        index = send("create_midi_track", index=-1)["index"]
        name = send("set_track_name", track_index=index, name=prefix + track["name"])["name"]
        send("set_track_volume", track_index=index, volume=live_fader(track.get("volume_db", 0.0)))
        send("set_track_pan", track_index=index, pan=track.get("pan", 0.0))
        if track.get("mute", False):
            send("set_track_mute", track_index=index, mute=True)
        notes_sent = 0
        for item in sorted(entry["clips"], key=lambda i: i["clip"]["start"]):
            clip = item["clip"]
            send("create_arrangement_clip", track_index=index, start_time=clip["start"], length=clip["length"])
            # Live numbers a track's arrangement clips itself: find the one just made by where it starts
            listed = send("get_arrangement_clips", track_index=index)["clips"]
            position = next((c["index"] for c in listed if abs(c["start_time"] - clip["start"]) < 0.01), None)
            if position is None:
                raise ProjectError(f"Live did not report the clip made at beat {clip['start']} on {name}")
            notes = [{"pitch": n["pitch"], "start_time": n["start"], "duration": n["length"], "velocity": n["velocity"]}
                     for n in item["notes"]]
            for i in range(0, len(notes), NOTES_PER_CALL):
                send("add_notes_to_arrangement_clip", track_index=index, clip_index=position, notes=notes[i:i + NOTES_PER_CALL])
            notes_sent += len(notes)
        added.append({"name": name, "index": index, "clips": len(entry["clips"]), "notes": notes_sent})
    return {"tracks": added, "commands": commands}


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "midi":
        print(export_midi(Project.load(sys.argv[2]), sys.argv[3]))
    elif len(sys.argv) >= 3 and sys.argv[1] == "live":
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))
        from live_client import LiveClient
        chosen = sys.argv[3:] or None
        loaded = Project.load(sys.argv[2])
        plan = _midi_tracks(loaded, chosen)
        print("This will ADD these tracks to the set open in Live (nothing existing is changed):")
        for e in plan:
            print(f"   AI {e['track']['name']}: {len(e['clips'])} clips, {sum(len(i['notes']) for i in e['clips'])} notes")
        if input("Send? [y/N] ").strip().lower() == "y":
            with LiveClient() as client:
                print(push_to_live(loaded, client, chosen))
    else:
        raise SystemExit(__doc__)
