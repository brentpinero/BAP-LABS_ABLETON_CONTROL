"""
test_recs.py — handing parts back to Live as a Recs group, against a stand-in for Live.

    pytest daw_project/test_recs.py
"""
from __future__ import annotations

import gzip
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import recs  # noqa: E402
from project import Project, ProjectError  # noqa: E402


class Live:
    """A set as the Remote Script reports it, and the commands recs.py sends."""

    def __init__(self, tracks, careless=False):
        self.tracks = [dict(t, mute=t.get("mute", False), solo=False, devices=list(t.get("devices", [])), mixer={"volume": 0.85, "pan": 0.0})
                       for t in tracks]
        self.selected, self.sent, self.messages, self.careless, self.position = 1, [], [], careless, 8.0

    def snapshot(self):
        return {"tracks": [dict(t, index=i, devices=[{"name": d} for d in t["devices"]]) for i, t in enumerate(self.tracks)]}

    def send(self, command, params):
        self.sent.append(command)
        if command == "get_user_state":
            return {"selected_track": self.selected, "detail_clip": None, "focused_view": "Arranger", "visible": {}, "playing": False,
                    "position": self.position, "record": False, "loop": False, "tempo": 126.0, "armed": [], "soloed": [], "track_count": len(self.tracks)}
        if command == "get_set_snapshot":
            return self.snapshot()
        if command == "batch":
            return {"results": [self.send(c["type"], c["params"]) for c in params["commands"]]}
        if command == "create_track":
            at = len(self.tracks) if params["index"] == -1 else params["index"]
            group = -1 if params["index"] == -1 else self.tracks[at]["group"]
            self.tracks.insert(at, {"kind": "regular", "name": params["name"], "group": group, "mute": False, "solo": False, "devices": [],
                                    "mixer": {"volume": 0.85, "pan": 0.0}, "clips": []})
            for t in self.tracks:                                   # the groups below the new track moved down one
                if t is not self.tracks[at] and t["group"] >= at:
                    t["group"] += 1
            if self.selected >= at:
                self.selected += 1                                  # the same track, one place further down
            if self.careless:
                self.selected = at                                  # what Live does when nothing puts the selection back
            return {"index": at, "name": params["name"], "group": group, "arm": False, "track_count": len(self.tracks)}
        if command == "fill_track":
            track = self.tracks[params["track_index"]]
            track.update({k: params[k] for k in ("name", "mute") if k in params})
            if "volume" in params:
                track["mixer"] = {"volume": params["volume"], "pan": params.get("pan", 0.0)}
            track.setdefault("clips", []).extend(params.get("clips", []))
            if self.careless and params.get("clips"):
                self.position = params["clips"][-1]["start"]        # a stopped Live moves its playhead to a new clip
            return {"name": track["name"]}
        if command == "get_browser_items_at_path":
            return {"items": [{"name": f.name, "uri": "uri:" + f.stem} for f in sorted(self.library.glob("Presets/Audio Effects/Recs sounds/*.adv"))]}
        if command == "load_preset":
            assert params["path"] == "user_library/Presets/Audio Effects/Recs sounds"
            self.tracks[params["track_index"]]["devices"].append(params["name"].split(" ")[2])
            return {"item": params["name"], "devices": self.tracks[params["track_index"]]["devices"]}
        if command == "show_message":
            self.messages.append(params["text"])
            return {"shown": True}
        raise AssertionError(command)


SET = [{"kind": "regular", "name": "1-MIDI", "group": -1}, {"kind": "regular", "name": "Bass", "group": -1, "devices": ["Serum 2", "EQ Eight"]},
       {"kind": "group", "name": "Recs", "group": -1}, {"kind": "regular", "name": "old idea", "group": 2, "mute": True}]


def project_with_parts():
    p = Project.new(tempo=126, sample_rate=48000)
    with p.transaction("test", "parts"):
        p.add("track", id="t7", name="Bass")
        for n, (name, volume) in enumerate((("line a", -9.0), ("line b", -6.0))):
            track = p.add("track", id=f"part{n}", name=name, volume_db=volume, sound_from="t7")
            clip = p.add("clip", track=track, start=64.0, length=32.0, type="midi")
            for step in range(4 + n):
                p.add("note", clip=clip, pitch=36 + n, start=step * 2.0, length=1.0, velocity=100)
    return p


def saved_set(path):
    xml = ('<?xml version="1.0" encoding="UTF-8"?><Ableton MajorVersion="5" Creator="Ableton Live 12.4"><LiveSet><Tracks>'
           '<MidiTrack Id="7"><DeviceChain><DeviceChain><Devices>'
           '<PluginDevice Id="3"><On><Manual Value="false"/></On></PluginDevice><Eq8 Id="4"><On><Manual Value="true"/></On></Eq8>'
           '</Devices></DeviceChain></DeviceChain></MidiTrack></Tracks></LiveSet></Ableton>')
    path.write_bytes(gzip.compress(xml.encode()))
    return path


