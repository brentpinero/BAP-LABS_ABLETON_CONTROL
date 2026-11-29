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

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))

from project import Project, ProjectError, blob_path, get_blob  # noqa: E402

ENGINE = ROOT / "build/bridge_probe/bridge_probe_artefacts/Release/bridge_probe"
HELPER = Path(os.environ.get("PLUGHOST_HELPER") or ROOT / "build/host_rs/PlughostHelper.app/Contents/MacOS/plughost-helper")
PLUGIN_FIELDS = ("format", "bundle", "class_name", "au")
TAIL_S = 2.0          # rendered past the last clip, for reverb and delay tails


def compile_job(project: Project, directory: str | Path, seconds: Optional[float] = None,
                solo: Optional[str] = None) -> dict:
    """The engine job for a project. Times stay in beats; the engine applies the tempo.
    `solo`: a track id; the job holds that track alone (stem renders; pass `seconds` so every
    stem is as long as the mix)."""
    directory = Path(directory)
    head = project.get("project")
    # one pass over the document (already in file order), grouped by what each record belongs to
    children: dict = {}
    for record in project.query():
        owner = record.get("clip") if record["kind"] == "note" else record.get("track")
        children.setdefault((record["kind"], owner), []).append(record)
    tracks, end_beats = [], 0.0
    # what plays: the stem's one track, else the soloed tracks if any, else every unmuted track
    all_tracks = children.get(("track", None), [])
    soloed = {solo} if solo else {t["id"] for t in all_tracks if t.get("solo", False)}
    for track in all_tracks:
        if solo and track["id"] != solo:
            continue                                       # a stem job carries its one track only
        chain = []
        for device in children.get(("device", track["id"]), []):
            if not device.get("enabled", True):
                continue
            slot = {k: v for k, v in device["plugin"].items() if k in PLUGIN_FIELDS}
            if device.get("state"):
                get_blob(directory, device["state"])                        # exists and is intact
                slot["preset"] = str(blob_path(directory, device["state"]))
            if device.get("params"):
                slot["params"] = device["params"]                           # {title or "#id": 0..1}
            chain.append(slot)
        clips = []
        for clip in children.get(("clip", track["id"]), []):
            end_beats = max(end_beats, clip["start"] + clip["length"])     # a muted clip still has its place
            if clip.get("mute", False):
                continue
            out = {"type": clip["type"], "start": clip["start"], "length": clip["length"]}
            if clip["type"] == "audio":
                file = Path(clip.get("file", ""))
                out["file"] = str(file if file.is_absolute() else directory / file)
                out["offset"] = clip.get("offset", 0.0)
                out["gain_db"] = clip.get("gain_db", 0.0)
            elif clip["type"] == "midi":
                out["notes"] = [[n["pitch"], n["start"], n["length"], n["velocity"]]
                                for n in children.get(("note", clip["id"]), [])]
            else:
                raise ProjectError(f"{clip['id']}: unknown clip type {clip['type']!r}")
            clips.append(out)
        muted = track["id"] not in soloed if soloed else track.get("mute", False)
        tracks.append({"volume_db": track.get("volume_db", 0.0), "pan": track.get("pan", 0.0),
                       "mute": muted, "chain": chain, "clips": clips})
    return {"mode": "offline", "plugin": "bridge", "block": 512, "sum_64bit": True,
            "master_volume_db": head.get("master_volume_db", 0.0),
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


def _run_engine(job: dict, job_path: Path, timeout: float) -> dict:
    """Runs one engine job; returns the engine's report, or {"error": ...}."""
    job_path.parent.mkdir(parents=True, exist_ok=True)
    job_path.write_text(json.dumps({**job, "helper": str(HELPER)}))
    try:
        run = subprocess.run([str(ENGINE), str(job_path)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": f"engine timed out after {timeout} s"}
    report = next((json.loads(line) for line in run.stdout.splitlines() if line.startswith("{")), None)
    # Exit 0 or 1 with a report means the engine ran the job (1: it wrote no audio file, which
    # is the caller's check). Anything else is a crash, whatever was printed before it.
    if report is None or run.returncode not in (0, 1):
        return {"error": run.stderr.strip()[-600:] or f"engine exit {run.returncode}"}
    return report


def render_project(project: Project, directory: str | Path, out_wav: str | Path, seconds: Optional[float] = None,
                   timeout: float = 600, solo: Optional[str] = None) -> dict:
    """Renders `project` (its files and blobs live in `directory`) to `out_wav`."""
    out_wav = Path(out_wav)
    job = {**compile_job(project, directory, seconds, solo), "output": str(out_wav)}
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.unlink(missing_ok=True)                        # Tracktion's writer appends to an existing file
    report = _run_engine(job, out_wav.with_suffix(".job.json"), timeout)
    if "error" in report:
        return {"ok": False, "error": report["error"]}
    # the engine's own report: a helper that failed mid-render plays silence, it does not exit
    failed = sum(b.get("errors", 0) + b.get("state_errors", 0) for b in report.get("bridged", []))
    if failed:
        return {"ok": False, "error": f"{failed} plugin host errors during the render"}
    if out_wav.exists():
        audio, sr = sf.read(out_wav, dtype="float64", always_2d=True)
    else:
        # Tracktion writes no file when the whole render is silent: that is a result, not a failure
        sr = job["sample_rate"]
        audio = np.zeros((int(job["seconds"] * sr), 2))
    return {"ok": True, "output": str(out_wav) if out_wav.exists() else None, "silent": not out_wav.exists(),
            "sample_rate": sr, "tracks": len(job["project_tracks"]), "analysis": analyze(audio, sr)}


def render_stems(project: Project, directory: str | Path, out_dir: str | Path, seconds: Optional[float] = None,
                 timeout: float = 600) -> dict:
    """Each unmuted track rendered alone (in parallel): {track id: {"name", "output", "analysis"} or {"error"}}."""
    from concurrent.futures import ThreadPoolExecutor
    tracks = [t for t in project.query("track") if not t.get("mute", False)]
    length = seconds if seconds is not None else compile_job(project, directory)["seconds"]   # same length as the mix
    with ThreadPoolExecutor(max_workers=4) as pool:
        runs = list(pool.map(lambda t: render_project(project, directory, Path(out_dir) / f"stem_{t['id']}.wav",
                                                      length, timeout, solo=t["id"]), tracks))
    return {t["id"]: {"name": t["name"], **({"output": r["output"], "analysis": r["analysis"]} if r["ok"]
                                            else {"error": r["error"]})} for t, r in zip(tracks, runs)}


def render(directory: str | Path, out_wav: str | Path, seconds: Optional[float] = None, timeout: float = 600) -> dict:
    """Renders the project in `directory` to `out_wav`; returns {"ok", "analysis", ...}."""
    return render_project(Project.load(directory), directory, out_wav, seconds, timeout)


def plugin_parameters(plugin: dict, work: str | Path, timeout: float = 120) -> list:
    """The parameters a plugin reports ([{"id", "title", "units", "value", "default", "steps"}]),
    asked of a fresh instance in a plugin host helper. Raises ProjectError when it cannot load."""
    slot = {k: v for k, v in plugin.items() if k in PLUGIN_FIELDS}
    work = Path(work)
    report = _run_engine({"mode": "offline", "plugin": "bridge", "block": 512, "sample_rate": 48000, "tracks": 1,
                          "seconds": 0.1, "chain": [slot], "list_params": True, "output": str(work / "params.wav")},
                         work / "params.job.json", timeout)
    if "params" not in report:
        raise ProjectError(f"could not load {plugin.get('bundle')}: {report.get('error', 'no parameters reported')}")
    return report["params"]


if __name__ == "__main__":
    result = render(sys.argv[1], sys.argv[2])
    print(json.dumps(result, indent=1))
    raise SystemExit(0 if result["ok"] else 1)
