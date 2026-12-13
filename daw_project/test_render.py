"""Tests for rendering a native project through the engine.

The compile tests need nothing built. The engine tests run Tracktion + plughost and are
skipped unless bridge_probe, the plughost helper and the two Kilohearts plugins exist.
    python -m pytest daw_project/test_render.py -v
"""
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project as pj  # noqa: E402
import render as rd  # noqa: E402
from project import Project, ProjectError  # noqa: E402

KHS = "/Library/Audio/Plug-Ins/VST3/Kilohearts"
DISTORTION = {"format": "vst3", "bundle": f"{KHS}/kHs Distortion.vst3"}
DELAY = {"format": "vst3", "bundle": f"{KHS}/kHs Delay.vst3"}


def write_loop(path: Path, sr: int = 48000, seconds: float = 2.0) -> Path:
    """A decaying 110 Hz hit twice a second, peaking at -12 dBFS."""
    t = np.arange(int(sr * seconds)) / sr
    x = 0.25 * np.sin(2 * np.pi * 110 * t) * np.exp(-(t % 0.5) * 10)
    sf.write(path, np.stack([x, x], axis=1).astype(np.float32), sr, subtype="FLOAT")
    return path


def two_track_project(directory: Path, drive: float = 0.9) -> Project:
    """Track A: the loop through Distortion -> Delay. Track B: the loop, dry, panned, -6 dB."""
    write_loop(directory / "loop.wav")
    p = Project.new(tempo=120, sample_rate=48000)
    with p.transaction("test", "build"):
        a = p.add("track", id="ta", name="Wet")
        p.add("device", id="d1", track=a, plugin=DISTORTION, params={"Drive": drive, "Bias": 0.8})
        p.add("device", id="d2", track=a, plugin=DELAY, params={"Feedback": 0.6})
        p.add("clip", id="ca", track=a, start=0, length=4, type="audio", file="loop.wav")
        b = p.add("track", id="tb", name="Dry", volume_db=-6.0, pan=-0.5)
        p.add("clip", id="cb", track=b, start=2, length=2, type="audio", file="loop.wav")
    p.save(directory)
    return p


# ---- compile (no engine) -----------------------------------------------------------------
def test_compile_job_carries_tracks_devices_clips_and_notes(tmp_path):
    p = two_track_project(tmp_path)
    ref = pj.put_blob(tmp_path, b"VST3 preset bytes")
    with p.transaction("test", "midi + state"):
        p.set("d2", state=ref)
        clip = p.add("clip", id="cm", track="tb", start=0, length=1, type="midi")
        p.add("note", clip=clip, start=0.5, length=0.25, pitch=60, velocity=90)
        p.add("note", clip=clip, start=0.0, length=0.25, pitch=48, velocity=100)
    job = rd.compile_job(p, tmp_path)
    wet, dry = job["project_tracks"]
    assert (job["tempo"], job["sample_rate"], job["sum_64bit"]) == (120.0, 48000, True)
    assert job["seconds"] == 4 * 60 / 120 + rd.TAIL_S                  # last clip end + tail
    assert [s["bundle"] for s in wet["chain"]] == [DISTORTION["bundle"], DELAY["bundle"]]
    assert wet["chain"][0]["params"] == {"Drive": 0.9, "Bias": 0.8} and "preset" not in wet["chain"][0]
    assert wet["chain"][1]["preset"] == str(tmp_path / "blobs" / ref.split(":")[1])
    assert wet["clips"][0]["file"] == str(tmp_path / "loop.wav")       # relative to the project
    assert (dry["volume_db"], dry["pan"], dry["chain"]) == (-6.0, -0.5, [])
    midi = next(c for c in dry["clips"] if c["type"] == "midi")
    assert midi["notes"] == [[48, 0.0, 0.25, 100], [60, 0.5, 0.25, 90]]


def test_compile_job_refuses_a_missing_state_blob(tmp_path):
    p = two_track_project(tmp_path)
    with p.transaction("test"):
        p.set("d1", state="sha256:" + "0" * 64)
    with pytest.raises((ProjectError, FileNotFoundError)):
        rd.compile_job(p, tmp_path)


