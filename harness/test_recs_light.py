"""build_recs_light.py: the patcher is wired end to end and its pattern reads the group's badge."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_recs_light as light  # noqa: E402


def test_every_wire_joins_two_boxes_that_exist_and_have_those_ports():
    p = light.patcher()["patcher"]
    boxes = {b["box"]["id"]: b["box"] for b in p["boxes"]}
    for line in p["lines"]:
        (src, out), (dst, into) = line["patchline"]["source"], line["patchline"]["destination"]
        assert out < boxes[src]["numoutlets"] and into < boxes[dst]["numinlets"], line
    reached, frontier = set(), {"obj-device"}
    while frontier:                                             # from the device loading to the light, by wires
        reached |= frontier
        frontier = {l["patchline"]["destination"][0] for l in p["lines"] if l["patchline"]["source"][0] in frontier} - reached
    assert {"obj-name", "obj-find", "obj-count", "obj-light"} <= reached and p["openinpresentation"] == 1
    assert boxes["obj-count"]["saved_attribute_attributes"]["valueof"]["parameter_longname"] == "New"


def test_the_pattern_reads_the_count_recs_py_writes():
    typed = light.PATTERN.split(" ", 1)[1].replace("\\\\", "\\")   # what Max hands its regexp engine
    assert " " not in light.PATTERN.split(" ", 1)[1]                # a space would split the object's arguments
    assert re.search(typed, "Recs (3 new)").group(1) == "3" and re.search(typed, "Recs (12 new)").group(1) == "12"
    assert re.search(typed, "Recs") is None and re.search(typed, "Recs (new)") is None


def test_the_device_is_written_as_an_audio_effect(tmp_path):
    template = b"ampf" + b"\x04\x00\x00\x00" + b"aaaa" + b"meta" + b"\x04\x00\x00\x00" + b"\x00" * 4 + b"ptch" + b"\x00" * 4 + b"{}"
    (tmp_path / light.TEMPLATE).write_bytes(template)
    out = light.build(tmp_path)
    data = out.read_bytes()
    assert out.name == "BAP Labs Recs Light.amxd" and data[:4] == b"ampf" and data[8:12] == b"aaaa" and b"live.observer name" in data
    assert int.from_bytes(data[28:32], "little") == len(data) - 32 and data.endswith(b"\n\x00")
