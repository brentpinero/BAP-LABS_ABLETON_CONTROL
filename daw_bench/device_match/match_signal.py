"""
match_signal.py — the test signal every device is measured with, in Live and in the clone.

    python daw_bench/device_match/match_signal.py out.wav

One 34 s stereo file at 48 kHz, the same every time (seeded). SECTIONS names each part and
where it sits, so a measurement can cut out the part it needs:

    click    one sample, to line recordings up
    sweep    20 Hz to 20 kHz, for frequency response and (through a shaper) harmonics
    noise    pink noise, for band levels
    steps    1 kHz at ten levels 6 dB apart, for a compressor's static curve
    burst    1 kHz quiet, loud, quiet, for attack and release
    drums    a synthetic kick, snare and hat pattern, for how dynamics feel on a loop
    bass     four low saw notes
    sides    noise on the left only, then the right only, for width and balance
    tail     silence, for reverb and echo tails
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

RATE = 48000
SECTIONS = {"click": (0.5, 0.6), "sweep": (1.0, 7.0), "noise": (7.5, 10.5), "steps": (11.0, 16.0),
            "burst": (16.5, 20.5), "drums": (21.0, 25.0), "bass": (25.5, 29.5), "sides": (30.0, 32.0),
            "tail": (32.0, 34.0)}
SECONDS = 34.0
STEP_DB = [-60 + 6 * i for i in range(10)]           # the levels of the "steps" section, 0.5 s each
BURST_DB = (-30.0, -6.0, -30.0)                      # held for 1 s, 1 s, 2 s
SWEEP_HZ = (20.0, 20000.0)


def db(x: float) -> float:
    return 10.0 ** (x / 20.0)


def _fade(x: np.ndarray, ms: float = 10.0) -> np.ndarray:
    n = int(RATE * ms / 1000)
    ramp = np.linspace(0.0, 1.0, n)
    x = x.copy()
    x[:n] *= ramp
    x[-n:] *= ramp[::-1]
    return x


def sweep(seconds: float = 6.0) -> np.ndarray:
    """A log sweep at -12 dBFS peak."""
    t = np.arange(int(seconds * RATE)) / RATE
    lo, hi = SWEEP_HZ
    k = np.log(hi / lo)
    return _fade(db(-12) * np.sin(2 * np.pi * lo * seconds / k * (np.exp(t / seconds * k) - 1.0)))


def pink(seconds: float, rng: np.random.Generator, rms_db: float = -18.0) -> np.ndarray:
    n = int(seconds * RATE)
    spectrum = np.fft.rfft(rng.standard_normal(n))
    spectrum[1:] /= np.sqrt(np.arange(1, len(spectrum)))
    spectrum[0] = 0
    x = np.fft.irfft(spectrum, n)
    return _fade(x * db(rms_db) / np.sqrt(np.mean(x ** 2)))


def _tone(seconds: float, level_db: float, hz: float = 1000.0) -> np.ndarray:
    return db(level_db) * np.sin(2 * np.pi * hz * np.arange(int(seconds * RATE)) / RATE)


def drums(rng: np.random.Generator) -> np.ndarray:
    """Two bars at 120 BPM: kick on the beats, snare on 2 and 4, hats on the eighths."""
    out = np.zeros(int(4.0 * RATE))

    def hit(at: float, x: np.ndarray):
        i = int(at * RATE)
        out[i:i + len(x)] += x[:len(out) - i]

    t = np.arange(int(0.3 * RATE)) / RATE
    kick = 0.7 * np.sin(2 * np.pi * (45 * t + 60 * 0.03 * (1 - np.exp(-t / 0.03)))) * np.exp(-t / 0.09)
    snare = 0.35 * (rng.standard_normal(len(t)) * np.exp(-t / 0.05) + np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.04))
    hat = 0.12 * np.diff(rng.standard_normal(int(0.05 * RATE) + 1)) * np.exp(-np.arange(int(0.05 * RATE)) / RATE / 0.012)
    for beat in range(8):
        hit(beat * 0.5, kick)
        if beat % 2:
            hit(beat * 0.5, snare)
        hit(beat * 0.5, hat)
        hit(beat * 0.5 + 0.25, hat)
    return out * (db(-3) / np.max(np.abs(out)))             # peaks at -3 dBFS


def bass() -> np.ndarray:
    """Four 1 s saw notes (A1, C2, G1, A1) peaking at -12 dBFS, band-limited by adding harmonics."""
    t = np.arange(RATE) / RATE
    notes = []
    for hz in (55.0, 65.41, 49.0, 55.0):
        saw = sum(np.sin(2 * np.pi * hz * h * t) / h for h in range(1, int(8000 / hz)))
        notes.append(_fade(saw * np.exp(-t / 0.8)))
    out = np.concatenate(notes)
    return out * (db(-12) / np.max(np.abs(out)))


def build() -> np.ndarray:
    """The whole signal, shape (frames, 2)."""
    rng = np.random.default_rng(20261205)
    out = np.zeros((int(SECONDS * RATE), 2))

    def put(name: str, x: np.ndarray, channels=(0, 1)):
        i = int(SECTIONS[name][0] * RATE)
        for c in channels:
            out[i:i + len(x), c] = x

    put("click", np.array([0.5]))
    put("sweep", sweep())
    put("noise", pink(3.0, rng))
    put("steps", np.concatenate([_fade(_tone(0.5, level), 2.0) for level in STEP_DB]))
    put("burst", np.concatenate([_tone(seconds, level) for seconds, level in zip((1.0, 1.0, 2.0), BURST_DB)]))
    put("drums", drums(rng))
    put("bass", bass())
    side = pink(1.0, rng)
    put("sides", side, channels=(0,))
    out[int(31.0 * RATE):int(31.0 * RATE) + len(side), 1] = side
    return out


def write(path: str | Path, audio: np.ndarray | None = None) -> Path:
    import soundfile as sf
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), build() if audio is None else audio, RATE, subtype="PCM_24")
    return path


# ---- for devices that act on a key from another track (a ducker, keyed compression) ----------
KEY_SECTIONS = {"kicks": (1.0, 7.0), "levels": (7.5, 10.5), "lengths": (11.0, 16.0), "long": (16.5, 20.5),
                "noise": (21.0, 25.0), "low": (25.5, 29.5), "clicks": (30.0, 32.0)}
KEY_LEVELS_DB = (0.0, -6.0, -12.0, -18.0, -24.0, -30.0)      # 100 ms bursts, one every 0.5 s
KEY_LENGTHS_MS = (1.0, 5.0, 20.0, 100.0, 500.0)              # bursts at -6 dBFS, one a second
STEADY_DB = -12.0


def steady() -> np.ndarray:
    """The programme a key acts on: a 1 kHz tone at one level, so the gain can be read off it."""
    t = np.arange(int(SECONDS * RATE)) / RATE
    x = 10 ** (STEADY_DB / 20) * np.sin(2 * np.pi * 1000.0 * t)
    x[:int(0.25 * RATE)] = 0.0
    x[int((SECONDS - 0.25) * RATE):] = 0.0
    return np.stack([x, x], axis=1)


def key() -> np.ndarray:
    """The key: kick-like hits, bursts at stepped levels and lengths, one long burst (hold and
    release), gated noise, a low tone (how much the follower ripples) and single-sample clicks."""
    out = np.zeros(int(SECONDS * RATE))
    rng = np.random.default_rng(11)

    def put(at: float, x: np.ndarray) -> None:
        out[int(at * RATE):int(at * RATE) + len(x)] += x

    def burst(seconds: float, level_db: float, hz: float = 1000.0) -> np.ndarray:
        t = np.arange(max(1, int(round(seconds * RATE)))) / RATE
        return 10 ** (level_db / 20) * np.sin(2 * np.pi * hz * t)

    t = np.arange(int(0.3 * RATE)) / RATE
    kick = 0.5 * np.sin(2 * np.pi * (55.0 * t + 40.0 * 0.03 * (1 - np.exp(-t / 0.03)))) * np.exp(-t / 0.06)
    for n in range(12):
        put(KEY_SECTIONS["kicks"][0] + 0.5 * n, kick)
    for n, level in enumerate(KEY_LEVELS_DB):
        put(KEY_SECTIONS["levels"][0] + 0.5 * n, burst(0.1, level))
    for n, ms in enumerate(KEY_LENGTHS_MS):
        put(KEY_SECTIONS["lengths"][0] + 1.0 * n, burst(ms / 1000.0, -6.0))
    put(KEY_SECTIONS["long"][0], burst(2.0, -6.0))
    for n in range(8):
        put(KEY_SECTIONS["noise"][0] + 0.5 * n, pink(0.25, rng))
    put(KEY_SECTIONS["low"][0], burst(2.0, -6.0, 60.0))
    for n in range(2):
        put(KEY_SECTIONS["clicks"][0] + n, np.array([0.9]))
    return np.stack([out, out], axis=1)


def midi_pattern() -> list:
    """The notes an instrument is recorded with: (pitch, start beat, length in beats, velocity) at
    120 BPM. Single hits, a velocity ladder, a pitch ladder, pairs closing in on each other (does
    a new note cut the last?), a very short and a long note (trigger or gate?), two pitches at once,
    a roll 105 ms apart, and a kick pattern with ghost notes."""
    notes = [(60, b, 0.25, 100) for b in (2, 4, 6)]
    notes += [(60, 8 + 2 * i, 0.25, v) for i, v in enumerate((127, 100, 64, 32, 1))]
    notes += [(p, 18 + 2 * i, 0.25, 100) for i, p in enumerate((48, 53, 57, 58, 60, 72))]
    for beat, gap in ((30, 0.125), (32, 0.25), (34, 0.5), (36, 1.0)):
        notes += [(60, beat, 0.1, 100), (60, beat + gap, 0.1, 100)]
    notes += [(60, 38, 0.03125, 100), (60, 40, 1.75, 100)]
    notes += [(60, 42, 0.25, 100), (64, 42.125, 0.25, 100)]
    notes += [(57, 44 + 0.21 * i, 0.1, 100) for i in range(8)]
    for beat in range(48, 60):
        notes.append((57, beat, 0.25, 110 if beat % 4 == 0 else 96))
        if beat % 2:
            notes.append((57, beat + 0.75, 0.2, 60))
    return notes


# A key that asks a triggered device what it counts as a hit. One event every 1.1 s from 1 s on:
# (what, value). A "hit" is 5 ms of 1 kHz at -6 dBFS unless said otherwise.
PROBE_EVENTS = (
    [("pair_gap_ms", g) for g in (20, 40, 60, 80, 100, 130, 160, 200, 300)]       # two equal hits, this far apart
    + [("second_db", d) for d in (-20, -12, -6, 6)]                                 # a second hit 150 ms on, this much louder
    + [("level_db", d) for d in (-36, -42, -48, -54, -60, -70)]                     # one hit at this level
    + [("over_bed_db", d) for d in (3, 6, 12, 20)]                                  # a hit this far above a 1 kHz bed at -26 dBFS that started 400 ms before
    + [("fade_in_ms", f) for f in (5, 20, 50, 100, 200)]                            # a 400 ms tone at -6 dBFS that fades in over this long
)
PROBE_STEP = 1.1


def key_probe() -> np.ndarray:
    out = np.zeros(int(SECONDS * RATE))

    def tone(seconds: float, level_db: float) -> np.ndarray:
        t = np.arange(int(round(seconds * RATE))) / RATE
        return 10 ** (level_db / 20) * np.sin(2 * np.pi * 1000.0 * t)

    def put(at: float, x: np.ndarray) -> None:
        out[int(round(at * RATE)):int(round(at * RATE)) + len(x)] += x

    for n, (what, value) in enumerate(PROBE_EVENTS):
        at = 1.0 + PROBE_STEP * n
        if what == "pair_gap_ms":
            put(at, tone(0.005, -6.0))
            put(at + value / 1000.0, tone(0.005, -6.0))
        elif what == "second_db":
            put(at, tone(0.005, -12.0))
            put(at + 0.150, tone(0.005, -12.0 + value))
        elif what == "level_db":
            put(at, tone(0.005, value))
        elif what == "over_bed_db":
            put(at - 0.4, tone(0.8, -26.0))
            put(at, tone(0.005, -26.0 + value) * (10 ** (value / 20) - 1) / 10 ** (value / 20))   # bed + this = `value` above the bed
        else:
            x = tone(0.4, -6.0)
            ramp = int(value / 1000.0 * RATE)
            x[:ramp] *= np.linspace(0.0, 1.0, ramp)
            put(at, x)
    assert 1.0 + PROBE_STEP * len(PROBE_EVENTS) < SECONDS
    return np.stack([out, out], axis=1)


def cut(audio: np.ndarray, name: str, rate: int = RATE) -> np.ndarray:
    """The named section of a recording that starts where the signal starts."""
    start, end = SECTIONS[name]
    return audio[int(start * rate):int(end * rate)]


if __name__ == "__main__":
    print(write(sys.argv[1] if len(sys.argv) > 1 else "test_signal.wav"))
