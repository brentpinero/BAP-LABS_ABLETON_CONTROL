"""
test_als_stock_devices.py — Live's own devices in an imported set become the engine's stand-ins.

    pytest daw_project/test_als_stock_devices.py
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import als_import  # noqa: E402
import render as rd  # noqa: E402
from project import Project, ProjectError  # noqa: E402


def manual(tag, value) -> str:
    return f'<{tag}><Manual Value="{value}"/></{tag}>'


def band(i, on, mode, hz, gain, q) -> str:
    a = manual("IsOn", on) + manual("Mode", mode) + manual("Freq", hz) + manual("Gain", gain) + manual("Q", q)
    return f"<Bands.{i}><ParameterA>{a}</ParameterA><ParameterB>{a}</ParameterB></Bands.{i}>"


def eq8(mode=0) -> ET.Element:
    bands = band(0, "true", 0, 80, 0, 0.71) + band(1, "false", 3, 200, 6, 1) + band(2, "true", 3, 1000, -4.5, 2) \
        + band(3, "true", 5, 8000, 3, 0.71)
    return ET.fromstring(f'<Eq8>{manual("On", "true")}<Mode Value="{mode}"/>{manual("GlobalGain", -1.5)}'
                         f'{manual("Scale", 0.5)}{bands}{manual("AdaptiveQ", "true")}<AdaptiveQFactor Value="1.2"/>'
                         f'<AdaptiveQAffectsShelves Value="true"/></Eq8>')


def utility(**changes) -> ET.Element:
    fields = {"PhaseInvertL": "false", "PhaseInvertR": "true", "ChannelMode": 1, "StereoWidth": 1.5, "Mono": "false",
              "BassMono": "true", "BassMonoFrequency": 150, "Balance": -0.2, "Gain": 1.41253757, "Mute": "false",
              "DcFilter": "true", **changes}
    extra = '<MidSideBalanceOn Value="%s"/><LegacyMode Value="false"/>' % fields.pop("MidSideBalanceOn", "false")
    return ET.fromstring("<StereoGain>" + "".join(manual(k, v) for k, v in fields.items()) + extra + "</StereoGain>")


def test_eq_eight_bands_carry_over_in_their_own_units():
    found = als_import.stand_in(eq8(), "Eq8")
    assert found["kind"] == "eq" and found["params"]["output_gain_db"] == -1.5 and found["params"]["scale"] == 0.5
    assert found["params"]["bands"] == [                             # the band that is off is left out
        {"type": "lowcut48", "hz": 80.0, "gain_db": 0.0, "q": 0.71},
        {"type": "bell", "hz": 1000.0, "gain_db": -4.5, "q": 2.0},
        {"type": "highshelf", "hz": 8000.0, "gain_db": 3.0, "q": 0.71}]
    # Live keeps the switch under Manual and the two beside it directly (read wrongly until 2026-12-08)
    assert (found["params"]["adaptive_q"], found["params"]["adaptive_q_factor"], found["params"]["adaptive_q_shelves"]) == (True, 1.2, True)


def test_utility_carries_over_with_its_gain_in_db():
    params = als_import.stand_in(utility(), "StereoGain")["params"]
    assert params == {"channel_mode": "stereo", "invert_left": False, "invert_right": True, "width": 1.5, "mono": False,
                      "bass_mono": True, "bass_mono_hz": 150.0, "balance": -0.2, "gain_db": pytest.approx(3.0, abs=1e-3),
                      "mute": False, "dc_filter": True}
    assert als_import.stand_in(utility(ChannelMode=3), "StereoGain")["params"]["channel_mode"] == "swap"


def compressor(legacy="false", keyed="false", target="AudioIn/None", **changes) -> ET.Element:
    values = {"Threshold": "0.1791548878", "Ratio": "4", "Attack": "30", "Release": "120", "AutoReleaseControlOnOff": "false",
              "Gain": "3", "GainCompensation": "false", "DryWet": "1", "Model": "0", "LogEnvelope": "true", "Knee": "0.421875",
              "LookAhead": "1", "SideChainEq_On": "false", "SideChainEq_Mode": "5", "SideChainEq_Freq": "80", "SideChainEq_Q": "0.7071",
              "SideChainEq_Gain": "0", **changes}
    return ET.fromstring(f'<Compressor2>{"".join(manual(tag, value) for tag, value in values.items())}'
                         f'<SideChain>{manual("OnOff", keyed)}<RoutedInput><Routable><Target Value="{target}"/></Routable></RoutedInput></SideChain>'
                         f'<Live8LegacyMode Value="{legacy}"/></Compressor2>')


def test_a_compressor_carries_over_in_real_units():
    got = als_import.stand_in(compressor(), "Compressor")
    assert got["kind"] == "compressor"
    assert got["params"] == {"threshold_db": pytest.approx(-14.9357, abs=1e-3), "ratio": 4.0, "attack_ms": 30.0, "release_ms": 120.0,
                             "knee_db": 0.421875, "model": "peak", "lookahead_ms": 1.0, "output_db": 3.0, "makeup": False, "mix": 1.0}
    limiter = als_import.stand_in(compressor(Ratio="340282326356119256160033759537265639424", Model="1", SideChainEq_On="true"), "Compressor")["params"]
    assert limiter["ratio"] == 1e6 and limiter["model"] == "rms"                   # "inf : 1" stays a number the engine can read
    assert limiter["sidechain_eq"] == {"type": "highpass", "hz": 80.0, "q": 0.7071, "gain_db": 0.0}


def test_a_compressor_that_live_leaves_idle_passes_the_audio_through():
    idle = {"kind": "passthrough", "params": {}}
    assert als_import.stand_in(compressor(keyed="true", legacy="true", Threshold="0.0003"), "Compressor") == idle     # keyed from "No Input"
    assert als_import.stand_in(compressor(legacy="true", Threshold="1"), "Compressor") == idle                        # legacy, threshold 0 dB


def test_a_compressor_the_engine_cannot_play_yet_stays_a_placeholder():
    for unplayable in (compressor(keyed="true", target="AudioIn/Track.19/PostFxOut"),      # keyed from another track
                       compressor(legacy="true"),                                           # a legacy model set to act
                       compressor(Model="2"), compressor(LogEnvelope="false"), compressor(AutoReleaseControlOnOff="true"),
                       compressor(SideChainEq_On="true", SideChainEq_Mode="4")):
        assert als_import.stand_in(unplayable, "Compressor") is None


def saturator(**changes) -> ET.Element:
    values = {"PreDrive": "1.71428776", "PreDcFilter": "false", "Type": "1", "ColorOn": "true", "BaseDrive": "0", "ColorDepth": "0",
              "PostClip": "1", "PostDrive": "-3", "DryWet": "0.62", **changes}
    return ET.fromstring(f'<Saturator>{"".join(manual(tag, value) for tag, value in values.items())}<Oversampling Value="true"/></Saturator>')


def test_a_saturator_carries_over_unless_colour_or_an_unfitted_curve_is_in_play():
    assert als_import.stand_in(saturator(), "Saturator") == {"kind": "saturator", "params": {
        "type": "soft_sine", "drive_db": 1.71428776, "dc_filter": False, "output_clip": "soft", "output_db": -3.0, "mix": 0.62}}
    assert als_import.stand_in(saturator(ColorOn="false", BaseDrive="8.2", Type="5"), "Saturator")["params"]["type"] == "sinoid_fold"   # colour set but off
    for unplayable in (saturator(BaseDrive="8.2"), saturator(ColorDepth="-9"),            # colour doing something
                       saturator(Type="2"), saturator(Type="7")):                         # Bass Shaper, Waveshaper
        assert als_import.stand_in(unplayable, "Saturator") is None
    assert als_import.stand_in(saturator(Type="4"), "Saturator")["params"]["type"] == "hard_curve"
    assert als_import.stand_in(ET.fromstring("<Saturator/>"), "Saturator") is None


def test_modes_without_a_stand_in_stay_placeholders():
    assert als_import.stand_in(eq8(mode=2), "Eq8") is None                       # mid/side EQ
    assert als_import.stand_in(utility(MidSideBalanceOn="true"), "StereoGain") is None
    assert als_import.stand_in(ET.fromstring("<Eq8/>"), "Eq8") is None            # nothing to read
    assert als_import.stand_in(ET.fromstring("<Compressor2/>"), "Compressor2") is None


def test_meters_pass_the_audio_through():
    device = ET.fromstring('<MxDeviceAudioEffect><SourceContext><Value><BranchSourceContext><OriginalFileRef><FileRef>'
                           '<Path Value="/Library/Max Devices/Swiss Army Meter 5.3.3.amxd"/></FileRef></OriginalFileRef>'
                           '</BranchSourceContext></Value></SourceContext></MxDeviceAudioEffect>')
    assert als_import._device_file(device) == "Swiss Army Meter 5.3.3.amxd"
    assert als_import.stand_in(device, als_import._device_file(device)) == {"kind": "passthrough", "params": {}}
    assert als_import.stand_in(ET.fromstring("<MxDeviceAudioEffect/>"), "Some Ducker.amxd") is None


def test_an_imported_stand_in_reaches_the_engine_as_one_of_its_own_devices(tmp_path):
    found = als_import.stand_in(eq8(), "Eq8")
    p = Project.new()
    with p.transaction("test", "stock"):
        track = p.add("track", name="T")
        p.add("device", id="d0", track=track, plugin={"format": "native", "kind": found["kind"], "was": "Eq8"}, params=found["params"])
        p.add("device", id="d1", track=track, plugin={"format": "live", "name": "Compressor2"}, enabled=False)
        off = p.add("device", track=track, plugin={"format": "native", "kind": "utility"}, params={}, enabled=False)
    chain = rd.compile_job(p, tmp_path)["project_tracks"][0]["chain"]
    assert chain == [{"native": "eq", "params": found["params"]}]               # placeholders and switched-off devices stay out
    with p.transaction("test", "bad"):
        p.set(off, enabled=True, plugin={"format": "native", "kind": "reverb9"})
    with pytest.raises(ProjectError, match="no built-in device"):
        rd.compile_job(p, tmp_path)


def test_a_ducker_passes_audio_with_no_key_and_takes_its_key_from_a_tracks_output():
    def ducker(target, **knobs):
        knobs = {"Amount": 100, "Hold": 339.89502, "Release": 347.416656, "Curve": 0, "Envelope Mode": 0, "Invert": 0, **knobs}
        return ET.fromstring(f'<MxDeviceAudioEffect><InRoutings><MxDInRoutable Id="0"><Routable><Target Value="{target}"/></Routable>'
                             '</MxDInRoutable></InRoutings>' + "".join(
                                 f'<MxDFloatParameter Id="{i}"><ShortName Value="{k}"/><Timeable><Manual Value="{v}"/></Timeable></MxDFloatParameter>'
                                 for i, (k, v) in enumerate(knobs.items())) + '</MxDeviceAudioEffect>')
    name = "BAP_LABS-GMaudio-Ducker-1.6.amxd"
    assert als_import.stand_in(ducker("AudioIn/None"), name) == {"kind": "passthrough", "params": {}}
    found = als_import.stand_in(ducker("AudioIn/Track.12/TrackOut"), name)
    assert found["kind"] == "ducker" and found["sidechain"] == "t12"
    assert found["params"] == pytest.approx({"amount": 1.0, "hold_ms": 40.0, "release_ms": 125.0}, abs=0.05)   # as Live displays them
    assert als_import.stand_in(ducker("AudioIn/Track.12/TrackOut", Release=199.306427, Amount=50), name)["params"] == pytest.approx(
        {"amount": 0.5, "hold_ms": 40.0, "release_ms": 46.2}, abs=0.05)
    assert als_import.stand_in(ducker("AudioIn/Track.12/PostFxOut"), name) is None           # another tap: not recorded
    assert als_import.stand_in(ducker("AudioIn/Track.12/TrackOut", Curve=0.5), name) is None   # another release curve: not recorded
    assert als_import.stand_in(ducker("AudioIn/None"), "Some Other Device.amxd") is None


# ---- Simpler and Drum Cell become the engine's sampler ------------------------------------
def simpler(file, frames=8153, mode=1, **changes) -> ET.Element:
    one = {"FadeInTime": 0, "SustainMode": 0, "FadeOutTime": 0.1, **{k: v for k, v in changes.items() if k in ("FadeInTime", "SustainMode", "FadeOutTime")}}
    part = (f'<MultiSamplePart><RootKey Value="60"/><Volume Value="{changes.get("part_volume", 1)}"/><Panorama Value="0"/>'
            f'<SampleStart Value="{changes.get("start", 0)}"/><SampleEnd Value="{frames - 1}"/>'
            f'<SampleWarpProperties><IsWarped Value="false"/></SampleWarpProperties>'
            f'<SampleRef><FileRef><Path Value="{file}"/></FileRef><DefaultDuration Value="{frames}"/></SampleRef></MultiSamplePart>')
    return ET.fromstring(
        f'<OriginalSimpler><Player><MultiSampleMap><SampleParts>{part * changes.get("parts", 1)}</SampleParts></MultiSampleMap></Player>'
        f'<Globals><PlaybackMode Value="{mode}"/></Globals><Filter>{manual("IsOn", changes.get("filter", "false"))}</Filter>'
        f'<Pitch>{manual("TransposeKey", changes.get("transpose", 0))}{manual("TransposeFine", 0)}<Envelope>{manual("IsOn", "false")}</Envelope></Pitch>'
        f'<VolumeAndPan>{manual("Volume", changes.get("volume", 0))}{manual("VolumeVelScale", changes.get("vel", 0))}{manual("Panorama", 0)}'
        f'<OneShotEnvelope>{"".join(manual(k, v) for k, v in one.items())}</OneShotEnvelope></VolumeAndPan></OriginalSimpler>')


def drum_cell(file, frames=20000, **changes) -> ET.Element:
    fields = {"Voice_Transpose": 0, "Voice_Detune": 0, "Voice_VelocityToVolume": 0.35, "Voice_Filter_On": "true", "Voice_Filter_Frequency": 22000,
              "Voice_Envelope_Attack": 0.0001, "Voice_Envelope_Hold": 0.3, "Voice_Envelope_Decay": 1, "Voice_Envelope_Mode": 0,
              "Voice_PlaybackStart": 0, "Voice_PlaybackLength": 0.5, "Volume": 0, "Effect_On": "true", "Effect_StretchFactor": 1,
              "Effect_PunchAmount": 0, **changes}
    return ET.fromstring(f'<DrumCell><UserSample><Value><SampleRef><FileRef><Path Value="{file}"/></FileRef><DefaultDuration Value="{frames}"/>'
                         f'</SampleRef></Value></UserSample><Voice_Gain Value="0.5"/>{"".join(manual(k, v) for k, v in fields.items())}</DrumCell>')


def test_a_one_shot_simpler_and_a_drum_cell_become_the_sampler_with_their_sample_and_settings(tmp_path):
    file = tmp_path / "kick.wav"
    file.write_bytes(b"RIFF")                                               # only has to be there
    found = als_import.stand_in(simpler(file, vel=0.35, volume=-12, start=49, FadeInTime=6.86, transpose=-2), "OriginalSimpler")
    assert found["kind"] == "sampler"
    assert found["params"] == pytest.approx({"file": str(file), "root": 60, "start": 49, "end": 8153, "transpose": -2.0, "gain_db": -12.0,
                                             "velocity_to_volume": 0.35, "fade_in_ms": 6.86, "fade_out_ms": 0.1, "voices": 1})
    for other in (simpler(file, mode=0), simpler(file, mode=2), simpler(file, filter="true"), simpler(file, SustainMode=1),
                  simpler(file, parts=2), simpler(tmp_path / "gone.wav"), simpler(file, parts=0)):
        assert als_import.stand_in(other, "OriginalSimpler") is None          # classic, slicing, filtered, gated, several samples, none

    cell = als_import.stand_in(drum_cell(file), "DrumCell")
    assert cell["kind"] == "sampler"
    assert cell["params"] == pytest.approx({"file": str(file), "root": 60, "start": 0, "end": 10000, "transpose": 0.0, "gain_db": -6.0206,
                                            "velocity_to_volume": 0.35, "fade_in_ms": 0.1, "hold_ms": 300.0, "decay_ms": 1000.0,
                                            "fade_out_ms": 10.0, "fade_out_curve": "cosine", "voices": 1}, abs=1e-3)
    whole = als_import.stand_in(drum_cell(file, Voice_PlaybackStart=0.25, Voice_PlaybackLength=1), "DrumCell")["params"]
    assert (whole["start"], whole["end"], whole["fade_out_ms"]) == (5000, 20000, 0.0)      # to the sample's own end: no fade added
    for other in (drum_cell(file, Voice_Envelope_Mode=1), drum_cell(file, Voice_Filter_Frequency=800), drum_cell(file, Effect_PunchAmount=0.5),
                  drum_cell(file, Effect_StretchFactor=2), drum_cell(tmp_path / "gone.wav")):
        assert als_import.stand_in(other, "DrumCell") is None


def test_a_samplers_file_is_found_from_the_project_and_one_that_is_gone_is_left_out(tmp_path):
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio" / "kick.wav").write_bytes(b"RIFF")
    p = Project.new()
    with p.transaction("test", "sampler"):
        track = p.add("track", id="d", name="Drums")
        p.add("device", id="s", track=track, plugin={"format": "native", "kind": "sampler"}, params={"file": "audio/kick.wav", "root": 60})
    assert rd.compile_job(p, tmp_path)["project_tracks"][0]["chain"] == [
        {"native": "sampler", "params": {"file": str(tmp_path / "audio" / "kick.wav"), "root": 60}}]
    with p.transaction("test", "gone"):
        p.set("s", params={"file": "audio/gone.wav"})
    assert rd.compile_job(p, tmp_path)["project_tracks"][0]["chain"] == []
