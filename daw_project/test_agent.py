"""Tests for the two-tool agent surface: search_api, execute, the song API and the migration list.

Tests marked needs_engine run Tracktion + plughost and are skipped unless the engine, the
plughost helper and the Kilohearts test plugins exist. The sandbox tests need macOS sandbox-exec.
    python -m pytest daw_project/test_agent.py -v
"""
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent  # noqa: E402
import migration  # noqa: E402
import render as rd  # noqa: E402
from project import Project, ProjectError, get_blob  # noqa: E402
from song import Song  # noqa: E402
from test_render import DELAY, DISTORTION, needs_engine, write_loop  # noqa: E402

needs_sandbox = pytest.mark.skipif(not os.path.exists(agent.SANDBOX_EXEC), reason="no sandbox-exec")
ROOT = Path(__file__).resolve().parent.parent


def fixture_song(directory: Path) -> Path:
    """Bass: a 4-beat MIDI clip (4 notes, one off the grid) through Distortion. Drums: an audio loop."""
    directory.mkdir(parents=True, exist_ok=True)
    write_loop(directory / "loop.wav")
    p = Project.new(tempo=120)
    with p.transaction("test", "fixture"):
        bass = p.add("track", id="tbass", name="Bass")
        p.add("device", id="ddist", track=bass, plugin=DISTORTION, params={"Drive": 0.5})
        clip = p.add("clip", id="cmidi", track=bass, start=0, length=4, type="midi")
        for i, start in enumerate((0.0, 1.03, 2.0, 3.0)):
            p.add("note", id=f"n{i}", clip=clip, start=start, length=0.5, pitch=36 + i, velocity=100)
        drums = p.add("track", id="tdrums", name="Drums")
        p.add("clip", id="caudio", track=drums, start=0, length=4, type="audio", file="loop.wav")
    p.save(directory)
    return directory


class NoEngine:
    """A host for in-process Song tests that must not reach the engine."""
    def render(self, *a):
        raise AssertionError("no engine in this test")
    plugin_parameters = render


def song_for(directory: Path) -> Song:
    return Song(Project.load(fixture_song(directory)), directory, NoEngine(), "test", "edit")


# ---- the gate: tools, tokens, coverage ----------------------------------------------------
def test_gate_two_tools_described_in_under_2000_tokens():
    text = agent.describe()
    assert len(agent.TOOLS) == 2 <= 5
    assert agent.estimate_tokens(text) <= 2000 and (len(text) + 2) // 3 <= 2000     # even at 3 chars per token
    assert all(e["name"] in text for e in agent.api_index())


def test_migration_list_is_the_old_catalog_exactly():
    source = (ROOT / "harness/unified_mcp_bridge.py").read_text()
    catalog = source[source.index("TOOL_CATALOG"):]
    catalog = catalog[:catalog.index("\n    }\n")]
    names = set(re.findall(r'"([a-z_]+)":\s*"', catalog)) - {"description"}
    assert names == set(migration.MIGRATION) and len(names) == 75
    c = migration.coverage()
    assert (c["done"], c["by_design"], c["later"]) == (62, 7, 6)
    assert sorted(len(tools) for tools in c["missing_features"].values()) == [1, 2, 3]   # windows, clip launch, warp
    assert all(migration.MIGRATION[tool][0] == "done" for tool in migration.NEEDS_ENGINE)


@pytest.mark.parametrize("tool", [t for t, (status, _) in migration.MIGRATION.items()
                                  if status == "done" and t not in migration.NEEDS_ENGINE])
def test_migrated_tool_runs_through_execute(tmp_path, tool):
    r = agent.execute(fixture_song(tmp_path), migration.PRELUDE + migration.MIGRATION[tool][1], dry_run=True)
    assert r["ok"], (tool, r)


@needs_engine
@pytest.mark.parametrize("tool", sorted(migration.NEEDS_ENGINE))
def test_migrated_tool_runs_through_execute_with_the_engine(tmp_path, tool):
    transport = agent.Transport(fixture_song(tmp_path), device="none")          # silent virtual device
    try:
        r = agent.execute(tmp_path, migration.PRELUDE + migration.MIGRATION[tool][1], dry_run=True, transport=transport)
    finally:
        transport.close()
    assert r["ok"], (tool, r)
    if tool == "get_device_parameters":
        drive = next(p for p in r["result"] if p["title"] == "Drive")
        assert drive["value"] == 0.5 and drive["default"] != 0.5          # this device's setting, not the default


