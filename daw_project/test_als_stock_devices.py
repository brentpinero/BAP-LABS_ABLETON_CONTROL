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
                         f'{manual("Scale", 0.5)}{bands}</Eq8>')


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


def test_utility_carries_over_with_its_gain_in_db():
    params = als_import.stand_in(utility(), "StereoGain")["params"]
    assert params == {"channel_mode": "stereo", "invert_left": False, "invert_right": True, "width": 1.5, "mono": False,
                      "bass_mono": True, "bass_mono_hz": 150.0, "balance": -0.2, "gain_db": pytest.approx(3.0, abs=1e-3),
                      "mute": False, "dc_filter": True}
    assert als_import.stand_in(utility(ChannelMode=3), "StereoGain")["params"]["channel_mode"] == "swap"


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
