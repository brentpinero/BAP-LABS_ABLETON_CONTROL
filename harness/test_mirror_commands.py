"""
test_mirror_commands.py — the Remote Script's copy-and-add commands, against stand-ins for Live.

    pytest harness/test_mirror_commands.py

The module runs inside Live; here its functions get plain objects shaped like Live's.
"""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "mirror_commands", Path(__file__).resolve().parent / "AbletonMCP_Extended" / "mirror_commands.py")
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)


class Obj:
    def __init__(self, **fields):
        self.__dict__.update(fields)


class Param(Obj):
    def __init__(self, name, value, lo=0.0, hi=1.0, **more):
        super().__init__(name=name, value=value, min=lo, max=hi, **more)

    def str_for_value(self, v):
        return "%.1f dB" % v


def note(pitch, start):
    return Obj(pitch=pitch, start_time=start, duration=0.5, velocity=100.0, mute=False, probability=0.8)


class Clip(Obj):
    def __init__(self, start, length, notes=None, **more):
        super().__init__(name="", start_time=start, end_time=start + length, length=length, muted=False,
                         color=1, looping=False, loop_start=0.0, loop_end=length, start_marker=0.0,
                         end_marker=length, is_midi_clip=notes is not None, _notes=list(notes or []), **more)

    def get_all_notes_extended(self):
        return self._notes

    def add_new_notes(self, specs):
        self._notes += specs


class Track(Obj):
    def __init__(self, name, group=None, foldable=False, devices=(), clips=(), sends=(0.0,)):
        mixer = Obj(volume=Obj(value=0.85), panning=Obj(value=0.0), sends=[Obj(value=s) for s in sends])
        super().__init__(name=name, color=0, mute=False, solo=False, arm=False, can_be_armed=True,
                         mixer_device=mixer, devices=list(devices), group_track=group, is_foldable=foldable,
                         fold_state=1, has_midi_input=True, is_frozen=False, arrangement_clips=list(clips))

    def create_midi_clip(self, start, length):
        self.arrangement_clips.append(Clip(start, length, notes=[]))

    def insert_device(self, name, index):
        self.devices.insert(index, Obj(name=name, class_name=name, parameters=[Param("Device On", 1.0)]))


class Song(Obj):
    """A set with a group holding one track, then a loose track; new tracks join the group
    they are placed inside, the way the probe hopes Live behaves."""

    def __init__(self):
        group = Track("Recs", foldable=True)
        eq = Obj(name="EQ Eight", class_name="Eq8", parameters=[Param("Device On", 1.0), Param("1 Gain A", -3.0, -15, 15)])
        rack = Obj(name="Rack", class_name="AudioEffectGroupDevice", parameters=[Param("Device On", 0.0)],
                   can_have_chains=True, chains=[Obj(name="A", mute=False, devices=[eq])])
        inside = Track("Idea 1", group=group, clips=[Clip(16.0, 4.0, notes=[note(36, 0.0), note(38, 4.5)])])
        loose = Track("Bass", devices=[eq, rack], clips=[Clip(0.0, 8.0, file_path="/a/b.wav", gain=0.5, warping=True)])
        super().__init__(tracks=[group, inside, loose], return_tracks=[Track("A Reverb")], master_track=Track("Main"),
                         tempo=126.0, signature_numerator=4, signature_denominator=4, is_playing=True,
                         current_song_time=33.0, record_mode=False, loop=False, can_undo=True, file_path="",
                         undo_log=[])
        self.view = Obj(selected_track=loose, detail_clip=loose.arrangement_clips[0])

    def _new(self, name, index):
        at = len(self.tracks) if index == -1 else index
        before = self.tracks[at - 1] if at > 0 else None
        group = before if (before is not None and before.is_foldable) else getattr(before, "group_track", None)
        if at >= len(self.tracks) and index == -1:
            group = None
        track = Track(name, group=group)
        track.arm = True
        self.tracks.insert(at, track)
        self.view.selected_track = track                     # Live selects what it creates

    def create_midi_track(self, index):
        self._new("MIDI", index)

    create_audio_track = create_midi_track

    def duplicate_track(self, index):
        self._new(self.tracks[index].name, index + 1)

    def begin_undo_step(self):
        self.undo_log.append("begin")

    def end_undo_step(self):
        self.undo_log.append("end")


