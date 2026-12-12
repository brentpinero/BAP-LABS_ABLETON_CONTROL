"""
set_presets.py — the settings of Live's own devices that saved sets actually use, written out as
Live preset files so capture_refs.py can record Live at exactly those settings.

    python daw_bench/device_match/set_presets.py sets.txt            # count them (prints a table)
    python daw_bench/device_match/set_presets.py sets.txt --write    # and write the presets
    python daw_bench/device_match/set_presets.py --remove            # take the presets out again

`sets.txt` lists .als paths, one per line. A setting is a device's whole state apart from what
only the screen cares about (signature()), so two devices that sound the same count once.
A preset file (.adv) is the device's own XML from the set, gzipped under the set's <Ableton>
header; Live loads it from the User Library like any preset. They go in one folder,
"<User Library>/Presets/Audio Effects/DM device match", named by class and signature only (no
set or track names), with an index in refs/set_presets.json and a copy of each in
refs/set_presets/ (which match.py imports the settings from, so --remove does not take those).
Nothing here reads Ableton's code.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
REFS = HERE / "refs"
FOLDER_NAME = "DM device match"
USER_LIBRARY = Path.home() / "Music" / "Ableton" / "User Library"

# Live's class name -> the device's name in Live's browser
CLASSES = {"Compressor2": "Compressor", "GlueCompressor": "Glue Compressor", "Saturator": "Saturator", "Roar": "Roar",
           "Reverb": "Reverb", "Amp": "Amp", "Echo": "Echo", "MultibandDynamics": "Multiband Dynamics",
           "AutoFilter2": "Auto Filter", "AutoFilter": "Auto Filter (old)", "GrainDelay": "Grain Delay",
           "FilterDelay": "Filter Delay", "Eq8": "EQ Eight", "StereoGain": "Utility", "OriginalSimpler": "Simpler", "DrumCell": "Drum Cell",
           "MxDeviceAudioEffect": "Max Audio Effect"}

# State that does not change the sound: ids, what is folded or selected on screen, names, automation hooks.
SCREEN_ONLY = {"LomId", "LomIdView", "IsExpanded", "BreakoutIsExpanded", "Pointee", "LastSelectedTimeableIndex",
               "LastSelectedClipEnvelopeIndex", "LastPresetRef", "LockedScripts", "IsFolded", "ShouldShowPresetName",
               "UserName", "Annotation", "SourceContext", "ViewData", "OverwriteProtectionNumber", "SpectrumAnalyzer",
               "SelectedBand", "EditMode", "AutomationTarget", "ModulationTarget", "MidiControllerRange",
               "MidiCCOnOffThresholds", "UpperDisplayString", "LowerDisplayString", "AuditionOnOff", "On",
               "ModulationSourceCount", "ParametersListWrapper", "BranchSourceContext", "SideListen"}


def signature(device: ET.Element) -> str:
    """Eight hex digits that are the same for two devices exactly when their sounding state is."""
    parts: list = []

    def walk(element: ET.Element, path: str) -> None:
        for child in element:
            if child.tag in SCREEN_ONLY:
                continue
            here = f"{path}/{child.tag}"
            if child.get("Value") is not None:
                parts.append(f"{here}={child.get('Value')}")
            if child.text and child.text.strip():                # binary state (Max devices, samples)
                parts.append(f"{here}#{hashlib.sha1(''.join(child.text.split()).encode()).hexdigest()[:12]}")
            walk(child, here)
    walk(device, "")
    return hashlib.sha1("\n".join(parts).encode()).hexdigest()[:8]


def distinct(set_paths: list, classes=CLASSES) -> dict:
    """{class: {signature: {"count", "on", "device" (one example element), "header" (its set's <Ableton> attributes)}}}"""
    found: dict = {name: {} for name in classes}
    for path in set_paths:
        root = ET.parse(gzip.open(path)).getroot()
        for name in classes:
            for device in root.iter(name):
                entry = found[name].setdefault(signature(device), {"count": 0, "on": 0, "device": device, "header": dict(root.attrib)})
                entry["count"] += 1
                entry["on"] += device.find("On/Manual") is not None and device.find("On/Manual").get("Value") == "true"
    return found


def preset_bytes(device: ET.Element, header: dict) -> bytes:
    """The .adv file for one device: switched on, under the header of the set it came from."""
    device = copy.deepcopy(device)
    device.attrib.clear()                                   # inside a set it carries an Id; with one, Live will not load it
    if (on := device.find("On/Manual")) is not None:
        on.set("Value", "true")
    for ref in device.iter("FileRef"):                      # a sample: found by its full path, not relative to the set's project
        if ref.find("RelativePathType") is not None and ref.find("Path") is not None and ref.find("Path").get("Value"):
            ref.find("RelativePathType").set("Value", "0")
            if ref.find("RelativePath") is not None:
                ref.find("RelativePath").set("Value", "")
    root = ET.Element("Ableton", header)
    root.append(device)
    return gzip.compress(b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8"))


def folder(user_library: Path = USER_LIBRARY) -> Path:
    return user_library / "Presets" / "Audio Effects" / FOLDER_NAME


def write(found: dict, user_library: Path = USER_LIBRARY, skip_unused: bool = True) -> list:
    """Writes one preset per setting and the index; returns the index ([{class, device, signature, count, on, file}])."""
    out = folder(user_library)
    out.mkdir(parents=True, exist_ok=True)
    (REFS / "set_presets").mkdir(parents=True, exist_ok=True)
    index = []
    for name, settings in found.items():
        for sig, entry in sorted(settings.items(), key=lambda kv: -kv[1]["count"]):
            if skip_unused and entry["on"] == 0:
                continue                                         # only ever switched off: it never sounds
            file = out / f"{name} {sig}.adv"
            file.write_bytes(preset_bytes(entry["device"], entry["header"]))
            shutil.copyfile(file, REFS / "set_presets" / file.name)
            index.append({"class": name, "device": CLASSES[name], "signature": sig, "count": entry["count"],
                          "on": entry["on"], "file": file.name})
    REFS.mkdir(parents=True, exist_ok=True)
    (REFS / "set_presets.json").write_text(json.dumps(index, indent=1))
    return index


def write_variants(name: str, cls: str, variants: list, user_library: Path = USER_LIBRARY) -> list:
    """Presets at settings chosen here, including ones Live offers no parameter for (a Saturator's
    oversampling): the commonest saved-set preset of the class with `variants` ([{field: value}])
    written over it. A field is a path under the device ("PreDrive", "SideChain/OnOff"); its
    Manual value is set if it has one, else its own. Returns their index entries, also kept in
    refs/variant_presets.json."""
    saved = [e for e in json.loads((REFS / "set_presets.json").read_text()) if e["class"] == cls]
    if not saved:
        raise RuntimeError(f"no saved-set preset of {cls} to start from; run set_presets.py sets.txt --write first")
    roots = [ET.fromstring(gzip.open(REFS / "set_presets" / e["file"]).read()) for e in saved]
    # an instrument starts from the commonest preset whose sample is on disk (one without plays nothing)
    root = next((r for r in roots if any(Path(p.get("Value")).is_file() for p in r.iter("Path") if p.get("Value"))), roots[0])
    out = folder(user_library)
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for i, changes in enumerate(variants):
        device = copy.deepcopy(root[0])
        for field, value in changes.items():
            target = device.find(field)
            if target is None:
                raise RuntimeError(f"{cls} has no field {field}")
            target = target.find("Manual") if target.find("Manual") is not None else target
            target.set("Value", {True: "true", False: "false"}.get(value, str(value)) if isinstance(value, bool) else str(value))
        signature = f"v-{name}-{i:02d}"
        file = out / f"{cls} {signature}.adv"
        file.write_bytes(preset_bytes(device, dict(root.attrib)))
        shutil.copyfile(file, REFS / "set_presets" / file.name)
        entries.append({"class": cls, "device": CLASSES[cls], "signature": signature, "count": 0, "on": 1, "file": file.name, "changes": changes})
    index = REFS / "variant_presets.json"
    kept = [e for e in (json.loads(index.read_text()) if index.exists() else []) if not e["signature"].startswith(f"v-{name}-")]
    index.write_text(json.dumps(kept + entries, indent=1))
    return entries


def remove(user_library: Path = USER_LIBRARY) -> bool:
    out = folder(user_library)
    if out.is_dir():
        shutil.rmtree(out)
        return True
    return False


def main(argv: list) -> int:
    if argv == ["--remove"]:
        print("removed" if remove() else "nothing to remove", folder())
        return 0
    paths = [line.strip() for line in Path(argv[0]).read_text().splitlines() if line.strip()]
    found = distinct(paths)
    for name, settings in found.items():
        counts = sorted((e["count"] for e in settings.values()), reverse=True)
        print(f"{CLASSES[name]:20s} {sum(counts):4d} devices, {len(counts):3d} settings, the commonest: {counts[:6]}")
    if "--write" in argv:
        index = write(found)
        print(f"wrote {len(index)} presets to {folder()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
