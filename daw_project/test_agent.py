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
    assert (c["done"], c["by_design"], c["later"]) == (40, 7, 28)
    assert all(migration.MIGRATION[tool][0] == "done" for tool in migration.NEEDS_ENGINE)


@pytest.mark.parametrize("tool", [t for t, (status, _) in migration.MIGRATION.items()
                                  if status == "done" and t not in migration.NEEDS_ENGINE])
def test_migrated_tool_runs_through_execute(tmp_path, tool):
    r = agent.execute(fixture_song(tmp_path), migration.PRELUDE + migration.MIGRATION[tool][1], dry_run=True)
    assert r["ok"], (tool, r)


@needs_engine
@pytest.mark.parametrize("tool", sorted(migration.NEEDS_ENGINE))
def test_migrated_tool_runs_through_execute_with_the_engine(tmp_path, tool):
    r = agent.execute(fixture_song(tmp_path), migration.PRELUDE + migration.MIGRATION[tool][1], dry_run=True)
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
