"""
whole_set.py — how true the sandbox copy of a whole Live set is, track by track.

Live's side is a stem corpus recorded earlier from the set (harness/stem_ablation.py): for each
track and group, its output after its devices and before its fader, once as the set has it
("baseline") and once with its effects switched off ("all off"), plus the master. The sandbox's
side is the same set imported (daw_project/als_import.py) and each of those rendered the same
way (render.stem_audio). Each pair is lined up and compared in loudness, in seven bands and in
the shape of its level over time.

    python daw_bench/device_match/whole_set.py <set.als> <corpus dir> [--out DIR] [--limit N]

"All off" says how true the sources are (audio clips, samples, hosted instruments); "baseline"
adds the devices. Results (which name the set's tracks) go to DIR, sandbox_sessions/whole_set by
default, which git ignores; what is printed holds counts only.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
sys.path.insert(0, str(HERE.parent.parent / "daw_project"))

import als_import  # noqa: E402
import render as rd  # noqa: E402
from harness import bands, loudness  # noqa: E402
from project import Project, ProjectError  # noqa: E402

FRAME_S = 0.02                    # the level over time is read in steps of this
QUIET_DB = -50.0                  # a band this far under the loudest one is not compared
SILENT = 1e-4                     # a stem that never rises above this is silent
SAME_AUDIO = 0.5                  # level-over-time likeness under this: the two are not the same passage, and are not scored


def band_levels_db(audio: np.ndarray, rate: int) -> np.ndarray:
    """The level of each of the seven bands (dB re full scale, mean of the channels)."""
    audio = audio if audio.ndim == 2 else audio[:, None]
    spectrum = np.mean(np.abs(np.fft.rfft(audio, axis=0)) ** 2, axis=1) * 2 / len(audio) ** 2
    hz = np.fft.rfftfreq(len(audio), 1 / rate)
    return np.array([10 * np.log10(np.sum(spectrum[(hz >= low) & (hz < high)]) + 1e-30) for low, high in bands.band_edges()])


def level_frames_db(audio: np.ndarray, rate: int) -> np.ndarray:
    """The level over time: RMS of each FRAME_S of the mean of the channels, in dB (floor -90)."""
    mono = audio.mean(axis=1) if audio.ndim == 2 else audio
    step = int(FRAME_S * rate)
    frames = mono[:len(mono) // step * step].reshape(-1, step)
    return 20 * np.log10(np.sqrt(np.mean(frames ** 2, axis=1)) + 10 ** (-90 / 20))


def shifted(audio: np.ndarray, start: int, length: int) -> np.ndarray:
    """`length` frames of `audio` from `start`, which may lie before its beginning or run past its end (silence there)."""
    out = np.zeros((length,) + audio.shape[1:], dtype=audio.dtype)
    a, b = max(start, 0), min(start + length, len(audio))
    if b > a:
        out[a - start:b - start] = audio[a:b]
    return out


def offset_frames(live_db: np.ndarray, ours_db: np.ndarray, low: int, high: int) -> tuple:
    """Where in our render (frames; negative: before it begins) Live's recording starts, searched
    from `low` to `high`: (frames, correlation there). Both are levels over time."""
    best = (low, -1.0)
    if np.std(live_db) < 1e-6:
        return best
    for at in range(low, high + 1):
        ours = shifted(ours_db, at, len(live_db))
        ours[ours == 0.0] = ours_db.min()                  # outside our render: its quietest level
        if np.std(ours) < 1e-6:
            continue
        best = max(best, (at, float(np.corrcoef(live_db, ours)[0, 1])), key=lambda b: b[1])
    return best


def compare(live: np.ndarray, ours: np.ndarray, rate: int) -> dict:
    """Two recordings of the same thing, already lined up: the difference (ours - Live) in
    loudness (LU), in each band that matters (dB), and how alike their level over time is."""
    n = min(len(live), len(ours))
    live, ours = live[:n], np.clip(ours[:n], -1.0, 1.0)     # Live's stems are 24-bit files, which stop at full scale
    quiet = (float(np.max(np.abs(live))) < SILENT, float(np.max(np.abs(ours))) < SILENT)
    if any(quiet):
        return {"silent": {"live": quiet[0], "ours": quiet[1]}}
    a, b = band_levels_db(live, rate), band_levels_db(ours, rate)
    heard = a > a.max() + QUIET_DB
    la, lb = level_frames_db(live, rate), level_frames_db(ours, rate)
    return {"lufs": round(loudness.integrated_lufs(ours, rate) - loudness.integrated_lufs(live, rate), 2),
            "bands": {name: round(float(b[i] - a[i]), 2) for i, name in enumerate(bands.band_names()) if heard[i]},
            "shape": round(float(np.corrcoef(la, lb)[0, 1]), 3) if np.std(la) > 1e-6 and np.std(lb) > 1e-6 else None}


def worst_band(result: dict) -> float:
    return max((abs(v) for v in result.get("bands", {}).values()), default=float("nan"))


# ---- the corpus and the imported set -------------------------------------------------------
def corpus_stems(corpus: Path) -> dict:
    """{(kind, ref): {"name", "baseline": wav, "all_off": wav or None, "flags": [device on?] or None}}."""
    found = {}
    for node in json.loads((corpus / "manifest.json").read_text())["nodes"]:
        first = sorted(corpus.glob(f"{node['kind']}_{node['ref']}_*__rung00_*.wav"))
        off = sorted(corpus.glob(f"{node['kind']}_{node['ref']}_*__rung01_all_off.wav"))
        if not first:
            continue
        flags = None
        if off and off[0].with_suffix(".json").exists():
            flags = [bool(d.get("enabled", True)) for d in json.loads(off[0].with_suffix(".json").read_text()).get("devices", [])]
        found[(node["kind"], node["ref"])] = {"name": node["name"], "baseline": first[0], "all_off": off[0] if off else None, "flags": flags}
    return found


def makes_sound(device: dict) -> bool:
    """Whether a device on a track of notes can be its instrument: the engine's sampler, or a hosted plugin."""
    return rd.playable(device) and (device["plugin"].get("kind") == "sampler" or not rd.native(device))


