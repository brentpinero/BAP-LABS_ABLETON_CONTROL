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
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import render as rd  # noqa: E402
from project import FILE, HISTORY, Project, ProjectError, put_blob  # noqa: E402
from song import Song  # noqa: E402

RUNNER = Path(__file__).resolve().parent / "agent_runner.py"
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# last matching rule wins: everything readable and runnable, nothing written, nothing sent
SANDBOX_PROFILE = '(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (literal "/dev/null"))'
DIFF_LIMIT = 200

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
    return f"{stars}{p.name}{kind}" + ("" if p.default is p.empty else f" = {p.default!r}")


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


# ---- the engine, as the trusted side offers it to scripts -----------------------------------
class LocalHost:
    """Engine operations for a Song, run in this process against the project directory."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self.work = self.directory / "renders"

    def render(self, document: str, stems: bool = False, seconds: Optional[float] = None) -> dict:
        project = Project.loads(document)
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
        result["delta"] = {key: {k: round(v - last[key][k], 3) for k, v in a.items()
                                 if isinstance(v, (int, float)) and isinstance(last[key].get(k), (int, float))}
                           for key, a in now.items() if key in last}
        last_path.write_text(json.dumps({**last, **now}))
        return result

    def plugin_parameters(self, plugin: dict) -> list:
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
            timeout: float = 300, sandbox: bool = True) -> dict:
    """Runs `code` against the project in `directory` (see TOOLS for the contract)."""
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
    host, done = LocalHost(directory), None
    try:
        child.stdin.write(json.dumps({"code": code}) + "\n")
        child.stdin.flush()
        for line in child.stdout:
            message = json.loads(line)
            if message["op"] == "done":
                done = message
                break
            try:
                reply = (host.render(message["document"], message["stems"], message["seconds"])
                         if message["op"] == "render" else {"params": host.plugin_parameters(message["plugin"])})
            except (ProjectError, OSError, ValueError) as e:
                reply = {"ok": False, "error": f"{type(e).__name__}: {e}"}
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
    try:
        Project.loads(done["document"])                    # never save what does not load
    except ProjectError as e:
        return {**base, "error": f"the script produced an invalid project: {e}", "stdout": done["stdout"]}
    diff = _diff(before, done["document"])
    committed = not dry_run and (bool(diff) or done["history"] != _read(directory / HISTORY))
    if committed:
        for data in done["blobs"].values():
            put_blob(directory, base64.b64decode(data))
        (directory / FILE).write_text(done["document"], encoding="utf-8")
        (directory / HISTORY).write_text(done["history"], encoding="utf-8")
    return {"ok": True, "result": done["result"], "stdout": done["stdout"], "changed": len(diff),
            "diff": diff[:DIFF_LIMIT] + ([f"... {len(diff) - DIFF_LIMIT} more lines"] if len(diff) > DIFF_LIMIT else []),
            "committed": committed, "sandboxed": sandboxed}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


if __name__ == "__main__":
    if sys.argv[1:] == ["describe"]:
        text = describe()
        print(text)
        print(f"\n[{len(text)} characters, about {estimate_tokens(text)} tokens]")
    else:
        print(__doc__)