# ---- search_api ---------------------------------------------------------------------------
def test_search_api_finds_methods_by_task_words():
    top = agent.search_api("quantize notes", 3)
    assert top[0]["signature"].startswith("song.quantize(clip: str, grid: float = 0.25")
    assert "grid" in top[0]["doc"]
    assert any("add_device" in e["signature"] for e in agent.search_api("load a plugin on a track"))
    assert agent.search_api("zzzz") == []
    everything = agent.search_api()
    assert len(everything) == len(agent.api_index()) > 20 and "doc" not in everything[0]


def test_every_api_method_has_a_one_line_description():
    for entry in agent.api_index():
        assert entry["doc"] and len(entry["doc"]) < 260, entry["name"]
        assert "'" not in entry["signature"].replace("''", "")           # no quoted annotations


# ---- execute ------------------------------------------------------------------------------
def test_execute_commits_one_transaction_and_reports_the_diff(tmp_path):
    d = fixture_song(tmp_path)
    r = agent.execute(d, 'keys = song.add_track("Keys")\n'
                         'clip = song.add_midi_clip(keys, 0, 4, [(60, 0, 1), (64, 1, 1, 80)])\n'
                         'print("made", clip)\nresult = song.info()["notes"]', author="agent:test", label="keys")
    assert r["ok"] and r["committed"] and r["result"] == 6 and r["stdout"].startswith("made c")
    assert r["changed"] == 4 == len(r["diff"]) and all(line.startswith("+") for line in r["diff"])
    saved = Project.load(d)
    assert len(saved.query("track")) == 3
    assert (saved.undo_stack[-1].author, saved.undo_stack[-1].label) == ("agent:test", "keys")


def test_execute_error_saves_nothing_and_names_the_line(tmp_path):
    d = fixture_song(tmp_path)
    before = (d / "project.jsonl").read_text()
    r = agent.execute(d, 'song.add_track("Half done")\nsong.set("no_such_id", name="x")\n')
    assert not r["ok"] and not r["committed"] and "KeyError" in r["error"] and "line 2" in r["error"]
    r = agent.execute(d, 'song.add_notes("cmidi", [(60.5, 0, 1)])\nsong.set("n0", clip="nope")')   # invalid at commit
    assert not r["ok"] and "ProjectError" in r["error"]
    assert (d / "project.jsonl").read_text() == before


def test_dry_run_returns_the_diff_and_saves_nothing(tmp_path):
    d = fixture_song(tmp_path)
    before = (d / "project.jsonl").read_text()
    r = agent.execute(d, 'song.set(song.find("bass"), volume_db=-6.0)', dry_run=True)
    assert r["ok"] and not r["committed"] and r["changed"] == 2
    assert r["diff"][0].startswith('-{"kind":"track","id":"tbass"') and '"volume_db":-6.0' in r["diff"][1]
    assert (d / "project.jsonl").read_text() == before


def test_undo_and_redo_work_across_calls(tmp_path):
    d = fixture_song(tmp_path)
    original = (d / "project.jsonl").read_text()
    assert agent.execute(d, "song.set_tempo(140)", label="faster")["committed"]
    r = agent.execute(d, "result = [song.undo(), song.info()['tempo'], song.history(1)]")
    assert r["result"] == ["faster", 120.0, [{"author": "test", "label": "fixture", "records": 9}]] and r["committed"]
    assert (d / "project.jsonl").read_text() == original
    assert agent.execute(d, "result = song.redo()")["result"] == "faster"
    assert Project.load(d).get("project")["tempo"] == 140.0
    r = agent.execute(d, "song.set_tempo(90)\nsong.undo()")
    assert not r["ok"] and "before this script's own edits" in r["error"]


def test_a_script_that_never_ends_is_stopped(tmp_path):
    r = agent.execute(fixture_song(tmp_path), "while True: pass", timeout=2)
    assert not r["ok"] and "did not finish" in r["error"]


@needs_sandbox
def test_sandbox_blocks_network_and_file_writes(tmp_path):
    d = fixture_song(tmp_path)
    target = tmp_path / "escape.txt"
    r = agent.execute(d, f'''
import socket
out = {{}}
try:
    socket.create_connection(("1.1.1.1", 53), timeout=3)
    out["network"] = "REACHED"
except OSError as e:
    out["network"] = "blocked"
for path in ({str(target)!r}, {str(d / "project.jsonl")!r}):
    try:
        open(path, "w").write("x")
        out[path] = "WROTE"
    except OSError:
        out[path] = "blocked"
result = out
''')
    assert r["ok"] and r["sandboxed"] and set(r["result"].values()) == {"blocked"}
    assert not target.exists() and Project.load(d).get("tbass")["name"] == "Bass"