def effects_off(directory: Path, track: str, flags: list | None) -> tuple:
    """A copy of the project with the track's effects switched off as the corpus had them:
    by the corpus's own list of what stayed on where it matches the track's chain, else every
    device after the first one that makes sound. Returns (project, "by corpus" or "by rule")."""
    p = Project.load(directory)
    devices = p.query("device", track=track)
    how = "by corpus" if flags is not None and len(flags) == len(devices) else "by rule"
    if how == "by rule":
        source = next((i for i, d in enumerate(devices) if makes_sound(d) and p.query("clip", track=track, type="midi")), -1)
        flags = [i <= source for i in range(len(devices))]
    with p.transaction("whole_set", "effects off"):
        for device, on in zip(devices, flags):
            if not on and device.get("enabled", True):
                p.set(device["id"], enabled=False)
    return p, how


def describe(p: Project, track: str) -> dict:
    """What a track is made of, for grouping the results: its source and the devices that do not play."""
    devices = p.query("device", track=track)
    if p.get(track).get("type", "audio") == "group":
        source = "group"
    elif p.query("clip", track=track, type="midi"):
        first = next((d for d in devices if makes_sound(d)), None)
        source = "no instrument that plays" if first is None else first["plugin"].get("kind") or first["plugin"].get("class_name", "plugin")
    else:
        source = "audio clips" if p.query("clip", track=track) else "no clips"
    return {"source": source, "missing": sorted(d["plugin"].get("name") or "?" for d in devices if not rd.playable(d) and d.get("was_enabled", True)),
            "stand_ins": sorted(d["plugin"]["kind"] for d in devices if rd.native(d) and d.get("enabled", True))}


