"""
test_live_mirror.py — the copy follows what Live reports (a stand-in for Live; no Live needed).

    pytest daw_project/test_live_mirror.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import live_mirror as lm  # noqa: E402
from project import Project  # noqa: E402


def track(name, kind="regular", group=-1, volume="0.0 dB", pan=0.0, sends=("-inf dB",), devices=(), clips=(), midi=True, **more):
    out = {"kind": kind, "name": name, "mute": False, "solo": False, "arm": False,
           "mixer": {"volume": 0.85, "pan": pan, "sends": [0.0] * len(sends), "volume_text": volume, "send_texts": list(sends)},
           "devices": list(devices), **more}
    if kind in ("regular", "group"):
        out.update(group=group, midi=midi)
        if kind == "regular":
            out["clips"] = list(clips)
    return out


def midi(start, end, notes, **more):
    return {"type": "midi", "name": "", "start": start, "end": end, "length": end - start, "muted": False, "looping": False,
            "loop_start": 0.0, "loop_end": end - start, "start_marker": 0.0, "end_marker": end - start,
            "notes": [{"pitch": p, "start": s, "length": d, "velocity": v, "mute": False} for p, s, d, v in notes], **more}


def device(name, class_name, enabled=True, chains=None):
    return {"name": name, "class_name": class_name, "enabled": enabled, **({"chains": chains} if chains is not None else {})}


def snapshot():
    return {"tempo": 126.0, "time_sig": [4, 4], "file_path": "", "track_count": 3, "first": 0,
            "tracks": [track("Drums", kind="group"),
                       track("Kick", group=0, volume="-6.0 dB", sends=("-12.0 dB",), devices=[device("Utility", "StereoGain")],
                             clips=[midi(4.0, 8.0, [(36, 0.0, 0.25, 100.0), (36, 1.0, 0.25, 90.0)])]),
                       track("Bass", devices=[device("Rack", "AudioEffectGroupDevice", chains=[{"name": "a", "mute": False, "devices": [
                           device("EQ Eight", "Eq8"), device("Saturator", "Saturator", enabled=False)]}])])],
            "returns": [track("A-Reverb", kind="return", sends=())],
            "master": track("Master", kind="master", volume="-1.5 dB", sends=())}


def notes_of(project, name):
    tid = project.query("track", name=name)[0]["id"]
    return [[(n["pitch"], n["start"], n["length"], n["velocity"]) for n in project.query("note", clip=c["id"])]
            for c in project.query("clip", track=tid)]


def test_levels_are_read_from_what_live_shows():
    assert lm.level_db("-6.0 dB") == -6.0 and lm.level_db("0.00 dB") == 0.0 and lm.level_db("6.0 dB") == 6.0
    assert lm.level_db("-inf dB") == lm.FADER_FLOOR_DB and lm.level_db("-90.0 dB") == lm.FADER_FLOOR_DB
    assert lm.level_db(None) is None and lm.level_db("") is None and lm.level_db("off") is None


def test_a_set_never_saved_is_copied_from_live_alone():
    project = lm.from_snapshot(snapshot())
    result = lm.sync(project, snapshot())
    tracks = project.query("track")
    assert [(t["name"], t.get("type", "audio")) for t in tracks] == [("Drums", "group"), ("Kick", "audio"), ("Bass", "audio"), ("A-Reverb", "return")]
    kick = tracks[1]
    assert kick["parent"] == tracks[0]["id"] and kick["volume_db"] == -6.0
    assert [(s["to"], s["level_db"]) for s in project.query("send", track=kick["id"])] == [(tracks[3]["id"], -12.0)]
    assert project.get("project")["tempo"] == 126.0 and project.get("project")["master_volume_db"] == -1.5
    assert notes_of(project, "Kick") == [[(36, 0.0, 0.25, 100), (36, 1.0, 0.25, 90)]]
    # a rack with one chain is its devices, as the importer has it; all are placeholders that remember being on
    assert [(d["plugin"]["name"], d["enabled"], d["was_enabled"]) for d in project.query("device", track=tracks[2]["id"])] == [
        ("Eq8", False, True), ("Saturator", False, False)]
    assert result["stale"] == [] and project.undo_stack[-1].author == "live"
    assert lm.sync(project, snapshot()) == {"changes": [], "stale": []}          # in step: nothing more to do
    before = len(project.undo_stack)
    lm.sync(project, snapshot())
    assert len(project.undo_stack) == before                                      # and no empty transaction


def test_what_changes_in_live_is_applied_and_shows_in_the_history():
    project = lm.from_snapshot(snapshot())
    lm.sync(project, snapshot())
    live = snapshot()
    kick, bass = live["tracks"][1], live["tracks"][2]
    kick["mixer"].update(volume_text="-3.5 dB", pan=-0.25, send_texts=["-inf dB"])
    kick["mute"], bass["solo"], bass["name"] = True, True, "Sub Bass"
    kick["clips"][0]["notes"].append({"pitch": 38, "start": 2.0, "length": 0.5, "velocity": 64.0, "mute": False})   # a note added
    kick["clips"].append(midi(16.0, 18.0, [(36, 0.0, 0.25, 127.0)]))                                             # a clip added
    bass["devices"][0]["chains"][0]["devices"][1]["enabled"] = True
    live["tempo"] = 128.0
    result = lm.sync(project, live)
    k, b = project.query("track", name="Kick")[0], project.query("track", name="Sub Bass")[0]
    assert (k["volume_db"], k["pan"], k["mute"]) == (-3.5, -0.25, True) and b["solo"] is True
    assert [s["level_db"] for s in project.query("send", track=k["id"])] == [lm.FADER_FLOOR_DB]      # a send turned down stays, off
    assert notes_of(project, "Kick") == [[(36, 0.0, 0.25, 100), (36, 1.0, 0.25, 90), (38, 2.0, 0.5, 64)], [(36, 0.0, 0.25, 127)]]
    assert [d["was_enabled"] for d in project.query("device", track=b["id"])] == [True, True]
    assert project.get("project")["tempo"] == 128.0
    assert any("MIDI clip at beat 4 changed (3 notes)" in c for c in result["changes"]) and any("beat 16 added" in c for c in result["changes"])
    assert project.undo_stack[-1].author == "live" and lm.sync(project, live)["changes"] == []
    live["tracks"][1]["clips"].pop(0)                                             # a clip deleted in Live
    assert any("beat 4 removed" in c for c in lm.sync(project, live)["changes"]) and notes_of(project, "Kick") == [[(36, 0.0, 0.25, 127)]]
    project.undo()                                                               # an ordinary transaction: it can be undone
    assert len(notes_of(project, "Kick")) == 2


def test_a_looped_clip_is_played_out_and_muted_notes_are_left_out():
    live = snapshot()
    clip = midi(0.0, 4.0, [(60, 0.0, 0.5, 100.0), (62, 0.5, 0.5, 100.0), (64, 3.0, 0.5, 100.0)], looping=True)
    clip.update(loop_start=0.0, loop_end=1.0, start_marker=0.5)                   # starts half a beat into a one-beat loop
    clip["notes"][0]["mute"] = True
    live["tracks"][1]["clips"] = [clip]
    assert lm.midi_clips(live["tracks"][1]) == {(0.0, 4.0): (False, [(0.0, 62, 0.5, 100), (1.0, 62, 0.5, 100), (2.0, 62, 0.5, 100), (3.0, 62, 0.5, 100)])}


def test_an_automated_level_is_left_to_its_curve_and_a_rack_that_is_off_switches_off_what_is_in_it():
    project = lm.from_snapshot(snapshot())
    lm.sync(project, snapshot())
    kick = project.query("track", name="Kick")[0]
    with project.transaction("test", "a fader curve"):
        project.add("point", target=kick["id"], param="volume_db", time=0.0, value=-6.0)
        project.add("point", target=kick["id"], param="volume_db", time=8.0, value=-20.0)
    live = snapshot()
    live["tracks"][1]["mixer"].update(volume_text="-13.0 dB", pan=0.5)             # where the curve is as Live plays
    live["tracks"][2]["devices"][0]["enabled"] = False                            # the rack is switched off
    result = lm.sync(project, live)
    kick = project.query("track", name="Kick")[0]
    assert kick["volume_db"] == -6.0 and kick["pan"] == 0.5                       # the fader is its curve's; the pan follows
    bass = project.query("track", name="Bass")[0]
    assert [d["was_enabled"] for d in project.query("device", track=bass["id"])] == [False, False]
    assert not any("volume_db" in c for c in result["changes"])


def test_what_live_cannot_report_is_listed_and_not_guessed():
    project = lm.from_snapshot(snapshot())
    lm.sync(project, snapshot())
    live = snapshot()
    live["tracks"][2]["devices"].append(device("Reverb", "Reverb"))               # a device added since
    audio = {"type": "audio", "start": 0.0, "end": 8.0, "muted": False, "file_path": "/x.wav"}
    live["tracks"].append(track("Vox", midi=False, clips=[audio]))                # and a track
    result = lm.sync(project, live)
    assert any("tracks were added, removed or moved (4 in Live, 3 in the copy)" in s for s in result["stale"])
    assert any("'Bass': devices were added or removed (3 in Live, 2 in the copy)" in s for s in result["stale"])
    assert len(project.query("track")) == 4 and len(project.query("device")) == 3            # nothing was made up
    live["tracks"][1]["mixer"]["volume_text"] = "-9.0 dB"                         # tracks with a name of their own still follow
    lm.sync(project, live)
    assert project.query("track", name="Kick")[0]["volume_db"] == -9.0


class FakeLive:
    def __init__(self, state):
        self.state, self.calls = state, []

    def send(self, command, params=None):
        self.calls.append((command, params))
        assert command == "get_set_snapshot"                                      # the mirror only reads
        return copy.deepcopy(self.state)


def test_the_mirror_builds_saves_and_follows(tmp_path):
    live = FakeLive(snapshot())
    mirror = lm.Mirror(live, tmp_path / "copy")
    first = mirror.start()
    assert "never saved" in first["source"] and (tmp_path / "copy" / "project.jsonl").exists()
    live.state["tracks"][1]["mixer"]["volume_text"] = "-12.0 dB"
    seen = []
    mirror.watch(every=0.0, rounds=2, report=seen.append)
    assert len(seen) == 1 and "volume_db -6.0 -> -12.0" in seen[0]
    assert Project.load(tmp_path / "copy").query("track", name="Kick")[0]["volume_db"] == -12.0
    again = lm.Mirror(live, tmp_path / "copy")                                    # a later session picks the copy up
    assert again.start()["changes"] == []
