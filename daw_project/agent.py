"""
agent.py — the whole agent surface: two tools (plan section 9, requirement 3).

    search_api(query)          find methods of `song` by name or description
    execute(directory, code)   run Python against the project; one script = one transaction

`execute` runs the code in a child process (agent_runner.py) under macOS sandbox-exec: no
network, no file writes, a time limit. The child returns the new document; this process checks
it and saves it (unless dry_run), and serves the child's engine requests (render, plugin
parameters), because plugins need access a sandbox would break.

    python daw_project/agent.py describe            # what a model is told, with a token estimate
"""
from __future__ import annotations

import base64
import hashlib
import inspect
import json
import math
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fit  # noqa: E402
import gates  # noqa: E402
import recs  # noqa: E402
import trajectory  # noqa: E402
import handoff  # noqa: E402
import render as rd  # noqa: E402
import search  # noqa: E402
from project import FILE, HISTORY_LIMIT, Project, ProjectError, blob_path, put_blob  # noqa: E402
from song import PLUGIN_DIRS, Song  # noqa: E402

RUNNER = Path(__file__).resolve().parent / "agent_runner.py"
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# last matching rule wins: everything readable and runnable, nothing written, nothing sent
SANDBOX_PROFILE = '(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (literal "/dev/null"))'
# what a script may ask of LocalHost
GATE = gates.for_tracks                                    # what a delivery to Live must pass; None only in tests that are not about it

HOST_OPS = ("render", "plugin_parameters", "freeze_audio", "reverse_audio", "play", "stop", "seek", "position",
            "export_midi", "push_to_live", "section_context", "try_parts", "recommend", "recs_outcomes")
DIFF_LIMIT = 200
MAX_NEW_BLOB_BYTES = 256 * 1024 * 1024       # presets one script may add

