"""
test_device_match.py — the test signal, the settings spread and the Live probes, without Live.

    pytest daw_bench/device_match
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "harness"))

import capture_refs as cr  # noqa: E402
import live_probes as lp  # noqa: E402
import match_signal as signals  # noqa: E402
import test_mirror_commands as fake  # noqa: E402


# ---- the signal --------------------------------------------------------------------------------
def test_signal_is_the_same_every_time_and_its_sections_hold_what_they_say():
    audio = signals.build()
    assert audio.shape == (int(signals.SECONDS * signals.RATE), 2) and np.array_equal(audio, signals.build())
    assert np.max(np.abs(audio)) == pytest.approx(signals.db(-3), abs=1e-9)        # the drums are the loudest part
    click = signals.cut(audio, "click")
    assert np.count_nonzero(click[:, 0]) == 1 and click[0, 0] == 0.5
    rms = lambda x: 20 * np.log10(np.sqrt(np.mean(x ** 2)))                      # noqa: E731
    assert rms(signals.cut(audio, "noise")[:, 0]) == pytest.approx(-18.0, abs=0.2)
    steps = signals.cut(audio, "steps")[:, 0]
    half = signals.RATE // 2
    levels = [rms(steps[i * half + 2000:(i + 1) * half - 2000]) + 3.01 for i in range(10)]     # sine: peak = rms + 3 dB
    assert levels == pytest.approx(signals.STEP_DB, abs=0.05)
    sides = signals.cut(audio, "sides")
    assert np.all(sides[:signals.RATE, 1] == 0) and np.all(sides[signals.RATE:, 0] == 0)
    assert np.all(signals.cut(audio, "tail") == 0)
    assert all(a[1] <= b[0] for a, b in zip(list(signals.SECTIONS.values()), list(signals.SECTIONS.values())[1:]))


def test_sweep_covers_the_audible_range():
    spectrum = np.abs(np.fft.rfft(signals.sweep()))
    hz = np.fft.rfftfreq(6 * signals.RATE, 1 / signals.RATE)
    level = lambda f: 20 * np.log10(np.mean(spectrum[(hz > f * 0.9) & (hz < f * 1.1)]))    # noqa: E731
    assert level(100) - level(10000) == pytest.approx(20.0, abs=1.5)            # a log sweep falls 10 dB a decade in power
    assert level(30) > level(25000) + 40


# ---- the settings spread -----------------------------------------------------------------------
PARAMS = [{"name": "Device On", "value": 1.0, "min": 0.0, "max": 1.0, "quantized": True},
          {"name": "Threshold", "value": 1.0, "min": 0.0, "max": 1.0, "quantized": False},
          {"name": "Ratio", "value": 0.0, "min": 0.0, "max": 1.0, "quantized": False},
          {"name": "Model", "value": 0.0, "min": 0.0, "max": 2.0, "quantized": True}]


def test_settings_start_as_loaded_then_the_base_then_one_move_each():
    spec = {"base": {"Threshold": 0.4}, "focus": ["Threshold", "Model", "Knee"]}
    settings, missing = cr.settings_for(PARAMS, spec)
    assert missing == ["Knee"]
    assert settings[:2] == [{}, {"Threshold": 0.4}]
    assert settings[2:4] == [{"Threshold": 0.15}, {"Threshold": 0.4, "Model": 1.0}]       # each parameter once...
    assert settings[4:] == [{"Threshold": 0.85}, {"Threshold": 0.4, "Model": 2.0}]        # ...before any twice
    assert all(s.get("Model", 0) == int(s.get("Model", 0)) for s in settings)


def test_settings_respect_the_budget():
    settings, _ = cr.settings_for(PARAMS, {"focus": ["Threshold", "Ratio", "Model"], "budget": 4})
    assert len(settings) == 4 and settings[0] == {}


def test_every_device_spec_names_parameters_live_has():
    import json
    table = json.loads((HERE / "live_parameters.json").read_text())       # read from Live 12.4 by capture_refs
    for device, spec in cr.DEVICES.items():
        if "presets" in spec:
            continue                                         # those load whole presets; they name no parameters
        known = {p["name"] for p in table[spec.get("device", device)]["params"]}
        assert cr.settings_for(table[spec.get("device", device)]["params"], spec)[1] == [], device


def test_a_spec_can_list_its_takes_outright():
    settings, missing = cr.settings_for(PARAMS, {"takes": [{"Threshold": 0.5, "Model": 2}, {"Nope": 1}]})
    assert settings == [{}, {"Threshold": 0.5, "Model": 2.0}, {}] and missing == ["Nope"]


def test_live_display_text_becomes_numbers():
    import match
    assert [match.unit(t) for t in ("9.0 %", "70.6 Hz", "1.23 kHz", "-17.5 dB", "-inf dB", "0.71", "C", "35L", "50R")] == \
        [pytest.approx(0.09), 70.6, 1230.0, -17.5, -200.0, 0.71, 0.0, -0.7, 1.0]
    shown = {"Channel Mode": [3.0, "Swap"], "Left Inv": [1.0, "On"], "Right Inv": [0.0, "Off"], "Stereo Width": [1.7, "289 %"],
             "Mono": [0.0, "Off"], "Bass Mono": [1.0, "On"], "Bass Freq": [0.5, "158 Hz"], "Balance": [-0.7, "35L"],
             "Output": [0.25, "8.75 dB"], "Mute": [0.0, "Off"], "DC Filter": [1.0, "On"]}
    assert match.utility_from_live(shown) == {
        "channel_mode": "swap", "invert_left": True, "invert_right": False, "width": 2.89, "mono": False, "bass_mono": True,
        "bass_mono_hz": 158.0, "balance": -0.7, "gain_db": 8.75, "mute": False, "dc_filter": True}
    assert match.utility_from_live(dict(shown, Output=[-0.7, "-26.4 dB"]))["gain_db"] == -26.4       # below -17.5 dB: the text


# ---- the probes, against a stand-in for Live --------------------------------------------------
class FakeClient:
    def __init__(self):
        self.ctx = fake.Ctx()
        song = self.ctx._song
        song.tracks = song.tracks[:2]                        # a scratch set: the group and its one track
        song.tracks[1].arrangement_clips = []
        song.view.selected_track, song.view.detail_clip = song.tracks[1], None
        self.ctx._app.file_path = ""
        marks = []
        song.begin_undo_step = lambda: marks.append(list(song.tracks))
        song.end_undo_step = lambda: None
        song.undo = lambda: setattr(song, "tracks", marks.pop())

    def send(self, command, params=None):
        params = params or {}
        handler = fake.mc.READS.get(command) or fake.mc.WRITES.get(command)
        if handler:
            return handler(self.ctx, params)
        if command == "delete_track":
            del self.ctx._song.tracks[params["track_index"]]
            return {}
        raise AssertionError(command)


def test_probes_answer_each_question_and_leave_the_set_as_it_was(monkeypatch):
    monkeypatch.setitem(sys.modules, "Live", type(sys)("Live"))
    sys.modules["Live"].Clip = fake.Obj(MidiNoteSpecification=lambda **f: f)
    client = FakeClient()
    out = lp.run(client)
    assert out["create_changes_selection"] == ["selected_track"] and out["create_keeps_state"] == []
    assert out["insert_device"] == {"ok": True, "changed": []}
    assert out["group"] == {"index_inside_joins": True, "index_after_last_child_joins": True, "duplicate_joins": True}
    assert out["undo_step"] == {"available": True, "tracks_made": 2, "undos_needed": 1, "single_step": True}
    assert [t.name for t in client.ctx._song.tracks] == ["Recs", "Idea 1"]
    text = lp.table(out)
    assert "12.4.16" in text and "nothing changes" in text and "not shown" in text


def test_capture_and_probes_refuse_a_real_project():
    client = FakeClient()
    client.ctx._app.file_path = "/Music/My Song Project/My Song.als"
    with pytest.raises(cr.NotScratch, match="saved project"):
        lp.run(client)
    client.ctx._app.file_path = "/tmp/Scratch.als"
    cr.require_scratch_set(client)
    client.ctx._song.tracks[1].arrangement_clips = [fake.Clip(0.0, 4.0, notes=[])]
    with pytest.raises(cr.NotScratch, match="1 clips"):
        cr.require_scratch_set(client)


def test_the_key_and_the_steady_programme_line_up():
    key, steady = signals.key(), signals.steady()
    assert key.shape == steady.shape == (int(signals.SECONDS * signals.RATE), 2)
    assert np.max(np.abs(key)) <= 1.0 and abs(20 * np.log10(np.max(np.abs(steady))) - signals.STEADY_DB) < 0.01
    at = int(signals.KEY_SECTIONS["levels"][0] * signals.RATE)
    peaks = [np.max(np.abs(key[at + int(0.5 * n * signals.RATE):][:int(0.1 * signals.RATE), 0])) for n in range(len(signals.KEY_LEVELS_DB))]
    assert np.allclose([20 * np.log10(p) for p in peaks], signals.KEY_LEVELS_DB, atol=0.05)          # the stepped bursts
    assert not np.any(key[int(20.0 * signals.RATE):int(20.5 * signals.RATE), 0])                  # silence to release into


def test_the_trigger_probe_puts_each_event_where_its_table_says():
    probe = signals.key_probe()
    assert probe.shape == (int(signals.SECONDS * signals.RATE), 2) and np.max(np.abs(probe)) <= 1.0
    for n, (what, value) in enumerate(signals.PROBE_EVENTS):
        at = int(round((1.0 + signals.PROBE_STEP * n) * signals.RATE))
        before = probe[at - int(0.45 * signals.RATE):at - 1, 0]
        assert np.max(np.abs(probe[at:at + 480, 0])) > 0                       # something starts here
        if what == "over_bed_db":
            assert np.max(np.abs(before[-9600:])) == pytest.approx(10 ** (-26 / 20), rel=0.01)   # the bed is already running
        else:
            assert np.max(np.abs(before)) == 0.0                                # out of silence
        if what == "level_db":
            assert np.max(np.abs(probe[at:at + 480, 0])) == pytest.approx(10 ** (value / 20), rel=0.01)


def test_the_note_pattern_fits_the_recording_and_asks_each_question():
    notes = signals.midi_pattern()
    assert notes == signals.midi_pattern()                                   # the same every time
    assert all(0 < start and start + length < signals.SECONDS * 2 for _, start, length, _ in notes)     # beats at 120 BPM
    assert all(1 <= velocity <= 127 and 0 <= pitch <= 127 for pitch, _, _, velocity in notes)
    assert {1, 32, 64, 100, 127} <= {n[3] for n in notes} and {48, 60, 72} <= {n[0] for n in notes}
    starts = sorted(n[1] for n in notes)
    assert min(b - a for a, b in zip(starts, starts[1:])) < 0.25              # notes close enough to cut each other


def test_a_preset_finds_its_sample_by_full_path():
    import gzip
    import xml.etree.ElementTree as ET
    import set_presets
    device = ET.fromstring('<DrumCell Id="3"><On><Manual Value="false"/></On><SampleRef><FileRef><RelativePathType Value="6"/>'
                           '<RelativePath Value="Samples/kick.wav"/><Path Value="/music/Samples/kick.wav"/></FileRef></SampleRef></DrumCell>')
    saved = ET.fromstring(gzip.decompress(set_presets.preset_bytes(device, {"MajorVersion": "5"})))[0]
    assert saved.attrib == {} and saved.find("On/Manual").get("Value") == "true"
    ref = saved.find("SampleRef/FileRef")
    assert (ref.find("RelativePathType").get("Value"), ref.find("RelativePath").get("Value")) == ("0", "")
    assert ref.find("Path").get("Value") == "/music/Samples/kick.wav"
    assert device.find("SampleRef/FileRef/RelativePathType").get("Value") == "6"       # the set's own device is not touched