def test_scripts_cannot_talk_on_the_protocol_pipe(tmp_path):
    r = agent.execute(fixture_song(tmp_path), 'import os, sys\nos.write(1, b\'{"op": "done", "ok": true}\\n\')\n'
                                              'sys.stdin.read()\nresult = "still here"')
    assert r["ok"] and r["result"] == "still here"


def test_history_is_derived_by_the_parent_not_taken_from_the_script(tmp_path):
    d = fixture_song(tmp_path)
    # the script wipes its own copy of the history and edits a record behind the API's back
    r = agent.execute(d, 'song.project.undo_stack.clear()\n'
                         'song.project.records["tbass"] = {**song.project.records["tbass"], "name": "Sneaky"}',
                      author="agent:x", label="behind the back")
    assert r["ok"] and r["committed"] and r["changed"] == 2
    saved = Project.load(d)
    assert [(c.author, c.label) for c in saved.undo_stack] == [("test", "fixture"), ("agent:x", "behind the back")]
    assert agent.execute(d, "result = song.undo()")["result"] == "behind the back"
    assert Project.load(d).get("tbass")["name"] == "Bass"


def test_a_document_the_parent_cannot_stand_behind_is_not_saved(tmp_path):
    d = fixture_song(tmp_path)
    before = (d / "project.jsonl").read_text()
    r = agent.execute(d, 'song.set("ddist", state="sha256:" + "0" * 64)')          # a preset nobody stored
    assert not r["ok"] and "not in blobs/" in r["error"]
    r = agent.execute(d, 'song.project.records["tbass"] = {"kind": "track", "id": "tbass"}')   # not a valid track
    assert not r["ok"] and "KeyError" in r["error"]                    # it cannot even be written out
    r = agent.execute(d, 'song.project.records["tbass"] = {**song.get("tbass"), "name": 7}')   # writes, but is invalid
    assert not r["ok"] and "invalid project" in r["error"]
    assert (d / "project.jsonl").read_text() == before


def test_the_engine_only_loads_plugins_from_the_plugin_folders(tmp_path):
    d = fixture_song(tmp_path)
    (tmp_path / "evil.vst3").mkdir()
    r = agent.execute(d, f'dev = song.add_device("Drums", {str(tmp_path / "evil.vst3")!r})\n'
                         'try:\n    song.device_params(dev)\nexcept RuntimeError as e:\n    first = str(e)\n'
                         'try:\n    song.render()\nexcept RuntimeError as e:\n    result = [first, str(e)]', dry_run=True)
    assert r["ok"] and all("outside the plugin folders" in message for message in r["result"])


def test_preset_file_becomes_a_blob_saved_by_the_parent(tmp_path):
    d = fixture_song(tmp_path)
    (tmp_path / "lead.vstpreset").write_bytes(b"VST3 preset bytes")
    r = agent.execute(d, f'result = song.add_device("Drums", {DELAY["bundle"]!r}, preset_file={str(tmp_path / "lead.vstpreset")!r})')
    assert r["ok"] and r["committed"]
    device = Project.load(d).get(r["result"])
    assert get_blob(d, device["state"]) == b"VST3 preset bytes" and device["plugin"]["bundle"] == DELAY["bundle"]


def test_mcp_server_offers_the_same_two_tools_and_runs_them(tmp_path):
    asyncio = pytest.importorskip("asyncio")
    pytest.importorskip("mcp")
    import mcp_server
    server = mcp_server.build(tmp_path / "new_song")                 # created on first use
    assert server.transport.engine is None                            # the live engine starts on the first play
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert set(tools) == {"search_api", "execute"}
    assert tools["execute"].description == agent.TOOLS[1]["description"]
    assert tools["execute"].inputSchema["required"] == ["code"]
    asyncio.run(server.call_tool("execute", {"code": 'song.add_track("Lead")', "label": "first track"}))
    assert [t["name"] for t in Project.load(tmp_path / "new_song").query("track")] == ["Lead"]


# ---- the song API, in process -------------------------------------------------------------
def test_split_clip_divides_notes_and_keeps_the_tail_playable(tmp_path):
    song = song_for(tmp_path)
    right = song.split_clip("cmidi", 2.0)
    song._commit()
    assert (song.get("cmidi")["length"], song.get(right)["start"], song.get(right)["length"]) == (2.0, 2.0, 2.0)
    assert [n["pitch"] for n in song.notes("cmidi")] == [36, 37] and [n["start"] for n in song.notes(right)] == [0.0, 1.0]
    tail = song.split_clip("caudio", 1.0)
    assert song.get(tail)["offset"] == 0.5 and song.get(tail)["file"] == "loop.wav"      # 1 beat at 120 BPM
    with pytest.raises(ProjectError):
        song.split_clip("cmidi", 9.0)