def test_analysis_reports_loudness_peak_and_spectrum():
    sr = 48000
    t = np.arange(sr * 3) / sr
    tone = 0.5 * np.sin(2 * np.pi * 100 * t)
    a = rd.analyze(np.stack([tone, tone], axis=1), sr)
    assert a["seconds"] == 3.0 and abs(a["sample_peak_dbfs"] + 6.02) < 0.05
    assert -12 < a["lufs_integrated"] < -6 and abs(a["true_peak_dbtp"] + 6.02) < 0.1
    fractions = a["band_energy_fractions"]
    assert abs(sum(fractions.values()) - 1) < 1e-3 and max(fractions.values()) > 0.99   # one band holds it


# ---- through the engine ------------------------------------------------------------------
engine_ready = rd.ENGINE.exists() and rd.HELPER.exists() and all(Path(d["bundle"]).exists() for d in (DISTORTION, DELAY))
needs_engine = pytest.mark.skipif(not engine_ready, reason="engine / plughost helper not built, or Kilohearts plugins missing")


@needs_engine
def test_project_renders_and_returns_analysis(tmp_path):
    two_track_project(tmp_path)
    r = rd.render(tmp_path, tmp_path / "out" / "mix.wav")
    assert r["ok"], r
    a = r["analysis"]
    assert r["tracks"] == 2 and r["sample_rate"] == 48000 and a["seconds"] == 4.0
    assert -40 < a["lufs_integrated"] < 0 and -30 < a["true_peak_dbtp"] < 6
    x, _ = sf.read(tmp_path / "out" / "mix.wav")
    assert np.abs(x[:, 0]).max() > 0.01 and not np.allclose(x[:, 0], x[:, 1])   # the dry track is panned


@needs_engine
def test_a_parameter_edit_in_the_document_changes_the_render_and_undo_restores_it(tmp_path):
    p = two_track_project(tmp_path, drive=0.9)
    first = sf.read(Path(rd.render(tmp_path, tmp_path / "a.wav")["output"]))[0]
    with p.transaction("agent:test", "less drive") as tx:
        p.set("d1", params={"Drive": 0.1, "Bias": 0.8})
    assert tx.diff().count("\n") == 1                                   # one line out, one line in
    p.save(tmp_path)
    edited = sf.read(Path(rd.render(tmp_path, tmp_path / "b.wav")["output"]))[0]
    p.undo()
    p.save(tmp_path)
    again = sf.read(Path(rd.render(tmp_path, tmp_path / "c.wav")["output"]))[0]
    assert np.abs(edited - first).max() > 1e-3                          # the edit is audible
    assert np.array_equal(again, first)                                 # undo: the same samples


@needs_engine
def test_unknown_parameter_fails_the_render(tmp_path):
    p = two_track_project(tmp_path)
    with p.transaction("test"):
        p.set("d1", params={"No Such Knob": 0.5})
    p.save(tmp_path)
    r = rd.render(tmp_path, tmp_path / "x.wav")
    assert not r["ok"] and "No Such Knob" in r["error"]


# ---- mixing structure, measured against flat equivalents ---------------------------------
def tone_clip(p: Project, directory: Path, track: str, hz: int) -> None:
    """A 2 s decaying tone as an audio clip on `track` (one file per pitch)."""
    file = directory / f"tone_{hz}.wav"
    if not file.exists():
        t = np.arange(48000 * 2) / 48000
        x = 0.2 * np.sin(2 * np.pi * hz * t) * np.exp(-(t % 0.5) * 8)
        sf.write(file, np.stack([x, x], axis=1).astype(np.float32), 48000, subtype="FLOAT")
    p.add("clip", track=track, start=0, length=4, type="audio", file=file.name)


def rendered(directory: Path, name: str, build) -> np.ndarray:
    p = Project.new(tempo=120, sample_rate=48000)
    with p.transaction("test", name):
        build(p)
    r = rd.render_project(p, directory, directory / "out" / f"{name}.wav", seconds=3.0)
    assert r["ok"] and not r["silent"], (name, r)
    return sf.read(r["output"], dtype="float64")[0]


def null_dbfs(a: np.ndarray, b: np.ndarray) -> float:
    n = min(len(a), len(b))
    return float(20 * np.log10(np.max(np.abs(a[:n] - b[:n])) + 1e-30))


