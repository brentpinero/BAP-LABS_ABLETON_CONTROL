"""
test_set_presets.py — the settings saved sets use, found and written as Live preset files.

    pytest daw_bench/device_match/test_set_presets.py
"""
from __future__ import annotations

import gzip
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import set_presets as sp  # noqa: E402


def compressor(threshold="0.5", on="true", lom="7", name="Kick comp", target="AudioIn/None") -> str:
    return (f'<Compressor2 Id="3"><LomId Value="{lom}"/><On><Manual Value="{on}"/></On><UserName Value="{name}"/>'
            f'<Threshold><Manual Value="{threshold}"/><AutomationTarget Id="{lom}9"/></Threshold>'
            f'<SideChain><RoutedInput><Routable><Target Value="{target}"/><UpperDisplayString Value="{name}"/></Routable>'
            '</RoutedInput></SideChain></Compressor2>')


def a_set(path: Path, *devices: str) -> Path:
    xml = f'<Ableton MajorVersion="5" MinorVersion="12.0_12402" Creator="Ableton Live 12.4.6"><LiveSet>{"".join(devices)}</LiveSet></Ableton>'
    path.write_bytes(gzip.compress(xml.encode()))
    return path


def test_a_signature_ignores_what_only_the_screen_shows():
    one = ET.fromstring(compressor())
    assert sp.signature(one) == sp.signature(ET.fromstring(compressor(on="false", lom="88", name="Other")))
    assert sp.signature(one) != sp.signature(ET.fromstring(compressor(threshold="0.25")))
    assert sp.signature(one) != sp.signature(ET.fromstring(compressor(target="AudioIn/Track.4/PostFxOut")))


def test_settings_are_counted_once_each_and_written_as_presets(tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "REFS", tmp_path / "refs")
    sets = [a_set(tmp_path / "a.als", compressor(), compressor(name="Snare", lom="12"), compressor(threshold="0.25", on="false")),
            a_set(tmp_path / "b.als", compressor(on="false"))]
    found = sp.distinct(sets, {"Compressor2": "Compressor"})["Compressor2"]
    assert sorted((e["count"], e["on"]) for e in found.values()) == [(1, 0), (3, 2)]

    library = tmp_path / "User Library"
    index = sp.write({"Compressor2": found}, library)
    assert [(e["device"], e["count"], e["on"]) for e in index] == [("Compressor", 3, 2)]      # the one never switched on is left out
    file = sp.folder(library) / index[0]["file"]
    root = ET.fromstring(gzip.open(file).read())
    assert root.tag == "Ableton" and root.get("MinorVersion") == "12.0_12402" and [c.tag for c in root] == ["Compressor2"]
    assert root.find("Compressor2/On/Manual").get("Value") == "true"
    assert root.find("Compressor2").attrib == {}                                  # no Id: Live refuses a preset that has one
    assert set(index[0]) == {"class", "device", "signature", "count", "on", "file"} and index[0]["signature"] in file.name

    variants = sp.write_variants("probe", "Compressor2", [{"Threshold": 0.25, "SideChain/RoutedInput/Routable/Target": "AudioIn/None"},
                                                          {"On": False}], library)
    assert [v["signature"] for v in variants] == ["v-probe-00", "v-probe-01"] and variants[0]["count"] == 0
    first = ET.fromstring(gzip.open(sp.folder(library) / variants[0]["file"]).read())[0]
    assert first.find("Threshold/Manual").get("Value") == "0.25" and first.find("SideChain/RoutedInput/Routable/Target").get("Value") == "AudioIn/None"
    assert (tmp_path / "refs" / "set_presets" / variants[1]["file"]).exists()                # match.py imports the settings from here
    assert len(sp.write_variants("probe", "Compressor2", [{"Threshold": 0.5}], library)) == 1
    assert [e["signature"] for e in json.loads((tmp_path / "refs" / "variant_presets.json").read_text())] == ["v-probe-00"]     # a rerun replaces its own
    with pytest.raises(RuntimeError, match="no field"):
        sp.write_variants("probe", "Compressor2", [{"Nothing": 1}], library)

    assert sp.remove(library) and not sp.folder(library).exists() and not sp.remove(library)
