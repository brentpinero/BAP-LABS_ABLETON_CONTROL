"""
recs.py — hand chosen parts back to the set open in Live, as muted tracks in a group called Recs.

The Ableton side of "here are your options": nothing that exists in the set is changed, the
producer's selection, transport and armed tracks are left as they were (and that is checked
on every delivery, not assumed), and they are told quietly: the group's name becomes
"Recs (3 new)" and one line appears in Live's status bar.

    deliver(live, project, ["t_ab12", ...], request="bass for bars 17-25", als="/path/to/set.als")

What arrives per part: a MIDI track inside the Recs group, named for the request and its
rank, muted and not armed, with its clip and notes, its fader, and its sound. The sound of a
part that borrowed a track's sound (search.py's {"like": track}) is that track's own device
chain from the saved set, as one Instrument Rack preset: Ableton's documented way to keep a
third-party plugin with its state ("group the plug-in to a Rack and save the Rack",
help.ableton.com/hc/en-us/articles/209073089). Inside a rack preset a plugin is its preset
node (the `Vst3Preset` each plugin device of a saved set already carries) and a Live device
sits in a device-preset wrapper; the rack around them is taken from a one-branch Instrument
Rack of Live's own Core Library.

Live offers no way to make a group from a script, so the Recs group is made once by the
producer (any group whose name starts with "Recs"). Without one the parts are added at the
end of the set, ungrouped, and the result says so.

`live` is the Remote Script client (`send(command, params)`); the commands used are in
harness/AbletonMCP_Extended/mirror_commands.py.

State on 2026-12-12, Live 12.4.17, a scratch set: a part arrived inside the Recs group with
its clip, notes, fader and a rack holding a saved set's whole track chain (Serum 2 as its
Vst3Preset, EQ Eight, two Saturators, Roar, and an effect rack with two Max for Live
devices) in 7.0 s (most of it Live's browser noticing the new file; the load itself takes
0.5 s), with no side effects, the playhead of a stopped set included. The 10 settings of those Live devices that could
be matched by name to the saved set are equal; and by audio: the same notes through the delivered Serum 2 in Live and through
the same state in the engine differ by 0.04 LU, every band within 0.1 dB. A rack whose
macro holds its devices off arrives with them off. Racks inside the chain and Max for Live devices go in too (a Max for Live
device uses the same wrapper as one of Live's own). What Live taught on the way: a plugin's device written as a device preset
(.adv) freezes Live (it has no such preset for plugins); inside a rack a Live device keeps
an Id attribute, alone in a preset file it must have none; a branch's name is one Value in
a preset (a set keeps it in parts); a rack Live cannot read is refused without a word. Left out of the rack and named under "skipped": devices that are
off, drum and MIDI effect racks, racks with return chains, and Audio Unit plugins.
"""
from __future__ import annotations

import copy
import gzip
import os
import hashlib
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "daw_bench" / "device_match"))

import handoff  # noqa: E402
import set_presets  # noqa: E402
from project import Project, ProjectError  # noqa: E402

MAX_PARTS = 8                              # in one delivery
KEPT = 24                                  # rack presets of ours left in the User Library
GROUP = "Recs"
FOLDER = "Recs sounds"                     # in the User Library, under Presets/Audio Effects
BROWSER_PATH = "user_library/Presets/Audio Effects/" + FOLDER
BRANCH_PRESETS = {"AudioEffectGroupDevice": "AudioEffectBranchPreset", "InstrumentGroupDevice": "InstrumentBranchPreset"}
CORE_RACKS = Path("/Applications/Ableton Live 12 Suite.app/Contents/App-Resources/Core Library/Racks/Instrument Racks")
COLOR = 13                                 # Live's colour index for the group while it holds something new
# what a delivery must leave exactly as it found it (get_user_state); track numbers are compared by name
UNTOUCHED = ("detail_clip", "focused_view", "visible", "playing", "record", "loop", "tempo")


def find_group(snapshot: dict) -> Optional[int]:
    """The Recs group's place in the set, None when the producer has not made one."""
    return next((t["index"] for t in snapshot["tracks"] if t["kind"] == "group" and t["name"].strip().lower().startswith(GROUP.lower())), None)


