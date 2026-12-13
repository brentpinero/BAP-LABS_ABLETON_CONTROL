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
chain from the saved set, each device loaded as a preset file, so plugins arrive with their
exact state and Live's own devices as Live's own devices.

Live offers no way to make a group from a script, so the Recs group is made once by the
producer (any group whose name starts with "Recs"). Without one the parts are added at the
end of the set, ungrouped, and the result says so.

`live` is the Remote Script client (`send(command, params)`); the commands used are in
harness/AbletonMCP_Extended/mirror_commands.py.

State on 2026-12-12, Live 12.4.17, a scratch set: tracks, clips, notes, faders, the group's
new name and the side-effect check ran clean (2.0 s, no side effects). Loading a third-party
plugin's device as a preset file made this way froze Live twice (it never answered again and
had to be force-quit), so plugin devices are NOT loaded: they are named under "skipped" until
another route is proven. Loading Live's own devices this way is proven by the capture tooling
(daw_bench/device_match) but has not been run through deliver() yet.
"""
from __future__ import annotations

import gzip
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

GROUP = "Recs"
FOLDER = "Recs sounds"                     # in the User Library, under Presets/Audio Effects
BROWSER_PATH = "user_library/Presets/Audio Effects/" + FOLDER
PLUGIN_TAGS = ("PluginDevice", "AuPluginDevice")   # third-party plugins: not loaded as preset files (they froze Live)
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


def sound_presets(als: str | Path, live_track_id: str) -> List[dict]:
    """The device chain of one track of the saved set, each top-level device (a rack counts as
    one) as a preset file's bytes: [{"name", "data"}], in chain order."""
    root = ET.parse(gzip.open(als)).getroot()
    track = next((t for t in root.find("LiveSet/Tracks") if t.get("Id") == live_track_id), None)
    if track is None:
        raise ProjectError(f"the saved set has no track with Id {live_track_id}")
    presets = []
    for n, device in enumerate(track.findall("DeviceChain/DeviceChain/Devices/*")):
        if device.tag in PLUGIN_TAGS or any(inner.tag in PLUGIN_TAGS for inner in device.iter()):
            presets.append({"name": device.tag, "data": None})             # see the module docstring: it freezes Live
            continue
        data = set_presets.preset_bytes(device, dict(root.attrib))
        same = hashlib.sha256(gzip.decompress(data)).hexdigest()[:10]       # of the XML: the gzip wrapper holds the time of day
        presets.append({"name": f"rec {n:02d} {device.tag} {same}", "data": data})
    return presets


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


def deliver(live, project: Project, parts: Iterable[str], request: str, als: Optional[str | Path] = None,
            user_library: Path = set_presets.USER_LIBRARY, wait_s: float = 30.0) -> dict:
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
            presets = sound_presets(als, source[1:])
            folder = user_library / "Presets" / "Audio Effects" / FOLDER
            folder.mkdir(parents=True, exist_ok=True)
            entry["skipped"] = [p["name"] for p in presets if p["data"] is None]
            presets = [p for p in presets if p["data"] is not None]
            for preset in presets:
                (folder / (preset["name"] + ".adv")).write_bytes(preset["data"])
            if presets:
                _listed(send, [p["name"] for p in presets], wait_s)
            for preset in presets:
                loaded = send("load_preset", track_index=places[which], path=BROWSER_PATH, name=preset["name"])
                entry["devices"] = loaded["devices"]
            entry["sound"] = "from the set, without its plugins" if entry["skipped"] else "from the set"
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
        uris = {item["name"].rsplit(".adv", 1)[0]: item["uri"] for item in listing.get("items", [])}
        if all(name in uris for name in names):
            return uris
        if time.time() > deadline:
            raise ProjectError(f"Live's browser does not list the new presets under {BROWSER_PATH} yet; open the User Library once and retry")
        time.sleep(1.0)
