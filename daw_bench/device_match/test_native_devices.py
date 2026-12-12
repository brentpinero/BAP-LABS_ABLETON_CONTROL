"""
test_native_devices.py — the engine's own devices (daw_engine/devices.h) against what the
maths says they should do. Matching them to Live's devices is a separate, measured step.

    pytest daw_bench/device_match/test_native_devices.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "daw_project"))

import match  # noqa: E402
import match_signal as signals  # noqa: E402
from test_render import DISTORTION, needs_engine  # noqa: E402


def analytic_db(sections) -> np.ndarray:
    """The response in dB at RESPONSE_HZ of cascaded (b, a) sections."""
    from scipy.signal import freqz
    total = np.zeros(len(match.RESPONSE_HZ))
    for b, a in sections:
        total += 20 * np.log10(np.abs(freqz(b, a, worN=match.RESPONSE_HZ, fs=signals.RATE)[1]))
    return total


def bell(hz, q, db):
    w, A = 2 * np.pi * hz / signals.RATE, 10 ** (db / 40)
    alpha = np.sin(w) / (2 * q)
    return [1 + alpha * A, -2 * np.cos(w), 1 - alpha * A], [1 + alpha / A, -2 * np.cos(w), 1 - alpha / A]


@pytest.fixture(scope="module")
def dry(tmp_path_factory):
    work = tmp_path_factory.mktemp("device_match")
    return work, match.through(None, None, work, "dry")


@needs_engine
def test_the_dry_render_is_the_signal_and_a_passthrough_changes_nothing(dry):
    work, audio = dry
    assert match.null_dbfs(audio, signals.build()) < -120 and match.lag(audio, signals.build()) == 0
    assert match.null_dbfs(match.through("passthrough", {}, work, "pass"), audio) < -140
    assert match.null_dbfs(match.through("eq", {"bands": []}, work, "flat_eq"), audio) < -140
    assert match.step_levels_db(audio) == pytest.approx(signals.STEP_DB, abs=0.05)


@needs_engine
def test_utility_does_what_each_setting_says(dry):
    work, audio = dry
    left, right = audio[:, 0], audio[:, 1]

    def got(name, **params):
        return match.through("utility", params, work, name)

    assert match.null_dbfs(got("gain", gain_db=-6.0), audio * 10 ** (-6 / 20)) < -120
    assert np.max(np.abs(got("mute", mute=True))) == 0
    mono = np.stack([(left + right) / 2] * 2, axis=1)
    assert match.null_dbfs(got("mono", mono=True), mono) < -120
    assert match.null_dbfs(got("width0", width=0.0), mono) < -120
    assert match.null_dbfs(got("swap", channel_mode="swap"), audio[:, ::-1]) < -120
    assert match.null_dbfs(got("left", channel_mode="left"), np.stack([left, left], axis=1)) < -120
    assert match.null_dbfs(got("invert", invert_left=True), np.stack([-left, right], axis=1)) < -120
    hard_right = np.stack([left * 0, right * np.sqrt(2)], axis=1)       # Live's law: 0 dB at centre, +3 dB at the ends
    assert match.null_dbfs(got("balance", balance=1.0), hard_right) < -120
    sides = signals.cut(got("wide", width=2.0), "sides")[:signals.RATE]     # left-only noise: mid = side
    assert np.sqrt(np.mean(sides[:, 0] ** 2)) / np.sqrt(np.mean(sides[:, 1] ** 2)) == pytest.approx(3.0, rel=1e-3)


@needs_engine
def test_compressor_follows_its_curve_makeup_and_lookahead(dry):
    work, audio = dry

    def step_gain_db(wet, step):                              # the settled gain on one of the ten stepped tones
        a = int((signals.SECTIONS["steps"][0] + 0.5 * step + 0.3) * signals.RATE)
        return float(20 * np.log10(np.sqrt(np.mean(wet[a:a + 7200, 0] ** 2)) / np.sqrt(np.mean(audio[a:a + 7200, 0] ** 2))))

    settings = {"threshold_db": -16.0, "ratio": 4.0, "knee_db": 6.0, "model": "rms", "attack_ms": 1.0, "release_ms": 30.0}
    plain = match.through("compressor", settings, work, "comp")
    assert abs(step_gain_db(plain, 0)) < 0.01                                  # -60 dB: far under the threshold
    assert step_gain_db(plain, 9) == pytest.approx(-0.75 * (-6.0 - 3.01 + 16.0), abs=0.05)      # a -6 dB sine is -9 dB RMS: 7 dB over, 4:1
    assert step_gain_db(plain, 8) == pytest.approx(-0.75 * (0.99 + 6.0) ** 2 / 24.0, abs=0.05)  # 1 dB over: inside the knee, twice 6 dB wide
    made_up = match.through("compressor", {**settings, "makeup": True}, work, "comp_makeup")
    assert step_gain_db(made_up, 0) == pytest.approx(0.7 * 16.0 * 0.75, abs=0.01)
    ahead = match.through("compressor", {**settings, "lookahead_ms": 10.0}, work, "comp_ahead")
    assert match.null_dbfs(signals.cut(ahead, "steps")[:9600], signals.cut(audio, "steps")[:9600]) < -120      # quiet steps: unchanged and on time
    assert step_gain_db(ahead, 9) == pytest.approx(step_gain_db(plain, 9), abs=0.01)
    idle = match.through("compressor", {**settings, "threshold_db": 6.0}, work, "comp_idle")
    assert match.null_dbfs(idle, audio) < -120


def test_saturator_applies_its_curve_sample_by_sample(dry):
    work, audio = dry
    half_pi = np.pi / 2
    drive = 10 ** (6 / 20)

    def got(name, **params):
        return match.through("saturator", params, work, name)

    assert match.null_dbfs(got("sat_sine", type="soft_sine", drive_db=6.0), np.sin(half_pi * np.clip(drive * audio, -1, 1))) < -110
    assert match.null_dbfs(got("sat_fold", type="sinoid_fold", drive_db=6.0), np.sin(half_pi * drive * audio)) < -110
    assert match.null_dbfs(got("sat_digital", type="digital_clip", drive_db=6.0, output_db=-6.0), np.clip(drive * audio, -1, 1) / drive) < -110
    v = np.abs(drive * audio)
    medium = np.sign(audio) * np.where(v < 1 / 3, 2 * v, np.where(v < 2 / 3, (3 - (2 - 3 * v) ** 2) / 3, 1.0))
    assert match.null_dbfs(got("sat_medium", type="medium_curve", drive_db=6.0), medium) < -110
    hard = np.arctan(10 * np.clip(drive * audio, -1, 1)) / np.arctan(10)
    assert match.null_dbfs(got("sat_hard", type="hard_curve", drive_db=6.0), hard) < -110
    analog = got("sat_analog", type="analog_clip", drive_db=6.0)
    quiet = np.abs(drive * audio) < 0.7                                         # a straight line under the knee, never past 1 above it
    assert np.max(np.abs(analog - drive * audio)[quiet]) < 1e-6 and np.max(np.abs(analog)) <= 1.0
    assert np.all(np.abs(analog)[~quiet] <= np.abs(drive * audio)[~quiet] + 1e-6)
    half = got("sat_half", type="digital_clip", drive_db=6.0, mix=0.5)
    assert match.null_dbfs(half, 0.5 * audio + 0.5 * np.clip(drive * audio, -1, 1)) < -110
    soft = got("sat_soft", type="digital_clip", drive_db=6.0, output_clip="soft")
    assert np.max(np.abs(soft)) < 0.91 and match.null_dbfs(soft[~quiet], analog[~quiet]) > -60     # the clamp's 1.0 comes out as the knee's 0.90


def test_saturator_dc_filter_takes_out_an_offset_only(dry):
    work, audio = dry
    filtered = match.through("saturator", {"type": "digital_clip", "dc_filter": True}, work, "sat_dc")
    response = match.response_db(audio, filtered)
    assert abs(response[int(np.argmin(np.abs(match.RESPONSE_HZ - 1000.0)))]) < 0.01
    assert response[0] == pytest.approx(-20 * np.log10(1 + (27.86 / match.RESPONSE_HZ[0]) ** 2), abs=0.2)     # two one-poles at 27.9 Hz


def test_an_unknown_saturator_curve_fails_the_render(tmp_path):
    with pytest.raises(RuntimeError, match="bass_shaper"):
        match.through("saturator", {"type": "bass_shaper"}, tmp_path)


def test_eq_bands_follow_the_filter_maths(dry):
    work, audio = dry
    one = match.through("eq", {"bands": [{"type": "bell", "hz": 1000, "q": 1.0, "gain_db": 6.0}]}, work, "bell")
    assert match.response_db(audio, one) == pytest.approx(analytic_db([bell(1000, 1.0, 6.0)]), abs=0.05)
    two = match.through("eq", {"scale": 0.5, "output_gain_db": -3.0, "bands": [
        {"type": "bell", "hz": 200, "q": 2.0, "gain_db": -12.0}, {"type": "bell", "hz": 5000, "q": 0.7, "gain_db": 8.0},
        {"type": "bell", "hz": 1000, "q": 1.0, "gain_db": 20.0, "on": False}]}, work, "two")
    assert match.response_db(audio, two) == pytest.approx(analytic_db([bell(200, 2.0, -6.0), bell(5000, 0.7, 4.0)]) - 3.0, abs=0.05)
    cut = match.response_db(audio, match.through("eq", {"bands": [{"type": "lowcut48", "hz": 200}]}, work, "cut"))
    at = lambda hz: cut[np.argmin(np.abs(match.RESPONSE_HZ - hz))]                       # noqa: E731
    assert at(200) == pytest.approx(-3.0, abs=0.4) and at(100) == pytest.approx(-48.0, abs=1.5) and abs(at(2000)) < 0.05
    shelf = match.response_db(audio, match.through("eq", {"bands": [{"type": "highshelf", "hz": 3000, "gain_db": -9.0}]}, work, "shelf"))
    assert shelf[-1] == pytest.approx(-9.0, abs=0.3) and abs(shelf[0]) < 0.05


@needs_engine
def test_a_builtin_device_sits_between_hosted_plugins(dry):
    work, _ = dry
    hosted = {"plugin": DISTORTION, "params": {"Drive": 0.5}}
    native = {"format": "native", "kind": "passthrough"}
    apart = match.through(None, None, work, "apart", chain=[hosted, {"plugin": native}, hosted])
    together = match.through(None, None, work, "together", chain=[hosted, hosted])
    assert match.null_dbfs(apart, together) < -100                        # two hosted chains around it, same sound
    quiet = match.through(None, None, work, "quiet", chain=[
        hosted, {"plugin": {"format": "native", "kind": "utility"}, "params": {"gain_db": -20.0}}, hosted])
    assert match.null_dbfs(quiet, together) > -40                         # and the device in the middle is heard


def test_an_unknown_builtin_device_is_refused_before_the_engine_runs(tmp_path):
    with pytest.raises(Exception, match="no built-in device called 'reverb9'"):
        match.through("reverb9", {}, tmp_path)


@needs_engine
def test_an_unknown_compressor_model_fails_the_render(tmp_path):
    with pytest.raises(RuntimeError, match="expand"):
        match.through("compressor", {"model": "expand"}, tmp_path)


def test_an_unknown_band_type_fails_the_render(tmp_path):
    with pytest.raises(RuntimeError):
        match.through("eq", {"bands": [{"type": "tilt", "hz": 1000}]}, tmp_path)


@needs_engine
def test_a_ducker_fades_out_ahead_of_each_hit_of_its_key_holds_and_lets_go(tmp_path):
    from scipy.signal import hilbert
    rate, t = signals.RATE, np.arange(signals.RATE * 3) / signals.RATE
    programme = 0.25 * np.sin(2 * np.pi * 1000 * t)
    key = np.zeros_like(t)
    key[rate:rate + rate // 200] = 0.5 * np.sin(2 * np.pi * 1000 * t[:rate // 200])               # a 5 ms burst at 1 s
    tail = t[:int(0.3 * rate)]
    key[2 * rate:2 * rate + len(tail)] = 0.5 * np.sin(2 * np.pi * 55 * tail) * np.exp(-tail / 0.06)   # a kick at 2 s, ringing for 0.3 s
    for name, x in (("programme", programme), ("key", key)):
        signals.write(tmp_path / f"{name}.wav", np.stack([x, x], axis=1))

    def gain(params, keyed=True):
        out = match.through("ducker", params, tmp_path, f"duck_{len(params)}_{keyed}", source=tmp_path / "programme.wav",
                            key=tmp_path / "key.wav" if keyed else None)[:len(t), 0]
        return np.abs(hilbert(out)) / np.abs(hilbert(programme))

    def at(g, seconds):
        return g[int(round(seconds * rate))]

    g = gain({"hold_ms": 40.0, "release_ms": 125.0})
    assert at(g, 0.985) == pytest.approx(1.0, abs=0.01)                    # untouched until 10 ms before the hit
    assert at(g, 0.995) == pytest.approx(0.5, abs=0.05)                    # halfway down the fade
    assert max(at(g, 1.002), at(g, 1.038)) < 0.01                          # silent through the hold
    assert at(g, 1.040 + 0.0625) == pytest.approx(0.5, abs=0.02)           # halfway back
    assert at(g, 1.170) == pytest.approx(1.0, abs=0.01)
    assert at(g, 2.020) < 0.01 and np.min(g[int(2.17 * rate):int(2.9 * rate)]) > 0.99   # one hit for the kick: its ringing is not another
    half = gain({"hold_ms": 40.0, "release_ms": 125.0, "amount": 0.5})
    assert at(half, 1.020) == pytest.approx(0.5, abs=0.01)
    assert np.max(np.abs(gain({"hold_ms": 40.0}, keyed=False)[rate // 10:-rate // 10] - 1.0)) < 1e-3   # no key: it passes the audio


@needs_engine
def test_a_ducker_fires_on_every_hit_of_a_roll_but_not_within_its_lockout_or_under_its_threshold(tmp_path):
    """The trigger rule read from Live with a probe key: hits ringing into each other 105 ms apart
    all fire; a second hit 60 ms on does not; a hit under -34 dBFS does not; soon after a hit, a
    quieter one must beat what is left of it."""
    from scipy.signal import hilbert
    rate, t = signals.RATE, np.arange(signals.RATE * 6) / signals.RATE
    programme = 0.25 * np.sin(2 * np.pi * 1000 * t)
    key = np.zeros_like(t)
    tail = t[:int(0.4 * rate)]
    kick = 0.4 * np.sin(2 * np.pi * 55 * tail) * np.exp(-tail / 0.12)          # rings well past the next hit
    kick[:48] += 0.2 * np.hanning(48)                                           # with a click on its front
    roll = [1.0 + 0.105 * n for n in range(6)]
    for at in roll:
        key[int(at * rate):int(at * rate) + len(kick)] += kick

    def hit(at, db):
        n = rate // 200
        key[int(at * rate):int(at * rate) + n] += 10 ** (db / 20) * np.sin(2 * np.pi * 1000 * t[:n])

    hit(3.0, -6), hit(3.06, -6)                                                 # the second is inside the lockout
    hit(4.0, -40)                                                               # under the threshold
    hit(4.5, -12), hit(4.65, -26)                                               # too quiet so soon after the last
    hit(5.2, -12), hit(5.35, -16)                                               # loud enough
    for name, x in (("programme", programme), ("key", key)):
        signals.write(tmp_path / f"{name}.wav", np.stack([x, x], axis=1))
    out = match.through("ducker", {"hold_ms": 40.0, "release_ms": 125.0}, tmp_path, "roll", source=tmp_path / "programme.wav",
                        key=tmp_path / "key.wav")[:len(t), 0]
    g = np.abs(hilbert(out)) / np.abs(hilbert(programme))
    silent = g < 0.02
    fired = (np.nonzero(silent[1:] & ~silent[:-1])[0] + 1) / rate
    assert fired == pytest.approx(roll + [3.0, 4.5, 5.2, 5.35], abs=0.004)