def inside(snapshot: dict, group: int) -> List[int]:
    """The places of the tracks inside a group (at any depth), in order."""
    parents = {t["index"]: t.get("group", -1) for t in snapshot["tracks"]}

    def within(index):
        while index is not None and index >= 0:
            index = parents.get(index, -1)
            if index == group:
                return True
        return False
    return [i for i in sorted(parents) if within(i)]


def part(project: Project, track: str, name: str) -> dict:
    """What Live is told about one part: its fader, pan, clips and notes."""
    entry = handoff._midi_tracks(project, [track])[0]
    record = entry["track"]
    return {"name": name, "mute": True, "volume": handoff.live_fader(record.get("volume_db", 0.0)), "pan": record.get("pan", 0.0),
            "clips": [{"start": item["clip"]["start"], "length": item["clip"]["length"], "name": name,
                       "notes": [{"pitch": n["pitch"], "start": n["start"], "length": n["length"], "velocity": n["velocity"]} for n in item["notes"]]}
                      for item in sorted(entry["clips"], key=lambda i: i["clip"]["start"])]}


_frame_cache: dict = {}                    # per library folder


def rack_frame(library: Path = CORE_RACKS) -> ET.Element:
    """A one-branch Instrument Rack preset of Live's own, parsed: the rack a part's sound is put in."""
    if library not in _frame_cache:
        for file in sorted(library.rglob("*.adg")):
            try:
                root = ET.parse(gzip.open(file)).getroot()
            except (OSError, ET.ParseError):
                continue
            preset = root.find("GroupDevicePreset")
            if (preset is not None and preset.find("Device/InstrumentGroupDevice") is not None
                    and len(preset.findall("BranchPresets/*")) == 1 and len(preset.findall("ReturnBranchPresets/*")) == 0):
                _frame_cache[library] = root
                break
        else:
            raise ProjectError(f"no one-branch Instrument Rack preset under {library} to build a sound from")
    return copy.deepcopy(_frame_cache[library])


def rack_preset(als: str | Path, live_track_id: str, frame: Optional[ET.Element] = None) -> dict:
    """The device chain of one track of the saved set as one Instrument Rack preset:
    {"name", "data" (the .adg file's bytes, None when nothing could go in), "holds": [device
    tags, in chain order], "skipped": [what was left out and why]}."""
    root = ET.parse(gzip.open(als)).getroot()
    track = next((t for t in root.find("LiveSet/Tracks") if t.get("Id") == live_track_id), None)
    if track is None:
        raise ProjectError(f"the saved set has no track with Id {live_track_id}")
    frame = copy.deepcopy(frame) if frame is not None else rack_frame()
    group = frame.find("GroupDevicePreset")
    number = group.find("OverwriteProtectionNumber").get("Value")
    holds, skipped = [], []
    mixer_ref = group.find("BranchPresets")[0].find("MixerPreset/AbletonDevicePreset/PresetRef")
    presets = _device_presets(track.findall("DeviceChain/DeviceChain/Devices/*"), number, mixer_ref, holds, skipped)
    if not presets:
        return {"name": None, "data": None, "holds": [], "skipped": skipped}
    slot = group.find("BranchPresets")[0].find("DevicePresets")
    for old in list(slot):
        slot.remove(old)
    slot.extend(presets)
    for name in group.findall("Device/InstrumentGroupDevice/UserName"):
        name.set("Value", "Rec sound")
    xml = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(frame, encoding="utf-8")
    return {"name": f"rec {hashlib.sha256(xml).hexdigest()[:12]}", "data": gzip.compress(xml), "holds": holds, "skipped": skipped}


