"""Tests for the Ableton set importer, on a small synthetic set written here (no real set is
needed or stored).
    python -m pytest daw_project/test_als_import.py -v
"""
import gzip
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import als_import  # noqa: E402
import render as rd  # noqa: E402
from project import Project, ProjectError, get_blob  # noqa: E402

PAST = -63072000              # where Live puts an envelope's value before the song
FAKE_BUNDLE = "/Library/Audio/Plug-Ins/VST3/Test Vendor Squash.vst3"


def v(tag: str, value) -> str:
    return f'<{tag} Value="{value}"/>'


def mixer(volume=1.0, pan=0.0, on="true", sends=(), tempo=None, targets=0) -> str:
    """Automation targets are numbered from `targets`: volume +1, pan +2, send i +10+i."""
    holders = "".join(f'<TrackSendHolder Id="{i}"><Send>{v("Manual", level)}<AutomationTarget Id="{targets + 10 + i}"/></Send>'
                      '</TrackSendHolder>' for i, level in enumerate(sends))
    extra = (f'<Tempo>{v("Manual", tempo)}<AutomationTarget Id="8"/></Tempo><TimeSignature>{v("Manual", 200)}</TimeSignature>'
             if tempo else "")
    return (f'<Mixer><Sends>{holders}</Sends><Speaker>{v("Manual", on)}</Speaker>'
            f'<Pan>{v("Manual", pan)}<AutomationTarget Id="{targets + 2}"/></Pan>'
            f'<Volume>{v("Manual", volume)}<AutomationTarget Id="{targets + 1}"/></Volume>{extra}</Mixer>')


def envelope(pointee: int, events) -> str:
    """One automation envelope; Live writes the value before the song as an event far in the past."""
    floats = "".join(f'<FloatEvent Id="{i}" Time="{time}" Value="{value}"/>' for i, (time, value) in enumerate(events))
    return (f'<AutomationEnvelope Id="0"><EnvelopeTarget>{v("PointeeId", pointee)}</EnvelopeTarget>'
            f'<Automation><Events>{floats}</Events></Automation></AutomationEnvelope>')


def loop(on, start, end, relative=0.0) -> str:
    return f'<Loop>{v("LoopStart", start)}{v("LoopEnd", end)}{v("StartRelative", relative)}{v("LoopOn", on)}</Loop>'


def track(tag, tid, name, group=-1, clips="", devices="", sequencer="ClipTimeable", envelopes="", **mix) -> str:
    return (f'<{tag} Id="{tid}"><Name>{v("EffectiveName", name)}</Name>{v("TrackGroupId", group)}'
            f'<AutomationEnvelopes><Envelopes>{envelopes}</Envelopes></AutomationEnvelopes>'
            f'<DeviceChain>{mixer(targets=tid * 100, **mix)}'
            f'<MainSequencer><{sequencer}><ArrangerAutomation><Events>{clips}</Events></ArrangerAutomation></{sequencer}>'
            f'<ClipSlotList/></MainSequencer><DeviceChain><Devices>{devices}</Devices></DeviceChain></DeviceChain></{tag}>')


MIDI_CLIP = (f'<MidiClip Id="0" Time="4">{v("CurrentStart", 4)}{v("CurrentEnd", 12)}{loop("true", 0, 4, 1)}{v("Name", "Beat")}'
             f'{v("Disabled", "false")}<Notes><KeyTracks><KeyTrack Id="0"><Notes>'
             '<MidiNoteEvent Time="0" Duration="0.5" Velocity="100.6" IsEnabled="true"/>'
             '<MidiNoteEvent Time="1.5" Duration="0.5" Velocity="90" IsEnabled="false"/>'
             '<MidiNoteEvent Time="3.5" Duration="2" Velocity="64" IsEnabled="true"/>'
             f'</Notes>{v("MidiKey", 36)}</KeyTrack></KeyTracks></Notes></MidiClip>')


def audio_clip(cid, start, end, file, warped, loop_xml, markers=(), pitch=0, volume=1.0) -> str:
    marks = "".join(f'<WarpMarker Id="{i}" SecTime="{s}" BeatTime="{b}"/>' for i, (b, s) in enumerate(markers))
    return (f'<AudioClip Id="{cid}" Time="{start}">{v("CurrentStart", start)}{v("CurrentEnd", end)}{loop_xml}{v("Name", "Take")}'
            f'{v("Disabled", "false")}{v("IsWarped", warped)}<SampleRef><FileRef>{v("Path", file)}</FileRef></SampleRef>'
            f'{v("PitchCoarse", pitch)}{v("PitchFine", 0)}{v("SampleVolume", volume)}<WarpMarkers>{marks}</WarpMarkers></AudioClip>')


