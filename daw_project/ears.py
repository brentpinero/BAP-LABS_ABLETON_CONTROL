"""ears.py: the Max for Live analysis devices, rebuilt to listen to the sandbox.

In Live the Mix Analysis devices report each track's bands, level and stereo image while the
song plays. The sandbox can render any track over any bars without anyone pressing play, so
the same analysis runs here on rendered stems, per track and per bar, with the harness's own
code: harness/bands.py (the band scheme), mix_analysis_bridge.TrackState (one node's state),
perception_roles.py (which mix role a track fills) and masking.py (who clashes with whom).

    Stems      a section's tracks rendered alone, each kept under a fingerprint of that track
               (its clips, notes, devices and the tracks that key them), so an edit re-renders
               one track and a section visited before costs nothing
    listen()   stems -> per-track states for the section and for each bar, and each track's role
    section_card()  what plays there, by role: who, in which bars, how loud, where it is crowded
    part_card()     a candidate heard against that: its role, whom it sits on top of, its level
                    against them, which tracks it clashes with and in which band

Cards are facts for the LLM and inputs to gates.py. They judge nothing.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "harness"))
import bands as _bands  # noqa: E402
import masking as mk  # noqa: E402
import perception_roles as pr  # noqa: E402
from mix_analysis_bridge import TrackState  # noqa: E402
from perception_config import cfg  # noqa: E402
from project import Project, ProjectError  # noqa: E402

PLAYING_DB = -60.0            # a track quieter than this in a bar is not playing in it
SILENT_DB = -120.0
CACHE_BYTES = 2 * 1024 ** 3   # kept stems on disk: the least recently used go first past this


def _group(track: dict) -> Optional[str]:
    """The group a track sits in ("parent" in the document; "group" in older records)."""
    return track.get("parent") or track.get("group")


def _db(linear: float) -> float:
    return 20.0 * math.log10(linear) if linear > 1e-6 else SILENT_DB


def state(track_id: str, name: str, kind: str, group_id: str, audio: np.ndarray, rate: int) -> TrackState:
    """One node's state from stereo audio, as the device reports it: band fractions, RMS and peak per side, mid and side energy, correlation."""
    if audio.ndim == 1:
        audio = np.stack([audio, audio], axis=1)
    left, right = audio[:, 0].astype(np.float64), audio[:, 1].astype(np.float64)
    rms_l, rms_r = float(np.sqrt(np.mean(left ** 2))) if len(left) else 0.0, float(np.sqrt(np.mean(right ** 2))) if len(right) else 0.0
    sounding = max(_db(rms_l), _db(rms_r)) > -90.0
    varies = sounding and left.std() > 1e-9 and right.std() > 1e-9
    return TrackState(track_id=str(track_id), name=name, kind=kind, group_id=str(group_id),
                      bands=_bands.band_energies(audio, rate) if sounding else [],
                      rms_l=_db(rms_l), rms_r=_db(rms_r),
                      peak_l=_db(float(np.max(np.abs(left)))) if len(left) else SILENT_DB,
                      peak_r=_db(float(np.max(np.abs(right)))) if len(right) else SILENT_DB,
                      mid_energy=float(np.mean(((left + right) / 2) ** 2)) if len(left) else 0.0,
                      side_energy=float(np.mean(((left - right) / 2) ** 2)) if len(left) else 0.0,
                      correlation=float(np.corrcoef(left, right)[0, 1]) if varies else 0.0, updated_at=time.time())


def fingerprint(project: Project, track_id: str, start: float, end: float, _seen: Optional[set] = None) -> str:
    """What a track's stem over a stretch depends on: the track, its clips and notes, its devices, the tracks that key those devices, tempo."""
    seen = _seen if _seen is not None else set()
    seen.add(track_id)
    head = project.query("project")[0]
    clips = sorted(project.query("clip", track=track_id), key=lambda c: c["id"])
    devices = sorted(project.query("device", track=track_id), key=lambda d: d["id"])
    parts = [project.get(track_id), clips, [sorted(project.query("note", clip=c["id"]), key=lambda n: n["id"]) for c in clips], devices,
             sorted(project.query("point", track=track_id), key=lambda p: p["id"]) if _has_kind(project, "point") else [],
             [head.get("tempo"), head.get("time_sig"), head.get("sample_rate"), start, end]]
    for key in sorted({d["sidechain"] for d in devices if d.get("sidechain")} - seen):
        parts.append(fingerprint(project, key, start, end, seen))
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:20]


def _has_kind(project: Project, kind: str) -> bool:
    try:
        project.query(kind, limit=1)
        return True
    except Exception:  # noqa: BLE001
        return False