def side_effects(before: dict, after: dict, new: set) -> List[str]:
    """What a delivery changed that it should not have: [] is the pass mark. `new`: where the
    delivered tracks sit; every other track is expected one place down for each new one above it."""
    found = [key for key in UNTOUCHED if before.get(key) != after.get(key)]
    if before["playing"] is False and abs(before.get("position", 0.0) - after.get("position", 0.0)) > 1e-6:
        found.append("position")
    old = sorted(set(range(after.get("track_count", 0))) - new)            # where each track from before is now

    def moved(indices):
        return sorted(old[i] if isinstance(i, int) and 0 <= i < len(old) else i for i in indices)
    for key in ("armed", "soloed"):
        if moved(before.get(key, [])) != sorted(after.get(key, [])):
            found.append(key)
    if moved([before.get("selected_track")]) != [after.get("selected_track")]:
        found.append("selected_track")
    return found


def _others(snapshot: dict, skip: set) -> list:
    """Every track a delivery has no business with, as what must stay the same about it. Live
    numbers tracks that were never named ("21-MIDI"), and the number moves when tracks are added."""
    return [(re.sub(r"^\d+-(?=(MIDI|Audio)$)", "", t["name"]), t["kind"], t["mute"], t["solo"], t["mixer"].get("volume"), t["mixer"].get("pan"),
             [d["name"] for d in t["devices"]]) for t in snapshot["tracks"] if t["index"] not in skip]


def _put(folder: Path, rack: dict) -> None:
    """Writes a rack preset where Live's browser finds it: whole or not at all (Live refuses a
    half-written rack without a word), and the oldest of ours beyond KEPT are removed (a rack
    Live has loaded lives in the set, not in the file)."""
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / (rack["name"] + ".part")
    partial.write_bytes(rack["data"])
    os.replace(partial, folder / (rack["name"] + ".adg"))
    ours = sorted((f for f in folder.glob("rec *.adg") if re.fullmatch(r"rec [0-9a-f]{12}\.adg", f.name)), key=lambda f: f.stat().st_mtime)
    for old in ours[:-KEPT]:
        old.unlink(missing_ok=True)


def _wrapped(device: ET.Element, number: str) -> ET.Element:
    """One of Live's own devices or a Max for Live device, in the wrapper a rack preset holds it in."""
    prepared = ET.fromstring(gzip.decompress(set_presets.preset_bytes(device, {})))[0]
    prepared.set("Id", "0")                                 # inside a rack a device keeps an Id (alone in a preset file it must have none)
    wrapper = ET.Element("AbletonDevicePreset")
    ET.SubElement(wrapper, "OverwriteProtectionNumber", Value=number)
    ET.SubElement(wrapper, "Device").append(prepared)
    ref = ET.SubElement(wrapper, "PresetRef")
    for last in device.findall("LastPresetRef/Value/*"):    # the preset it was made from, as the set has it
        ref.append(copy.deepcopy(last))
        ref[-1].set("Id", "0")
    return wrapper