class Ctx:
    def __init__(self):
        self._song, self.messages = Song(), []
        self._app = Obj(file_path="/sets/song.als", view=Obj(focused_document_view="Arranger", is_view_visible=lambda n: n != "Browser"),
                        get_major_version=lambda: 12, get_minor_version=lambda: 4, get_bugfix_version=lambda: 16)

    def application(self):
        return self._app

    def show_message(self, text):
        self.messages.append(text)

    def schedule_message(self, ticks, callback):             # Live runs these on later ticks; tests run them by hand
        self.later = getattr(self, "later", []) + [callback]

    def _resolve_track(self, ref):
        return self._song.tracks[ref]


def test_snapshot_holds_what_a_copy_needs():
    snap = mc.get_set_snapshot(Ctx(), {})
    assert snap["tempo"] == 126.0 and snap["file_path"] == "/sets/song.als" and snap["track_count"] == 3
    group, inside, loose = snap["tracks"]
    assert (group["kind"], group["folded"], "clips" in group) == ("group", True, False)
    assert inside["group"] == 0 and loose["group"] == -1
    assert inside["clips"][0]["notes"][1] == {"pitch": 38, "start": 4.5, "length": 0.5, "velocity": 100.0, "mute": False,
                                             "probability": 0.8, "velocity_deviation": 0.0, "release_velocity": 64}
    audio = loose["clips"][0]
    assert (audio["type"], audio["file_path"], audio["warping"], audio["pitch_coarse"]) == ("audio", "/a/b.wav", True, None)
    assert loose["mixer"] == {"volume": 0.85, "pan": 0.0, "sends": [0.0], "volume_text": None, "send_texts": [None]}
    eq, rack = loose["devices"]
    assert eq["params"] == [["Device On", 1.0], ["1 Gain A", -3.0]] and eq["enabled"] and not rack["enabled"]
    assert rack["chains"][0]["devices"][0]["class_name"] == "Eq8"         # devices inside racks come too
    assert snap["returns"][0]["name"] == "A Reverb" and snap["master"]["kind"] == "master"


def test_snapshot_can_be_read_in_pieces_and_without_the_bulk():
    snap = mc.get_set_snapshot(Ctx(), {"first": 1, "count": 1, "notes": False, "params": "none"})
    assert [t["index"] for t in snap["tracks"]] == [1] and "returns" not in snap
    assert "notes" not in snap["tracks"][0]["clips"][0]
    bare = mc.get_set_snapshot(Ctx(), {"params": "none"})["tracks"][2]["devices"][0]
    assert "params" not in bare and bare["enabled"]
    full = mc.get_set_snapshot(Ctx(), {"params": "full"})["tracks"][2]["devices"][0]["params"][1]
    assert full == {"name": "1 Gain A", "value": -3.0, "min": -15, "max": 15, "quantized": False}


def test_user_state_names_what_must_not_change():
    state = mc.get_user_state(Ctx(), {})
    assert state["selected_track"] == 2 and state["detail_clip"] == {"name": "", "start": 0.0}
    assert state["playing"] and state["position"] == 33.0 and state["armed"] == [] and state["track_count"] == 3
    assert state["visible"]["Arranger"] and not state["visible"]["Browser"]


def test_created_tracks_are_disarmed_and_the_selection_is_put_back():
    ctx = Ctx()
    before = mc.get_user_state(ctx, {})
    made = mc.create_track(ctx, {"index": 2, "name": "Idea 2"})
    assert made == {"index": 2, "name": "Idea 2", "group": 0, "arm": False, "track_count": 4}
    after = mc.get_user_state(ctx, {})
    assert after["selected_track"] == 3                      # the same track, one place further down
    assert ctx._song.view.selected_track.name == "Bass" and after["armed"] == before["armed"]
    assert mc.create_track(ctx, {"index": -1})["group"] == -1
    ctx = Ctx()
    mc.create_track(ctx, {"index": 2, "keep_selection": False})
    assert ctx._song.view.selected_track.name == "MIDI"      # what Live does when left alone


