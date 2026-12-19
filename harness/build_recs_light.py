"""
build_recs_light.py — generate the "Recs Light" Max for Live device.

The third notification the producer chose (with the group's badge and the status bar line):
a small device dragged once onto the Recs group. It watches the name of the track it sits on
and shows the number in "Recs (3 new)" with a light. Nothing is sent to it: recs.py already
renames the group, so the device needs no script, port or daemon, and works in any set.

    live.thisdevice -> "path this_device canonical_parent" -> live.path -> live.observer name
      -> regexp \\((\\d+)\\snew\\) -> the count (0 when the name carries none) -> number + light

The count is a device parameter ("New"), so it can be read back through the Remote Script.
Audio passes straight through (plugin~ -> plugout~).

Output: "BAP Labs Recs Light.amxd" in the User Library, beside the other BAP Labs devices.
Run:  python build_recs_light.py
"""
import json
import tempfile
from pathlib import Path

import device_ui
import maxpat_to_amxd

LIBRARY = Path.home() / "Music/Ableton/User Library/Presets/Audio Effects/Max Audio Effect"
TEMPLATE = "BAP Labs Mix Analysis Hub (Master).amxd"      # any audio effect of ours: its header is reused
NAME = "BAP Labs Recs Light"
PATTERN = "regexp \\\\((\\\\d+)\\\\snew\\\\)"              # typed in Max as: regexp \\((\\d+)\\snew\\)


def obj(id_, text, inlets, outlets, x, y, types=None):
    return {"box": {"id": id_, "maxclass": "newobj", "text": text, "numinlets": inlets, "numoutlets": outlets,
                    "outlettype": types or [""] * outlets, "patching_rect": [float(x), float(y), 220.0, 22.0]}}


def patcher() -> dict:
    count = {"box": {"id": "obj-count", "maxclass": "live.numbox", "varname": "New", "numinlets": 1, "numoutlets": 2,
                     "outlettype": ["", "float"], "parameter_enable": 1, "patching_rect": [40.0, 330.0, 44.0, 15.0],
                     "saved_attribute_attributes": {"valueof": {
                         "parameter_longname": "New", "parameter_shortname": "New", "parameter_type": 1,
                         "parameter_mmin": 0.0, "parameter_mmax": 64.0, "parameter_unitstyle": 0}}}}
    light = {"box": {"id": "obj-light", "maxclass": "led", "numinlets": 1, "numoutlets": 1, "outlettype": ["int"],
                     "parameter_enable": 0, "patching_rect": [40.0, 400.0, 24.0, 24.0]}}
    message = {"box": {"id": "obj-ask", "maxclass": "message", "text": "path this_device canonical_parent", "numinlets": 2,
                       "numoutlets": 1, "outlettype": [""], "patching_rect": [40.0, 80.0, 220.0, 22.0]}}
    boxes = [
        obj("obj-in", "plugin~", 2, 2, 400, 40, ["signal", "signal"]),
        obj("obj-out", "plugout~", 2, 2, 400, 120, ["signal", "signal"]),
        obj("obj-device", "live.thisdevice", 1, 3, 40, 40, ["bang", "int", "int"]),
        message,
        obj("obj-path", "live.path", 1, 3, 40, 120, ["", "", ""]),
        obj("obj-name", "live.observer name", 2, 2, 40, 160, ["", ""]),
        obj("obj-find", PATTERN, 1, 5, 40, 200, ["", "", "", "", ""]),
        obj("obj-number", "fromsymbol", 1, 1, 40, 250),
        obj("obj-none", "t 0", 1, 1, 280, 250, ["int"]),
        obj("obj-any", "> 0", 2, 1, 40, 365, ["int"]),
        device_ui._pres(count, 44, 26, 40, 15),
        device_ui._pres(light, 10, 22, 24, 24),
        device_ui.plabel("obj-title", "Recs", 10, 4, 80, fontsize=10.0, x=400, y=200),
        device_ui.plabel("obj-unit", "new", 44, 44, 40, x=400, y=230),
    ]
    wires = [("obj-in", 0, "obj-out", 0), ("obj-in", 1, "obj-out", 1),
             ("obj-device", 0, "obj-ask", 0), ("obj-ask", 0, "obj-path", 0), ("obj-path", 0, "obj-name", 1),
             ("obj-name", 0, "obj-find", 0), ("obj-find", 1, "obj-number", 0), ("obj-find", 4, "obj-none", 0),
             ("obj-find", 3, "obj-none", 0),     # the unmatched text: fires before the count (right to left), alone when there is none
             ("obj-number", 0, "obj-count", 0), ("obj-none", 0, "obj-count", 0),
             ("obj-count", 0, "obj-any", 0), ("obj-any", 0, "obj-light", 0)]
    made = {"fileversion": 1, "appversion": {"major": 8, "minor": 6, "revision": 0, "architecture": "x64", "modernui": 1},
            "classnamespace": "box", "rect": [50.0, 50.0, 700.0, 500.0], "gridsize": [15.0, 15.0],
            "devicewidth": 100.0, "boxes": boxes, "lines": [device_ui._line(*w) for w in wires]}
    device_ui.enable_presentation(made)
    return {"patcher": made}


def build(library: Path = LIBRARY) -> Path:
    out = library / f"{NAME}.amxd"
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / f"{NAME}.maxpat"
        source.write_text(json.dumps(patcher(), indent=1))
        maxpat_to_amxd.wrap(str(source), str(library / TEMPLATE), str(out))
    return out


if __name__ == "__main__":
    print(build())
