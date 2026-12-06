"""
live_probes.py — asks the running Live the questions the copy and the Recs delivery depend on.

    python daw_bench/device_match/live_probes.py

Run it with Live open on a scratch set (it refuses a saved project). For the group questions
the set needs ONE group with one track in it: make a MIDI track, press Cmd+G. Everything the
probes add is removed again. Results print as a table and are saved to
daw_bench/device_match/refs/live_probes.json.

    file path        can the script find the saved .als (needed for plugin state)
    undo step        can several changes share one step in the user's undo history
    into a group     does a track made at an index inside a group join it; does a duplicate
    selection        do the changes leave the selected track, the playhead and the transport alone
    stock device     does inserting one of Live's own devices work, and leave the selection alone
    snapshot         how long reading the whole set takes
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "harness"))

from capture_refs import REFS, require_scratch_set  # noqa: E402

PREFIX = "PROBE "
WATCHED = ("selected_track", "detail_clip", "focused_view", "visible", "playing", "position", "record",
           "loop", "tempo", "armed", "soloed")


def changed(before: dict, after: dict, shift_from: int | None = None) -> list:
    """The watched parts of the user's state that differ. A track added at `shift_from` moves
    the ones after it down a place, which is not a change to what is selected or armed."""
    def moved(i):
        return i + 1 if shift_from is not None and isinstance(i, int) and i >= shift_from else i
    expect = dict(before, selected_track=moved(before["selected_track"]),
                  armed=[moved(i) for i in before["armed"]], soloed=[moved(i) for i in before["soloed"]])
    return [k for k in WATCHED if expect.get(k) != after.get(k)]


def run(client) -> dict:
    require_scratch_set(client)
    out = {"api": client.send("probe_api")}
    snap = client.send("get_set_snapshot", {"params": "none"})
    group = next((t for t in snap["tracks"] if t["kind"] == "group"), None)
    out["file_path"] = {"found": bool(out["api"]["file_path"]),
                        "note": "an unsaved scratch set has no path; save it as 'scratch' and rerun to confirm"
                        if not out["api"]["file_path"] else "ok"}

    # selection: what Live does when left alone, then with the restore
    before = client.send("get_user_state")
    client.send("create_track", {"index": -1, "name": PREFIX + "raw", "keep_selection": False})
    out["create_changes_selection"] = changed(before, client.send("get_user_state"))
    before = client.send("get_user_state")
    client.send("create_track", {"index": -1, "name": PREFIX + "kept"})
    out["create_keeps_state"] = changed(before, client.send("get_user_state"))

    # one of Live's own devices
    end = client.send("get_user_state")["track_count"] - 1
    before = client.send("get_user_state")
    try:
        got = client.send("insert_device", {"track_index": end, "name": "EQ Eight"})
        out["insert_device"] = {"ok": "EQ Eight" in got["devices"], "changed": changed(before, client.send("get_user_state"))}
    except Exception as e:
        out["insert_device"] = {"ok": False, "error": str(e)}

    # into a group
    if group is None:
        out["group"] = {"skipped": "no group in the set (make a MIDI track and press Cmd+G), then rerun"}
    else:
        children = [t["index"] for t in snap["tracks"] if t["group"] == group["index"]]
        inside = client.send("create_track", {"index": group["index"] + 1, "name": PREFIX + "first in group"})
        after_last = client.send("create_track", {"index": max(children) + 2, "name": PREFIX + "after last child"})
        copy = client.send("duplicate_track", {"track_index": inside["index"], "name": PREFIX + "duplicate"})
        out["group"] = {"index_inside_joins": inside["group"] == group["index"],
                        "index_after_last_child_joins": after_last["group"] == group["index"],
                        "duplicate_joins": copy["group"] == group["index"]}

    # one undo step for a whole delivery
    count = client.send("get_user_state")["track_count"]
    batch = client.send("batch", {"commands": [
        {"type": "create_track", "params": {"index": -1, "name": PREFIX + "batch 1"}},
        {"type": "create_track", "params": {"index": -1, "name": PREFIX + "batch 2"}},
        {"type": "fill_track", "params": {"track_index": count, "mute": True, "volume": 0.5,
                                          "clips": [{"start": 0.0, "length": 4.0, "name": "probe",
                                                     "notes": [{"pitch": 60, "start": 0.0, "length": 1.0}]}]}}]})
    made = client.send("get_user_state")["track_count"] - count
    try:
        after_undo = client.send("undo")["track_count"]
        out["undo_step"] = {"available": batch["undo_step"], "tracks_made": made,
                            "one_undo_removed": count + made - after_undo, "single_step": after_undo == count}
    except Exception as e:
        out["undo_step"] = {"available": batch["undo_step"], "tracks_made": made, "error": str(e)}

    # reading the set
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        client.send("get_set_snapshot", {})
        times.append((time.perf_counter() - t0) * 1000)
    out["snapshot_ms"] = {"median": round(sorted(times)[2], 1), "worst": round(max(times), 1),
                          "tracks": snap["track_count"], "note": "an empty set; time it on a real one, read-only"}

    # tidy up
    tracks = client.send("get_set_snapshot", {"params": "none", "clips": False})["tracks"]
    for t in sorted(tracks, key=lambda t: -t["index"]):
        if t["name"].startswith(PREFIX):
            client.send("delete_track", {"track_index": t["index"]})
    return out


def table(out: dict) -> str:
    api, rows = out["api"], []
    rows.append(("Live version", api["live_version"]))
    rows.append(("Set's file path readable", "yes" if out["file_path"]["found"] else "not shown: " + out["file_path"]["note"]))
    rows.append(("Creating a track changes the user's state", ", ".join(out["create_changes_selection"]) or "nothing"))
    rows.append(("...with the restore", ", ".join(out["create_keeps_state"]) or "nothing changes"))
    ins = out["insert_device"]
    rows.append(("Insert a stock device", ("works; changes: " + (", ".join(ins["changed"]) or "nothing")) if ins["ok"]
                 else "FAILS: " + ins.get("error", "device did not appear")))
    g = out["group"]
    if "skipped" in g:
        rows.append(("Tracks into a group", "not run: " + g["skipped"]))
    else:
        rows += [("Track at an index inside a group joins it", "yes" if g["index_inside_joins"] else "NO"),
                 ("Track just after the last child joins it", "yes" if g["index_after_last_child_joins"] else "no"),
                 ("Duplicate of a track in a group stays in it", "yes" if g["duplicate_joins"] else "NO")]
    u = out["undo_step"]
    rows.append(("One undo step for a batch", "error: " + u["error"] if "error" in u else
                 ("yes" if u["single_step"] else f"NO: one undo removed {u['one_undo_removed']} of {u['tracks_made']} tracks")
                 + ("" if u["available"] else " (no undo-step call in this Live)")))
    s = out["snapshot_ms"]
    rows.append(("Whole-set read", f"{s['median']} ms median, {s['worst']} ms worst ({s['tracks']} tracks)"))
    width = max(len(r[0]) for r in rows)
    return "\n".join(f"{name.ljust(width)}  {value}" for name, value in rows)


if __name__ == "__main__":
    from live_client import LiveClient

    with LiveClient(timeout=30.0) as live:
        result = run(live)
    REFS.mkdir(parents=True, exist_ok=True)
    (REFS / "live_probes.json").write_text(json.dumps(result, indent=1))
    print(table(result))