def test_a_selection_live_moves_after_the_call_is_put_back_on_the_next_tick():
    ctx = Ctx()
    song = ctx._song
    was, target = song.view.selected_track, song.tracks[2]
    target.insert_device = lambda name, index=None: None
    mc.insert_device(ctx, {"track_index": 2, "name": "EQ Eight"})
    song.view.selected_track, target.arm = target, True     # what Live 12.4 does a moment after a device lands
    for callback in ctx.later:
        callback()
    assert song.view.selected_track is was and target.arm is False
    other = song.tracks[1]
    song.view.selected_track = other                         # the user clicking elsewhere is left alone
    for callback in ctx.later:
        callback()
    assert song.view.selected_track is other


def test_a_preset_is_loaded_onto_its_track_and_the_selection_is_put_back():
    ctx = Ctx()
    song = ctx._song
    was = song.view.selected_track

    target, loaded = song.tracks[2], []
    preset = Obj(name="rec 00 Eq8 abc.adv", children=[])
    library = Obj(name="User Library", children=[Obj(name="Presets", children=[Obj(name="Audio Effects", children=[
        Obj(name="Recs sounds", children=[Obj(name="other.adv", children=[]), preset])])])])
    ctx._app.browser = Obj(user_library=library, load_item=lambda item: (loaded.append((item, song.view.selected_track)),
                                                                           target.devices.append(Obj(name="EQ Eight"))))
    out = mc.load_preset(ctx, {"track_index": 2, "path": "user_library/Presets/Audio Effects/Recs sounds", "name": "rec 00 Eq8 abc"})
    assert out["item"] == "rec 00 Eq8 abc.adv" and out["devices"][-1] == "EQ Eight"
    assert loaded == [(preset, target)]                      # loaded while its track was the selected one
    assert song.view.selected_track is was and song.undo_log == ["begin", "end"]
    with pytest.raises(ValueError):
        mc.load_preset(ctx, {"track_index": 2, "path": "user_library/Presets/Nowhere", "name": "x"})


def test_a_stopped_playhead_is_put_back_and_a_playing_one_is_left_alone(monkeypatch):
    ctx = Ctx()
    song, track = ctx._song, ctx._song.tracks[2]
    song.is_playing, song.current_song_time = False, 8.0

    def clip(start, length):                                 # what Live 12.4.17 does when stopped
        song.current_song_time = start
    track.create_midi_clip, track.arrangement_clips = clip, [Obj(start_time=32.0, name="")]
    mc.fill_track(ctx, {"track_index": 2, "clips": [{"start": 32.0, "length": 4.0}]})
    assert song.current_song_time == 8.0
    song.current_song_time = 32.0                            # Live moving it to the clip a moment later
    for callback in ctx.later:
        callback()
    assert song.current_song_time == 8.0
    song.current_song_time = 20.0                            # the user moving it is left alone
    for callback in ctx.later:
        callback()
    assert song.current_song_time == 20.0
    ctx2 = Ctx()
    song2, track2 = ctx2._song, ctx2._song.tracks[2]
    song2.is_playing, song2.current_song_time = False, 8.0
    type(song2.view).detail_clip = property(lambda self: "a clip", lambda self, value: 1 / 0)   # a view that cannot be put back
    track2.create_midi_clip, track2.arrangement_clips = (lambda start, length: setattr(song2, "current_song_time", start)), [Obj(start_time=32.0, name="")]
    try:
        mc.fill_track(ctx2, {"track_index": 2, "clips": [{"start": 32.0, "length": 4.0}]})
        assert song2.current_song_time == 8.0                # the playhead is put back all the same
    finally:
        del type(song2.view).detail_clip
    song.is_playing, song.current_song_time = True, 9.0
    track.create_midi_clip = lambda start, length: None
    mc.fill_track(ctx, {"track_index": 2, "clips": [{"start": 32.0, "length": 4.0}]})
    assert song.current_song_time == 9.0