def vst3(name, state_hex, on="true") -> str:
    fields = "".join(v(f"Fields.{i}", n) for i, n in enumerate((1447909480, -1, 0, 255)))
    return (f'<PluginDevice Id="0"><On>{v("Manual", on)}</On><PluginDesc><Vst3PluginInfo Id="0">{v("Name", name)}'
            f'<Uid>{fields}</Uid><Preset><Vst3Preset Id="0"><ProcessorState>{state_hex}</ProcessorState>'
            '<ControllerState>0A\n\t0B</ControllerState></Vst3Preset></Preset></Vst3PluginInfo></PluginDesc>'
            f'<ParameterList><PluginFloatParameter Id="0">{v("ParameterId", 7)}<ParameterValue>{v("Manual", 0.2)}'
            '<AutomationTarget Id="900"/></ParameterValue></PluginFloatParameter></ParameterList></PluginDevice>')


def stock(tag, on="true") -> str:
    return f'<{tag} Id="0"><On>{v("Manual", on)}</On></{tag}>'


def write_set(path: Path, audio_file: Path) -> Path:
    """Tempo 128 in 3/4, a group with a MIDI track, an audio track that sends to a return, and a master chain."""
    rack = ('<AudioEffectGroupDevice Id="0"><On><Manual Value="true"/></On><Branches><AudioEffectBranch Id="0"><DeviceChain>'
            f'<AudioToAudioDeviceChain><Devices>{stock("Compressor2")}{vst3("Squash", "DEAD BEEF")}</Devices></AudioToAudioDeviceChain>'
            '</DeviceChain></AudioEffectBranch></Branches></AudioEffectGroupDevice>')
    clips = (audio_clip(0, 0, 8, audio_file, "false", loop("false", 0.5, 4.25), volume=0.5)
             + audio_clip(1, 16, 24, "/nowhere/gone.wav", "true", loop("true", 2, 6), markers=((0, 0.0), (4, 2.0)), pitch=-2))
    tracks = (track("GroupTrack", 10, "Drums", volume=0.5, sequencer="Sample")
              + track("MidiTrack", 11, "Kick", group=10, clips=MIDI_CLIP, devices=rack + stock("Eq8", "false"), on="false",
                      sends=(0.0003162,),                    # off, but automated below: it becomes a send
                      envelopes=envelope(1110, [(PAST, 0.0003162), (2, 1.0)])
                      + envelope(900, [(PAST, 0.2), (1, 0.2), (1, 0.9)])        # the plugin's parameter 7: a step
                      + envelope(555, [(PAST, 0.5), (3, 0.1)]))                 # a Live device's control: not imported
              + track("AudioTrack", 12, "Vox", clips=clips, sequencer="Sample", sends=(0.5,), pan=-0.25,
                      devices=vst3("Not Installed", "00"),
                      envelopes=envelope(1201, [(PAST, 1.0), (0, 0.5), (4, 1.0)]) + envelope(1202, [(PAST, -0.25), (8, 0.5)]))
              + track("ReturnTrack", 13, "Verb", sends=(0.0003162,), sequencer="Sample"))
    master = track("MainTrack", 0, "Main", devices=stock("Limiter"), sequencer="Sample", volume=0.7079457844, tempo=128,
                   envelopes=envelope(8, [(PAST, 128)]) + envelope(1, [(PAST, 0.7079457844), (16, 0.2238721139)]))
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><Ableton Creator="Ableton Live 12.0"><LiveSet><Tracks>{tracks}</Tracks>'
           f'{master}</LiveSet></Ableton>')
    path.write_bytes(gzip.compress(xml.encode()))
    return path


@pytest.fixture
def imported(tmp_path, monkeypatch):
    monkeypatch.setattr(als_import, "_installed_vst3", lambda: {"test vendor squash": FAKE_BUNDLE})
    from test_render import write_loop
    audio = write_loop(tmp_path / "take.wav")
    source = write_set(tmp_path / "song.als", audio)
    report = als_import.import_als(source, tmp_path / "project")
    return source, tmp_path / "project", report, audio


def test_structure_tempo_mixer_groups_and_sends_come_across(imported):
    source, directory, report, _ = imported
    p = Project.load(directory)
    head = p.get("project")
    assert (head["tempo"], head["time_sig"], head["pan_law"], head["master_volume_db"]) == (128.0, [3, 4], "0+3", -3.0)
    assert [(t["name"], t.get("type"), t.get("parent")) for t in p.query("track")] == [
        ("Drums", "group", None), ("Kick", None, "t10"), ("Vox", None, None), ("Verb", "return", None)]
    assert (p.get("t10")["volume_db"], p.get("t11")["mute"], p.get("t12")["pan"]) == (-6.0206, True, -0.25)
    # an off send is no send, unless it is automated (the Kick's); the return's own send is never one
    assert [(s["track"], s["to"], s["level_db"]) for s in p.query("send")] == [("t11", "t13", -70.0), ("t12", "t13", -6.0206)]
    assert report["tracks"] == {"group": 1, "midi": 1, "audio": 1, "return": 1} and report["sends"] == 2
    assert als_import.check(source, directory) == {"intact": True, "problems": []}