@needs_engine
def test_a_group_is_a_submix_and_is_transparent_at_unity(tmp_path):
    def members(p, **fields):
        for name, hz, pan in (("a", 110, -0.4), ("b", 330, 0.3)):
            tone_clip(p, tmp_path, p.add("track", id=name, name=name, pan=pan, **fields), hz)
        tone_clip(p, tmp_path, p.add("track", id="c", name="c"), 990)

    def grouped(p, **group_fields):
        p.add("track", id="g", name="G", type="group", order=-1.0, **group_fields)
        members(p)
        for name in "ab":
            p.set(name, parent="g")

    flat = rendered(tmp_path, "flat", members)
    assert null_dbfs(rendered(tmp_path, "unity", grouped), flat) < -120                # grouping changes nothing
    down = rendered(tmp_path, "down", lambda p: grouped(p, volume_db=-6.0))
    flat_down = rendered(tmp_path, "flat_down", lambda p: members(p, volume_db=-6.0) or p.set("c", volume_db=0.0))
    assert null_dbfs(down, flat_down) < -120 and null_dbfs(down, flat) > -40           # the group fader moves its tracks
    only_c = rendered(tmp_path, "only_c", lambda p: tone_clip(p, tmp_path, p.add("track", id="c", name="c"), 990))
    assert null_dbfs(rendered(tmp_path, "muted", lambda p: grouped(p, mute=True)), only_c) < -120


@needs_engine
@pytest.mark.parametrize("level_db", [0.0, -6.0])
def test_a_send_adds_the_track_to_its_return_at_the_send_level(tmp_path, level_db):
    def with_send(p):
        tone_clip(p, tmp_path, p.add("track", id="a", name="a", volume_db=-3.0, pan=0.25), 110)
        p.add("track", id="r", name="R", type="return")
        p.add("send", track="a", to="r", level_db=level_db)

    louder = 20 * np.log10(1 + 10 ** (level_db / 20))          # dry plus an empty return = this much more of it
    reference = rendered(tmp_path, "ref", lambda p: tone_clip(
        p, tmp_path, p.add("track", id="a", name="a", volume_db=-3.0 + louder, pan=0.25), 110))
    assert null_dbfs(rendered(tmp_path, "send", with_send), reference) < -120


@needs_engine
def test_master_devices_and_master_volume_apply_to_the_mix(tmp_path):
    def one_track(p, **fields):
        tone_clip(p, tmp_path, p.add("track", id="a", name="a", **fields), 110)

    def delay_on(owner):
        return lambda p: one_track(p) or p.add("device", track=owner, plugin=DELAY, params={"Feedback": 0.3})

    dry, on_master = rendered(tmp_path, "dry", one_track), rendered(tmp_path, "on_master", delay_on("project"))
    assert null_dbfs(on_master, rendered(tmp_path, "on_track", delay_on("a"))) < -120   # a delay commutes with the fader
    assert null_dbfs(on_master, dry) > -40
    master_down = rendered(tmp_path, "master_down", lambda p: one_track(p) or p.set("project", master_volume_db=-6.0))
    assert null_dbfs(master_down, rendered(tmp_path, "track_down", lambda p: one_track(p, volume_db=-6.0))) < -120


# ---- time-stretch and transposition, measured ----------------------------------------------
def burst_file(path: Path, bpm: float, beats: int) -> Path:
    """A 60 ms tone burst on every beat at `bpm`; burst k is at 300 + 100 k Hz, so each is recognisable."""
    x = np.zeros(int(48000 * 60 / bpm * beats) + 48000)
    t = np.arange(int(0.06 * 48000)) / 48000
    for k in range(beats):
        i = int(round(k * 60 / bpm * 48000))
        x[i:i + len(t)] += 0.5 * np.sin(2 * np.pi * (300 + 100 * (k % 8)) * t) * np.hanning(len(t))
    sf.write(path, np.stack([x, x], axis=1).astype(np.float32), 48000, subtype="FLOAT")
    return path


def burst_centres(x: np.ndarray) -> list:
    """(centre in seconds, frequency in Hz) of each burst. A centre is not biased by smeared attacks."""
    env = np.convolve(x * x, np.ones(240) / 240, mode="same")
    above = np.concatenate([[False], env > env.max() / 10, [False]])
    starts, ends = np.nonzero(above[1:] & ~above[:-1])[0], np.nonzero(~above[1:] & above[:-1])[0]
    found = []
    for s, e in zip(starts, ends):
        if e - s > 480:
            centre = (s + np.sum(env[s:e] * np.arange(e - s)) / np.sum(env[s:e])) / 48000
            spectrum = np.abs(np.fft.rfft(x[s:e] * np.hanning(e - s), 1 << 16))
            found.append((float(centre), float(np.argmax(spectrum) * 48000 / (1 << 16))))
    return found


