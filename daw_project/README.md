# daw_project: the project document and the agent API

Phase 2 of `docs/agentic_daw_research.md`. Results and gate status are recorded there.

| File | What it is |
|---|---|
| `project.py` | The project document: `project.jsonl` (one entity per line, stable IDs), `blobs/`, transactions, undo |
| `song.py` | The `song` object agent code calls (tracks, clips, notes, devices, render, undo) |
| `agent.py` | The two tools: `search_api` and `execute` (sandboxed child process) |
| `agent_runner.py` | The child that runs one agent script |
| `mcp_server.py` | The two tools over MCP (stdio) |
| `render.py` | Compiles a project to an engine job, renders it, returns the analysis; `EngineSession` for live playback |
| `migration.py` | The old 75-tool catalog mapped onto the new API, with coverage |
| `als_import.py` | Ableton Live sets into a project (`set.als out_dir`, or `--survey list.txt out_dir`) |

## Use

```bash
python daw_project/mcp_server.py path/to/song     # MCP server; creates an empty song if needed
                                                  # song.play() uses the default audio output;
                                                  # DAW_ENGINE_DEVICE=none makes it silent
python daw_project/agent.py describe              # what a model is told, with a token estimate
python daw_project/migration.py                   # coverage of the old tool catalog
python daw_project/render.py path/to/song out.wav # render from the command line
```

From Python:

```python
import agent
agent.search_api("add notes")
agent.execute("path/to/song", '''
bass = song.add_track("Bass")
clip = song.add_midi_clip(bass, 0, 4, [(36, 0, 0.5), (43, 2, 0.5)])
song.add_device(bass, "kHs Distortion", params={"Drive": 0.7})
result = song.render()["analysis"]["lufs_integrated"]
''', label="bass line", dry_run=True)
```

## A project directory

| Path | Keep in git? |
|---|---|
| `project.jsonl` | yes: the song |
| `blobs/` | yes: plugin presets, named by content hash |
| `audio/` | yes: audio the project made (frozen tracks, reversed clips), named by content |
| `history.jsonl` | optional: undo/redo stacks |
| `renders/` | no: render output and caches |

## Tests

```bash
python -m pytest daw_project -q
```

Rendering and playback need the engine built (`daw_engine/CMakeLists.txt` lists the steps) and
the plugin host helper (`daw_bench/host_bakeoff/README.md`); those tests skip when they are
missing. Tests play into a silent virtual device, never the speakers.