def test_parts_arrive_muted_inside_recs_best_on_top_and_the_producer_is_told(tmp_path):
    live = Live(SET)
    live.library = tmp_path / "library"
    out = recs.deliver(live, project_with_parts(), ["part0", "part1"], "bass for  bars 17-25", als=saved_set(tmp_path / "set.als"),
                       user_library=live.library, wait_s=1.0)
    names = [t["name"] for t in live.tracks]
    assert names == ["1-MIDI", "Bass", "Recs (2 new)", "bass for bars 17-25 · 1", "bass for bars 17-25 · 2", "old idea"]
    first, second = live.tracks[3], live.tracks[4]
    assert first["mute"] and second["mute"] and first["group"] == second["group"] == 2
    assert first["mixer"]["volume"] == pytest.approx(0.85 - 9 / 40) and len(first["clips"][0]["notes"]) == 4 and len(second["clips"][0]["notes"]) == 5
    assert first["clips"][0]["start"] == 64.0 and first["devices"] == ["Eq8"]                          # Live's own devices of the borrowed chain
    assert out["grouped"] and out["group"] == "Recs (2 new)" and out["side_effects"] == [] and out["outside_changed"] is False
    assert [d["index"] for d in out["delivered"]] == [3, 4] and out["delivered"][0]["sound"] == "from the set, without its plugins"
    assert out["delivered"][0]["skipped"] == ["PluginDevice"]                                          # a plugin preset froze Live: not sent
    assert live.messages == ["Recs: 2 new options for “bass for bars 17-25”"]
    assert live.sent.count("batch") == 1                                                               # tracks, clips and notes in one step
    folder = live.library / "Presets" / "Audio Effects" / "Recs sounds"
    assert [f.name.split(" ")[2] for f in folder.glob("*.adv")] == ["Eq8"]
    text = gzip.decompress(next(folder.glob("rec 01 Eq8*.adv")).read_bytes()).decode()
    assert "<Eq8>" in text and 'Manual Value="true"' in text and "MidiTrack" not in text               # no Id, switched on, the device alone


def test_without_a_recs_group_parts_go_to_the_end_and_the_result_says_so(tmp_path):
    live = Live(SET[:2])
    out = recs.deliver(live, project_with_parts(), ["part0", "part1"], "bass")
    assert [t["name"] for t in live.tracks] == ["1-MIDI", "Bass", "bass · 1", "bass · 2"]
    assert out["grouped"] is False and out["group"] is None and [d["index"] for d in out["delivered"]] == [2, 3]
    assert out["delivered"][0]["sound"] == "not delivered: no saved set was given" and out["delivered"][0]["devices"] == []
    assert live.tracks[2]["mute"] and out["side_effects"] == []


def test_a_delivery_that_moves_the_selection_or_touches_another_track_is_reported(tmp_path):
    live = Live(SET, careless=True)
    out = recs.deliver(live, project_with_parts(), ["part0"], "bass")
    assert out["side_effects"] == ["position", "selected_track"]
    live = Live(SET)
    real = live.send

    def meddling(command, params):
        if command == "show_message":
            live.tracks[0]["mute"] = True                          # something changed a track that is not ours
        return real(command, params)
    live.send = meddling
    assert recs.deliver(live, project_with_parts(), ["part0"], "bass")["outside_changed"] is True


def test_what_cannot_be_delivered_is_refused_or_named(tmp_path):
    with pytest.raises(ProjectError):
        recs.deliver(Live(SET), project_with_parts(), [], "bass")
    with pytest.raises(ProjectError):
        recs.deliver(Live(SET), project_with_parts(), ["t7"], "bass")       # a track with no MIDI
    with pytest.raises(ProjectError):
        recs.sound_presets(saved_set(tmp_path / "set.als"), "99")
    p = project_with_parts()
    with p.transaction("test", "own sound"):
        p.set("part0", sound_from="somewhere else")
    live = Live(SET)
    live.library = tmp_path / "library"
    out = recs.deliver(live, p, ["part0"], "bass", als=saved_set(tmp_path / "set2.als"), user_library=live.library)
    assert out["delivered"][0]["sound"].startswith("not delivered")
    assert recs.inside({"tracks": [{"index": 0, "group": -1}, {"index": 1, "group": 0}, {"index": 2, "group": 1}, {"index": 3, "group": -1}]}, 0) == [1, 2]