def one_clip(directory: Path, name: str, tempo: float, seconds: float, **clip) -> np.ndarray:
    p = Project.new(tempo=tempo, sample_rate=48000)
    with p.transaction("test", name):
        p.set("project", pan_law="0+3")
        p.add("clip", track=p.add("track", name="t"), type="audio", **clip)
    r = rd.render_project(p, directory, directory / "out" / f"{name}.wav", seconds=seconds)
    assert r["ok"] and not r["silent"], r
    return sf.read(r["output"], dtype="float64")[0][:, 0]


@needs_engine
@pytest.mark.parametrize("file_bpm", [100.0, 118.5, 150.0])
def test_a_stretched_clip_lands_on_the_songs_beats(tmp_path, file_bpm):
    burst_file(tmp_path / "bursts.wav", file_bpm, 8)
    x = one_clip(tmp_path, "stretched", 120.0, 4.5, file="bursts.wav", start=0, length=8, source_bpm=file_bpm)
    found = burst_centres(x)
    assert len(found) == 8
    for k, (centre, hz) in enumerate(found):                # a burst is 60 ms in the file: its centre moves with the speed
        assert abs(centre - (k * 0.5 + 0.03 * file_bpm / 120)) < 0.002, (k, centre)
        assert abs(hz - (300 + 100 * k)) < 3                # stretched, not repitched


@needs_engine
def test_a_stretched_clip_starts_at_its_offset_into_the_file(tmp_path):
    burst_file(tmp_path / "bursts.wav", 100.0, 8)
    # placed at beat 2 of the song, starting 0.6 s into the file: the file's beat 1 (400 Hz)
    x = one_clip(tmp_path, "offset", 120.0, 3.0, file="bursts.wav", start=2, length=4, source_bpm=100.0, offset=0.6)
    centre, hz = burst_centres(x)[0]
    assert abs(centre - 1.025) < 0.002 and abs(hz - 400) < 3


@needs_engine
def test_stretched_audio_does_not_drift(tmp_path):
    burst_file(tmp_path / "long.wav", 118.5, 79)            # 40 s of a file 1.3% off the song's tempo
    x = one_clip(tmp_path, "long", 120.0, 39.0, file="long.wav", start=0, length=79, source_bpm=118.5)
    centres = [c for c, _ in burst_centres(x)]
    errors = [c - (round((c - 0.03) / 0.5) * 0.5 + 0.03 * 118.5 / 120) for c in centres]
    assert len(centres) > 70 and max(abs(e) for e in errors) < 0.002       # upstream: +56 ms per minute


@needs_engine
@pytest.mark.parametrize("semitones", [12, -2, 7])
def test_a_transposed_clip_keeps_its_length(tmp_path, semitones):
    t = np.arange(48000 * 3) / 48000
    tone = 0.3 * np.sin(2 * np.pi * 440 * t)
    sf.write(tmp_path / "a440.wav", np.stack([tone, tone], axis=1).astype(np.float32), 48000, subtype="FLOAT")
    x = one_clip(tmp_path, "pitched", 120.0, 3.0, file="a440.wav", start=0, length=6, pitch=semitones)
    middle = x[24000:72000] * np.hanning(48000)
    hz = float(np.argmax(np.abs(np.fft.rfft(middle, 1 << 18))) * 48000 / (1 << 18))
    assert abs(1200 * np.log2(hz / (440 * 2 ** (semitones / 12)))) < 5         # cents
    assert abs(20 * np.log10(np.abs(x[24000:96000]).max() / 0.3)) < 0.5        # same level, same length


# ---- automation, measured -------------------------------------------------------------------
def tone_level_db(x: np.ndarray, at_s: float, reference: float = 0.25) -> float:
    """Level of a steady tone around `at_s` (a 20 ms window), in dB relative to the source tone."""
    i = int(at_s * 48000)
    return float(20 * np.log10(np.sqrt(2 * np.mean(x[i - 480:i + 480] ** 2)) / reference + 1e-12))


def automated(directory: Path, name: str, build, source: np.ndarray) -> np.ndarray:
    """A 6 s render at 120 BPM of one track ("a") playing `source`, with whatever `build` adds."""
    if not (directory / "source.wav").exists():
        sf.write(directory / "source.wav", np.stack([source, source], axis=1).astype(np.float32), 48000, subtype="FLOAT")
    p = Project.new(tempo=120, sample_rate=48000)
    with p.transaction("test", name):
        p.set("project", pan_law="0+3")
        p.add("clip", track=p.add("track", id="a", name="a"), type="audio", file="source.wav", start=0, length=12)
        build(p)
    r = rd.render_project(p, directory, directory / "out" / f"{name}.wav", seconds=6.0)
    assert r["ok"] and not r["silent"], r
    return sf.read(r["output"], dtype="float64")[0]