def _group(rack: ET.Element, number: str, mixer_ref: Optional[ET.Element], holds: list, skipped: list) -> Optional[ET.Element]:
    """A rack of the set as the preset a rack preset holds it in: the rack device with its
    branches emptied, and each branch as a branch preset (its devices as presets, its mixer as
    a device preset). None, with the reason under `skipped`, for a rack that cannot go."""
    branches = list(rack.find("Branches")) if rack.find("Branches") is not None else []
    returns = rack.find("ReturnBranches")
    needed = ("MixerDevice", "DeviceChain/*/Devices", "IsSoloed", "BranchSelectorRange", "SessionViewBranchWidth", "AutoColored", "AutoColorScheme")
    if (rack.tag not in BRANCH_PRESETS or not branches or (returns is not None and len(returns))
            or any(b.find(name) is None for b in branches for name in needed)):
        skipped.append(f"{rack.tag} (a kind of rack not built yet)")
        return None
    wrapper = _wrapped(rack, number)
    wrapper.tag = "GroupDevicePreset"
    shell = wrapper.find("Device")[0]
    for branch in list(shell.find("Branches")):
        shell.find("Branches").remove(branch)
    out = ET.SubElement(wrapper, "BranchPresets")
    for n, branch in enumerate(branches):
        made = ET.SubElement(out, BRANCH_PRESETS[rack.tag], Id=str(n))
        named = branch.find("Name/UserName")                # a set keeps a branch's name in parts, a preset as one value
        ET.SubElement(made, "Name", Value=named.get("Value", "") if named is not None else "")
        made.append(copy.deepcopy(branch.find("IsSoloed")))
        inner = ET.SubElement(made, "DevicePresets")
        inner.extend(_device_presets(list(branch.find("DeviceChain/*/Devices")), number, mixer_ref, holds, skipped))
        mixer = ET.SubElement(ET.SubElement(made, "MixerPreset"), "AbletonDevicePreset", Id="0")
        ET.SubElement(mixer, "OverwriteProtectionNumber", Value=number)
        strip = ET.SubElement(ET.SubElement(mixer, "Device"), "AudioBranchMixerDevice", Id="0")
        strip.extend(copy.deepcopy(child) for child in branch.find("MixerDevice"))
        mixer.append(copy.deepcopy(mixer_ref) if mixer_ref is not None else ET.Element("PresetRef"))
        for name in ("BranchSelectorRange", "SessionViewBranchWidth"):
            made.append(copy.deepcopy(branch.find(name)))
        ET.SubElement(made, "DocumentColorIndex", Value=branch.find("Color").get("Value") if branch.find("Color") is not None else "0")
        for name in ("AutoColored", "AutoColorScheme"):
            made.append(copy.deepcopy(branch.find(name)))
        ET.SubElement(made, "SourceContext")
        if branch.find("ZoneSettings") is not None:         # an instrument rack's key and velocity zones
            made.append(copy.deepcopy(branch.find("ZoneSettings")))
    ET.SubElement(wrapper, "ReturnBranchPresets")
    return wrapper


def _device_presets(devices: list, number: str, mixer_ref: Optional[ET.Element], holds: list, skipped: list) -> list:
    """A chain of the set's devices as the presets a rack preset holds, numbered in order.
    Adds what went in to `holds` and what was left out (and why) to `skipped`."""
    presets = []
    for device in devices:
        on = device.find("On/Manual")
        if on is not None and on.get("Value") == "false":
            skipped.append(f"{device.tag} (off)")
            continue
        if device.tag == "PluginDevice" and device.find("PluginDesc/*/Preset/*") is not None:
            made = copy.deepcopy(device.find("PluginDesc/*/Preset/*"))     # Vst3Preset or VstPreset: state, class id, parameters
        elif device.tag in ("PluginDevice", "AuPluginDevice"):
            skipped.append(f"{device.tag} (an Audio Unit, or a plugin with no state in the set)")
            continue
        elif device.tag.endswith("GroupDevice"):
            made = _group(device, number, mixer_ref, holds, skipped)
            if made is None:
                continue
        else:
            made = _wrapped(device, number)
        holds.append(device.tag)
        presets.append(made)
    for n, preset in enumerate(presets):
        preset.attrib.clear()
        preset.set("Id", str(n))
    return presets


