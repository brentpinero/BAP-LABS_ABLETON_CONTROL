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