def points(p: Project, target: str, param: str, curve) -> None:
    for beat, value in curve:
        p.add("point", target=target, param=param, time=float(beat), value=float(value))


TONE = 0.25 * np.sin(2 * np.pi * 1000 * np.arange(48000 * 6) / 48000)
RAMP = [(0, -40), (4, 0), (8, 0), (12, -20)]              # beats, dB: up, hold, down
ON_RAMPS = [0.5, 1.0, 1.5, 2.5, 3.5, 4.5, 5.0, 5.5]       # seconds, away from the corners


@needs_engine
@pytest.mark.parametrize("target", ["track", "group", "master"])
def test_a_fader_follows_its_automation_in_straight_lines_of_db(tmp_path, target):
    def build(p):
        if target == "group":
            p.add("track", id="g", name="G", type="group", order=-1.0)
            p.set("a", parent="g")
        owner, param = {"track": ("a", "volume_db"), "group": ("g", "volume_db"), "master": ("project", "master_volume_db")}[target]
        points(p, owner, param, RAMP)

    x = automated(tmp_path, target, build, TONE)[:, 0]
    for s in ON_RAMPS:                                     # upstream trails a ramp by 15 ms: 0.3 dB here
        assert abs(tone_level_db(x, s) - np.interp(2 * s, *zip(*RAMP))) < 0.03, s


@needs_engine
def test_pan_automation_follows_the_pan_law(tmp_path):
    x = automated(tmp_path, "pan", lambda p: points(p, "a", "pan", [(0, -1.0), (12, 1.0)]), TONE)
    for s in ON_RAMPS:
        angle = (np.interp(2 * s, [0, 12], [-1, 1]) + 1) * np.pi / 4
        assert abs(tone_level_db(x[:, 0], s) - 20 * np.log10(np.cos(angle) * np.sqrt(2))) < 0.03
        assert abs(tone_level_db(x[:, 1], s) - 20 * np.log10(np.sin(angle) * np.sqrt(2))) < 0.03


@needs_engine
def test_send_automation_feeds_the_return_at_the_automated_level(tmp_path):
    def build(p):
        p.add("track", id="r", name="R", type="return")
        p.add("send", id="s", track="a", to="r", level_db=-60.0)
        points(p, "s", "level_db", [(0, -60), (8, 0)])

    x = automated(tmp_path, "send", build, TONE)[:, 0]
    for s in ON_RAMPS:                                     # dry plus the return: 1 + the send's gain
        send_db = np.interp(2 * s, [0, 8], [-60, 0])
        assert abs(tone_level_db(x, s) - 20 * np.log10(1 + 10 ** (send_db / 20))) < 0.1


@needs_engine
def test_a_plugin_parameter_changes_where_its_automation_says(tmp_path):
    rng = np.random.default_rng(3)
    noise = 0.1 * rng.standard_normal(48000 * 6)

    def delay(mix, curve=()):
        def build(p):
            p.add("device", id="d", track="a", plugin=DELAY, params={"Mix": mix, "Feedback": 0.3})
            points(p, "d", "Mix", curve)
        return build

    dry, wet = (automated(tmp_path, f"mix{m}", delay(float(m)), noise)[:, 0] for m in (0, 1))
    stepped = automated(tmp_path, "step", delay(0.0, [(0, 0.0), (6, 0.0), (6.001, 1.0)]), noise)[:, 0]   # at 3.0005 s
    step = int(3.0005 * 48000)
    begins = int(np.argmax(stepped != dry))
    still_moving = np.nonzero(np.abs(stepped - wet) > 1e-7)[0]
    assert 0 <= begins - step <= 64                        # within one 64-sample step of the automation
    assert still_moving[-1] - step < 256                   # and it is the static Mix=1 render soon after
    assert np.abs(wet - dry).max() > 0.01                  # (the two do differ)


# ---- a device keyed from another track ---------------------------------------------------
COMP = {"threshold_db": -20.0, "ratio": 4.0, "attack_ms": 5.0, "release_ms": 80.0, "knee_db": 6.0}