def playing(project: Project, start: float, end: float) -> List[dict]:
    """The tracks with an unmuted clip between two beats (not groups, not muted, not the search's own parts)."""
    found = []
    for track in project.query("track"):
        if track.get("mute") or track.get("sound_from"):
            continue
        if any(not c.get("mute") and c["start"] < end and c["start"] + c["length"] > start for c in project.query("clip", track=track["id"])):
            found.append(track)
    return found


def prune(directory: Path, limit: int = CACHE_BYTES) -> int:
    """Removes the least recently used kept stems until the folder holds at most `limit` bytes; returns how many went."""
    kept = sorted((f for f in Path(directory).glob("stem_*.npy")), key=lambda f: f.stat().st_mtime)
    total, gone = sum(f.stat().st_size for f in kept), 0
    for f in kept:
        if total <= limit:
            break
        total -= f.stat().st_size
        f.unlink(missing_ok=True)
        gone += 1
    return gone


class Stems:
    """A section's tracks rendered alone and kept by fingerprint under <directory>/renders/stems."""

    def __init__(self, project: Project, directory: str | Path, start: float, end: float, workers: int = 4):
        import search                                            # late: search imports the engine
        self.project, self.start, self.end, self.workers = project, float(start), float(end), workers
        self.search = search.Search(project, directory, start, end, workers=workers)
        self.search.work = Path(directory) / "renders" / "stems"
        self.rate = self.search.rate
        self.timings = {"rendered": 0, "reused": 0, "seconds": 0.0}
        self.bare: set = set()                                   # tracks heard without plug-ins the host could not run

    def one(self, track_id: str, project: Optional[Project] = None) -> np.ndarray:
        """One track's stem for the section (rendered, or read back when its fingerprint has been rendered before)."""
        import soundfile as sf
        project = project or self.project
        name = f"stem_{fingerprint(project, track_id, self.start, self.end)}"
        kept = self.search.work / f"{name}.npy"
        if kept.exists():
            self.timings["reused"] += 1
            kept.touch()                                         # used now: the last to be pruned
            return np.load(kept)
        try:
            audio = self.search._render(project, name, solo=track_id)
        except ProjectError:                                     # a plug-in the host cannot run: the track is heard without its plug-ins, and said
            bare = Project.loads(project.dumps())
            mine = [d["id"] for d in bare.query("device", track=track_id) if (d.get("plugin") or {}).get("format") in ("vst3", "vst2", "au")]
            if not mine:
                raise
            with bare.transaction("ears", "without the plug-ins that will not run"):
                for device in mine:
                    bare.remove(device)
            audio = self.search._render(bare, name, solo=track_id)
            self.bare.add(track_id)
        self.search.work.mkdir(parents=True, exist_ok=True)
        np.save(kept, audio.astype(np.float32))
        (self.search.work / f"{name}.wav").unlink(missing_ok=True)   # the engine's file; the kept copy is the section only
        self.timings["rendered"] += 1
        return audio

    def all(self) -> Dict[str, np.ndarray]:
        """Every playing track's stem: {track id: audio}. A track that will not render is left out and named in `failed`."""
        began = time.time()
        tracks = playing(self.project, self.start, self.end)
        self.failed: Dict[str, str] = {}

        def render(track):
            try:
                return track["id"], self.one(track["id"])
            except Exception as e:  # noqa: BLE001  (one track that will not render is said, the rest are heard)
                self.failed[track["id"]] = f"{type(e).__name__}: {e}"[:200]
                return track["id"], None
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            found = dict(pool.map(render, tracks))
        self.timings["seconds"] = round(time.time() - began, 1)
        prune(self.search.work)
        return {tid: audio for tid, audio in found.items() if audio is not None}


def listen(project: Project, stems: Dict[str, np.ndarray], rate: int, start: float, end: float) -> dict:
    """Stems heard as the devices hear tracks: {"whole": {id: state over the section}, "bars": [{id: state}],
    "roles": {id: mix role}, "names": {id: name}, "rate", "bar_samples", "first_bar"}."""
    head = project.query("project")[0]
    sig = head.get("time_sig", [4, 4])
    beats_per_bar = sig[0] * 4.0 / sig[1]
    bar_samples = int(round(beats_per_bar * 60.0 / float(head["tempo"]) * rate))
    tracks = {t["id"]: t for t in project.query("track")}
    groups = {_group(t) for t in tracks.values() if _group(t)}

    def node(tid, audio):
        t = tracks.get(tid, {})
        return state(tid, t.get("name", tid), "midi", _group(t) or "-1", audio, rate)
    whole = {tid: node(tid, audio) for tid, audio in stems.items()}
    named = dict(whole)                                          # groups carry names for the role lookup, and no sound of their own
    for gid in groups:
        if gid in tracks and gid not in named:
            named[gid] = TrackState(track_id=gid, name=tracks[gid].get("name", ""), kind="group", group_id=_group(tracks[gid]) or "-1")
    role_map, return_role, scheme = cfg("role_map"), cfg("return_role"), cfg("band_scheme")
    roles = {tid: pr.role_of(s, named, role_map, return_role, scheme) for tid, s in whole.items()}
    count = max(1, int(math.ceil((end - start) / beats_per_bar - 1e-9)))
    bars = [{tid: node(tid, audio[b * bar_samples:(b + 1) * bar_samples]) for tid, audio in stems.items()} for b in range(count)]
    return {"whole": whole, "bars": bars, "roles": roles, "names": {tid: s.name for tid, s in whole.items()}, "named": named,
            "rate": rate, "bar_samples": bar_samples, "first_bar": int(start // beats_per_bar) + 1}


NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)      # Krumhansl-Kessler key profiles
MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)


