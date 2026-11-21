"""
render.py — render a native project through the engine and return its analysis.

    python daw_project/render.py <project dir> <out.wav>

`compile_job` turns the project document into one engine job (pure, no I/O beyond checking
blobs). `render` runs it offline through Tracktion (the patched engine) with every track's
device chain hosted out of process by plughost, then measures the result, so a render call
answers with numbers (plan section 9, requirements 6 and 7): integrated LUFS, true peak,
and the repo's 7-band spectrum.

The engine binary is the bridge spike's `bridge_probe` (build: daw_bench/plughost_bridge/
README.md). A device's `state` blob is its native preset (.vstpreset / .aupreset bytes).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))

from project import Project, ProjectError, blob_path, get_blob  # noqa: E402

ENGINE = ROOT / "build/bridge_probe/bridge_probe_artefacts/Release/bridge_probe"
HELPER = Path(os.environ.get("PLUGHOST_HELPER") or ROOT / "build/host_rs/PlughostHelper.app/Contents/MacOS/plughost-helper")
TAIL_S = 2.0          # rendered past the last clip, for reverb and delay tails


def compile_job(project: Project, directory: str | Path, seconds: Optional[float] = None) -> dict:
    """The engine job for a project. Times stay in beats; the engine applies the tempo."""
    directory = Path(directory)
    head = project.get("project")
    # one pass over the document (already in file order), grouped by what each record belongs to
    children: dict = {}
    for record in project.query():
        owner = record.get("clip") if record["kind"] == "note" else record.get("track")
        children.setdefault((record["kind"], owner), []).append(record)
    tracks, end_beats = [], 0.0
    for track in children.get(("track", None), []):
        chain = []
        for device in children.get(("device", track["id"]), []):
            slot = {k: v for k, v in device["plugin"].items() if k in ("format", "bundle", "class_name", "au")}
            if device.get("state"):
                get_blob(directory, device["state"])                        # exists and is intact
                slot["preset"] = str(blob_path(directory, device["state"]))
            if device.get("params"):
                slot["params"] = device["params"]                           # {title or "#id": 0..1}
            chain.append(slot)
        clips = []
        for clip in children.get(("clip", track["id"]), []):
            out = {"type": clip["type"], "start": clip["start"], "length": clip["length"]}
            if clip["type"] == "audio":
                file = Path(clip.get("file", ""))
                out["file"] = str(file if file.is_absolute() else directory / file)
                out["offset"] = clip.get("offset", 0.0)
            elif clip["type"] == "midi":
                out["notes"] = [[n["pitch"], n["start"], n["length"], n["velocity"]]
                                for n in children.get(("note", clip["id"]), [])]
            else:
                raise ProjectError(f"{clip['id']}: unknown clip type {clip['type']!r}")
            clips.append(out)
            end_beats = max(end_beats, clip["start"] + clip["length"])
        tracks.append({"volume_db": track.get("volume_db", 0.0), "pan": track.get("pan", 0.0),
                       "mute": track.get("mute", False), "chain": chain, "clips": clips})
    return {"mode": "offline", "plugin": "bridge", "block": 512, "sum_64bit": True,
            "sample_rate": head.get("sample_rate", 48000), "tempo": head["tempo"],
            "seconds": seconds if seconds is not None else end_beats * 60.0 / head["tempo"] + TAIL_S,
            "project_tracks": tracks}


def analyze(audio, sr: int) -> dict:
    """What a render call returns about its audio."""
    from harness import bands, loudness
    report = loudness.analyze(audio, sr)
    report["band_energy_fractions"] = dict(zip(bands.band_names(),
                                               (round(float(e), 4) for e in bands.band_energies(audio, sr))))
    report["seconds"] = round(len(audio) / sr, 3)
    return report


def render(directory: str | Path, out_wav: str | Path, seconds: Optional[float] = None, timeout: float = 600) -> dict:
    """Renders the project in `directory` to `out_wav`; returns {"ok", "analysis", ...}."""
    directory, out_wav = Path(directory), Path(out_wav)
    job = {**compile_job(Project.load(directory), directory, seconds), "helper": str(HELPER), "output": str(out_wav)}
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.unlink(missing_ok=True)                        # Tracktion's writer appends to an existing file
    job_path = out_wav.with_suffix(".job.json")
    job_path.write_text(json.dumps(job))
    try:
        run = subprocess.run([str(ENGINE), str(job_path)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"engine timed out after {timeout} s"}
    if run.returncode != 0 or not out_wav.exists():
        return {"ok": False, "error": run.stderr.strip()[-600:] or f"engine exit {run.returncode}"}
    # the engine's own report: a helper that failed mid-render plays silence, it does not exit
    report = next((json.loads(line) for line in run.stdout.splitlines() if line.startswith("{")), {})
    failed = sum(b.get("errors", 0) + b.get("state_errors", 0) for b in report.get("bridged", []))
    if failed:
        return {"ok": False, "error": f"{failed} plugin host errors during the render", "output": str(out_wav)}
    audio, sr = sf.read(out_wav, dtype="float64", always_2d=True)
    return {"ok": True, "output": str(out_wav), "sample_rate": sr, "tracks": len(job["project_tracks"]),
            "analysis": analyze(audio, sr)}


if __name__ == "__main__":
    result = render(sys.argv[1], sys.argv[2])
    print(json.dumps(result, indent=1))
    raise SystemExit(0 if result["ok"] else 1)