def keyed_song(directory: Path):
    """A steady 1 kHz programme and a key of two 100 Hz bursts, as files; returns both signals."""
    t = np.arange(48000 * 3) / 48000
    programme = 0.1 * np.sin(2 * np.pi * 1000 * t)
    key = 0.5 * np.sin(2 * np.pi * 100 * t) * (((t >= 0.5) & (t < 1.0)) | ((t >= 1.5) & (t < 2.0)))
    for name, x in (("programme", programme), ("key", key)):
        sf.write(directory / f"{name}.wav", np.stack([x, x], axis=1), 48000, subtype="FLOAT")
    return programme, key


def test_a_key_is_compiled_as_the_key_tracks_place_and_dropped_from_a_stem(tmp_path):
    p = Project.new()
    with p.transaction("test", "keyed"):
        key = p.add("track", id="k", name="Key", order=5.0)
        pad = p.add("track", id="p", name="Pad", order=1.0)
        p.add("device", id="c", track=pad, plugin={"format": "native", "kind": "compressor"}, params=COMP, sidechain=key)
    job = rd.compile_job(p, tmp_path)
    assert job["project_tracks"][0]["chain"] == [{"native": "compressor", "params": COMP, "sidechain": 1}]
    assert rd.compile_job(p, tmp_path, solo="p", seconds=1.0)["project_tracks"][0]["chain"] == []      # no key in a stem: left out
    for bad in ({"sidechain": "p"}, {"sidechain": "nope"}, {"plugin": {"format": "native", "kind": "eq"}}):
        with pytest.raises(ProjectError):
            with p.transaction("test", "bad"):
                p.set("c", **bad)
    with pytest.raises(ProjectError, match="takes a key"):
        with p.transaction("test", "group key"):
            p.set("c", sidechain=p.add("track", name="G", type="group"))


@needs_engine
def test_a_keyed_compressor_follows_the_other_tracks_level(tmp_path):
    programme, key = keyed_song(tmp_path)

    def song(p, keyed=True, with_programme=True, own=False):
        p.set("project", pan_law="0+3")                      # faders at unity, so the key is tapped at file level
        k = p.add("track", id="k", name="Key")
        p.add("clip", track=k, start=0, length=6, type="audio", file="key.wav")
        if own:                                              # the same compressor on the key itself, reading its own level
            p.add("device", track=k, plugin={"format": "native", "kind": "compressor"}, params=COMP)
        if with_programme:
            pad = p.add("track", id="p", name="Pad")
            p.add("clip", track=pad, start=0, length=6, type="audio", file="programme.wav")
            p.add("device", track=pad, plugin={"format": "native", "kind": "compressor"}, params=COMP, **({"sidechain": k} if keyed else {}))

    n = len(programme)
    key_alone = rendered(tmp_path, "key_alone", lambda p: song(p, with_programme=False))[:n, 0]
    assert null_dbfs(key_alone, key) < -120
    ducked = rendered(tmp_path, "keyed", song)[:n, 0] - key_alone                    # the programme, as the key moved it
    own = rendered(tmp_path, "own", lambda p: song(p, with_programme=False, own=True))[:n, 0]
    loud = (np.abs(key) > 0.1) & (np.abs(programme) > 0.02)
    gain, expected = ducked[loud] / programme[loud], own[loud] / key[loud]
    assert np.max(np.abs(20 * np.log10(gain / expected))) < 0.01                      # the same gain, sample for sample
    assert -11.0 < 20 * np.log10(np.median(gain)) < -8.0                              # about 3/4 of the 14 dB over the threshold
    at_rest = slice(int(2.8 * 48000), int(2.9 * 48000))                               # 0.8 s after a burst: released
    assert null_dbfs(ducked[at_rest], programme[at_rest]) < -80
    unkeyed = rendered(tmp_path, "unkeyed", lambda p: song(p, keyed=False))[:n, 0] - key_alone
    assert null_dbfs(unkeyed[at_rest], programme[at_rest]) > -60                      # on its own level it sits in the knee