def test_duplicate_track_copies_devices_clips_and_notes_next_to_it(tmp_path):
    song = song_for(tmp_path)
    copy = song.duplicate("tbass")
    song._commit()
    assert [t["name"] for t in song.tracks()] == ["Bass", "Bass copy", "Drums"]
    assert song.devices(copy)[0]["params"] == {"Drive": 0.5} and song.devices(copy)[0]["id"] != "ddist"
    assert [n["pitch"] for n in song.notes(song.clips(copy)[0]["id"])] == [36, 37, 38, 39]
    assert len(song.notes("cmidi")) == 4


def test_quantize_moves_only_off_grid_notes_and_order_edits_touch_one_line(tmp_path):
    song = song_for(tmp_path)
    assert song.quantize("cmidi") == 1 and song.get("n1")["start"] == 1.0
    song.move_track("Drums", 0)
    first = song.add_track("Intro", index=0)
    change = song._commit()
    assert [t["name"] for t in song.tracks()] == ["Intro", "Drums", "Bass"]
    assert sorted(change.after) == sorted(["n1", "tdrums", first])        # nothing else was renumbered


def test_find_takes_ids_and_names_and_refuses_ambiguity(tmp_path):
    song = song_for(tmp_path)
    assert song.find("tbass") == song.find("BASS") == "tbass"
    song.add_track("Bass")
    with pytest.raises(ProjectError):
        song.find("Bass")
    with pytest.raises(ProjectError):
        song.find("Nope")


def test_compile_honours_solo_mute_enabled_gain_and_master(tmp_path):
    song = song_for(tmp_path)
    song.set("tdrums", solo=True)
    song.set("ddist", enabled=False)
    song.set("caudio", gain_db=-4.0)
    song.set("project", master_volume_db=-3.0)
    song._commit()
    job = rd.compile_job(song.project, tmp_path)
    bass, drums = job["project_tracks"]
    assert (bass["mute"], drums["mute"], bass["chain"]) == (True, False, [])
    assert drums["clips"][0]["gain_db"] == -4.0 and job["master_volume_db"] == -3.0
    stem = rd.compile_job(song.project, tmp_path, seconds=6.0, solo="tbass")
    assert [t["mute"] for t in stem["project_tracks"]] == [False] and stem["seconds"] == 6.0      # that track alone
    song.set("caudio", mute=True)
    assert rd.compile_job(song.project, tmp_path)["project_tracks"][1]["clips"] == []
    assert rd.compile_job(song.project, tmp_path)["seconds"] == 4 * 60 / 120 + rd.TAIL_S


# ---- through the engine -------------------------------------------------------------------
@needs_engine
def test_script_edits_measures_and_gets_stems_and_deltas_in_one_call(tmp_path):
    d = fixture_song(tmp_path)
    first = agent.execute(d, 'result = song.render(stems=True)')["result"]
    assert first["ok"] and set(first["stems"]) == {"tbass", "tdrums"} and first["delta"] == {}
    baseline = (d / "renders" / "last.json").read_text()
    preview = agent.execute(d, 'song.set_tempo(90)\nresult = song.render()["delta"]', dry_run=True)
    assert preview["ok"] and "mix" in preview["result"]
    assert (d / "renders" / "last.json").read_text() == baseline               # a dry run moves no baseline
    assert first["stems"]["tbass"]["analysis"]["lufs_integrated"] < -60        # MIDI into an effect: silent
    assert first["stems"]["tbass"]["output"] is None and first["stems"]["tdrums"]["output"].endswith("stem_tdrums.wav")
    r = agent.execute(d, '''
before = song.render()["analysis"]["lufs_integrated"]
song.set(song.find("Drums"), volume_db=-12.0)
after = song.render(stems=True)                      # hears the uncommitted edit
result = {"before": before, "after": after["analysis"]["lufs_integrated"], "delta": after["delta"]}
''', label="drums down")
    out = r["result"]
    assert r["ok"] and r["committed"] and 11.5 < out["before"] - out["after"] < 12.5
    assert -12.5 < out["delta"]["tdrums"]["lufs_integrated"] < -11.5 and "mix" in out["delta"]