TOOLS = [
    {"name": "search_api",
     "description": "Find methods of `song` (the object `execute` code uses). Returns signatures with one-line "
                    "descriptions for the methods matching `query` (words from a name or task, e.g. \"notes quantize\"); "
                    "an empty query lists every signature.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}}},
    {"name": "execute",
     "description": "Run Python against the open song. The code gets `song`; set `result` to return a value (prints are "
                    "returned too). All edits in one call are one transaction: they are validated together and either all "
                    "apply or none do. Returns {ok, result, stdout, diff, changed, committed, error}; `diff` is the changed "
                    "lines of the project file. dry_run=true computes everything, including renders, and saves nothing. "
                    "Times are beats; a note is (pitch, start, length, velocity) relative to its clip; tracks are addressed "
                    "by id or name. song.render() returns loudness and spectrum numbers, so check edits by measuring. "
                    "No network or file writes inside the code.",
     "input_schema": {"type": "object", "required": ["code"],
                      "properties": {"code": {"type": "string"}, "label": {"type": "string", "description": "what this change is, for the undo history"},
                                     "dry_run": {"type": "boolean"}}}},
]


# ---- search_api ------------------------------------------------------------------------------
def api_index() -> List[dict]:
    """Every public `song` method: name, signature, and the first line of its docstring."""
    index = []
    for name, fn in inspect.getmembers(Song, inspect.isfunction):
        if not name.startswith("_"):
            params = [_show(p) for p in list(inspect.signature(fn).parameters.values())[1:]]   # drop self
            index.append({"name": name, "signature": f"song.{name}({', '.join(params)})",
                          "doc": inspect.getdoc(fn).splitlines()[0]})
    return index


def _show(p: inspect.Parameter) -> str:
    """One parameter as an agent should read it: name, type, default (annotations are strings here)."""
    stars = {p.VAR_POSITIONAL: "*", p.VAR_KEYWORD: "**"}.get(p.kind, "")
    kind = "" if p.annotation is p.empty or stars else f": {p.annotation}"
    default = json.dumps(p.default) if isinstance(p.default, str) else repr(p.default)      # "Group", not 'Group'
    return f"{stars}{p.name}{kind}" + ("" if p.default is p.empty else f" = {default}")


def search_api(query: str = "", limit: int = 8) -> List[dict]:
    """Methods whose name or description contains the query's words, best match first.
    An empty query returns every signature (no descriptions)."""
    index = api_index()
    words = [w[:-1] if len(w) > 3 and w.endswith("s") else w                   # "notes" finds "note"
             for w in query.lower().replace("_", " ").split()]
    if not words:
        return [{"signature": e["signature"]} for e in index]

    def score(entry: dict) -> tuple:
        """(query words found anywhere, with a name hit worth 3 of a description hit)."""
        name, doc = entry["name"].replace("_", " "), entry["doc"].lower()
        return (sum(w in name or w in doc for w in words), sum(3 * (w in name) + (w in doc) for w in words))

    ranked = sorted((e for e in index if score(e)[0]), key=lambda e: (*(-s for s in score(e)), e["name"]))
    return [{"signature": e["signature"], "doc": e["doc"]} for e in ranked[:limit]]


def describe() -> str:
    """Everything a model is given up front: the two tools and the method names to search for."""
    tools = "\n\n".join(f"{t['name']}: {t['description']}\ninput: {json.dumps(t['input_schema'])}" for t in TOOLS)
    return f"{tools}\n\nsong methods (search_api gives signatures): {', '.join(e['name'] for e in api_index())}"


def estimate_tokens(text: str) -> int:
    """Token count: tiktoken's cl100k_base when installed, otherwise 1 token per 3 characters
    (deliberately high for English prose and JSON)."""
    try:
        import tiktoken
        return len(tiktoken.get_encoding("cl100k_base").encode(text))
    except Exception:  # noqa: BLE001
        return (len(text) + 2) // 3


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


STOPPED = {"beats": 0.0, "seconds": 0.0, "playing": False}      # the playhead when no engine is running


def _beats(value) -> float:
    """A playhead position a script asked for, checked before it reaches the engine."""
    if not _number(value) or not math.isfinite(value) or not 0 <= value <= 1e6:
        raise ProjectError(f"not a position in beats: {value!r}")
    return float(value)


def _check_bundle(plugin: dict) -> None:
    """The engine and its helpers run outside the sandbox, so a script may only have them load
    plugins from the system plugin folders, not a bundle from anywhere on disk."""
    bundle = Path(str(plugin.get("bundle", ""))).resolve()
    if not any(bundle.is_relative_to(Path(root).expanduser().resolve()) for root in PLUGIN_DIRS):
        raise ProjectError(f"plugin bundle outside the plugin folders: {plugin.get('bundle')!r}")


def _check_bundles(devices: List[dict]) -> None:
    for device in devices:
        if rd.playable(device) and not rd.native(device):  # placeholders never reach the engine
            _check_bundle(device["plugin"])


def _check_blobs(project: Project, directory: Path, new_blobs: List[bytes]) -> None:
    """Every device preset reference must be a stored blob or one of the blobs being added."""
    if sum(map(len, new_blobs)) > MAX_NEW_BLOB_BYTES:
        raise ProjectError(f"more than {MAX_NEW_BLOB_BYTES} bytes of new blobs")
    arriving = {"sha256:" + hashlib.sha256(data).hexdigest() for data in new_blobs}
    for device in project.query("device"):
        ref = device.get("state")
        if ref and ref not in arriving and not blob_path(directory, ref).exists():
            raise ProjectError(f"{device['id']}: preset {ref[:19]}... is not in blobs/")


# ---- the engine, as the trusted side offers it to scripts -----------------------------------
class Transport:
    """The live engine for one project: started on first use, and given the song again whenever
    it has changed (it keeps its place, and keeps playing if it was). Whoever owns it outlives
    single `execute` calls: the MCP server, or a test."""

    def __init__(self, directory: str | Path, device: str = "coreaudio"):
        self.directory, self.device = Path(directory), device
        self.engine: Optional[rd.EngineSession] = None
        self.loaded: Optional[str] = None                  # digest of the document the engine holds

    def sync(self, document: str) -> rd.EngineSession:
        """The engine, holding `document`."""
        if self.engine is None or self.engine.process.poll() is not None:
            self.engine, self.loaded = rd.EngineSession(self.device, work=self.directory / "renders"), None
        digest = hashlib.sha256(document.encode()).hexdigest()
        if digest != self.loaded:
            project = Project.loads(document)
            _check_bundles(project.query("device"))
            was = self.engine.position() if self.loaded else {"beats": 0.0, "playing": False}
            self.loaded = None                             # a failed load leaves the engine with no song
            self.engine.load(project, self.directory)
            self.loaded = digest
            (self.engine.play if was["playing"] else self.engine.seek)(was["beats"])
        return self.engine

    def close(self) -> None:
        if self.engine is not None:
            self.engine.close()
        self.engine = self.loaded = None


class LocalHost:
    """Engine operations for a Song, run in this process against the project directory."""

    def __init__(self, directory: str | Path, dry_run: bool = False, transport: Optional[Transport] = None, live=None, record=None):
        self.record = record or trajectory.Recorder(directory)
        self.directory, self.dry_run, self.transport, self.live = Path(directory), dry_run, transport, live
        self.work = self.directory / "renders"

    def export_midi(self, document: str, only: Optional[list] = None) -> dict:
        return handoff.export_midi(Project.loads(document), self.directory / "exports" / "midi", only)

    def push_to_live(self, document: str, only: Optional[list] = None) -> dict:
        """Into the user's own Live session: only where they switched it on, and never from a dry run."""
        if self.live is None:
            raise ProjectError("pushing to Live is switched off here (the server needs DAW_LIVE_PUSH=1); export_midi() works anywhere")
        if self.dry_run:
            raise ProjectError("a dry run sends nothing to Live")
        with self.live() as client:
            return handoff.push_to_live(Project.loads(document), client, only)

    def _connected(self):
        if self.live is None:
            raise ProjectError("Live is switched off here (the server needs DAW_LIVE_PUSH=1)")
        return self.live()

    def recommend(self, document: str, tracks: list, request: str) -> dict:
        """Into the Recs group of the set open in Live, and into the trajectory."""
        if self.dry_run:
            raise ProjectError("a dry run sends nothing to Live")
        if not isinstance(tracks, list) or not all(isinstance(t, str) for t in tracks) or not 1 <= len(tracks) <= recs.MAX_PARTS:
            raise ProjectError(f"recommend takes 1 to {recs.MAX_PARTS} track ids")
        project = Project.loads(document)
        blocked = {}
        if GATE is not None:                               # nothing reaches Live that the gates hold back (gates.py)
            verdict = GATE(project, self.directory, tracks)
            blocked = verdict["blocked"]
            tracks = [t for t in tracks if project.get(t).get("name", t) in verdict["pass"]]
            if not tracks:
                self.record.write("withheld", request=str(request)[:500], blocked=blocked, scores=verdict.get("scores"))
                return {"delivered": [], "withheld": True, "blocked": blocked, "grouped": False}
        with self._connected() as client:
            saved = client.send("get_set_snapshot", {"params": "none", "clips": False, "count": 0}).get("file_path") or ""
            result = recs.deliver(client, project, tracks, str(request), als=saved if saved and Path(saved).exists() else None)
        result["blocked"] = blocked
        parts = [dict(recs.part(project, track, entry["name"]), track=track, index=entry["index"]) for track, entry in zip(tracks, result["delivered"])]
        try:                                               # the parts are in Live: a log that cannot be written must not ask for them again
            self.record.write("delivery", request=str(request)[:500], grouped=result["grouped"], parts=parts, result=result)
        except OSError:
            result["logged"] = False
        return result

    def recs_outcomes(self) -> dict:
        """What the producer did with the latest delivery, read from Live and added to the trajectory."""
        delivered = self.record.events("delivery")
        if not delivered:
            raise ProjectError("nothing has been delivered to Recs from this project yet")
        with self._connected() as client:
            snapshot = client.send("get_set_snapshot", {"params": "none", "clips": True})
        found = trajectory.outcomes(delivered[-1], snapshot)
        self.record.write("outcome", request=delivered[-1]["request"], delivered_at=delivered[-1]["at"], **found)
        return found

    def _live(self, document: str) -> rd.EngineSession:
        """The live engine holding the script's current song (play and seek)."""
        if self.transport is None:
            raise ProjectError("no live engine here: real-time playback runs through the MCP server")
        return self.transport.sync(document)

    def play(self, document: str, beats: Optional[float] = None) -> dict:
        beats = None if beats is None else _beats(beats)   # checked before any engine starts
        return self._live(document).play(beats)

    def seek(self, document: str, beats: float) -> dict:
        beats = _beats(beats)
        return self._live(document).seek(beats)

    def stop(self) -> dict:
        return self._playing().stop() if self._playing() else dict(STOPPED)

    def position(self) -> dict:
        return self._playing().position() if self._playing() else dict(STOPPED)

    def _playing(self) -> Optional[rd.EngineSession]:
        """The live engine if it holds a song; stop and position never start one."""
        t = self.transport
        return t.engine if t is not None and t.loaded is not None and t.engine.process.poll() is None else None

    def _search(self, document: str, start: float, end: float) -> search.Search:
        project = Project.loads(document)
        _check_bundles(project.query("device"))
        return search.Search(project, self.directory, _beats(start), _beats(end))

    def section_context(self, document: str, start: float, end: float) -> dict:
        """What a new part between two beats has to fit (the section is rendered once and kept)."""
        found = self._search(document, start, end)
        context = found.context()
        return {**context["harmony"], "groove": context["groove"], "sounds": fit.sounds(found.project),
                "arrangement": fit.arrangement(found.project, found.start, found.end, found.beats_per_bar),
                "left_out": context["left_out"], "seconds": found.timings["context_s"]}

    def try_parts(self, document: str, start: float, end: float, candidates: list, keep: int = 3) -> dict:
        """Candidates rendered alone, scored against the section and ranked; nothing is written."""
        found = self._search(document, start, end)
        candidates = search.checked(candidates, found.end - found.start)
        for candidate in candidates:                      # plugin paths a script names are checked like any other
            _check_bundles([d for d in candidate["sound"].get("devices", []) if isinstance(d, dict) and isinstance(d.get("plugin"), dict)])
        results = found.run(candidates)
        keep = max(1, min(int(keep), len(results)))
        offered = search.pick(results, keep)
        return {"results": [{k: v for k, v in r.items() if k != "candidate"} for r in results],
                "offered": [next(i for i, r in enumerate(results) if r is o) for o in offered], "settled": search.settled(results, keep=keep),
                "per_minute": found.per_minute(), "left_out": sorted(found.left_out)}

    def render(self, document: str, stems: bool = False, seconds: Optional[float] = None) -> dict:
        project = Project.loads(document)
        _check_bundles(project.query("device"))
        result = rd.render_project(project, self.directory, self.work / "mix.wav", seconds)
        if not result["ok"]:
            return result
        if stems:
            result["stems"] = rd.render_stems(project, self.directory, self.work, seconds)
        # what changed since the previous render of this project: the numbers, mix and per stem
        last_path = self.work / "last.json"
        last = json.loads(last_path.read_text()) if last_path.exists() else {}
        now = {"mix": result["analysis"],
               **{tid: s["analysis"] for tid, s in result.get("stems", {}).items() if "analysis" in s}}
        result["delta"] = {key: {k: round(v - last[key][k], 3) for k, v in analysis.items()
                                 if _number(v) and _number(last[key].get(k))}
                           for key, analysis in now.items() if key in last}
        if not self.dry_run:                               # a dry run must not move the baseline
            last_path.write_text(json.dumps({**last, **now}))
        return result

    def freeze_audio(self, document: str, track: str) -> dict:
        project = Project.loads(document)
        _check_bundles(project.query("device", track=track))
        return rd.freeze_audio(project, self.directory, track)

    def reverse_audio(self, file: str, offset_s: float, length_s: float) -> str:
        return rd.reverse_audio(self.directory, file, offset_s, length_s)

    def plugin_parameters(self, plugin: dict) -> list:
        _check_bundle(plugin)
        key = hashlib.sha256(json.dumps(plugin, sort_keys=True).encode()).hexdigest()[:16]
        cache = self.work / "plugin_params" / f"{key}.json"
        if not cache.exists():
            params = rd.plugin_parameters(plugin, self.work / "plugin_params")
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(params))
        return json.loads(cache.read_text())