def deliver(live, project: Project, parts: Iterable[str], request: str, als: Optional[str | Path] = None,
            user_library: Path = set_presets.USER_LIBRARY, wait_s: float = 30.0, frame: Optional[ET.Element] = None) -> dict:
    """Adds `parts` (track ids of the project, best first) to the set open in Live and tells the
    producer. Returns {"delivered": [{"name", "index", "notes", "devices", "sound"}], "grouped",
    "group", "side_effects" ([] when Live was left as found), "outside_changed", "commands"}."""
    parts = list(parts)
    if not parts:
        raise ProjectError("nothing to deliver")
    commands = 0

    def send(command: str, **params) -> dict:
        nonlocal commands
        commands += 1
        return live.send(command, params)

    parts = list(parts)
    if not 1 <= len(parts) <= MAX_PARTS or len(set(parts)) != len(parts):
        raise ProjectError(f"a delivery is 1 to {MAX_PARTS} different tracks")
    before = send("get_user_state")
    snapshot = send("get_set_snapshot", params="none", clips=False)
    count = len(snapshot["tracks"])
    group = find_group(snapshot)
    members = inside(snapshot, group) if group is not None else []
    # a track made at the place of a group's last track lands inside the group, above that track
    at = members[-1] if members else -1
    label = re.sub(r"\s+", " ", request).strip()[:40] or "idea"
    specs = [part(project, track, f"{label} · {rank}") for rank, track in enumerate(parts, 1)]

    # tracks, clips, notes, faders: one batch, so one step of Live's undo where Live allows
    batch = []
    for spec in reversed(specs) if at >= 0 else specs:      # each lands above the one before: the best ends on top
        batch.append({"type": "create_track", "params": {"kind": "midi", "index": at, "name": spec["name"]}})
        batch.append({"type": "fill_track", "params": {"track_index": at if at >= 0 else count + len(batch) // 2, **spec}})
    made = send("batch", commands=batch)["results"][0::2]
    order = list(reversed(range(len(specs)))) if at >= 0 else list(range(len(specs)))
    places = {}                                             # part number -> where it sits once all are in
    for n, (which, result) in enumerate(zip(order, made)):
        places[which] = result["index"] + (len(made) - 1 - n if at >= 0 else 0)
    grouped = group is not None and all(result["group"] == group for result in made)

    # sounds: the borrowed track's own devices from the saved set, as preset files
    delivered = []
    for which, (track, spec) in enumerate(zip(parts, specs)):
        source = project.get(track).get("sound_from", "")
        entry = {"name": spec["name"], "index": places[which], "notes": sum(len(c["notes"]) for c in spec["clips"]), "devices": [], "sound": "none"}
        if als is not None and re.fullmatch(r"t\d+", source):
            try:                                            # the track is already in Live: a sound that fails is said, not raised
                rack = rack_preset(als, source[1:], frame)
                entry["skipped"] = rack["skipped"]
                if rack["data"] is not None:
                    _put(user_library / "Presets" / "Audio Effects" / FOLDER, rack)
                    _listed(send, [rack["name"]], wait_s)
                    entry["devices"] = send("load_preset", track_index=places[which], path=BROWSER_PATH, name=rack["name"])["devices"]
                    entry["holds"] = rack["holds"]
                entry["sound"] = ("not delivered: nothing in the chain could go in a rack" if rack["data"] is None
                                  else "from the set, in a rack" + (", with parts left out" if rack["skipped"] else ""))
            except Exception as e:                          # a damaged set file, a rack Live would not list, a lost connection
                entry["sound"] = f"not delivered: {type(e).__name__}: {e}"[:200]
        elif source:
            entry["sound"] = ("not delivered: no saved set was given" if als is None
                              else "not delivered: the part's sound is not a track of the saved set")
        delivered.append(entry)

    # telling the producer: the group's name and colour, and one line in the status bar
    if grouped:
        send("fill_track", track_index=group, name=f"{GROUP} ({len(parts)} new)", color_index=COLOR)
    send("show_message", text=f"{GROUP}: {len(parts)} new option{'s' if len(parts) != 1 else ''} for “{label}”")

    after = send("get_user_state")
    now = send("get_set_snapshot", params="none", clips=False)
    new = set(places.values())
    outside = _others(now, new | ({find_group(now)} if grouped else set())) != _others(snapshot, {group} if grouped else set())
    return {"delivered": delivered, "grouped": grouped, "group": f"{GROUP} ({len(parts)} new)" if grouped else None,
            "side_effects": side_effects(before, after, new), "outside_changed": outside, "commands": commands}


def _listed(send, names: List[str], wait_s: float) -> dict:
    """Waits until Live's browser lists each preset just written (it rescans on its own time)."""
    deadline = time.time() + wait_s
    while True:
        try:
            listing = send("get_browser_items_at_path", path=BROWSER_PATH)
        except Exception:  # noqa: BLE001  (a folder Live has not scanned yet is "not found")
            listing = {}
        uris = {item["name"].rsplit(".", 1)[0] if item["name"].endswith((".adv", ".adg")) else item["name"]: item["uri"]
                for item in listing.get("items", [])}
        if all(name in uris for name in names):
            return uris
        if time.time() > deadline:
            raise ProjectError(f"Live's browser does not list the new presets under {BROWSER_PATH} yet; open the User Library once and retry")
        time.sleep(1.0)