# ---- real-time playback ----------------------------------------------------------------------
@needs_engine
def test_scripts_play_seek_and_stop_in_real_time_and_playback_follows_edits(tmp_path):
    import time
    d = fixture_song(tmp_path)
    transport = agent.Transport(d, device="none")
    try:
        r = agent.execute(d, '''
import time
started = song.play(4.0)
time.sleep(1.0)
later = song.position()
jumped = song.seek(1.0)
stopped = song.stop()
result = [started, later, jumped, stopped]
''', dry_run=True, transport=transport)
        assert r["ok"], r
        started, later, jumped, stopped = r["result"]
        assert started == {"beats": 4.0, "seconds": 2.0, "playing": True}
        assert 5.6 < later["beats"] < 6.4 and later["playing"]            # 1 s at 120 BPM is 2 beats
        assert jumped["beats"] == 1.0 and jumped["playing"] and not stopped["playing"]

        # the song changes while it plays: the engine is given the new song and carries on from the same place
        assert agent.execute(d, "result = song.play(2.0)", transport=transport)["result"]["playing"]
        loaded = transport.loaded
        edit = agent.execute(d, "song.set_tempo(60)\nresult = song.position()", label="half speed", transport=transport)
        assert edit["committed"] and transport.loaded != loaded
        now = transport.engine.position()
        assert now["playing"] and 2.0 <= now["beats"] < 4.0
        time.sleep(1.0)
        assert 0.8 < transport.engine.position()["beats"] - now["beats"] < 1.2      # 1 s at 60 BPM is 1 beat
        assert not agent.execute(d, "result = song.stop()", transport=transport)["result"]["playing"]
    finally:
        transport.close()
    assert transport.engine is None


def test_playback_without_a_live_engine_says_where_to_find_one(tmp_path):
    d = fixture_song(tmp_path)
    r = agent.execute(d, "song.play()", dry_run=True)
    assert not r["ok"] and "MCP server" in r["error"]
    # asking where the playhead is, or to stop, never starts an engine
    transport = agent.Transport(d, device="none")
    r = agent.execute(d, "result = [song.position(), song.stop()]", dry_run=True, transport=transport)
    assert r["result"] == [agent.STOPPED, agent.STOPPED] and transport.engine is None
    for bad in ('float("nan")', "-1", "1e9"):
        r = agent.execute(d, f"song.seek({bad})", dry_run=True, transport=transport)
        assert not r["ok"] and "not a position in beats" in r["error"], bad
    assert transport.engine is None                                  # refused before anything was started


# ---- groups, returns, sends, master --------------------------------------------------------
def test_group_and_ungroup_nest_tracks_without_renumbering_them(tmp_path):
    song = song_for(tmp_path)
    song.add_track("Keys")
    rhythm = song.group(["Bass", "Drums"], name="Rhythm")
    change = song._commit()
    assert [(t["name"], t.get("parent")) for t in song.tracks()] == [("Rhythm", None), ("Bass", rhythm), ("Drums", rhythm), ("Keys", None)]
    assert sorted(change.after) == sorted([rhythm, "tbass", "tdrums", song.find("Keys")])
    inner = song.group(["Bass"], name="Low")                       # a group inside the group
    assert song.get(inner)["parent"] == rhythm and song.get("tbass")["parent"] == inner
    song.ungroup(inner)
    assert song.get("tbass")["parent"] == rhythm and inner not in song.project.records
    song.ungroup("Rhythm")
    song._commit()
    assert all("parent" not in t for t in song.tracks()) and len(song.tracks()) == 3
    assert '"parent"' not in song.project.dumps()                  # no null left behind


def test_removing_a_group_or_a_return_takes_what_hangs_off_it(tmp_path):
    song = song_for(tmp_path)
    reverb = song.add_track("Reverb", type="return")
    first = song.send("Bass", reverb, -9.0)
    assert song.send("Bass", "Reverb", -3.0) == first and song.get(first)["level_db"] == -3.0   # one send per pair
    group = song.group(["Drums"])
    song._commit()
    song.remove(reverb)
    song.remove(group)                                              # as in Live: a deleted group takes its tracks
    song._commit()
    assert song.query("send") == [] and [t["name"] for t in song.tracks()] == ["Bass"]
    song.send("Bass", song.add_track("Delay", type="return"))
    assert song.send("Bass", "Delay", None) is None and song.query("send") == []


@pytest.mark.parametrize("code", [
    'song.set("tbass", parent="tdrums")',                                         # not a group
    'g = song.group(["Bass"])\nsong.set(g, parent=g)',                            # inside itself
    'song.send("Bass", "Drums")',                                                 # not a return
    'r = song.add_track("R", type="return")\nsong.send(r, r)',                    # into itself
    'song.add_device("nowhere", "/Library/Audio/Plug-Ins/VST3/X.vst3")',
])
def test_structure_that_cannot_play_is_refused(tmp_path, code):
    r = agent.execute(fixture_song(tmp_path), code, dry_run=True)
    assert not r["ok"] and "ProjectError" in r["error"]