def tones(audio: np.ndarray, rate: int) -> Optional[np.ndarray]:
    """Which of the twelve pitch classes an audio part sounds on, as shares that sum to 1 (None for silence).
    For parts that are audio, where there are no notes to read."""
    import librosa
    mono = audio.mean(axis=1) if audio.ndim == 2 else audio
    if len(mono) < 4096 or float(np.sqrt(np.mean(mono.astype(np.float64) ** 2))) < 1e-4:
        return None
    chroma = librosa.feature.chroma_cqt(y=mono.astype(np.float32), sr=rate, hop_length=1024, fmin=librosa.note_to_hz("C1"), n_octaves=7)
    weight = np.sqrt(np.maximum(librosa.feature.rms(y=mono.astype(np.float32), frame_length=2048, hop_length=1024)[0][:chroma.shape[1]], 0.0))
    share = (chroma[:, :len(weight)] ** 2 * weight).sum(axis=1)
    return share / share.sum() if share.sum() > 0 else None


def key_of(share: np.ndarray) -> dict:
    """The key a set of pitch-class shares fits best: {"tonic", "mode", "name", "confidence" (its lead over the next key, 0 to 1), "scale": pitch classes}."""
    found = []
    for mode, profile, steps in (("major", MAJOR, (0, 2, 4, 5, 7, 9, 11)), ("minor", MINOR, (0, 2, 3, 5, 7, 8, 10))):
        for tonic in range(12):
            found.append((float(np.corrcoef(share, np.roll(profile, tonic))[0, 1]), tonic, mode, steps))
    found.sort(reverse=True)
    best, second = found[0], found[1]
    return {"tonic": best[1], "mode": best[2], "name": f"{NOTE_NAMES[best[1]]} {best[2]}", "confidence": round(max(0.0, best[0] - second[0]), 3),
            "fit": round(best[0], 3), "scale": sorted((best[1] + s) % 12 for s in best[3]), "next": f"{NOTE_NAMES[second[1]]} {second[2]}"}


