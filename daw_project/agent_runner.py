"""
agent_runner.py — runs one agent script against a project. Started by agent.execute, normally
under sandbox-exec with no network and no file writes, so everything leaves through one pipe:

    child -> parent   {"op": "render" | "plugin_parameters", ...}     engine requests
                      {"op": "done", "ok", "result", "stdout", "document", "history", "blobs", "error"}
    parent -> child   first line {"code": ...}, then one JSON line per engine request

The script sees `song` (song.Song) and may set `result`. Its prints are captured, and its own
stdin/stdout are /dev/null, so it cannot disturb the pipe.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from project import Project  # noqa: E402
from song import Song, blob_payload  # noqa: E402

STDOUT_LIMIT = 20_000


def main() -> int:
    directory, author, label = sys.argv[1:4]
    # keep private copies of the pipe, then give the script's own descriptors /dev/null
    to_parent = os.fdopen(os.dup(1), "w")
    from_parent = os.fdopen(os.dup(0), "r")
    null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 0)
    os.dup2(null, 1)

    def ask(message: dict) -> dict:
        to_parent.write(json.dumps(message) + "\n")
        to_parent.flush()
        return json.loads(from_parent.readline())

    class PipeHost:
        def render(self, document, stems, seconds):
            return ask({"op": "render", "document": document, "stems": stems, "seconds": seconds})

        def plugin_parameters(self, plugin):
            reply = ask({"op": "plugin_parameters", "plugin": plugin})
            if "error" in reply:
                raise RuntimeError(reply["error"])
            return reply["params"]

    code = json.loads(from_parent.readline())["code"]
    project = Project.load(directory)
    song = Song(project, directory, PipeHost(), author, label)
    scope = {"song": song, "result": None, "__name__": "__agent__"}
    printed, error = io.StringIO(), None
    try:
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            exec(compile(code, "<agent>", "exec"), scope)
            song._commit()
    except BaseException as e:  # noqa: BLE001  (SystemExit and KeyboardInterrupt are failures here too)
        frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == "<agent>"]
        where = f" (line {frames[-1].lineno})" if frames else ""
        error = f"{type(e).__name__}: {e}{where}"
    done = {"op": "done", "ok": error is None, "error": error, "stdout": printed.getvalue()[-STDOUT_LIMIT:]}
    if error is None:
        done.update(result=json.loads(json.dumps(scope.get("result"), default=repr)), document=project.dumps(),
                    history=project.dumps_history(), blobs=blob_payload(song.new_blobs))
    to_parent.write(json.dumps(done) + "\n")
    to_parent.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
