"""
migration.py — the old tool surface, mapped onto the two-tool API (plan Phase 2 gate: "the 77
existing tool behaviours are reproducible through <= 5 tools").

The 77 are the entries of harness/unified_mcp_bridge.py's TOOL_CATALOG: 75 distinct names
(start_playback and stop_playback are listed twice). Each maps to one of:

    ("done", code)        the behaviour as an `execute` script; test_agent.py runs every one
    ("by_design", why)    nothing to reproduce: it existed only to steer Live's UI
    ("later", feature)    needs a model or engine feature that is not built yet

    python daw_project/migration.py          # the coverage table
"""
from __future__ import annotations

# Names every "done" script may use; the fixture song (test_agent.fixture_song) has a Bass
# track (MIDI clip, one device) and a Drums track (audio clip).
PRELUDE = '''bass, drums = song.find("Bass"), song.find("Drums")
dev = song.devices(bass)[0]["id"]
midi, audio = song.clips(bass)[0]["id"], song.clips(drums)[0]["id"]
'''

REALTIME = "clip launching (a session view of clip slots, Phase 3)"
WARP = "warp modes, warp markers and looping on audio clips (Phase 3)"
UI = "there is no UI selection or layout: records are addressed by id"

MIGRATION = {
    # session
    "get_session_info": ("done", "result = song.info()"),
    "get_all_tracks": ("done", "result = song.tracks()"),
    "set_tempo": ("done", "song.set_tempo(128)"),
    "start_playback": ("done", "result = song.play()"),
    "stop_playback": ("done", "song.play()\nresult = song.stop()"),
    # track
    "create_midi_track": ("done", 'result = song.add_track("Keys")'),
    "create_audio_track": ("done", 'result = song.add_track("Vox", index=0)'),
    "delete_track": ("done", "song.remove(drums)"),
    "get_track_info": ("done", 'result = {**song.get(bass), "clips": song.clips(bass), "devices": song.devices(bass)}'),
    "set_track_name": ("done", 'song.set(bass, name="Sub")'),
    "set_track_color": ("done", 'song.set(bass, color="#ff8800")'),
    "get_track_routing": ("done", 'result = {"output": song.get(bass).get("parent", "master"), "sends": song.query("send", track=bass)}'),
    "fold_track": ("done", "g = song.group([bass, drums])\nsong.set(g, folded=True)"),
    "create_return_track": ("done", 'result = song.add_track("Reverb", type="return")'),
    # device
    "get_device_parameters": ("done", "result = song.device_params(dev)"),
    "set_device_parameter": ("done", 'song.set_params(dev, **{"#1": 0.7})'),
    "set_device_parameter_by_name": ("done", "song.set_params(dev, Drive=0.8)"),
    "set_device_enabled": ("done", "song.set(dev, enabled=False)"),
    "delete_device": ("done", "song.remove(dev)"),
    "load_browser_item": ("done", 'result = song.add_device(bass, "kHs Delay", params={"Feedback": 0.4})'),
    # browser
    "get_browser_tree": ("done", 'result = song.plugins("kHs")'),
    "get_all_presets": ("done", "result = song.presets(limit=50)"),
    "search_presets": ("done", 'result = song.presets(query="bass")'),
    # clip
    "create_clip": ("done", "result = song.add_midi_clip(bass, 8, 4)"),
    "add_notes_to_clip": ("done", "result = song.add_notes(midi, [(48, 0, 0.5), (55, 1, 0.5, 80)])"),
    "fire_clip": ("later", REALTIME),
    "stop_clip": ("later", REALTIME),
    "set_clip_mute": ("done", "song.set(midi, mute=True)"),
    "set_clip_start_end": ("done", "song.set(midi, start=4, length=2)"),
    "set_clip_color": ("done", 'song.set(midi, color="#00aaff")'),
    # master
    "get_master_track": ("done", 'result = song.get("project")'),
    "set_master_volume": ("done", 'song.set("project", master_volume_db=-3.0)'),
    "get_master_device_parameters": ("done", 'd = song.add_device("master", "kHs Delay")\nresult = song.device_params(d)'),
    "set_master_device_parameter": ("done", 'd = song.add_device("master", "kHs Delay")\nsong.set_params(d, Feedback=0.2)'),
    # mixer
    "set_track_volume": ("done", "song.set(bass, volume_db=-6.0)"),
    "set_track_pan": ("done", "song.set(bass, pan=-0.3)"),
    "set_send_level": ("done", 'rev = song.add_track("Reverb", type="return")\nresult = song.send(bass, rev, -9.0)'),
    "set_track_mute": ("done", "song.set(bass, mute=True)"),
    "set_track_solo": ("done", "song.set(bass, solo=True)"),
    "get_return_tracks": ("done", 'result = song.query("track", type="return")'),
    "set_return_track_volume": ("done", 'rev = song.add_track("Reverb", type="return")\nsong.set(rev, volume_db=-3.0)'),
    # audio clip
    "get_audio_clip_properties": ("done", "result = song.get(audio)"),
    "set_clip_gain": ("done", "song.set(audio, gain_db=-4.0)"),
    "set_clip_pitch": ("done", "song.set(audio, pitch=-2)"),
    "set_clip_loop": ("later", WARP),
    "set_clip_warp_mode": ("later", WARP),
    "get_clip_warp_markers": ("later", WARP),
    # transport
    "get_current_position": ("done", "result = song.position()"),
    "set_current_position": ("done", "result = song.seek(8.0)"),
    # selection, smart select
    "select_track": ("by_design", UI),
    "select_clip": ("by_design", UI),
    "smart_select_tracks": ("by_design", UI),
    "smart_group_tracks": ("done", 'result = song.group(["Bass", "Drums"], name="Rhythm")'),
    "calibrate_layout": ("by_design", UI),
    "get_layout_config": ("by_design", UI),
    # automator (keystrokes and menus in Live)
    "automator_split": ("done", "result = song.split_clip(midi, 2.0)"),
    "automator_consolidate": ("done", "second = song.add_midi_clip(bass, 4, 4, [(40, 0, 1)])\nresult = song.join_clips([midi, second])"),
    "automator_undo": ("done", "result = song.undo()"),
    "automator_redo": ("done", "song.undo()\nresult = song.redo()"),
    "automator_export": ("done", "result = song.render()"),
    "automator_save": ("by_design", "every committed execute saves the project"),
    "automator_duplicate": ("done", "result = song.duplicate(midi, start=16)"),
    "automator_quantize": ("done", "result = song.quantize(midi, grid=0.25)"),
    "automator_group": ("done", "result = song.group([bass, drums])"),
    "automator_ungroup": ("done", "g = song.group([bass, drums])\nsong.ungroup(g)"),
    "automator_move_track_up": ("done", "song.move_track(drums, 0)"),
    "automator_move_track_down": ("done", "song.move_track(bass, 1)"),
    "automator_freeze": ("done", "result = song.freeze(drums)"),
    "automator_flatten": ("done", "result = song.flatten(drums)"),
    "automator_reverse": ("done", "song.reverse_clip(audio)"),
    "automator_keystroke": ("by_design", "no keystrokes: the API edits the document directly"),
    # vst
    "vst_register": ("done", 'result = song.add_device(drums, "kHs Distortion")'),
    "vst_set_param": ("done", "song.set_params(dev, Bias=0.6)"),
    "vst_list": ("done", 'result = song.query("device")'),
    "vst_open": ("later", "plugin windows (Phase 6, the GUI)"),
}

# scripts that need the engine binary or the Kilohearts test plugins installed to run
NEEDS_ENGINE = {"get_device_parameters", "automator_export", "load_browser_item", "vst_register",
                "get_master_device_parameters", "set_master_device_parameter", "automator_freeze", "automator_flatten",
                "start_playback", "stop_playback", "get_current_position", "set_current_position"}


def coverage() -> dict:
    by_status: dict = {}
    for tool, (status, detail) in MIGRATION.items():
        by_status.setdefault(status, []).append((tool, detail))
    missing: dict = {}
    for tool, feature in by_status.get("later", []):
        missing.setdefault(feature, []).append(tool)
    return {"tools": len(MIGRATION), **{s: len(v) for s, v in by_status.items()}, "missing_features": missing}


if __name__ == "__main__":
    c = coverage()
    print(f"{c['tools']} tools: {c['done']} done, {c['by_design']} obsolete by design, {c['later']} need a feature")
    for feature, tools in sorted(c["missing_features"].items(), key=lambda kv: -len(kv[1])):
        print(f"  {len(tools):2d}  {feature}: {', '.join(tools)}")
