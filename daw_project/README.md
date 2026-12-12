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
python daw_project/live_mirror.py path/to/copy    # keep a copy of the set open in Live in step with it
```

### A copy of the set that is open in Live

`live_mirror.py` builds a project from the open set's saved file (or from Live alone for a set
never saved) and then follows Live: every `--every` seconds (2 by default) it reads the set
through the Remote Script and applies what differs as a transaction authored `live`. It follows
tempo, each track's name, mute, solo, fader, pan and sends, which devices are on, and MIDI clips
with their notes. What Live cannot report (a device added since the last save, a plugin's state,
audio clips that were moved) is listed as "not in the copy until the set is saved". It only reads
from Live.

Measured on Live 12.4.16 with a 19-track scratch set (2026-12-12): the copy is built in 0.3 s,
one look at Live takes 0.3 s, and a clip and notes written in Live were in the copy 0.5 s later.
Fader and send levels need the Remote Script from this commit (`harness/install_remote_script.sh`,
then restart Live); that part is tested against a stand-in only. Not yet checked: a set with a
saved file (needs one of the owner's real sets open), and dropouts while polling during playback.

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