def test_a_looped_midi_clip_becomes_the_notes_that_play(imported):
    _, directory, report, _ = imported
    p = Project.load(directory)
    clip = p.get("c11_0")
    assert (clip["start"], clip["length"], clip["name"]) == (4.0, 8.0, "Beat")
    # the loop is beats 0-4, entered at beat 1: 1-4, then 0-4, then 0-1; the disabled note is left out
    assert [(n["start"], n["pitch"], n["velocity"], n["length"]) for n in p.query("note", clip="c11_0")] == [
        (2.5, 36, 64, 2.0), (3.0, 36, 101, 0.5), (6.5, 36, 64, 1.5), (7.0, 36, 101, 0.5)]
    assert report["notes"] == 4 and report["clips"] == {"midi": 1, "audio": 2}


def test_audio_clips_carry_what_they_need_to_play_right(imported):
    _, directory, report, audio = imported
    p = Project.load(directory)
    plain = p.get("c12_0")                                   # unwarped: markers are seconds of the file
    assert (plain["file"], plain["offset"], plain["gain_db"], plain["length"]) == (str(audio), 0.5, -6.0206, 8.0)
    assert not {"source_bpm", "warp_markers", "pitch", "missing"} & plain.keys()
    first, repeat = p.get("c12_1"), p.get("c12_1r1")         # warped and looped over beats 2-6: two passes
    assert (first["start"], first["length"], first["offset"]) == (16.0, 4.0, 1.0)      # beat 2 of a 120 BPM file
    assert (repeat["start"], repeat["length"], repeat["offset"]) == (20.0, 4.0, 1.0)
    assert (first["source_bpm"], first["pitch"], first["missing"]) == (120.0, -2.0, True)
    assert report["audio_needs"] == {"nothing": 1, "source_bpm": 1, "warp_markers": 0, "pitch": 1}
    assert report["missing_audio_files"] == 1


def test_plugins_become_devices_with_state_and_the_rest_placeholders(imported):
    _, directory, report, _ = imported
    p = Project.load(directory)
    kick = p.query("device", track="t11")                    # the one-chain rack is flattened in place
    assert [d["plugin"].get("name", "Squash") for d in kick] == ["Compressor2", "Squash", "Eq8"]
    squash = kick[1]
    assert squash["plugin"] == {"format": "vst3", "bundle": FAKE_BUNDLE, "class_name": "Squash"} and squash["enabled"]
    preset = get_blob(directory, squash["state"])
    assert preset[:8] == b"VST3\x01\x00\x00\x00" and preset[8:40] == b"564D5868FFFFFFFF00000000000000FF"
    assert preset[48:54] == b"\xde\xad\xbe\xef\x0a\x0b" and preset[54:58] == b"List" and b"Comp" in preset and b"Cont" in preset
    assert (kick[0]["enabled"], kick[0]["was_enabled"], kick[2]["was_enabled"]) == (False, True, False)
    assert p.query("device", track="t12")[0]["plugin"] == {"format": "vst3", "name": "Not Installed", "missing": True}
    assert p.query("device", track="project")[0]["plugin"] == {"format": "live", "name": "Limiter"}
    assert report["devices"] == {"plugin": 1, "native": 0, "placeholder": 4}
    assert report["placeholders"] == {"Compressor2": 1, "Eq8": 1, "Not Installed": 1, "Limiter": 1}


def test_automation_comes_across_as_points(imported):
    _, directory, report, _ = imported
    p = Project.load(directory)

    def curve(target, param):
        return [(point["time"], point["value"]) for point in p.query("point", target=target, param=param)]

    assert curve("t12", "volume_db") == [(0.0, -6.0206), (4.0, 0.0)]          # the event at 0 replaces the one before the song
    assert curve("t12", "pan") == [(0.0, -0.25), (8.0, 0.5)]
    assert curve("s11_0", "level_db") == [(0.0, -70.0), (2.0, 0.0)]
    assert curve("project", "master_volume_db") == [(0.0, -3.0), (16.0, -13.0)]
    assert curve("d11_1", "#7") == [(0.0, 0.2), (1.0, 0.2), (1.0, 0.9)]       # a step keeps its order
    # the tempo envelope every set has is not automation; the Live device's envelope is counted as left behind
    assert (report["automation_envelopes"], report["not_imported"]["automation_envelopes"]) == (5, 1)
    job = rd.compile_job(p, directory)
    kick, vox = job["project_tracks"][1], job["project_tracks"][2]
    assert kick["chain"][0]["automation"] == {"#7": [[0.0, 0.2], [1.0, 0.2], [1.0, 0.9]]}
    assert vox["automation"]["pan"] == [[0.0, -0.25], [8.0, 0.5]] and len(vox["automation"]["volume_db"]) == 8   # 1 dB steps
    assert kick["sends"][0]["automation"][-1] == [2.0, 0.0] and job["master_volume_automation"][-1] == [16.0, -13.0]