def run(als: Path, corpus: Path, out: Path, limit: int | None = None, workers: int = 4) -> dict:
    song = out / "song"
    if not (song / "project.jsonl").exists():
        als_import.import_als(als, song)
    p = Project.load(song)
    manifest = json.loads((corpus / "manifest.json").read_text())
    tempo, per_bar = p.get("project")["tempo"], 4
    length_s = (manifest["bars"] + 1) * per_bar * 60 / tempo
    # a recording starts a little before the place it was started from (Live counts in), and the corpus's
    # start bar may count from 0 or 1, or the pass may have run from the top: search all of those
    starts = [0.0] + [bar * per_bar * 60 / tempo for bar in (manifest["start_bar"] - 1, manifest["start_bar"])]
    seconds = max(starts) + length_s + 4.0
    by_name = collections.defaultdict(list)
    for t in p.query("track"):
        by_name[(t["name"], "group" if t.get("type", "audio") == "group" else "regular")].append(t["id"])
    jobs = []
    for (kind, ref), stem in corpus_stems(corpus).items():
        tracks = by_name.get((stem["name"], kind), [])
        if kind in ("regular", "group") and len(tracks) == 1:
            jobs.append({"node": f"{kind} {ref}", "name": stem["name"], "track": tracks[0], **stem})
    jobs = jobs[:limit]
    print(f"{len(jobs)} tracks and groups of the corpus are in the set under one name; rendering {seconds:.0f} s of each", flush=True)

    def render(job: dict) -> dict:
        row = {"node": job["node"], "name": job["name"], **describe(p, job["track"])}
        try:
            row["ours_baseline"] = str(out / "stems" / f"{job['track']}_baseline.wav")
            rd.stem_audio(p, song, job["track"], row["ours_baseline"], seconds)
            if job["all_off"] is not None:
                forked, row["off_how"] = effects_off(song, job["track"], job["flags"])
                row["ours_all_off"] = str(out / "stems" / f"{job['track']}_all_off.wav")
                rd.stem_audio(forked, song, job["track"], row["ours_all_off"], seconds)
        except ProjectError as e:
            row["error"] = str(e)[:300]
        print(f"  rendered {job['node']}" + (" (failed)" if "error" in row else ""), flush=True)
        return {**row, "live_baseline": str(job["baseline"]), "live_all_off": str(job["all_off"]) if job["all_off"] else None}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(render, jobs))

    # where Live's recordings start in our renders: one place for the whole corpus, found on every stem that has a shape
    loaded, guesses = {}, []
    for row in rows:
        for which in ("baseline", "all_off"):
            if row.get(f"ours_{which}") and row.get(f"live_{which}"):
                live, rate = sf.read(row[f"live_{which}"], dtype="float32", always_2d=True)
                ours, ours_rate = sf.read(row[f"ours_{which}"], dtype="float32", always_2d=True)
                if rate != ours_rate:
                    row["error"] = f"Live's stem is at {rate} Hz, ours at {ours_rate}"
                    continue
                loaded[(row["node"], which)] = (live, ours, rate)
                if max(np.max(np.abs(live)), np.max(np.abs(ours))) > SILENT:
                    at, r = offset_frames(level_frames_db(live, rate), level_frames_db(ours, rate),
                                          int((min(starts) - 1.0) / FRAME_S), int((max(starts) + 1.0) / FRAME_S))
                    if r > 0.6:
                        guesses.append(at)
    start = int(np.median(guesses)) if guesses else 0
    print(f"Live's recordings start {start * FRAME_S:.2f} s into the song ({len(guesses)} stems agree to within "
          f"{(np.percentile(guesses, 90) - np.percentile(guesses, 10)) * FRAME_S if guesses else 0:.2f} s)", flush=True)
    for row in rows:
        for which in ("baseline", "all_off"):
            if (row["node"], which) in loaded:
                live, ours, rate = loaded[(row["node"], which)]
                row[which] = compare(live, shifted(ours, int(round(start * FRAME_S * rate)), len(live)), rate)
    out.mkdir(parents=True, exist_ok=True)
    (out / "whole_set.json").write_text(json.dumps({"start_s": start * FRAME_S, "rows": rows}, indent=1))
    return {"start_s": start * FRAME_S, "rows": rows}