# ---- a stem keeps its keyed devices working, and a group is a stem with what is inside it ----
def test_a_stem_job_brings_a_groups_tracks_and_the_tracks_that_key_them(tmp_path):
    p = Project.new()
    with p.transaction("test", "stem"):
        key = p.add("track", id="k", name="Key", order=1.0, volume_db=-6.0, mute=True)
        group = p.add("track", id="g", name="Group", type="group", order=2.0, volume_db=-3.0)
        a = p.add("track", id="a", name="A", parent=group, order=3.0, volume_db=-2.0)
        p.add("track", id="b", name="B", parent=group, order=4.0)
        p.add("track", id="other", name="Other", order=5.0)
        p.add("device", id="c", track=a, plugin={"format": "native", "kind": "compressor"}, params=COMP, sidechain=key)
    job = rd.compile_job(p, tmp_path, 1.0, solo="g", prefader=True, keys=True)
    tracks = job["project_tracks"]
    assert [(t["kind"], t["parent"], t["prefader"], t["volume_db"], t["mute"]) for t in tracks] == [
        ("audio", -1, False, -6.0, True),                                   # the key, as it is in the song (muted there)
        ("group", -1, True, 0.0, False),                                    # the group, before its own fader
        ("audio", 1, False, -2.0, False), ("audio", 1, False, 0.0, False)]  # what is inside it, with their faders
    assert job["stem_tracks"] == [1, 2, 3] and tracks[2]["chain"] == [{"native": "compressor", "params": COMP, "sidechain": 0}]
    alone = rd.compile_job(p, tmp_path, 1.0, solo="g", prefader=True)
    assert len(alone["project_tracks"]) == 3 and alone["project_tracks"][1]["chain"] == []     # no key asked for: the device is left out
    one = rd.compile_job(p, tmp_path, 1.0, solo="a", prefader=True, keys=True)
    assert [(t["parent"], t["prefader"]) for t in one["project_tracks"]] == [(-1, False), (-1, True)] and one["stem_tracks"] == [1]
    assert "stem_tracks" not in rd.compile_job(p, tmp_path, 1.0)
    with p.transaction("test", "a key of the key"):
        p.add("device", id="kc", track="k", plugin={"format": "native", "kind": "compressor"}, params=COMP, sidechain="other")
    job = rd.compile_job(p, tmp_path, 1.0, solo="a", prefader=True, keys=True)          # a's key is k, whose own key is other
    assert [t["kind"] for t in job["project_tracks"]] == ["audio", "audio", "audio"] and job["stem_tracks"] == [1]
    assert job["project_tracks"][0]["chain"][0]["sidechain"] == 2                        # the key is ducked as it is in the song
    with p.transaction("test", "switched off"):
        p.set("c", enabled=False)
    assert len(rd.compile_job(p, tmp_path, 1.0, solo="a", prefader=True, keys=True)["project_tracks"]) == 1   # a device that is off brings no key


@needs_engine
def test_a_stem_is_the_track_as_its_key_moved_it_without_the_key(tmp_path):
    programme, key = keyed_song(tmp_path)
    p = Project.new(sample_rate=48000)
    with p.transaction("test", "keyed stem"):
        p.set("project", pan_law="0+3")
        k = p.add("track", id="k", name="Key")
        p.add("clip", track=k, start=0, length=6, type="audio", file="key.wav")
        group = p.add("track", id="g", name="Bus", type="group", volume_db=-9.0)
        pad = p.add("track", id="p", name="Pad", parent=group, volume_db=-6.0)
        p.add("clip", track=pad, start=0, length=6, type="audio", file="programme.wav")
        p.add("device", track=pad, plugin={"format": "native", "kind": "compressor"}, params=COMP, sidechain=k)
    n = len(programme)
    stem = rd.stem_audio(p, tmp_path, "p", tmp_path / "stem_p.wav", seconds=3.0)[0][:n, 0]
    loud = (np.abs(key) > 0.1) & (np.abs(programme) > 0.02)
    assert -11.0 < 20 * np.log10(np.median(stem[loud] / programme[loud])) < -8.0     # ducked by the key, before the pad's own fader
    at_rest = slice(int(2.8 * 48000), int(2.9 * 48000))
    assert null_dbfs(stem[at_rest], programme[at_rest]) < -80
    spectrum = np.abs(np.fft.rfft(stem[:48000] * np.hanning(48000)))                 # 1 Hz bins
    assert spectrum[100] < 1e-4 * spectrum[1000]                                    # none of the key's 100 Hz is left in it
    bus = rd.stem_audio(p, tmp_path, "g", tmp_path / "stem_g.wav", seconds=3.0)[0][:n, 0]
    assert null_dbfs(bus, stem * 10 ** (-6.0 / 20)) < -100                           # the group: the pad after its fader, before the group's


