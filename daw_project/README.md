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
Fader and send levels need the Remote Script from 2026-12-12 or later
(`harness/install_remote_script.sh`, then restart Live).

On one of the owner's saved sets open in Live (81 tracks, 529 clips, 475 notes, 365 devices; read
commands only): the copy is built from the saved file in 1.4 s and one look takes 0.4 s. Live and
the import of its own file agree on every track, clip, note, fader, pan and send, with nothing
listed as needing a save. The check found that the import had 30 devices on which Live has off
(their switches are driven by a rack's macro knob); with that fixed, 7 on/off switches still
differ, all of them automated in the set, where Live reports the curve's value at the playhead.
A fader, pan or send that is automated in the copy is left to its curve. Not yet checked:
dropouts while polling during playback (it would mean playing the set out loud).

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

### Trying parts for a section

A script can ask what a new part has to fit, try many candidates without changing the song, and
keep the ones worth keeping:

```python
agent.execute("path/to/song", '''
here = song.section(64, 96)                       # bars 17 to 25: key, each bar's root, where the mix hits
bass = here["sounds"][0]["track"]                 # a track of the set to borrow a sound from
lines = [{"name": f"line {i}", "role": "bass", "sound": {"like": bass},
          "notes": [(36 + (root - 36) % 12, bar * 4 + step, 0.5, 100)
                    for bar, root in enumerate(here["roots"]) if root is not None for step in steps]}
         for i, steps in enumerate(([0, 2], [0, 1.5, 3], [0, 0.75, 2, 2.75]))]
found = song.try_parts(64, 96, lines, keep=2)
for i in found["offered"]:
    best = found["results"][i]
    song.add_part(best["candidate"], 64, 96, best.get("suggested_volume_db"))
result = found["settled"]
''', label="bass options for bars 17 to 25")
```

- `search.py` renders the section's mix once and keeps it, then renders each candidate's track
  alone, four engine processes at a time. `fit.py` scores the notes against the set (its scale,
  each bar's root, where the rendered mix has its hits, the role's register and density) and the
  audio against the mix (how much of the part's band energy lies where the mix already is).
  Scores run 0 to 1; the weights are a first version.
- `offered` are the best that differ from each other; `settled` says whether more tries would
  change the answer (best three unchanged for 10 tries and leading by 0.02; uncalibrated).
- On the copy of a real 81-track set, 8 bars: 53 candidates a minute after a one-off 47 s for
  the context (longer the first time a plugin has to be left out). Lines written in key score
  0.88 on average, lines moved a semitone out 0.56.
- A hosted plugin that cannot be loaded, or one on the master that turns the mix into silence, is
  left out of these renders and named under `left_out`. On that set two of the four hosted
  master plugins are: one outputs silence in the plugin host, one refuses to load.
- Not there yet: a palette of sounds beyond what the set already holds, a key for sets with no
  MIDI, and weights learned from what is kept.

### Handing parts back to Live

`recs.py` adds chosen parts to the set open in Live as muted tracks inside a group whose name
starts with "Recs" (made once by the producer: Live has no way to make a group from a script),
best on top, each with its clip, notes, fader and sound. A part that borrowed a track's sound
gets that track's own device chain from the saved set, as one Instrument Rack. The group is
renamed "Recs (n new)" and one line appears in Live's status bar. Every delivery reads Live's
selection, transport, armed and soloed tracks and every other track before and after, and
reports any difference under `side_effects` and `outside_changed`.

```python
recs.deliver(live, project, ["t_part1", "t_part2"], request="bass for bars 17-25", als="/path/to/set.als")
```

Run on a scratch set in Live 12.4.17: two parts arrived inside the group in 2.0 s, muted, not
armed, with clips, notes and fader levels, and the check found no side effects (a stopped
set's playhead moves to a new clip; the Remote Script puts it back). A part with a borrowed
sound arrived in 7.0 s, with no side effects, with one Instrument Rack holding the saved set's
whole track chain (Serum 2, EQ Eight, two Saturators, Roar, and an effect rack with two Max
for Live devices); the load itself takes 0.5 s and the rest is Live's browser
noticing the new file. A plugin goes into the rack as the preset node its device carries in
the saved set, which is how Live itself keeps a plugin with its state (Ableton's advice is
to group the plug-in into a Rack and save the Rack; a plugin written as a device preset froze
Live). The 10 Live-device settings that could be matched by name equal the saved set's. By
audio, the same notes through the delivered Serum 2 in Live and through the same saved state
in the engine differ by 0.04 LU with every band within 0.1 dB, so a plugin's state arrives
whole. A rack whose macro knob holds its six devices off arrived with all six off. Drum and MIDI effect racks, racks with return chains, Audio Units and devices that are
off are left out and named under `skipped`.

The third notification is a Max for Live device, "BAP Labs Recs Light" (built by
`harness/build_recs_light.py` into the User Library). Dragged once onto the Recs group, it
watches the name of the track it sits on and shows the number in "Recs (3 new)" with a light;
nothing is sent to it. In Live 12.4.17 its count read 3, 0, 12 and 1 as the group was renamed.
How it looks has not been checked by eye.

### Runs as training data

`song.recommend(tracks, request)` is the delivery above from inside a script, and
`song.recs_outcomes()` reads back what the producer did with the latest delivery. The MCP
server writes every run to `trajectories/runs.jsonl` in the project folder (`trajectory.py`),
one JSON line per event:

| Event | Holds |
|---|---|
| `step` | a script's code, label, result and diff, each engine call with its reply (the scores of every candidate tried), and the set in counts |
| `delivery` | the request and each part as Live was given it: name, notes, fader |
| `outcome` | each part as kept (unmuted or moved out of Recs), edited, deleted or untouched, and the preference that follows (kept over deleted) |

A renamed part is found by its notes. The project's own document is never copied into the
log. Run in Live 12.4.17 on a scratch set: two parts delivered, one unmuted and one deleted,
read back as kept and deleted with the selection and playhead as before. Outcomes are read
when a script asks; nothing watches the Recs group on its own yet.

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

## Judging parts: measured, not assumed

`judge_bench.py` tests a judge where the answer is known. A part the producer wrote is taken out of
an 8-bar window of a set (with any layers of it), and the judge ranks it against 13 wrong versions:
transposed, shifted off the grid, pitches scrambled, a part from another set, and generic lines.
`judge.py` is a judge whose weights are fitted on those cases and tested on sets left out of the fitting.

81 held-out parts from 10 sets (chance of ranking the real part first: 7%):

| Judge | Real part first | In the first three | Beats generic lines | Beats a transposed copy |
|---|---|---|---|---|
| `fit.py`, hand-set weights (picked the first delivery) | 10% | 53% | 37% | 93% |
| `judge.py`, fitted, on sets left out | 57% | 79% | 82% | 95% |
| the same, generic lines never seen in fitting | | | 72% | |

Known limits. One producer's sets, and 81 cases. Notes only: the judge does not hear the sound, and
it does not know when a role is already filled. On the section of the first real delivery it scores
two of the three rejected lines inside the range of the section's own parts, so it is a filter for
wrong notes, not yet a judge of what belongs. The audio half is not built.

    python daw_project/judge_bench.py <project dir> ... [--save]

### The same test on sound

`stem_bench.py` holds a track's rendered stem out of an 8-bar window, sums the other tracks as the
context, and ranks the real stem against 8 wrong versions at the same loudness (pitch-shifted,
shifted in time, another track's stem from another window). Three signal-only judges on 120 cases
from one song's 69 stems (chance of first: 11%):

| Judge | Real stem first | Beats transposed | Beats shifted | Beats foreign |
|---|---|---|---|---|
| `smooth` (roughness against the context) | 6% | 63% | 68% | 51% |
| `in_tune` (pitch-class agreement) | 21% | 64% | 54% | 51% |
| `in_time` (onset agreement) | 19% | 70% | 76% | 48% |

None of them is a judge. They are weak tie-breakers at best on this material (dense, bass-heavy,
many layers). The foreign versions come from the same song, so a coin there is partly fair. A
learned stem-coherence model is the candidate for this half and has not been run.

## Ears, cards and gates (plan: `docs/recs_plan.md`)

`ears.py` runs the Max for Live analysis on sandbox renders: each playing track's stem for a
section, heard per bar with the harness's own band, role and masking code. Stems are kept under a
fingerprint of their track, so an edit re-renders one track. On the 81-track set, a 16-bar section
with 41 playing tracks: 46 s cold, 0.5 s from the cache.

`section_card()` says what plays, by mix role, in which bars and how loud, and where three or more
tracks crowd one band. `part_card()` says the same of a candidate against it: its role, the tracks of
that role it sounds on top of, its level against them, and what it clashes with.

`gates.py` holds a batch back before any judge ranks it: one sound for every option, a sound that is
already playing, a full role with nothing replaced, a silent part, tones the section does not play, a
line the judge finds generic. `song.recommend` runs the gates first; a batch with nothing left is
withheld and logged. Replaying the first real delivery (three lines, one borrowed sound): all three
blocked, on three to four rules each, in 3.8 s.

Limits: the role of a part with no borrowed sound is guessed from its spectrum, which is unreliable;
the copy still lacks 592 stock devices, so levels are those of the copy. Kept stems are capped at 2 GB.

## The grid, and parts as edits (`grid.py`)

A section's pitched tracks read as rows of events on sixteenth slots, one row per sound, with the
slots no row uses. On the 81-track set's 16-bar section: 13 bass rows on 13 sounds, at most two
sounding at once, 42 of 256 slots free. Six small edits (`answer`, `late`, `thin`, `short`, `turn`,
`borrow`) turn each row into candidates that play through the row's own sound and are offered
INSTEAD of that row (`replaces`); the gates hear and judge such a part without the track it replaces,
and block one of which under 25% differs from it.

On that section: 64 candidates through the gates in 104 s, 29 pass, from 11 of the 13 rows.

Limit: the note judge scores near-copies of a real part highest, so it cannot rank these edits
against each other. Which edit is better needs a listener or the audio critic.

## The sound index (`palette.py`): tested, and not good enough to choose sounds

Every pitched sound of the imported sets (199 from 21 sets, 439 s) played one fixed phrase and was
described by 13 measured numbers. Test: a set's own sound hidden among 49 sounds of other sets, ranked
by closeness to the rest of its set.

| | in the first 5 of 50 | first |
|---|---|---|
| chance | 0.10 | 0.02 |
| closest to the set's sounds | 0.18 to 0.25 | 0.04 to 0.06 |
| weights fitted on the other sets | 0.21 | 0.04 |
| pass mark | 0.40 | |

A set's sounds are not closer to each other than to other sets' by these measures (the nearest sound
is in the same set 13% of the time): every set is one producer's, so the palette measured is his, not
the song's. Until a measure passes, a candidate's sound comes from the song itself (the row it edits).