def test_solo_keeps_the_groups_above_and_the_returns(tmp_path):
    song = song_for(tmp_path)
    group = song.group(["Bass"])
    reverb = song.add_track("Reverb", type="return")
    song.send("Bass", reverb, -6.0)
    master = song.add_device("master", DELAY["bundle"])
    song.set("tbass", solo=True)
    song._commit()
    job = rd.compile_job(song.project, tmp_path)
    by_name = dict(zip(["Group", "Bass", "Drums", "Reverb"], job["project_tracks"]))
    assert [t["mute"] for t in by_name.values()] == [False, False, True, False]
    assert (by_name["Group"]["kind"], by_name["Bass"]["parent"], by_name["Reverb"]["kind"]) == ("group", 0, "return")
    assert by_name["Bass"]["sends"] == [{"to": 3, "level_db": -6.0}] and len(job["master_chain"]) == 1
    assert song.devices("master")[0]["id"] == master and song.get(master)["track"] == "project"
    stem = rd.compile_job(song.project, tmp_path, seconds=3.0, solo="tbass", prefader=True)
    assert stem["master_chain"] == [] and stem["master_volume_db"] == 0.0
    assert [(t["parent"], t["sends"], t["prefader"], t["mute"]) for t in stem["project_tracks"]] == [(-1, [], True, False)]
    assert group in song.project.records


def test_compile_puts_groups_first_and_keeps_a_muted_return_muted(tmp_path):
    song = song_for(tmp_path)
    group = song.group(["Drums"], name="Kit")
    song.move_track("Kit", 5)                                       # now the group comes after its track
    reverb = song.add_track("Reverb", type="return", mute=True)
    song.send("Drums", reverb)
    song.set("tbass", solo=True)
    song._commit()
    assert [t["name"] for t in song.tracks()] == ["Bass", "Drums", "Kit", "Reverb"]
    tracks = rd.compile_job(song.project, tmp_path)["project_tracks"]
    assert [(t["kind"], t["parent"]) for t in tracks] == [("audio", -1), ("group", -1), ("audio", 1), ("return", -1)]
    assert tracks[2]["sends"] == [{"to": 3, "level_db": 0.0}]       # indices follow the emitted order
    assert [t["mute"] for t in tracks] == [False, True, True, True]  # solo does not un-mute a muted return
    assert [round(t["makeup_db"], 2) for t in tracks] == [0.0, 3.01, 0.0, 3.01] and group in song.project.records


def test_engine_requests_from_a_script_are_checked_by_the_parent(tmp_path):
    d = fixture_song(tmp_path / "song")
    code = '''
out = []
for attempt in (lambda: song.host.freeze_audio(song.project.dumps(), "x/../../../escaped"),
                lambda: song.host.reverse_audio("loop.wav", float("nan"), 1.0),
                lambda: song.host.reverse_audio("project.jsonl", 0.0, 1.0),
                lambda: song.host.delete_everything()):
    try:
        attempt()
        out.append("ALLOWED")
    except RuntimeError as e:
        out.append(str(e)[:60])
result = out
'''
    r = agent.execute(d, code, dry_run=True)
    assert r["ok"] and "ALLOWED" not in r["result"], r
    assert "not a track" in r["result"][0] and "cannot reverse" in r["result"][1]
    assert "cannot read audio" in r["result"][2] and "no engine operation" in r["result"][3]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["song"] and not (d / "renders").exists()


def test_unknown_track_types_and_freezing_a_bus_are_refused(tmp_path):
    d = fixture_song(tmp_path)
    assert "track type" in agent.execute(d, 'song.add_track("X", type="aux")', dry_run=True)["error"]
    r = agent.execute(d, 'g = song.group(["Drums"])\nsong.freeze(g)', dry_run=True)
    assert not r["ok"] and "not a track with clips" in r["error"]


# ---- clips: join, reverse, presets ---------------------------------------------------------
def test_join_clips_keeps_every_note_where_it_sounded(tmp_path):
    song = song_for(tmp_path)
    late = song.add_midi_clip("Bass", 8, 2, [(48, 0.5, 0.5), (50, 1.5, 0.25, 70)])
    joined = song.join_clips([late, "cmidi"])
    song._commit()
    assert joined == "cmidi" and (song.get(joined)["start"], song.get(joined)["length"]) == (0.0, 10.0)
    assert [(n["pitch"], n["start"]) for n in song.notes(joined)][-2:] == [(48, 8.5), (50, 9.5)]
    assert late not in song.project.records and len(song.clips("Bass")) == 1
    with pytest.raises(ProjectError):
        song.join_clips(["cmidi", "caudio"])