# ---- execute -------------------------------------------------------------------------------
def _diff(before: str, after: str) -> List[str]:
    old, new = before.splitlines(), after.splitlines()
    gone, came = set(old) - set(new), set(new) - set(old)
    return [f"-{line}" for line in old if line in gone] + [f"+{line}" for line in new if line in came]


def execute(directory: str | Path, code: str, author: str = "agent", label: str = "", dry_run: bool = False,
            timeout: float = 300, sandbox: bool = True, transport: Optional[Transport] = None, live=None,
            record: Optional[trajectory.Recorder] = None) -> dict:
    """Runs `code` against the project in `directory` (see TOOLS for the contract). `transport`:
    the live engine scripts may play through; after a commit it is given the new song. `live`:
    a callable giving a connected Live client (a context manager with `send`); without it scripts
    cannot push to Ableton Live. `record`: where the run is written down as training data."""
    ops: list = []
    result = _execute(directory, code, author, label, dry_run, timeout, sandbox, transport, live, record, ops)
    if record is not None:
        try:
            record.write("step", author=author, label=label, dry_run=dry_run, code=code, ops=ops, result=trajectory.brief(result),
                         set=trajectory.summary(Project.load(directory)))
        except (OSError, ProjectError, ValueError):
            pass                                           # a run is never failed by its own log
    return result


