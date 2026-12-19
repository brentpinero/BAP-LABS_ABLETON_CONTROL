"""
test_handoff.py — MIDI export and the push into Live, against a stand-in for Live.

    pytest daw_project/test_handoff.py
"""
from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path

import mido
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent  # noqa: E402
import handoff  # noqa: E402
from project import Project, ProjectError  # noqa: E402
from test_agent import fixture_song  # noqa: E402


class FakeLive:
    """Answers the Remote Script commands the push uses, and keeps what it was sent."""

    def __init__(self):
        self.tracks, self.sent = [{"name": "Existing", "clips": []}], []

    def send(self, command, params):
        self.sent.append((command, params))
        track = self.tracks[params["track_index"]] if "track_index" in params else None
        if command == "create_midi_track":
            self.tracks.append({"name": "MIDI", "clips": []})
            return {"index": len(self.tracks) - 1, "name": "MIDI"}
        if command == "set_track_name":
            track["name"] = params["name"]
            return {"name": params["name"]}
        if command == "create_arrangement_clip":
            track["clips"].append({"start_time": params["start_time"], "notes": []})
            track["clips"].sort(key=lambda c: c["start_time"])          # Live orders clips by time
            return {"success": True}
        if command == "get_arrangement_clips":
            return {"clips": [{"index": i, "start_time": c["start_time"]} for i, c in enumerate(track["clips"])]}
        if command == "add_notes_to_arrangement_clip":
            track["clips"][params["clip_index"]]["notes"] += params["notes"]
        return {}


def project(tmp_path) -> Project:
    return Project.load(fixture_song(tmp_path))


def test_midi_export_keeps_every_note_where_it_was(tmp_path):
    out = handoff.export_midi(project(tmp_path), tmp_path / "midi")
    assert out["notes"] == 4 and list(out["tracks"]) == ["Bass"]         # Drums has no MIDI
    song = mido.MidiFile(out["song"])
    assert song.ticks_per_beat == handoff.TICKS_PER_BEAT
    assert [m.tempo for m in song.tracks[0] if m.type == "set_tempo"] == [mido.bpm2tempo(120)]
    tick, starts = 0, []
    for message in song.tracks[1]:
        tick += message.time
        if message.type == "note_on":
            starts.append((message.note, tick / handoff.TICKS_PER_BEAT))
    assert starts == [(36, 0.0), (37, pytest.approx(1.03, abs=1e-3)), (38, 2.0), (39, 3.0)]
    assert mido.MidiFile(out["tracks"]["Bass"]).tracks[1][0].name == "Bass"


def test_midi_export_cuts_a_note_at_its_clips_end(tmp_path):
    p = project(tmp_path)
    with p.transaction("test", "long note"):
        p.add("note", clip="cmidi", start=3.5, length=4.0, pitch=50, velocity=90)
    part = mido.MidiFile(handoff.export_midi(p, tmp_path / "midi")["song"]).tracks[1]
    assert sum(m.time for m in part) == 4 * handoff.TICKS_PER_BEAT        # nothing sounds past beat 4


def test_asking_for_a_track_without_midi_is_an_error(tmp_path):
    with pytest.raises(ProjectError, match="no MIDI"):
        handoff.export_midi(project(tmp_path), tmp_path / "midi", only=["Drums"])


def test_live_fader_matches_lives_scale_at_its_known_points():
    assert handoff.live_fader(0.0) == pytest.approx(0.85)
    assert handoff.live_fader(6.0) == pytest.approx(1.0)
    assert handoff.live_fader(-18.0) == pytest.approx(0.4)
    assert handoff.live_fader(-200.0) == 0.0
    assert handoff.live_fader(-17.9) > handoff.live_fader(-18.1) > handoff.live_fader(-40.0)   # no jump at the join


def test_push_only_adds_and_puts_the_notes_in_the_right_clip(tmp_path):
    p = project(tmp_path)
    with p.transaction("test", "second clip, written out of order"):
        p.set("tbass", volume_db=-6.0, pan=-0.25, mute=True)
        early = p.add("clip", track="tbass", start=8, length=4, type="midi")
        p.add("note", clip=early, start=0, length=1, pitch=60, velocity=80)
    live = FakeLive()
    result = handoff.push_to_live(p, live)
    assert result["tracks"] == [{"name": "AI Bass", "index": 1, "clips": 2, "notes": 5}]
    assert live.tracks[0] == {"name": "Existing", "clips": []}             # what was there is untouched
    added = live.tracks[1]
    assert [(c["start_time"], len(c["notes"])) for c in added["clips"]] == [(0.0, 4), (8.0, 1)]
    sent = dict((command, params) for command, params in live.sent)
    assert sent["set_track_volume"]["volume"] == pytest.approx(0.7) and sent["set_track_pan"]["pan"] == -0.25
    assert sent["set_track_mute"]["mute"] is True
    assert "set_tempo" not in sent                                         # the set's tempo is left alone
    assert all(params.get("track_index", 1) == 1 for _, params in live.sent)


def test_scripts_cannot_push_unless_it_is_switched_on(tmp_path):
    d = fixture_song(tmp_path)
    r = agent.execute(d, "result = song.push_to_live()", sandbox=False)
    assert "switched off" in r["error"]
    live = FakeLive()

    @contextmanager
    def connect():
        yield live

    assert "dry run" in agent.execute(d, "result = song.push_to_live()", sandbox=False, dry_run=True, live=connect)["error"]
    assert live.sent == []
    r = agent.execute(d, "result = song.push_to_live(['Bass'])", sandbox=False, live=connect)
    assert r["result"]["tracks"][0]["notes"] == 4 and live.tracks[1]["name"] == "AI Bass"


def test_scripts_can_export_midi(tmp_path):
    d = fixture_song(tmp_path)
    r = agent.execute(d, "result = song.export_midi()", sandbox=False)
    assert r["result"]["notes"] == 4 and Path(r["result"]["song"]).is_relative_to(d / "exports" / "midi")