def test_reverse_clip_plays_a_new_backwards_file(tmp_path):
    import numpy as np
    import soundfile as sf
    d = fixture_song(tmp_path)
    r = agent.execute(d, 'right = song.split_clip("caudio", 1.0)\nsong.reverse_clip(right)\nresult = song.get(right)')
    assert r["ok"] and r["committed"] and r["result"]["offset"] == 0.0
    original, sr = sf.read(d / "loop.wav", dtype="float32")
    backwards, _ = sf.read(d / r["result"]["file"], dtype="float32")
    assert r["result"]["file"].startswith("audio/loop_reversed_")
    assert np.array_equal(backwards, original[sr // 2: sr // 2 + int(1.5 * sr)][::-1])    # from 0.5 s, for 3 beats


def test_presets_lists_installed_presets_by_plugin_and_name(tmp_path, monkeypatch):
    import song as song_module
    library = tmp_path / "Presets"
    for path in ("Acme/Synth One/Bass/Deep Sub.vstpreset", "Acme/Synth One/Lead.vstpreset", "Other/Verb/Hall.vstpreset"):
        (library / path).parent.mkdir(parents=True, exist_ok=True)
        (library / path).write_bytes(b"VST3")
    monkeypatch.setattr(song_module, "PRESET_DIRS", (str(library),))
    song = song_for(tmp_path / "song")
    assert [(p["name"], p["plugin"], p["vendor"]) for p in song.presets("synth")] == [
        ("Deep Sub", "Synth One", "Acme"), ("Lead", "Synth One", "Acme")]
    assert [p["name"] for p in song.presets(query="hall")] == ["Hall"] and len(song.presets(limit=2)) == 2
    assert song.presets("synth", "sub")[0]["file"].endswith("Deep Sub.vstpreset")


# ---- freeze and flatten, through the engine ------------------------------------------------
@needs_engine
def test_freeze_and_flatten_keep_the_sound_and_unfreeze_restores_the_track(tmp_path):
    import numpy as np
    import soundfile as sf
    d = fixture_song(tmp_path)
    setup = ('dist = song.add_device("Drums", "kHs Distortion", params={"Drive": 0.8})\n'
             'song.set(song.find("Drums"), volume_db=-4.0, pan=0.3)\n')
    assert agent.execute(d, setup, label="drums chain")["committed"]
    before_text = (d / "project.jsonl").read_text()

    def mix(name):
        r = rd.render(d, d / "out" / f"{name}.wav", seconds=4.0)
        assert r["ok"], r
        return sf.read(r["output"], dtype="float64")[0]

    def null(a, b):
        return float(20 * np.log10(np.max(np.abs(a - b)) + 1e-30))

    live = mix("live")
    r = agent.execute(d, 'result = [song.freeze("Drums"), song.get(song.find("Drums"))["frozen"]]', label="freeze")
    assert r["ok"] and r["result"][1] is True
    frozen = Project.load(d)
    # the original is muted and the frozen clip plays (both start at 0, so their file order is by random id)
    assert {c.get("frozen", False): c.get("mute", False) for c in frozen.query("clip", track="tdrums")} == {False: True, True: False}
    assert frozen.query("device", track="tdrums")[0]["enabled"] is False
    assert null(mix("frozen"), live) < -100                               # same mix, fader and pan still live
    assert not agent.execute(d, 'song.freeze("Drums")')["ok"]             # already frozen
    assert agent.execute(d, 'song.unfreeze("Drums")', label="unfreeze")["ok"]
    assert (d / "project.jsonl").read_text() == before_text               # exactly as it was
    r = agent.execute(d, 'result = song.flatten("Drums")', label="flatten")
    flat = Project.load(d)
    assert r["ok"] and [c["id"] for c in flat.query("clip", track="tdrums")] == [r["result"]]
    assert flat.query("device", track="tdrums") == [] and "frozen" not in flat.get("tdrums")
    assert null(mix("flat"), live) < -100
    assert not agent.execute(d, 'song.freeze("Bass")')["ok"]              # MIDI into an effect: silent, nothing to freeze


# ---- automation ------------------------------------------------------------------------------
def test_automate_writes_points_replaces_them_and_reads_them_back(tmp_path):
    song = song_for(tmp_path)
    reverb = song.add_track("Reverb", type="return")
    send = song.send("Bass", reverb, -12.0)
    song.automate("Bass", "volume_db", [(0, -6), (8, 0)])
    song.automate("Bass", "pan", [(0, -1), (4, 1)])
    song.automate(send, "level_db", [(0, -40), (4, -6)])
    song.automate("master", "master_volume_db", [(0, 0), (16, -3)])
    song.automate("ddist", "Drive", [(0, 0.2), (2, 0.9)])
    song._commit()
    assert song.automation("Bass") == {"pan": [(0.0, -1.0), (4.0, 1.0)], "volume_db": [(0.0, -6.0), (8.0, 0.0)]}
    assert song.automation("ddist") == {"Drive": [(0.0, 0.2), (2.0, 0.9)]} and song.automation("Drums") == {}
    before = song.project.dumps()
    song.automate("Bass", "volume_db", [(0, -6), (8, 0), (12, -20)])       # the two it had, and one more
    change = song._commit()
    assert len(song.automation("Bass")["volume_db"]) == 3 and len(song.project.query("point")) == 11
    assert len([line for line in song.project.dumps().splitlines() if line not in before]) == 3
    song.automate("Bass", "pan", [])
    assert "pan" not in song.automation("Bass") and change is not None
    job = rd.compile_job(song.project, tmp_path)
    bass = job["project_tracks"][0]
    assert bass["automation"]["volume_db"][0] == [0.0, -6.0] and len(bass["automation"]["volume_db"]) == 27   # 1 dB steps
    assert bass["chain"][0]["automation"] == {"Drive": [[0.0, 0.2], [2.0, 0.9]]}
    assert bass["sends"][0]["automation"][-1] == [4.0, -6.0] and job["master_volume_automation"][-1] == [16.0, -3.0]
    assert rd.compile_job(song.project, tmp_path, seconds=3.0, solo="tbass", prefader=True)["project_tracks"][0]["automation"] == {}


def test_a_step_keeps_its_direction_and_wild_values_stay_in_range(tmp_path):
    for attempt in range(8):                               # ids are random: the order must not depend on them
        song = song_for(tmp_path / str(attempt))
        song.automate("Bass", "volume_db", [(0, 0), (4, 0), (4, -12), (8, -12)])
        song._commit()
        assert [value for _, value in song.automation("Bass")["volume_db"]] == [0.0, 0.0, -12.0, -12.0]
        ramp = rd.compile_job(song.project, tmp_path / str(attempt))["project_tracks"][0]["automation"]["volume_db"]
        assert ramp == [[0.0, 0.0], [4.0, 0.0], [4.0, -12.0], [8.0, -12.0]]            # a step, not a staircase
    for bad in ([(0, 10 ** 400)], [(0, float("nan"))], [(float("inf"), 0)], [(0, "loud")], [3]):
        with pytest.raises(ProjectError, match="automation points"):
            song.automate("Bass", "volume_db", bad)
    song.automate("Bass", "volume_db", [(0, 1e300), (4, -1e12)])
    song.automate("Bass", "pan", [(-5, -9), (2, 9)])
    song.automate("ddist", "Drive", [(0, -3), (1, 7)])
    song._commit()
    job = rd.compile_job(song.project, tmp_path / "7")
    bass = job["project_tracks"][0]
    volume = bass["automation"]["volume_db"]
    assert (volume[0], volume[-1], len(volume)) == ([0.0, 24.0], [4.0, -100.0], 125)    # held to the fader's range
    assert bass["automation"]["pan"] == [[0.0, -1.0], [2.0, 1.0]]
    assert bass["chain"][0]["automation"] == {"Drive": [[0.0, 0.0], [1.0, 1.0]]}
    song.automate("Bass", "pan", [(i / 100, 0.0) for i in range(rd.MAX_CURVE_POINTS + 1)])
    with pytest.raises(ProjectError, match="automation points"):
        rd.compile_job(song.project, tmp_path / "7")


def test_automation_goes_with_what_it_automates_and_only_drives_real_parameters(tmp_path):
    d = fixture_song(tmp_path)
    r = agent.execute(d, 'song.automate("Bass", "volume_db", [(0, -6), (4, 0)])\nsong.automate("ddist", "Drive", [(0, 0.1)])')
    assert r["ok"] and r["changed"] == 3 and all(line.startswith('+{"kind":"point"') for line in r["diff"])
    r = agent.execute(d, 'song.remove(song.find("Bass"))\nresult = song.query("point")')
    assert r["ok"] and r["result"] == []                              # the track took its automation, and its device's
    for code in ('song.automate("Drums", "level_db", [(0, 0)])',       # a track has no send level
                 'song.automate("master", "pan", [(0, 0)])',
                 'song.automate("nothing here", "volume_db", [(0, 0)])'):
        assert "ProjectError" in agent.execute(d, code, dry_run=True)["error"], code