def roots(audio: np.ndarray, rate: int, step_samples: int, low: float = 30.0, high: float = 130.0) -> List[Optional[int]]:
    """The note a bass part holds in each stretch of `step_samples` (a bar, a beat): MIDI pitch of its fundamental
    between `low` and `high` Hz, or None where it is silent or has no clear pitch."""
    import librosa
    mono = (audio.mean(axis=1) if audio.ndim == 2 else audio).astype(np.float32)
    f0, voiced, _ = librosa.pyin(mono, fmin=low, fmax=high, sr=rate, frame_length=8192, hop_length=2048)
    found = []
    for at in range(0, len(mono) - step_samples // 2, step_samples):
        frames = f0[at // 2048:(at + step_samples) // 2048]
        heard = frames[~np.isnan(frames)]
        if len(heard) < max(2, len(frames) // 4):
            found.append(None)
            continue
        midi = np.round(librosa.hz_to_midi(heard)).astype(int)
        found.append(int(np.bincount(midi).argmax()))
    return found


def heard_key(heard: dict, stems: Dict[str, np.ndarray]) -> Optional[dict]:
    """The key of a section from its audio: the tones of every part that is not drums, weighted by how loud it is.
    For sections whose pitched parts are samples, where there are no notes to read. None when nothing pitched sounds."""
    total = np.zeros(12)
    for tid, audio in stems.items():
        if heard["roles"].get(tid) == "drums":
            continue
        share = tones(audio, heard["rate"])
        if share is not None:
            total += share * float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
    return {**key_of(total / total.sum()), "shares": [round(float(v), 3) for v in total / total.sum()]} if total.sum() > 0 else None


def role_as(heard: dict, project: Project, source: str, audio: np.ndarray) -> str:
    """The mix role of a part that borrows the sound of `source`: that track's role where it plays in the section,
    else what its name or its group's name says, else what the part's own spectrum suggests."""
    if source in heard["roles"]:
        return heard["roles"][source]
    track = project.get(source)
    as_source = state(source, track.get("name", ""), "midi", _group(track) or "-1", audio, heard["rate"])
    return pr.role_of(as_source, {**heard["named"], source: as_source}, cfg("role_map"), cfg("return_role"), cfg("band_scheme"))


def _loud_band(s: TrackState) -> Optional[str]:
    return _bands.band_names()[int(np.argmax(s.bands))] if s.bands else None


def section_card(heard: dict) -> dict:
    """What plays in the section, by mix role: {"roles": {role: [{"track", "name", "bars", "level_db", "band"}]},
    "crowded": [{"bar", "band", "tracks"}] (three or more tracks loud in one band in one bar), "bars", "first_bar"}."""
    roles: Dict[str, list] = {}
    for tid, role in heard["roles"].items():
        active = [i for i, bar in enumerate(heard["bars"]) if bar[tid].rms_db > PLAYING_DB]
        if not active:
            continue
        level = float(np.median([heard["bars"][i][tid].rms_db for i in active]))
        roles.setdefault(role, []).append({"track": tid, "name": heard["names"][tid], "bars": [heard["first_bar"] + i for i in active],
                                           "level_db": round(level, 1), "band": _loud_band(heard["whole"][tid])})
    for members in roles.values():
        members.sort(key=lambda m: -m["level_db"])
    names = _bands.band_names()
    crowded = []
    for i, bar in enumerate(heard["bars"]):
        loud = [s.to_node().band_abs() for s in bar.values() if s.rms_db > PLAYING_DB and s.bands]
        for b, name in enumerate(names):
            top = max((v[b] for v in loud), default=0.0)
            n = sum(1 for v in loud if top > 0 and v[b] >= 0.25 * top and v[b] > 1e-3)   # within 12 dB of the loudest there
            if n >= 3:
                crowded.append({"bar": heard["first_bar"] + i, "band": name, "tracks": n})
    return {"roles": roles, "crowded": crowded, "bars": len(heard["bars"]), "first_bar": heard["first_bar"]}


def part_card(heard: dict, audio: np.ndarray, name: str = "candidate", role: Optional[str] = None, replaces: Optional[List[str]] = None) -> dict:
    """A candidate's stem against the section: its role, the role's other tracks it sounds on top of (leaving out
    those it `replaces`), its level against the loudest of them, and the tracks it clashes with most."""
    rate, n = heard["rate"], heard["bar_samples"]
    whole = state("candidate", name, "midi", "-1", audio, rate)
    if role is None:
        role = pr.role_of(whole, {**heard["whole"], "candidate": whole}, cfg("role_map"), cfg("return_role"), cfg("band_scheme"))
    gone = set(replaces or [])
    mine = [state("candidate", name, "midi", "-1", audio[b * n:(b + 1) * n], rate) for b in range(len(heard["bars"]))]
    active = [i for i, s in enumerate(mine) if s.rms_db > PLAYING_DB]
    mates = [tid for tid, r in heard["roles"].items() if r == role and tid not in gone]
    stacked, gaps, clash = [], [], {}
    for i in active:
        there = [heard["bars"][i][tid] for tid in mates if heard["bars"][i][tid].rms_db > PLAYING_DB]
        if there:
            stacked.append(i)
            gaps.append(mine[i].rms_db - max(s.rms_db for s in there))
        for tid, other in heard["bars"][i].items():
            if tid in gone or other.rms_db <= PLAYING_DB or not other.bands or not mine[i].bands:
                continue
            found = mk.masking_between(mine[i].to_node(), other.to_node())
            entry = clash.setdefault(tid, {"score": 0.0, "bands": {}})
            entry["score"] += found["score"]
            if found["top_band"]:
                entry["bands"][found["top_band"]] = entry["bands"].get(found["top_band"], 0) + 1
    worst = sorted(clash.items(), key=lambda kv: -kv[1]["score"])[:5]
    return {"name": name, "role": role, "silent": not active, "bars": [heard["first_bar"] + i for i in active],
            "level_db": round(float(np.median([mine[i].rms_db for i in active])), 1) if active else None, "band": _loud_band(whole),
            "role_mates": [heard["names"][tid] for tid in mates if any(heard["bars"][i][tid].rms_db > PLAYING_DB for i in active)],
            "on_top": round(len(stacked) / len(active), 3) if active else 0.0,
            "over_role_db": round(float(np.median(gaps)), 1) if gaps else None,
            "clashes": [{"track": tid, "name": heard["names"][tid], "score": round(v["score"] / max(1, len(active)), 4),
                         "band": max(v["bands"], key=v["bands"].get) if v["bands"] else None} for tid, v in worst]}