def _execute(directory, code, author, label, dry_run, timeout, sandbox, transport, live, record, ops) -> dict:
    directory = Path(directory).resolve()
    before = (directory / FILE).read_text(encoding="utf-8")
    command = [sys.executable, str(RUNNER), str(directory), author, label]
    sandboxed = sandbox and os.path.exists(SANDBOX_EXEC)
    if sandboxed:
        command = [SANDBOX_EXEC, "-p", SANDBOX_PROFILE, *command]
    child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    watchdog = threading.Timer(timeout, child.kill)
    watchdog.start()
    host, done = LocalHost(directory, dry_run, transport, live, record), None
    try:
        child.stdin.write(json.dumps({"code": code}) + "\n")
        child.stdin.flush()
        for line in child.stdout:
            message = json.loads(line)
            if message["op"] == "done":
                done = message
                break
            try:
                if message["op"] not in HOST_OPS:
                    raise ProjectError(f"no engine operation {message['op']!r}")
                reply = {"value": getattr(host, message["op"])(*message["args"])}
            except (ProjectError, OSError, ValueError, LookupError, TypeError, RuntimeError, ArithmeticError, AttributeError,
                    EOFError, SyntaxError) as e:           # the last two: a cut-off or malformed set file
                reply = {"raise": f"{type(e).__name__}: {e}"}        # raised inside the script
            ops.append({"op": message["op"], "args": trajectory.brief(message.get("args", [])), **trajectory.brief(reply)})
            child.stdin.write(json.dumps(reply) + "\n")
            child.stdin.flush()
    except (BrokenPipeError, json.JSONDecodeError):
        pass                                               # the child died; reported below
    finally:
        watchdog.cancel()
        child.kill()
        stderr = child.communicate()[1]
    base = {"ok": False, "committed": False, "sandboxed": sandboxed, "changed": 0, "diff": []}
    if done is None:
        return {**base, "error": f"the script did not finish (time limit {timeout} s): {stderr.strip()[-300:]}"}
    if not done["ok"]:
        return {**base, "error": done["error"], "stdout": done["stdout"]}
    # The child's word is taken for one thing only: the new document, and only once it loads
    # and its preset references resolve. History is not taken from it: this process replays
    # the script's undo/redo steps on the saved project and records whatever else differs.
    try:
        saved = Project.load(directory)
        steps = done["steps"]
        if len(steps) > HISTORY_LIMIT or not set(steps) <= {"undo", "redo"}:
            raise ProjectError("unexpected history steps")
        for step in steps:
            getattr(saved, step)()
        new_blobs = [base64.b64decode(data) for data in done["blobs"].values()]
        returned = Project.loads(done["document"])        # never save what does not load
        _check_blobs(returned, directory, new_blobs)
        saved.adopt(returned, author, label)
    except (ProjectError, ValueError, KeyError, TypeError) as e:
        return {**base, "error": f"the script produced an invalid project: {e}", "stdout": done["stdout"]}
    diff = _diff(before, saved.dumps())
    committed = not dry_run and bool(diff or steps)
    if committed:
        for data in new_blobs:
            put_blob(directory, data)
        saved.save(directory)
        if transport is not None and transport.loaded is not None:
            try:
                transport.sync(saved.dumps())              # what is playing follows what was saved
            except (ProjectError, OSError):                # the commit stands; the engine starts again on the next play
                transport.close()
    return {"ok": True, "result": done["result"], "stdout": done["stdout"], "changed": len(diff),
            "diff": diff[:DIFF_LIMIT] + ([f"... {len(diff) - DIFF_LIMIT} more lines"] if len(diff) > DIFF_LIMIT else []),
            "committed": committed, "sandboxed": sandboxed}


if __name__ == "__main__":
    if sys.argv[1:] == ["describe"]:
        text = describe()
        print(text)
        print(f"\n[{len(text)} characters, about {estimate_tokens(text)} tokens]")
    else:
        print(__doc__)