def test_a_render_goes_on_without_plugins_that_fail_to_load_or_swallow_the_mix(tmp_path, monkeypatch):
    p = Project.new(tempo=120, sample_rate=48000)
    with p.transaction("test", "song"):
        track = p.add("track", name="Synth")
        for device in ("fine", "broken"):
            p.add("device", id=device, track=track, plugin={"format": "vst3", "bundle": f"/x/{device}.vst3", "class_name": device})
        p.add("clip", track=track, start=0, length=4, type="midi")
        p.add("device", id="mute", track="project", plugin={"format": "vst3", "bundle": "/x/mute.vst3", "class_name": "mute"})
    jobs = []

    def engine(mode, job, job_path, timeout):                  # stands in for daw_engine
        slots = [s["class_name"] for t in job["project_tracks"] for s in t["chain"]]
        jobs.append((slots, [s["class_name"] for s in job["master_chain"]]))
        if "broken" in slots:
            return {"error": "track 0: devices failed to load: the plugin rejected the bypass change"}
        if job["master_chain"]:
            return {"ok": True, "wrote_audio": False}          # the master plugin swallowed it: nothing but silence
        sf.write(job["output"], np.full((4800, 2), 0.1), 48000, subtype="FLOAT")
        return {"ok": True, "wrote_audio": True}

    monkeypatch.setattr(rd, "_run_engine", engine)
    monkeypatch.setattr(rd, "unloadable", lambda project, directory, owner, timeout=120, swallows=False:
                        ["mute"] if owner == "project" and swallows else ["broken"] if owner != "project" else [])
    strict = rd.render_project(p, tmp_path, tmp_path / "out" / "a.wav", 0.1)
    assert not strict["ok"] and "failed to load" in strict["error"]            # the default is to say so and stop
    result = rd.render_project(p, tmp_path, tmp_path / "out" / "b.wav", 0.1, tolerate=True)
    assert result["ok"] and not result["silent"] and result["left_out"] == ["broken", "mute"]
    assert jobs[-1] == (["fine"], [])                                          # rendered with what does work
    assert sorted(d["id"] for d in p.query("device") if d.get("enabled", True)) == ["broken", "fine", "mute"]   # the project itself is untouched


@needs_engine
def test_a_render_can_start_partway_through_the_song(tmp_path):
    rate = 48000
    t = np.arange(4 * rate) / rate
    sf.write(tmp_path / "ramp.wav", 0.5 * np.sin(2 * np.pi * 440 * t) * t / 4.0, rate, subtype="FLOAT")   # a level that says where it is
    p = Project.new(tempo=120, sample_rate=rate)
    with p.transaction("test", "ramp"):
        p.set("project", pan_law="0+3")
        p.add("clip", track=p.add("track", name="Ramp"), start=0.0, length=8.0, type="audio", file="ramp.wav")
    whole = sf.read(rd.render_project(p, tmp_path, tmp_path / "out" / "whole.wav", seconds=4.0)["output"])[0][:, 0]
    part = sf.read(rd.render_project(p, tmp_path, tmp_path / "out" / "part.wav", seconds=1.5, start=2.0)["output"])[0][:, 0]
    assert abs(len(part) - int(1.5 * rate)) <= 1
    assert null_dbfs(part[:len(part) - 1], whole[2 * rate:2 * rate + len(part) - 1]) < -100              # the same audio as the whole render there


@needs_engine
def test_a_clip_of_a_file_with_a_tempo_in_its_name_stops_where_the_clip_ends(tmp_path):
    """A clip keeps the place and length the song gives it. For one real sample-pack loop Tracktion
    gave the inserted clip the whole loop's length (a half-beat clip played for 28 beats); the
    engine now puts every clip back. What about that file sets it off is not known (a copy under
    another name plays right), so this file does not reproduce it: it guards the behaviour only."""
    rate = 48000
    t = np.arange(4 * rate) / rate
    sf.write(tmp_path / "Loop_140.wav", 0.5 * np.sin(2 * np.pi * 440 * t), rate, subtype="PCM_24")

    def song(p):
        p.set("project", pan_law="0+3")
        p.add("clip", track=p.add("track", name="Loop"), start=1.0, length=1.0, type="audio", file="Loop_140.wav", offset=0.25)

    audio = rendered(tmp_path, "tempo_in_name", song)[:, 0]  # the clip is 0.5 s to 1.0 s
    assert np.max(np.abs(audio[:int(0.49 * rate)])) < 1e-4
    assert np.max(np.abs(audio[int(1.01 * rate):])) < 1e-4                        # it stops at its end
    at = np.arange(int(0.6 * rate), int(0.9 * rate))
    assert null_dbfs(audio[at], 0.5 * np.sin(2 * np.pi * 440 * (at / rate - 0.5 + 0.25))) < -60   # and plays from its own offset