def test_every_write_is_one_undo_step():
    ctx = Ctx()
    steps = []
    ctx._song.begin_undo_step, ctx._song.end_undo_step = lambda: steps.append("begin"), lambda: steps.append("end")
    mc.create_track(ctx, {"index": -1, "name": "one"})
    assert steps == ["begin", "end"]
    mc.batch(ctx, {"commands": [{"type": "create_track", "params": {"index": -1}}, {"type": "create_track", "params": {"index": -1}}]})
    assert steps == ["begin", "end"] * 2                     # the batch, not each command inside it


def test_duplicate_lands_in_the_same_group():
    ctx = Ctx()
    assert mc.duplicate_track(ctx, {"track_index": 1, "name": "Idea 2"}) == {
        "index": 2, "name": "Idea 2", "group": 0, "arm": True, "track_count": 4}
    assert ctx._song.view.selected_track.name == "Bass"


def test_fill_track_writes_the_mixer_clips_and_notes(monkeypatch):
    live = types.ModuleType("Live")
    live.Clip = Obj(MidiNoteSpecification=lambda **fields: fields)
    monkeypatch.setitem(sys.modules, "Live", live)
    ctx = Ctx()
    out = mc.fill_track(ctx, {"track_index": 1, "name": "Bass idea 1", "mute": True, "volume": 1.4, "pan": -0.5,
                              "clips": [{"start": 32.0, "length": 8.0, "name": "A",
                                         "notes": [{"pitch": 40, "start": 0, "length": 1}]}]})
    track = ctx._song.tracks[1]
    assert out == {"name": "Bass idea 1", "clips": 1, "notes": 1} and track.mute
    assert track.mixer_device.volume.value == 1.0 and track.mixer_device.panning.value == -0.5
    clip = track.arrangement_clips[-1]
    assert (clip.start_time, clip.name) == (32.0, "A")
    assert clip._notes == [{"pitch": 40, "start_time": 0.0, "duration": 1.0, "velocity": 100.0, "mute": False}]


def test_batch_is_one_undo_step_and_stops_at_a_failure():
    ctx = Ctx()
    out = mc.batch(ctx, {"commands": [{"type": "create_track", "params": {"index": 2}},
                                      {"type": "insert_device", "params": {"track_index": 2, "name": "EQ Eight"}},
                                      {"type": "show_message", "params": {"text": "Recs: 1 new"}}]})
    assert out["undo_step"] and ctx._song.undo_log == ["begin", "end"] and ctx.messages == ["Recs: 1 new"]
    assert out["results"][1] == {"devices": ["EQ Eight"]}
    with pytest.raises(ValueError, match="command 1"):
        mc.batch(ctx, {"commands": [{"type": "show_message"}, {"type": "delete_everything"}]})
    assert ctx._song.undo_log == ["begin", "end", "begin", "end"]          # the step is closed even then
    with pytest.raises(ValueError):
        mc.batch(ctx, {"commands": [{"type": "batch", "params": {"commands": []}}]})


def test_parameter_displays_and_api_probe():
    out = mc.get_parameter_displays(Ctx(), {"track_index": 2, "device_index": 0, "points": 3})
    gain = out["params"][1]
    assert out["class_name"] == "Eq8" and gain["display"] == "-3.0 dB"
    assert gain["points"] == [[-15.0, "-15.0 dB"], [0.0, "0.0 dB"], [15.0, "15.0 dB"]]
    probe = mc.probe_api(Ctx(), {})
    assert probe["live_version"] == "12.4.16" and probe["undo_step"] and probe["insert_device"]
    assert probe["song_has_file_path"] and probe["app_has_file_path"] and not probe["undo"]