# ---- the summary: counts only ------------------------------------------------------------
def summary(rows: list) -> list:
    lines = []

    def same(result):
        return result["shape"] is None or result["shape"] >= SAME_AUDIO

    def scored(which, keep=lambda r: True):
        return [r[which] for r in rows if which in r and "lufs" in r[which] and same(r[which]) and keep(r)]

    def line(label, results):
        if not results:
            return f"| {label} | 0 | | | | |"
        lufs, band, shape = [abs(r["lufs"]) for r in results], [worst_band(r) for r in results], [r["shape"] for r in results if r["shape"] is not None]
        return (f"| {label} | {len(results)} | {np.median(lufs):.1f} | {sum(x <= 1.0 for x in lufs)} / {sum(x <= 3.0 for x in lufs)} | "
                f"{np.median(band):.1f} | {np.median(shape):.2f} |")

    head = ["| | Stems | Loudness off by (median, LU) | Within 1 LU / 3 LU | Worst band off by (median, dB) | Level-over-time likeness (median) |", "|---|---|---|---|---|---|"]
    lines += ["### Sources alone (effects off), by what makes the sound", ""] + head
    for source in sorted({r["source"] for r in rows}):
        lines.append(line(source, scored("all_off", lambda r: r["source"] == source)))
    lines += ["", "### Whole chains (as the set has them)", ""] + head
    lines.append(line("every device on the track plays", scored("baseline", lambda r: not r["missing"])))
    lines.append(line("a device that was on does not play yet", scored("baseline", lambda r: r["missing"])))
    lines += ["", "### Tracks whose only missing device is one kind (whole chain)", ""] + head
    alone = collections.defaultdict(list)
    for r in rows:
        if "baseline" in r and "lufs" in r["baseline"] and same(r["baseline"]) and len(set(r["missing"])) == 1:
            alone[r["missing"][0]].append(r["baseline"])
    lines += [line(name, results) for name, results in sorted(alone.items(), key=lambda kv: -len(kv[1]))]
    silent = collections.Counter((which, "Live silent" if r[which]["silent"]["live"] else "", "ours silent" if r[which]["silent"]["ours"] else "")
                                 for r in rows for which in ("baseline", "all_off") if which in r and "silent" in r[which])
    other = collections.Counter(which for r in rows for which in ("baseline", "all_off")
                                if which in r and "lufs" in r[which] and not same(r[which]))
    lines += ["", f"Not compared: {sum('error' in r for r in rows)} failed to render; silent on one side or both: "
              + (", ".join(f"{n} {' / '.join(x for x in k[1:] if x)} ({k[0]})" for k, n in sorted(silent.items())) or "none")
              + "; the two do not hold the same passage (sound at different moments): "
              + (", ".join(f"{n} ({which})" for which, n in sorted(other.items())) or "none")]
    return lines


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("als", type=Path)
    ap.add_argument("corpus", type=Path)
    ap.add_argument("--out", type=Path, default=HERE.parent.parent / "sandbox_sessions" / "whole_set")
    ap.add_argument("--limit", type=int, default=None, help="only the first N tracks (a quick look)")
    ap.add_argument("--again", action="store_true", help="summarise the last run without rendering")
    args = ap.parse_args(argv)
    out = args.out.resolve()
    result = json.loads((out / "whole_set.json").read_text()) if args.again else run(args.als, args.corpus, out, args.limit)
    lines = summary(result["rows"])
    (out / "whole_set.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
