"""
render.py — render a native project through the engine and return its analysis.

    python daw_project/render.py <project dir> <out.wav>

`compile_job` turns the project document into one engine job (pure, no I/O beyond checking
blobs). `render` runs it offline through Tracktion (the patched engine) with every track's
device chain hosted out of process by plughost, then measures the result, so a render call
answers with numbers (plan section 9, requirements 6 and 7): integrated LUFS, true peak,
and the repo's 7-band spectrum.

The engine is `daw_engine` (daw_engine/, build steps in its CMakeLists.txt). `EngineSession`
keeps one alive for real-time playback. A device's `state` blob is its native preset
(.vstpreset / .aupreset bytes).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))

from project import NATIVE_KINDS, Project, ProjectError, blob_path, get_blob  # noqa: E402

ENGINE = ROOT / "build/daw_engine/daw_engine_artefacts/Release/daw_engine"      # daw_engine/CMakeLists.txt
REPLY = "@@ "         # the engine's answers on stdout start with this (it also logs there)
HELPER = Path(os.environ.get("PLUGHOST_HELPER") or ROOT / "build/host_rs/PlughostHelper.app/Contents/MacOS/plughost-helper")
PLUGIN_FIELDS = ("format", "bundle", "class_name", "au")

BUS_MAKEUP_DB = 20.0 * math.log10(math.sqrt(2.0))      # undoes the -3 dB pan law at centre
SILENT_DB = -100.0    # as low as a fader goes in automation
LOUDEST_DB = 24.0     # and as high
LATEST_BEAT = 1.0e7   # automation times are held inside this
MAX_CURVE_POINTS = 20000
TAIL_S = 2.0          # rendered past the last clip, for reverb and delay tails


def playable(device: dict) -> bool:
    """Whether the engine hosts this device: switched on, and a plugin it can load. Imported
    sets also hold placeholders for devices it cannot (Live's own, plugins not installed)."""
    plugin = device["plugin"]
    return device.get("enabled", True) and ("bundle" in plugin or "au" in plugin or native(device))


def native(device: dict) -> bool:
    """Whether the device is one of the engine's own: {"format": "native", "kind": ...}, with
    params in real units ({"gain_db": -6}) instead of a plugin's 0..1 values."""
    return device["plugin"].get("format") == "native"


def _db_ramp(points: list) -> list:
    """Points in dB with enough added between them that straight lines in the engine's fader
    scale stay within about 0.01 dB of straight lines in dB (a step of 1 dB is off by 0.006)."""
    out = [list(points[0])]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        steps = 1 if t1 == t0 else max(1, math.ceil(abs(v1 - v0)))      # two points at one time are a step, not a ramp
        out += [[t0 + (t1 - t0) * i / steps, v0 + (v1 - v0) * i / steps] for i in range(1, steps + 1)]
    return out


def _chain(devices: list, directory: Path, automation=lambda device: {}, index: Optional[dict] = None) -> list:
    """Engine slots for a chain of device records (devices that cannot play are left out).
    `automation(device id)` gives a device's parameter curves; `index` gives each track's place
    in the job. A keyed device whose key track is not in the job (a stem) is left out: with no
    key it would act on its own signal, which it never does in the song."""
    chain = []
    for device in devices:
        key = device.get("sidechain")
        if not playable(device) or (key and key not in (index or {})):
            continue
        if native(device):
            if device["plugin"].get("kind") not in NATIVE_KINDS:
                raise ProjectError(f"{device['id']}: no built-in device called {device['plugin'].get('kind')!r} (have {NATIVE_KINDS})")
            if device.get("state") or automation(device["id"]):
                raise ProjectError(f"{device['id']}: built-in devices take params only (no preset file or automation yet)")
            params = device.get("params", {})
            if device["plugin"]["kind"] == "sampler":                       # its audio file, like a clip's, is relative to the project
                file = Path(str(params.get("file", "")))
                file = file if file.is_absolute() else directory / file
                if not file.is_file():                                      # an imported set may point at audio that is gone
                    continue
                params = {**params, "file": str(file)}
            chain.append({"native": device["plugin"]["kind"], "params": params,
                          **({"sidechain": index[key]} if key else {})})
            continue
        slot = {k: v for k, v in device["plugin"].items() if k in PLUGIN_FIELDS}
        if device.get("state"):
            get_blob(directory, device["state"])                            # exists and is intact
            slot["preset"] = str(blob_path(directory, device["state"]))
        if device.get("params"):
            slot["params"] = device["params"]                               # {title or "#id": 0..1}
        if curves := automation(device["id"]):
            slot["automation"] = curves                                     # {title or "#id": [[beat, 0..1]]}
        chain.append(slot)
    return chain


def mix_seconds(project: Project) -> float:
    """How long a render of the whole song is: to the end of the last clip (muted or not), plus the tail."""
    end_beats = max((c["start"] + c["length"] for c in project.query("clip")), default=0.0)
    return end_beats * 60.0 / project.get("project")["tempo"] + TAIL_S


def _plugin_failures(report: dict) -> int:
    """Errors the plugin host helpers reported: a helper that fails mid-render plays silence, it does not exit."""
    return sum(b.get("errors", 0) + b.get("state_errors", 0) for b in report.get("bridged", []))


def compile_job(project: Project, directory: str | Path, seconds: Optional[float] = None,
                solo: Optional[str] = None, prefader: bool = False, keys: bool = False, start: float = 0.0) -> dict:
    """The engine job for a project. Times stay in beats; the engine applies the tempo.
    `solo`: a track id; the job holds that track alone (a group: with everything inside it),
    outside its group and without sends or the master chain (stem renders; pass `seconds` so
    every stem is as long as the mix).
    `prefader` (with `solo`): the track's own fader, pan and the master volume are left out too,
    so the audio can be put back on the track as a clip (freeze).
    `keys` (with `solo`): the tracks that key its devices come along, as they are in the song, so
    those devices act as they do there. They sound in the render; `stem_tracks` in the job lists
    the places of the solo track and what is inside it, the rest being those key tracks.
    `start`: where in the song the render begins, in seconds (`seconds` is then its length)."""
    directory = Path(directory)
    head = project.get("project")
    # one pass over the document (already in file order), grouped by what each record belongs to
    children: dict = {}
    for record in project.query():
        owner = record.get({"note": "clip", "point": "target"}.get(record["kind"], "track"))
        children.setdefault((record["kind"], owner), []).append(record)

    def curves(owner: str, in_db: tuple = ()) -> dict:
        """The automation of one record: {param: [[beat, value], ...]} in time order."""
        found: dict = {}
        for point in children.get(("point", owner), []):                # already ordered by param, then time
            # every value is brought into its parameter's range here, before anything reaches the engine
            low, high = (SILENT_DB, LOUDEST_DB) if point["param"] in in_db else (-1.0, 1.0) if point["param"] == "pan" else (0.0, 1.0)
            found.setdefault(point["param"], []).append([float(max(0.0, min(point["time"], LATEST_BEAT))),
                                                         float(max(low, min(point["value"], high)))])
        if any(len(points) > MAX_CURVE_POINTS for points in found.values()):
            raise ProjectError(f"{owner}: more than {MAX_CURVE_POINTS} automation points on one parameter")
        return {param: _db_ramp(points) if param in in_db else points for param, points in found.items()}
    all_tracks = children.get(("track", None), [])
    by_id = {t["id"]: t for t in all_tracks}

    def ancestors(track: dict) -> list:
        up, found = track.get("parent"), []
        while up in by_id and by_id[up].get("type") == "group" and up not in found:
            found.append(up)
            up = by_id[up].get("parent")
        return found

    # With any track soloed, what still plays: the soloed tracks, the groups they sit in,
    # everything inside a soloed group, and the returns (so soloed tracks keep their sends).
    # A muted return stays muted either way.
    soloed = {t["id"] for t in all_tracks if t.get("solo", False)}
    kept_groups = {g for t in all_tracks if t["id"] in soloed for g in ancestors(t)}

    def muted(track: dict) -> bool:
        if solo is not None:                               # a stem plays whether or not its track is muted
            return track["id"] != solo and track.get("mute", False)
        if not soloed or track.get("type") == "return":
            return track.get("mute", False)
        return not (track["id"] in soloed or track["id"] in kept_groups or soloed.intersection(ancestors(track)))

    # The engine builds tracks in this order and needs every group before the tracks inside it,
    # wherever `order` put them.
    inside: dict = {}
    for track in all_tracks:
        inside.setdefault(next(iter(ancestors(track)), None), []).append(track)

    def group_first(parent=None):
        for track in inside.get(parent, []):
            yield track
            yield from group_first(track["id"])

    stem = {solo} | {t["id"] for t in all_tracks if solo in ancestors(t)} if solo is not None else set()
    key_tracks: set = set()
    reach = stem if keys else set()
    while reach:                                           # the keys, and the keys of those (a key is never a group)
        found = {d.get("sidechain") for t in reach for d in children.get(("device", t), []) if playable(d)} & set(by_id)
        reach = found - stem - key_tracks
        key_tracks |= reach
    emitted = [t for t in group_first() if solo is None or t["id"] in stem | key_tracks]
    # Pan law (plan section 3): "-3" is the spec's -3 dB at centre; "0+3" is Live's, 0 dB at centre
    # and +3 dB hard-panned, which is the same curve with every track given the bus make-up.
    centre_unity, missing = head.get("pan_law", "-3") == "0+3", 0
    index = {t["id"]: i for i, t in enumerate(emitted)}
    tracks = []
    for track in emitted:
        clips = []
        for clip in children.get(("clip", track["id"]), []):
            if clip.get("mute", False):
                continue
            out = {"type": clip["type"], "start": clip["start"], "length": clip["length"]}
            if clip["type"] == "audio":
                file = Path(clip.get("file", ""))
                file = file if file.is_absolute() else directory / file
                if not file.is_file():                     # an imported set may point at audio that is gone
                    missing += 1
                    continue
                out["file"] = str(file)
                out["offset"] = clip.get("offset", 0.0)
                out["gain_db"] = clip.get("gain_db", 0.0)
                out.update({k: clip[k] for k in ("source_bpm", "pitch") if clip.get(k)})   # stretch, transpose
            elif clip["type"] == "midi":
                out["notes"] = [[n["pitch"], n["start"], n["length"], n["velocity"]]
                                for n in children.get(("note", clip["id"]), [])]
            else:
                raise ProjectError(f"{clip['id']}: unknown clip type {clip['type']!r}")
            clips.append(out)
        parents, kind = ancestors(track), track.get("type", "audio")
        prefader_here = prefader and track["id"] == solo
        tracks.append({"kind": kind, "mute": muted(track),
                       # a bus carries signal that is already panned, so it gets the pan law's
                       # centre loss back and is transparent at unity
                       "makeup_db": BUS_MAKEUP_DB if (kind != "audio" or centre_unity) and not prefader_here else 0.0,
                       "volume_db": 0.0 if prefader_here else track.get("volume_db", 0.0),
                       "pan": 0.0 if prefader_here else track.get("pan", 0.0), "prefader": prefader_here,
                       "parent": index[parents[0]] if parents and parents[0] in index else -1,
                       # fader and pan automation, unless the fader is left out (freeze)
                       "automation": {} if prefader_here else curves(track["id"], in_db=("volume_db",)),
                       "sends": [{"to": index[send["to"]], "level_db": send["level_db"],
                                  **({"automation": ramp} if (ramp := curves(send["id"], in_db=("level_db",)).get("level_db")) else {})}
                                 for send in children.get(("send", track["id"]), [])
                                 if solo is None and by_id[send["to"]].get("type") == "return"],
                       "chain": _chain(children.get(("device", track["id"]), []), directory, curves, index), "clips": clips})
    return {"block": 512, "sum_64bit": True,
            "master_volume_db": 0.0 if prefader else head.get("master_volume_db", 0.0),
            "master_volume_automation": [] if prefader else curves("project", in_db=("master_volume_db",)).get("master_volume_db", []),
            "master_chain": [] if solo is not None else _chain(children.get(("device", "project"), []), directory, curves, index),
            "sample_rate": head.get("sample_rate", 48000), "tempo": head["tempo"],
            "seconds": seconds if seconds is not None else mix_seconds(project), "start": max(0.0, float(start)),
            **({"stem_tracks": [index[t] for t in sorted(stem, key=index.get)]} if solo is not None else {}),
            "missing_audio_clips": missing, "track_ids": [t["id"] for t in emitted], "project_tracks": tracks}


def analyze(audio, sr: int) -> dict:
    """What a render call returns about its audio."""
    from harness import bands, loudness
    report = loudness.analyze(audio, sr)
    report["band_energy_fractions"] = dict(zip(bands.band_names(),
                                               (round(float(e), 4) for e in bands.band_energies(audio, sr))))
    report["seconds"] = round(len(audio) / sr, 3)
    return report


def _run_engine(mode: str, job: dict, job_path: Path, timeout: float) -> dict:
    """Runs one engine job ("render" or "params"); returns the engine's report, or {"error": ...}."""
    job_path.parent.mkdir(parents=True, exist_ok=True)
    job_path.write_text(json.dumps({**job, "helper": str(HELPER)}))
    try:
        run = subprocess.run([str(ENGINE), mode, str(job_path)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": f"engine timed out after {timeout} s"}
    report = next((json.loads(line[len(REPLY):]) for line in run.stdout.splitlines() if line.startswith(REPLY)), None)
    if report is None or run.returncode != 0:              # a crash, whatever was printed before it
        return {"error": run.stderr.strip()[-600:] or f"engine exit {run.returncode}"}
    return report


_PROBED: dict = {}             # (plugin, state, asked whether it swallows) -> it cannot be used
FAILED_CHAIN = re.compile(r"^(master|track (\d+)): devices failed to load", re.M)


def unloadable(project: Project, directory: str | Path, owner: str, timeout: float = 120, swallows: bool = False) -> list:
    """The hosted plugins on a track (or the master: "project") that the plugin host cannot
    load with their state, each tried alone on a track of its own: their device ids. With
    `swallows`, also the ones that turn a steady tone into silence (for effects only: an
    instrument ignores the audio it is given)."""
    directory, found = Path(directory), []
    rate = project.get("project").get("sample_rate", 48000)
    mine = uuid.uuid4().hex[:8]                              # several renders may be probing at once
    tone = directory / "renders" / f"probe_tone_{mine}.wav"
    tone.parent.mkdir(parents=True, exist_ok=True)
    sf.write(tone, 0.25 * np.sin(2 * np.pi * 220.0 * np.arange(rate) / rate), rate, subtype="FLOAT")
    for device in project.query("device", track=owner):
        if not playable(device) or native(device):
            continue
        known = (json.dumps(device["plugin"], sort_keys=True), device.get("state"), swallows)
        if known in _PROBED:                                # a plugin is asked once per process, not once per render
            found += [device["id"]] * _PROBED[known]
            continue
        before = len(found)
        alone = Project.new(tempo=120, sample_rate=rate)
        with alone.transaction("render", "one device"):
            track = alone.add("track", name="probe")
            alone.add("clip", track=track, start=0.0, length=2.0, type="audio", file=str(tone))
            alone.add("device", track=track, **{k: device[k] for k in ("plugin", "params", "state") if k in device})
        out = directory / "renders" / f"probe_{device['id']}_{mine}.wav"
        job = {**compile_job(alone, directory, 1.0), "output": str(out)}
        report = _run_engine("render", job, out.with_suffix(".job.json"), timeout)
        if "error" in report or _plugin_failures(report):
            found.append(device["id"])
        elif swallows and not (out.exists() and float(np.max(np.abs(sf.read(out, always_2d=True)[0]))) > 1e-6):
            found.append(device["id"])
        for left in (out, out.with_suffix(".job.json")):
            left.unlink(missing_ok=True)
        _PROBED[known] = len(found) > before
    tone.unlink(missing_ok=True)
    return found


def _without(project: Project, devices: list) -> Project:
    """A copy of the project with these devices switched off."""
    copy = Project.loads(project.dumps())
    with copy.transaction("render", "left out"):
        for device in devices:
            copy.set(device, enabled=False)
    return copy


def render_project(project: Project, directory: str | Path, out_wav: str | Path, seconds: Optional[float] = None,
                   timeout: float = 600, solo: Optional[str] = None, start: float = 0.0, tolerate: bool = False) -> dict:
    """Renders `project` (its files and blobs live in `directory`) to `out_wav`: `seconds` of it
    from `start` seconds into the song. `tolerate`: when a chain's plugins fail to load, the ones
    that cannot be loaded are found, left out and named under "left_out", and the render is
    made without them (a mix with one plugin missing says more than no mix). The same when the
    whole mix comes out silent because a plugin on the master swallows it."""
    out_wav = Path(out_wav)
    if seconds is None and start:
        seconds = max(0.1, mix_seconds(project) - start)   # to the song's end, not a whole song's length past `start`
    job = {**compile_job(project, directory, seconds, solo, start=start), "output": str(out_wav)}
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.unlink(missing_ok=True)                        # Tracktion's writer appends to an existing file
    report = _run_engine("render", job, out_wav.with_suffix(".job.json"), timeout)

    def again(culprits: list) -> dict:                     # another chain may fail too, hence the call to itself
        result = render_project(_without(project, culprits), directory, out_wav, seconds, timeout, solo, start, tolerate=True)
        return {**result, "left_out": culprits + result.get("left_out", [])} if result["ok"] else result
    failed = FAILED_CHAIN.search(report.get("error", "")) if tolerate else None
    if failed:
        owner = "project" if failed.group(1) == "master" else job["track_ids"][int(failed.group(2))]
        if culprits := unloadable(project, directory, owner):
            return again(culprits)
    if "error" in report:
        return {"ok": False, "error": report["error"]}
    if _plugin_failures(report):
        return {"ok": False, "error": f"{_plugin_failures(report)} plugin host errors during the render"}
    if report.get("wrote_audio") and out_wav.exists():
        audio, sr = sf.read(out_wav, dtype="float64", always_2d=True)
    else:
        # Tracktion writes no file when the whole render is silent: that is a result, not a failure
        sr = job["sample_rate"]
        audio = np.zeros((int(job["seconds"] * sr), 2))
    if tolerate and job["master_chain"] and not np.any(audio):
        if culprits := unloadable(project, directory, "project", swallows=True):
            return again(culprits)
    return {"ok": True, "output": str(out_wav) if out_wav.exists() else None, "silent": not out_wav.exists(),
            "missing_audio_clips": job["missing_audio_clips"],
            "sample_rate": sr, "tracks": len(job["project_tracks"]), "analysis": analyze(audio, sr)}


def _store_audio(directory: Path, audio, sr: int, stem: str) -> str:
    """Writes audio into the project's audio/ folder, named by content; returns the path
    relative to the project (what a clip's `file` holds)."""
    data = np.ascontiguousarray(audio, dtype=np.float32)
    name = f"audio/{stem}_{hashlib.sha256(data.tobytes()).hexdigest()[:12]}.wav"
    (directory / "audio").mkdir(parents=True, exist_ok=True)
    if not (directory / name).exists():
        sf.write(directory / name, data, sr, subtype="FLOAT")
    return name


def freeze_audio(project: Project, directory: str | Path, track: str, timeout: float = 600) -> dict:
    """One track's clips through its devices, before its fader, pan and sends, as a file in the
    project: {"file" (relative), "seconds"}. Putting that file back on the track as a clip at
    beat 0 plays the same audio (freeze, flatten)."""
    directory = Path(directory)
    # `track` comes from a script and names a file below: it must be a real track that holds clips
    record = project.records.get(track, {})
    if record.get("kind") != "track" or record.get("type", "audio") != "audio":
        raise ProjectError(f"{track!r} is not a track with clips of its own")
    out = directory / "renders" / f"freeze_{track}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    job = compile_job(project, directory, mix_seconds(project), solo=track, prefader=True)
    report = _run_engine("render", {**job, "output": str(out)}, out.with_suffix(".job.json"), timeout)
    if "error" in report or _plugin_failures(report):
        raise ProjectError(f"could not render track {track}: {report.get('error', 'plugin host errors')}")
    if not out.exists():
        raise ProjectError(f"track {track} is silent: nothing to freeze")
    audio, sr = sf.read(out, dtype="float32", always_2d=True)
    return {"file": _store_audio(directory, audio, sr, f"freeze_{track}"), "seconds": len(audio) / sr}


def stem_audio(project: Project, directory: str | Path, track: str, out_wav: str | Path, seconds: Optional[float] = None,
               timeout: float = 600):
    """A track (or a group with what is inside it) before its own fader, as freeze renders it,
    but with the devices that are keyed from other tracks acting as they do in the song:
    (audio, sample rate). The key tracks have to play for that, so the job is rendered a second
    time with the stem's own tracks muted, and that is taken back out. Exact while the key
    tracks play the same every time (audio and samples do; a synth with free-running parts
    leaves a little of itself behind)."""
    directory, out_wav = Path(directory), Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    job = compile_job(project, directory, seconds, solo=track, prefader=True, keys=True)

    def run(job: dict, out: Path):
        out.unlink(missing_ok=True)
        report = _run_engine("render", {**job, "output": str(out)}, out.with_suffix(".job.json"), timeout)
        if "error" in report or _plugin_failures(report):
            raise ProjectError(f"could not render track {track}: {report.get('error', 'plugin host errors')}")
        if not out.exists():                               # all silence
            return np.zeros((int(job["seconds"] * job["sample_rate"]), 2), dtype="float32")
        return sf.read(out, dtype="float32", always_2d=True)[0]

    audio = run(job, out_wav)
    keyed = len(job["stem_tracks"]) < len(job["project_tracks"])           # key tracks came along: take them out
    if keyed:
        alone = {**job, "project_tracks": [{**t, "mute": t["mute"] or i in job["stem_tracks"]} for i, t in enumerate(job["project_tracks"])]}
        keys_wav = out_wav.with_name(out_wav.stem + "_keys.wav")
        keys = run(alone, keys_wav)
        for left in (keys_wav, keys_wav.with_suffix(".job.json")):
            left.unlink(missing_ok=True)
        n = min(len(audio), len(keys))
        audio = audio[:n] - keys[:n]
    if keyed or not out_wav.exists():                      # a silent stem is a file too
        sf.write(out_wav, audio, job["sample_rate"], subtype="FLOAT")
    return audio, job["sample_rate"]


def reverse_audio(directory: str | Path, file: str, offset_s: float, length_s: float) -> str:
    """The `length_s` seconds of an audio file from `offset_s`, reversed, as a new file in the
    project; returns its relative path."""
    directory = Path(directory)
    if not (math.isfinite(offset_s) and math.isfinite(length_s) and offset_s >= 0 and 0 < length_s < 24 * 3600):
        raise ProjectError(f"cannot reverse {length_s} s from {offset_s} s")
    source = Path(file) if Path(file).is_absolute() else directory / file
    try:
        info = sf.info(str(source))
    except RuntimeError as e:                              # libsndfile: missing, unreadable, not audio
        raise ProjectError(f"cannot read audio file {file!r}: {e}") from None
    audio, sr = sf.read(source, dtype="float32", always_2d=True, start=int(offset_s * info.samplerate),
                        frames=max(0, int(length_s * info.samplerate)))
    return _store_audio(directory, audio[::-1], sr, f"{source.stem}_reversed")


def render_stems(project: Project, directory: str | Path, out_dir: str | Path, seconds: Optional[float] = None,
                 timeout: float = 600) -> dict:
    """Each unmuted track that holds clips, rendered alone (in parallel): {track id: {"name",
    "output", "analysis"} or {"error"}}. A stem is the track through its own devices and fader
    only: no group processing, sends or master chain, so stems need not sum to the mix."""
    from concurrent.futures import ThreadPoolExecutor
    # stems are the tracks that hold clips: not groups, not returns
    tracks = [t for t in project.query("track") if not t.get("mute", False) and t.get("type", "audio") == "audio"]
    length = seconds if seconds is not None else mix_seconds(project)                        # same length as the mix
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
    report = _run_engine("params", {"plugin": slot}, Path(work) / "params.job.json", timeout)
    if "params" not in report:
        raise ProjectError(f"could not load {plugin.get('bundle')}: {report.get('error', 'no parameters reported')}")
    return report["params"]


class EngineSession:
    """A live engine process that plays a project in real time (daw_engine session).

        with EngineSession(device="none") as engine:      # "coreaudio": the default output device
            engine.load(project, directory)
            engine.play(beats=4.0); engine.position(); engine.stop()

    Every call answers {"beats", "seconds", "playing"}. `device="none"` plays into a virtual device
    paced to the clock: silent, for tests and for machines with no audio output."""

    def __init__(self, device: str = "coreaudio", sample_rate: int = 48000, block: int = 512,
                 work: Optional[str | Path] = None, timeout: float = 60.0):
        import queue
        import tempfile
        import threading
        self.timeout = timeout
        self.work = Path(work) if work else Path(tempfile.mkdtemp(prefix="daw_engine_"))
        self.work.mkdir(parents=True, exist_ok=True)
        job_path = self.work / "session.job.json"
        job_path.write_text(json.dumps({"helper": str(HELPER), "device": device, "sample_rate": sample_rate, "block": block}))
        self.log = open(self.work / "session.log", "w")
        self.process = subprocess.Popen([str(ENGINE), "session", str(job_path)], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=self.log, text=True)
        # The engine logs on stdout between its answers, so one thread reads every line and
        # keeps the answers; a command then waits on the queue with a single deadline.
        self.answers: queue.Queue = queue.Queue()

        def collect(stdout, answers):
            for line in stdout:
                if line.startswith(REPLY):
                    answers.put(line[len(REPLY):])
            answers.put(None)                              # the engine is gone

        threading.Thread(target=collect, args=(self.process.stdout, self.answers), daemon=True).start()
        try:
            self._read()                                   # the engine says when it is ready
        except ProjectError:
            self.close()
            raise

    def _read(self) -> dict:
        import queue
        try:
            answer = self.answers.get(timeout=self.timeout)
        except queue.Empty:
            answer = ""
        if not answer:
            how = "ended" if answer is None else f"did not answer in {self.timeout} s"
            self.close()
            raise ProjectError(f"the engine session {how}: {(self.work / 'session.log').read_text()[-400:].strip()}")
        return json.loads(answer)

    def _ask(self, command: dict) -> dict:
        try:
            self.process.stdin.write(json.dumps(command) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):                      # the pipe is closed: the engine is gone
            self.close()
            raise ProjectError("the engine session has ended") from None
        answer = self._read()
        if not answer.get("ok"):
            raise ProjectError(f"engine: {answer.get('error', 'the command failed')}")
        return {k: answer[k] for k in ("beats", "seconds", "playing") if k in answer}

    def load(self, project: Project, directory: str | Path) -> dict:
        """Makes `project` the playing song (stopped, at the start). Call again after edits."""
        return self._ask({"cmd": "load", "job": compile_job(project, directory)})

    def play(self, beats: Optional[float] = None) -> dict:
        return self._ask({"cmd": "play", **({} if beats is None else {"beats": float(beats)})})

    def stop(self) -> dict:
        return self._ask({"cmd": "stop"})

    def seek(self, beats: float) -> dict:
        return self._ask({"cmd": "seek", "beats": float(beats)})

    def position(self) -> dict:
        return self._ask({"cmd": "position"})

    def close(self) -> None:
        """Ends the engine (and with it its plugin helpers) and releases the pipes. Safe to repeat."""
        if self.process.poll() is None:
            try:
                self.process.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                self.process.stdin.flush()
                self.process.wait(timeout=10)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.process.kill()
                self.process.wait()
        for stream in (self.process.stdin, self.process.stdout, self.log):
            try:
                stream.close()
            except OSError:
                pass

    def __del__(self) -> None:
        if hasattr(self, "process"):
            self.close()

    def __enter__(self) -> "EngineSession":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


if __name__ == "__main__":
    result = render(sys.argv[1], sys.argv[2])
    print(json.dumps(result, indent=1))
    raise SystemExit(0 if result["ok"] else 1)
