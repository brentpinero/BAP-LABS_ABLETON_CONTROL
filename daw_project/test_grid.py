"""grid.py: a section read as rows of events, and parts written as edits of those rows."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grid as gr  # noqa: E402
import search  # noqa: E402
from project import Project, ProjectError  # noqa: E402

import pytest


def a_section():
    p = Project.new(tempo=126)
    with p.transaction("test", "two sounds trading hits, a lead above, drums"):
        ids = {}
        for name, state, hits in (("stab a", "sha256:aaaaaa11", [(0.0, 27), (4.0, 27), (8.0, 27), (12.0, 28)]),
                                  ("stab b", "sha256:bbbbbb22", [(1.0, 27), (5.0, 27), (9.0, 27), (13.0, 27)]), ("lead", "sha256:cccccc33", [(2.0, 75)])):
            ids[name] = t = p.add("track", name=name)
            p.add("device", track=t, plugin={"format": "vst3", "bundle": "/x/Serum2.vst3", "class_name": "Serum 2"}, state=state)
            c = p.add("clip", track=t, start=16.0, length=16.0, type="midi")
            for at, pitch in hits:
                p.add("note", clip=c, pitch=pitch, start=at, length=1.0, velocity=100)
        k = p.add("track", name="Kick")
        p.add("note", clip=p.add("clip", track=k, start=16.0, length=16.0, type="midi"), pitch=36, start=0.0, length=0.25, velocity=110)
    return p, ids


def test_a_section_is_rows_of_events_with_the_room_left_between_them():
    p, ids = a_section()
    g = gr.grid(p, 16.0, 32.0, top=52)
    assert [r["name"] for r in g["rows"]] == ["stab a", "stab b"] and g["slots"] == 64 and g["tones"] == [3, 4]      # not the lead, not the drums
    assert g["rows"][0]["events"][:2] == [(0, 4, 27, 100), (16, 4, 27, 100)] and g["rows"][0]["sound"] == "Serum 2 aaaaaa"
    assert g["busy"][0] == 1 and g["busy"][4] == 1 and g["busy"][8] == 0 and g["free"][0] == 8 and len(g["free"]) == 32
    assert gr.notes_of(g["rows"][1]["events"])[0] == (27, 1.0, 1.0, 100) and len(gr.grid(p, 16.0, 32.0)["rows"]) == 3


def test_edits_keep_the_rows_sound_and_change_a_little():
    p, ids = a_section()
    g = gr.grid(p, 16.0, 32.0, top=52)
    a, b = g["rows"]
    assert gr.answer(b, g) == b["events"]                                             # already speaks where no one else does
    crowd = {**a, "events": [(4, 4, 27, 100)]}                                        # on top of stab b's first hit
    assert gr.answer(crowd, {**g, "busy": [n + (1 if 4 <= s < 8 else 0) for s, n in enumerate(g["busy"])]}) == [(8, 4, 27, 100)]
    assert gr.late(a, g)[0] == (2, 4, 27, 100) and gr.thin(a, g) == a["events"][::2] and gr.thin({**a, "events": a["events"][:2]}, g) is None
    assert gr.short(a, g)[0] == (0, 2, 27, 100) and gr.turn(b, g)[-1] == (52, 4, 28, 100) and gr.turn(b, g)[0] == (4, 4, 27, 100)
    assert [e[0] for e in gr.borrow(a, g)] == [e[0] for e in b["events"]] and [e[2] for e in gr.borrow(a, g)] == [27, 27, 27, 28]
    found = gr.variations(p, 16.0, 32.0, top=52, role="bass")
    assert {c["edit"] for c in found} == {"late", "thin", "short", "turn", "borrow"} and len(found) == 10            # 'answer' changed nothing
    assert all(c["sound"] == {"like": c["row"]} and c["replaces"] == [c["row"]] and c["role"] == "bass" for c in found)
    assert gr.variations(p, 16.0, 32.0, top=52) == gr.variations(p, 16.0, 32.0, top=52)                              # the same section, the same candidates


def test_a_part_offered_instead_of_a_track_says_so_in_the_song():
    p, ids = a_section()
    candidate = search.checked([c for c in gr.variations(p, 16.0, 32.0, top=52) if c["edit"] == "turn"][:1], 16.0)[0]
    assert candidate["replaces"] == [ids["stab a"]]
    with p.transaction("test", "the part"):
        track = search.write_part(p, candidate, 16.0, 32.0)
    assert p.get(track)["replaces"] == [ids["stab a"]] and p.get(track)["sound_from"] == ids["stab a"]
    with pytest.raises(ProjectError):
        search.checked([{**candidate, "replaces": "stab a"}], 16.0)
    with pytest.raises(ProjectError), p.transaction("test", "a part instead of nothing"):
        search.write_part(p, {**candidate, "replaces": ["no such track"]}, 16.0, 32.0)