def test_the_imported_project_compiles_without_what_cannot_play(imported):
    _, directory, _, audio = imported
    job = rd.compile_job(Project.load(directory), directory)
    group, kick, vox, verb = job["project_tracks"]
    assert [slot["bundle"] for slot in kick["chain"]] == [FAKE_BUNDLE] and vox["chain"] == [] and job["master_chain"] == []
    assert [c["file"] for c in vox["clips"]] == [str(audio)] and job["missing_audio_clips"] == 2
    assert (kick["parent"], vox["sends"], verb["kind"]) == (0, [{"to": 3, "level_db": -6.0206}], "return")
    assert kick["sends"][0]["level_db"] == -70.0
    assert all(round(t["makeup_db"], 2) == 3.01 for t in job["project_tracks"])     # Live's pan law: unity at centre


def test_import_is_repeatable_and_refuses_an_empty_file(imported, tmp_path):
    source, directory, _, _ = imported
    als_import.import_als(source, tmp_path / "again")
    assert (tmp_path / "again" / "project.jsonl").read_bytes() == (directory / "project.jsonl").read_bytes()
    (tmp_path / "placeholder.als").write_bytes(b"")
    with pytest.raises(ProjectError, match="empty"):
        als_import.import_als(tmp_path / "placeholder.als", tmp_path / "nothing")
    total = als_import.survey([str(source), str(tmp_path / "placeholder.als")], tmp_path / "survey")
    assert (total["sets"], total["intact"], total["notes"], total["audio_clips_needing_stretch"]) == (2, 1, 4, 1)


def test_loop_passes():
    assert list(als_import._passes(8, False, 2, 6, 0)) == [(0.0, 2, 8)]
    assert list(als_import._passes(10, True, 0, 4, 1)) == [(0.0, 1, 3), (3, 0, 4), (7, 0, 3)]
    assert list(als_import._passes(3, True, 0, 4, 9)) == [(0.0, 0, 3)]          # a start past the loop end


def test_a_switch_driven_by_a_rack_macro_and_a_rack_that_is_off_decide_what_is_on(tmp_path):
    def mapped(tag, macro, low=1, high=0, saved="true") -> str:      # the saved switch keeps its old value: the knob decides
        return (f'<{tag} Id="0"><On><KeyMidi><IsNote Value="false"/><Channel Value="16"/><NoteOrController Value="{macro}"/></KeyMidi>'
                f'{v("Manual", saved)}<MidiCCOnOffThresholds><Min Value="{low}"/><Max Value="{high}"/></MidiCCOnOffThresholds></On></{tag}>')

    def rack(devices, on="true", knobs=(0, 127)) -> str:
        macros = "".join(f'<MacroControls.{i}>{v("Manual", knob)}</MacroControls.{i}>' for i, knob in enumerate(knobs))
        return (f'<AudioEffectGroupDevice Id="0"><On>{v("Manual", on)}</On>{macros}<Branches><AudioEffectBranch Id="0"><DeviceChain>'
                f'<AudioToAudioDeviceChain><Devices>{devices}</Devices></AudioToAudioDeviceChain></DeviceChain></AudioEffectBranch>'
                '</Branches></AudioEffectGroupDevice>')

    devices = (rack(mapped("Reverb", 0) + mapped("Delay", 1) + mapped("Echo", 1, low=64, high=100) + stock("Chorus2"))
               + rack(stock("Phaser"), on="false") + stock("Limiter") + mapped("Amp", 0))
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><Ableton Creator="Ableton Live 12.0"><LiveSet><Tracks>'
           f'{track("AudioTrack", 12, "Vox", devices=devices, sequencer="Sample")}</Tracks>{track("MainTrack", 0, "Main", sequencer="Sample", tempo=120)}'
           '</LiveSet></Ableton>')
    (tmp_path / "macros.als").write_bytes(gzip.compress(xml.encode()))
    als_import.import_als(tmp_path / "macros.als", tmp_path / "project")
    found = {d["plugin"]["name"]: d["was_enabled"] for d in Project.load(tmp_path / "project").query("device")}
    assert found == {"Reverb": False,        # its knob is at 0, under the mapping's Min of 1
                     "Delay": True,          # its knob is at 127
                     "Echo": False,          # 127 is above a range of 64 to 100
                     "Chorus2": True,        # not mapped: its own switch
                     "Phaser": False,        # on, but inside a rack that is off
                     "Limiter": True,
                     "Amp": True}            # the same mapping outside a rack means nothing: its own switch

