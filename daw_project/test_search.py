"""
test_search.py — scoring a candidate against the set (fit.py) and trying many (search.py).

    pytest daw_project/test_search.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent  # noqa: E402
import fit  # noqa: E402
import render as rd  # noqa: E402
import search as sr  # noqa: E402
from project import Project, ProjectError  # noqa: E402

needs_engine = pytest.mark.skipif(not rd.ENGINE.exists(), reason="daw_engine is not built")
RATE = 48000
A_MINOR = [(57, 0, 1, 100), (60, 1, 1, 100), (64, 2, 1, 100), (62, 3, 1, 100), (57, 4, 2, 100), (59, 6, 1, 100), (55, 7, 1, 100),
           (53, 8, 2, 100), (52, 10, 2, 100), (45, 12, 4, 100)]


def song(tmp_path=None) -> Project:
    """Four bars in A minor at 120: chords over a bass that walks A, F, C, G, and a kick on every beat."""
    p = Project.new(tempo=120, sample_rate=RATE)
    with p.transaction("test", "song"):
        p.set("project", pan_law="0+3")
        keys = p.add("track", id="keys", name="Keys")
        clip = p.add("clip", track=keys, start=0, length=16, type="midi")
        for bar, (root, third, fifth) in enumerate(((57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62))):
            for pitch in (root - 12, root, third, fifth):
                p.add("note", clip=clip, pitch=pitch, start=bar * 4.0, length=4.0, velocity=90)
        kick = p.add("track", id="kick", name="Kick")
        if tmp_path is not None:
            t = np.arange(int(0.2 * RATE)) / RATE
            sf.write(tmp_path / "kick.wav", 0.8 * np.sin(2 * np.pi * 60 * t) * np.exp(-t * 25), RATE, subtype="FLOAT")
            sf.write(tmp_path / "pluck.wav", 0.5 * np.sin(2 * np.pi * 261.63 * t) * np.exp(-t * 12), RATE, subtype="FLOAT")
            p.add("device", track=kick, plugin={"format": "native", "kind": "sampler"}, params={"file": "kick.wav"})
        beat = p.add("clip", track=kick, start=0, length=16, type="midi")
        for n in range(16):
            p.add("note", clip=beat, pitch=60, start=float(n), length=0.25, velocity=110)
    return p


def test_the_key_is_read_from_the_sets_own_notes():
    assert fit.key_of(A_MINOR)["name"] == "A minor"
    c_major = [(p, i, 1, 100) for i, p in enumerate((60, 62, 64, 65, 67, 69, 71, 72, 67, 64, 60))]
    assert fit.key_of(c_major)["name"] == "C major" and fit.key_of(c_major)["confidence"] > 0
    assert fit.key_of([(p + 3, at, n, v) for p, at, n, v in c_major])["name"] == "D# major"
    nothing = fit.key_of([(60, 0, 1, 100)])
    assert nothing["name"] is None and nothing["confidence"] == 0.0 and len(nothing["scale"]) == 12      # too little: nothing is ruled out


def test_harmony_leaves_the_drums_out_and_finds_each_bars_root():
    p = song()
    found = fit.harmony(p, 0, 16)
    assert found["scale"] == (0, 2, 4, 5, 7, 9, 11) and found["roots"] == [9, 5, 0, 7]   # the white notes; A, F, C, G
    assert found["notes"] == 16                                                   # the kick's notes are not pitches
    assert fit.harmony(p, 4, 12)["roots"] == [5, 0] and fit.harmony(p, 4, 12)["scale"] == found["scale"]   # the key is the whole set's
    with p.transaction("test", "mute"):
        p.set("keys", mute=True)
    assert fit.harmony(p, 0, 16)["name"] is None


def test_the_groove_is_where_the_audio_has_its_hits():
    click = np.zeros(RATE * 4)                                                    # two bars at 120
    for beat in range(8):
        click[int(beat * 0.5 * RATE):int(beat * 0.5 * RATE) + 200] = 0.8          # a hit on every beat
    for bar in range(2):
        at = int((bar * 2.0 + 0.75) * RATE)                                       # and a quieter one on the "and" of two
        click[at:at + 200] = 0.3
    weights = fit.groove(click, RATE, 120.0)
    assert [i for i, w in enumerate(weights) if w > 0.4] == [0, 4, 8, 12]       # the very first hit has no silence before it to rise from
    tone = 0.3 * np.sin(2 * np.pi * 110 * np.arange(RATE * 2) / RATE)
    assert min(fit.groove(tone, RATE, 120.0)) > 0.9                              # a steady tone has no hit anywhere, the first step included
    assert 0.05 < weights[6] < 0.6 and max(weights[i] for i in (1, 2, 3, 5, 7)) < 0.02
    assert fit.groove(np.zeros(RATE), RATE, 120.0) == [1.0] * 16


def test_notes_are_scored_against_key_roots_groove_and_register():
    context = fit.harmony(song(), 0, 16)
    on_beats = [1.0 if i % 4 == 0 else 0.1 for i in range(16)]
    good = [(33, 0, 1, 100), (33, 2, 1, 100), (29, 4, 1, 100), (29, 6, 1, 100), (36, 8, 1, 100), (36, 10, 1, 100), (31, 12, 1, 100), (31, 14, 1, 100)]
    a = fit.score_notes(good, context, on_beats, "bass", bars=4)
    assert (a["in_key"], a["on_roots"], a["register"], a["density"]) == (1.0, 1.0, 1.0, 1.0) and a["on_groove"] == 1.0
    wrong_key = fit.score_notes([(p + 1, at, n, v) for p, at, n, v in good], context, on_beats, "bass", bars=4)
    assert wrong_key["in_key"] < 0.6 and wrong_key["on_roots"] == 0.0
    off_grid = fit.score_notes([(p, at + 0.11, n, v) for p, at, n, v in good], context, on_beats, "bass", bars=4)
    assert off_grid["on_groove"] < 0.2 * a["on_groove"] + 0.2
    off_beats = fit.score_notes([(p, at + 0.25, n, v) for p, at, n, v in good], context, on_beats, "bass", bars=4)
    assert 0.5 < off_beats["on_groove"] < 0.6                                     # on the grid, but where the set has no hits
    assert fit.score_notes([(p + 36, at, n, v) for p, at, n, v in good], context, on_beats, "bass", bars=4)["register"] == 0.0
    assert fit.score_notes(good * 12, context, on_beats, "bass", bars=4)["density"] < 0.5
    assert fit.score_notes(good[:1], context, on_beats, "arp", bars=4)["density"] < 0.1                # an arp of one note is empty
    triplets = fit.score_notes([(33, n / 3, 0.2, 100) for n in range(12)], context, [1.0] * 16, "bass", bars=1)
    assert 0.3 < triplets["on_groove"] < 0.8                                                           # off the sixteenths, not worthless
    assert fit.score_notes([], context)["notes"] == 0
    assert fit.total(a) == 1.0 and fit.total(wrong_key) < fit.total(a) and fit.total({}) == 0.0


def test_audio_is_scored_for_level_and_for_room_in_the_mix():
    t = np.arange(RATE * 3) / RATE
    low = (0.5 * np.sin(2 * np.pi * 70 * t))[:, None].repeat(2, axis=1)
    high = (0.1 * np.sin(2 * np.pi * 3000 * t))[:, None].repeat(2, axis=1)
    apart = fit.score_audio(high, low, RATE)
    assert apart["clear"] > 0.95 and apart["level"] == 1.0 and -14 < apart["lu_under_mix"] < -3
    same = fit.score_audio(0.2 * low, low, RATE)
    assert same["clear"] < 0.05                                                   # all of it where the mix already is
    assert fit.score_audio(4 * high, low, RATE)["level"] < 0.5                     # louder than the whole mix
    assert fit.score_audio(0.01 * high, low, RATE)["level"] < 0.5                  # buried
    assert fit.score_audio(np.zeros_like(low), low, RATE) == {"level": 0.0, "clear": 0.0, "silent": True}


def test_variety_tells_a_new_idea_from_the_same_one():
    line = [(36, 0, 1, 100), (36, 2, 1, 100), (41, 4, 1, 100), (43, 6, 1, 100)]
    assert fit.variety(line, line) == 0.0
    assert fit.variety(line, [(p + 12, at, n, v) for p, at, n, v in line]) == 0.0                     # an octave up is the same idea
    assert fit.variety(line, [(p, at + 1, n, v) for p, at, n, v in line]) == 1.0
    assert 0.0 < fit.variety(line, line[:3] + [(48, 6, 1, 100)]) < 0.5


def results(totals, names=None):
    return [{"name": (names or [f"c{i}" for i in range(len(totals))])[i], "total": t, "candidate": {"notes": [(36 + i, i, 1, 100)]}}
            for i, t in enumerate(totals)]


def test_the_options_offered_are_good_and_unlike_each_other():
    line = [(36, 0, 1, 100), (36, 2, 1, 100), (41, 4, 1, 100)]
    tried = [{"name": "best", "total": 0.9, "candidate": {"notes": line}},
             {"name": "its twin", "total": 0.89, "candidate": {"notes": [(p + 12, at, n, v) for p, at, n, v in line]}},
             {"name": "another idea", "total": 0.8, "candidate": {"notes": [(43, 1, 1, 100), (38, 3, 1, 100)]}},
             {"name": "failed", "total": 0.0, "candidate": {"notes": line}, "error": "x"}]
    assert [r["name"] for r in sr.pick(tried, keep=2)] == ["best", "another idea"]
    assert [r["name"] for r in sr.pick(tried, keep=2, variety_weight=0.0)] == ["best", "its twin"]
    assert [r["name"] for r in sr.pick(tried, keep=5)] == ["best", "another idea", "its twin"]         # a failure is never offered


def test_the_search_is_settled_once_more_tries_stop_changing_the_best():
    early = results([0.9, 0.8, 0.7, 0.5, 0.4])
    assert sr.settled(early, keep=3, patience=10)["settled"] is False             # the best three are right, but too soon to say
    later = early + results([0.3] * 10, names=[f"d{i}" for i in range(10)])
    state = sr.settled(later, keep=3, patience=10)
    assert state == {"settled": True, "unchanged_for": 12, "lead": 0.2, "tried": 15, "best": ["c0", "c1", "c2"]}
    upset = later + results([0.95], names=["late"])
    assert sr.settled(upset, keep=3, patience=10)["settled"] is False and sr.settled(upset)["best"][0] == "late"
    close = results([0.9, 0.8, 0.7, 0.695]) + results([0.1] * 12, names=[f"d{i}" for i in range(12)])
    assert sr.settled(close, keep=3, patience=10)["settled"] is False             # the third barely leads the fourth


@needs_engine
def test_candidates_are_rendered_alone_scored_and_the_project_is_left_as_it_was(tmp_path):
    p = song(tmp_path)
    before = p.dumps()
    search = sr.Search(p, tmp_path, 4.0, 12.0, workers=3)                          # bars 2 and 3: roots F and C
    pluck = {"devices": [{"plugin": {"format": "native", "kind": "sampler"}, "params": {"file": "pluck.wav", "root": 60}}]}
    fits = {"name": "fits", "role": "bass", "sound": pluck, "notes": [(41, 0, 1, 100), (41, 2, 1, 100), (36, 4, 1, 100), (36, 6, 1, 100)]}
    clashes = {"name": "clashes", "role": "bass", "sound": pluck, "notes": [(42, 0.3, 1, 100), (44, 2.3, 1, 100), (37, 4.3, 1, 100), (39, 6.3, 1, 100)]}
    borrowed = {"name": "borrowed", "role": "any", "sound": {"like": "kick"}, "notes": [(60, n, 0.25, 100) for n in range(8)]}
    no_sound = {"name": "no sound", "sound": {"like": "keys"}, "notes": [(60, 0, 1, 100)]}
    found = {r["name"]: r for r in search.run([fits, clashes, borrowed, no_sound])}
    context = search.context()
    assert context["harmony"]["scale"] == (0, 2, 4, 5, 7, 9, 11) and context["harmony"]["roots"] == [5, 0]
    assert [i for i, w in enumerate(context["groove"]) if w > 0.5] == [0, 4, 8, 12]                 # the kick, heard in the render
    assert len(context["audio"]) == int(4.0 * RATE)                                                 # 8 beats at 120
    assert found["fits"]["total"] > found["clashes"]["total"] + 0.2
    assert found["fits"]["scores"]["in_key"] == 1.0 and found["fits"]["scores"]["on_roots"] == 1.0 and not found["fits"]["scores"].get("silent")
    assert "suggested_volume_db" in found["fits"] and "lu_under_mix" in found["fits"]["scores"]
    assert found["borrowed"]["total"] > 0                                                           # a sound taken from a track of the set
    assert "no device that plays" in found["no sound"]["error"] and found["no sound"]["total"] == 0.0
    assert p.dumps() == before                                                                      # nothing was written to the project
    assert [r["name"] for r in sr.pick(list(found.values()), keep=2)][0] == "fits"
    assert search.timings["candidates"] == 4 and search.per_minute() > 0
    again = sr.Search(p, tmp_path, 4.0, 12.0)
    again.context()
    assert np.array_equal(again.context()["audio"], context["audio"])                               # the context is kept, not rendered twice
    assert again.context()["left_out"] == context["left_out"] == []
    with pytest.raises(ProjectError):
        sr.Search(p, tmp_path, 8.0, 8.0)


def test_candidates_from_a_script_are_checked_before_anything_is_rendered():
    good = {"name": "a", "role": "bass", "sound": {"like": "kick"}, "notes": [[36, 0, 1, 100]], "volume_db": -6}
    assert sr.checked([good], 8.0) == [{"name": "a", "role": "bass", "notes": [(36, 0.0, 1.0, 100.0)], "sound": {"like": "kick"}, "volume_db": -6.0}]
    assert sr.checked([{**good, "role": "banjo"}], 8.0)[0]["role"] == "any"
    for bad in ([], [good] * (sr.MAX_CANDIDATES + 1), ["x"], [{**good, "notes": [[36, 0, 1]]}], [{**good, "notes": [[36, 9.0, 1, 100]]}],
                [{**good, "notes": [[200, 0, 1, 100]]}], [{**good, "notes": [[36, float("nan"), 1, 100]]}], [{**good, "notes": [[36, 0, 0, 100]]}],
                [{**good, "sound": {}}], [{**good, "sound": "kick"}], [{**good, "notes": [[36, 0, 1, 100]] * (sr.MAX_NOTES + 1)}]):
        with pytest.raises(ProjectError):
            sr.checked(bad, 8.0)


def test_the_two_tool_api_lists_the_search_methods():
    names = {entry["name"] for entry in agent.api_index()}
    assert {"section", "try_parts", "add_part"} <= names
    assert {"section_context", "try_parts"} <= set(agent.HOST_OPS)


@needs_engine
def test_a_script_reads_the_section_tries_parts_and_keeps_the_best(tmp_path):
    song(tmp_path).save(tmp_path)
    code = '''
here = song.section(4, 12)
pluck = {"devices": [{"plugin": {"format": "native", "kind": "sampler"}, "params": {"file": "pluck.wav", "root": 60}}]}
lines = [{"name": f"line {i}", "role": "bass", "sound": pluck,
          "notes": [(36 + (root - 36) % 12 + shift, bar * 4 + beat * 2, 1, 100) for bar, root in enumerate(here["roots"]) for beat in range(2)]}
         for i, shift in enumerate((0, 1, 6))]
lines.append({"name": "borrowed", "sound": {"like": "Kick"}, "notes": [(60, n, 0.25, 100) for n in range(8)]})
found = song.try_parts(4, 12, lines, keep=2)
best = found["results"][found["offered"][0]]
track = song.add_part(best["candidate"], 4, 12, best.get("suggested_volume_db"))
result = {"roots": here["roots"], "scale": here["scale"], "sounds": [s["track"] for s in here["sounds"]],
          "totals": [r["total"] for r in found["results"]], "offered": found["offered"], "best": best["name"],
          "track": track, "notes": len(song.notes(song.clips(track)[0]["id"])), "settled": found["settled"]["settled"],
          "errors": [r.get("error") for r in found["results"]]}
'''
    out = agent.execute(tmp_path, code, label="a bass line for bars 2 and 3")
    assert out["ok"] and out["committed"], out.get("error")
    r = out["result"]
    assert r["roots"] == [5, 0] and r["sounds"] == ["kick"] and r["errors"] == [None] * 4      # "Kick": a sound borrowed by track name
    assert r["best"] == "line 0" and r["offered"][0] == 0 and r["totals"][0] > max(r["totals"][1:3]) + 0.1
    assert r["notes"] == 4 and r["settled"] is False              # four tries are too few to call it settled
    saved = Project.load(tmp_path)
    added = saved.get(r["track"])
    assert added["name"] == "line 0" and len(saved.query("device", track=r["track"])) == 1
    assert saved.query("clip", track=r["track"])[0]["start"] == 4.0
    dry = agent.execute(tmp_path, "result = song.try_parts(4, 12, [{'name': 'x', 'sound': {'like': 'kick'}, 'notes': [(60, 0, 1, 100)]}])['results'][0]['total']", dry_run=True)
    assert dry["ok"] and dry["result"] > 0 and not dry["committed"]
    bad = agent.execute(tmp_path, "song.try_parts(4, 12, [{'name': 'x', 'sound': {'devices': [{'plugin': {'format': 'vst3', 'bundle': '/tmp/evil.vst3'}}]}, 'notes': [(60, 0, 1, 100)]}])")
    assert not bad["ok"] and "evil" in bad["error"]               # a plugin path from a script is checked before any engine starts


def test_a_song_the_search_cannot_read_bars_or_time_from_is_refused_not_looped_over(tmp_path):
    for field, value in (("time_sig", [0, 4]), ("time_sig", [4, 0]), ("time_sig", []), ("tempo", 0)):
        p = song()
        p.records["project"][field] = value                 # past the document's own checks, as a damaged file would be
        with pytest.raises(ProjectError):
            sr.Search(p, tmp_path, 0.0, 16.0)
    with pytest.raises(ProjectError):
        sr.Search(song(), tmp_path, 0.0, 1e6)               # hours of audio are not a section
    with pytest.raises(ProjectError):
        sr.checked([{"name": "x", "notes": [[60, 0, 1, 100]], "sound": {"devices": [{"plugin": "x"}]}}], 8.0)
    same = {"name": "twin", "total": 0.5, "candidate": {"notes": [(36, 0, 1, 100)]}}
    assert len({id(r) for r in sr.pick([dict(same), dict(same)], keep=2)}) == 2


def test_the_section_is_read_as_written_and_a_part_is_scored_against_its_own_tones():
    p = Project.new(tempo=126)
    with p.transaction("test", "a riff on two neighbouring notes, traded between sounds"):
        for n, (name, state) in enumerate((("stab a", "sha256:aaaaaa11"), ("stab b", "sha256:bbbbbb22"))):
            t = p.add("track", name=name)
            p.add("device", track=t, plugin={"format": "vst3", "bundle": "/x/Serum2.vst3", "class_name": "Serum 2"}, state=state)
            c = p.add("clip", track=t, start=0.0, length=16.0, type="midi")
            for bar in range(4):
                p.add("note", clip=c, pitch=27, start=bar * 4.0 + n * 2.0, length=1.0, velocity=100)       # D#
                p.add("note", clip=c, pitch=28, start=bar * 4.0 + n * 2.0 + 1.0, length=0.5, velocity=100)  # E, a semitone up
        drums = p.add("track", name="Kick")
        c = p.add("clip", track=drums, start=0.0, length=16.0, type="midi")
        for beat in range(16):
            p.add("note", clip=c, pitch=60, start=float(beat), length=0.25, velocity=110)
        p.add("clip", track=p.add("track", name="vocal"), start=0.0, length=16.0, type="audio", file="v.wav")
        quiet = p.add("track", name="muted idea", mute=True)
        p.add("note", clip=p.add("clip", track=quiet, start=0.0, length=4.0, type="midi"), pitch=50, start=0.0, length=4.0, velocity=100)
    found = fit.arrangement(p, 0.0, 16.0)
    parts = {x["name"]: x for x in found["parts"]}
    assert sorted(parts) == ["Kick", "stab a", "stab b", "vocal"]                       # what plays; not the muted idea
    assert parts["vocal"]["kind"] == "audio" and parts["Kick"]["drums"] and parts["stab a"]["tones"] == [3, 4]
    assert parts["stab a"]["sound"] == "Serum 2 aaaaaa" and parts["stab b"]["sound"] == "Serum 2 bbbbbb" and found["sounds_in_use"] == 2
    assert parts["stab b"]["steps"][8] == 1.0 and parts["stab a"]["bars"] == [1, 2, 3, 4] and (parts["stab a"]["low"], parts["stab a"]["high"]) == (27, 28)
    assert [pc for pc, _ in found["bass_tones"]] == [3, 4] and found["bass_parts"] == 2 and found["bars"][0] == [3, 4]
    assert found["bass_steps"][0] == 1.0 and found["bass_steps"][2] == 0.0             # the bass hits on the beat, never a sixteenth after it
    context = fit.harmony(p, 0.0, 16.0)
    assert [pc for pc, _ in context["tones"]] == [3, 4]
    riff = [(39, bar * 4.0, 1.0, 100) for bar in range(4)] + [(40, bar * 4.0 + 1.0, 0.5, 100) for bar in range(4)]    # D# and E, as written
    scale = [(39, bar * 4.0, 1.0, 100) for bar in range(4)] + [(46, bar * 4.0 + 1.0, 0.5, 100) for bar in range(4)]   # D# and its fifth: "in key", not in the song
    assert fit.score_notes(riff, context, role="bass")["with_section"] == 1.0
    assert fit.score_notes(scale, context, role="bass")["with_section"] < 0.7
    assert fit.total(fit.score_notes(riff, context, role="bass")) > fit.total(fit.score_notes(scale, context, role="bass"))
    assert "with_section" not in fit.score_notes(riff, {**context, "notes": 3}, role="bass")   # too little written to judge by
