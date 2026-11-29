"""Tests for the native project document, including the two Phase 2 format gates.
    python -m pytest daw_project/test_project.py -v
"""
import difflib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project as pj  # noqa: E402
from project import Project, ProjectError  # noqa: E402


def song(tracks: int = 4, notes_per_clip: int = 64) -> Project:
    """A small arrangement: each track has a device (with a state blob ref) and a MIDI clip."""
    p = Project.new(tempo=126)
    with p.transaction("test", "build"):
        for t in range(tracks):
            track = p.add("track", id=f"t{t}", name=f"Track {t}")
            p.add("device", id=f"d{t}", track=track, state="sha256:" + "ab" * 32,
                  plugin={"format": "vst3", "bundle": "/Library/Audio/Plug-Ins/VST3/X.vst3", "class_name": "X"})
            clip = p.add("clip", id=f"c{t}", track=track, start=0, length=16, type="midi")
            for n in range(notes_per_clip):
                p.add("note", id=f"n{t}_{n:03d}", clip=clip, start=n * 0.25, length=0.25,
                      pitch=36 + (n * 7) % 24, velocity=100)
    return p


def changed_lines(a: str, b: str) -> int:
    diff = difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0)
    return sum(1 for line in diff if line[:1] in "+-" and line[:3] not in ("+++", "---"))


# ---- the gates ---------------------------------------------------------------------------
def test_gate_round_trip_is_byte_identical(tmp_path):
    p = song()
    first = p.save(tmp_path / "a").read_bytes()
    second = Project.load(tmp_path / "a").save(tmp_path / "b").read_bytes()
    assert first == second and len(first.splitlines()) == 1 + 4 * (1 + 1 + 1 + 64)


def test_gate_one_note_edit_is_at_most_three_lines():
    p = song()
    before = p.dumps()
    with p.transaction("test", "one note") as tx:
        p.add("note", clip="c2", start=3.1, length=0.5, pitch=60, velocity=90)
    assert changed_lines(before, p.dumps()) == 1 <= 3
    assert tx.diff().count("\n") == 0 and tx.diff().startswith('+{"kind":"note"')
    with p.transaction("test", "move it"):
        p.set("n2_010", start=9.9)
    assert changed_lines(before, p.dumps()) == 3     # the added note, plus one line out and one in


def test_file_order_does_not_depend_on_insertion_order():
    a, b = Project.new(), Project.new()
    notes = [dict(id=f"n{i}", clip="c", start=float(i % 5), length=1, pitch=60 + i, velocity=80) for i in range(12)]
    for p, order in ((a, notes), (b, notes[::-1])):
        with p.transaction("test"):
            p.add("track", id="t", name="T", order=0)
            p.add("clip", id="c", track="t", start=0, length=8, type="midi")
            for n in order:
                p.add("note", **n)
    assert a.dumps() == b.dumps()


def test_hand_edited_file_is_canonicalised_once():
    text = song(1, 2).dumps()
    lines = text.splitlines()
    messy = "\n".join(reversed(lines)) + "\n\n"          # any line order, blank lines
    once = Project.loads(messy).dumps()
    assert once == text == Project.loads(once).dumps()


def test_unknown_fields_survive():
    p = song(1, 1)
    text = p.dumps().replace('"mute":false', '"colour":"#ff8800","mute":false')   # in canonical place
    loaded = Project.loads(text)
    assert loaded.get("t0")["colour"] == "#ff8800" and loaded.dumps() == text


# ---- validation --------------------------------------------------------------------------
@pytest.mark.parametrize("bad", [
    '{"kind":"note","id":"n1","clip":"nope","start":0,"length":1,"pitch":60,"velocity":100}',   # dangling
    '{"kind":"note","id":"n1","clip":"c0","start":0,"length":1,"pitch":60.5,"velocity":100}',   # pitch type
    '{"kind":"track","id":"t0","name":"again","order":9}',                                      # repeated id
    '{"kind":"wobble","id":"w1"}',
    'not json',
])
def test_bad_lines_are_rejected(bad):
    with pytest.raises(ProjectError):
        Project.loads(song(1, 1).dumps() + bad + "\n")


def test_newer_format_is_refused():
    with pytest.raises(ProjectError):
        Project.loads(Project.new().dumps().replace('"format":1', '"format":2'))


# ---- transactions ------------------------------------------------------------------------
def test_changes_need_a_transaction():
    with pytest.raises(ProjectError):
        Project.new().add("track", name="x")


def test_failed_transaction_changes_nothing():
    p = song(1, 4)
    before = p.dumps()
    with pytest.raises(ProjectError):
        with p.transaction("test", "bad"):
            p.add("track", name="fine")
            p.add("note", clip="missing", start=0, length=1, pitch=60, velocity=100)
    with pytest.raises(RuntimeError):
        with p.transaction("test", "crash"):
            p.remove("t0")
            raise RuntimeError("agent code blew up")
    assert p.dumps() == before and p.undo_stack[-1].label == "build"


def test_dry_run_reports_the_diff_and_changes_nothing():
    p = song(1, 4)
    before = p.dumps()
    with p.transaction("agent:x", "preview", dry_run=True) as tx:
        p.set("t0", name="Bass", volume_db=-6.0)
    assert p.dumps() == before and len(p.undo_stack) == 1
    minus, plus = tx.diff().splitlines()
    assert minus.startswith("-") and '"name":"Track 0"' in minus
    assert plus.startswith("+") and '"name":"Bass"' in plus and '"volume_db":-6.0' in plus


def test_undo_and_redo_share_one_attributed_stack():
    p = song(1, 4)
    built = p.dumps()
    with p.transaction("human", "rename"):
        p.set("t0", name="Lead")
    with p.transaction("agent:x", "delete the track"):
        p.remove("t0")                                   # takes its device, clip and notes along
    assert [r["kind"] for r in p.query()] == ["project"]
    assert [c.author for c in p.undo_stack] == ["test", "human", "agent:x"]
    assert p.undo().label == "delete the track" and p.get("t0")["name"] == "Lead"
    assert p.undo().label == "rename" and p.dumps() == built
    assert p.redo().label == "rename" and p.get("t0")["name"] == "Lead"
    with p.transaction("human", "new work"):
        p.set("t0", mute=True)
    assert p.redo() is None                              # new work drops the redo branch


def test_history_survives_save_and_load_and_stays_bounded(tmp_path, monkeypatch):
    p = song(1, 4)
    with p.transaction("human", "rename"):
        p.set("t0", name="Lead")
    p.undo()
    p.save(tmp_path)
    again = Project.load(tmp_path)
    assert [c.label for c in again.undo_stack] == ["build"] and [c.label for c in again.redo_stack] == ["rename"]
    assert again.redo().author == "human" and again.get("t0")["name"] == "Lead"
    with pytest.raises(ProjectError):
        with again.transaction("test"):
            again.undo()                                 # not inside an open transaction
    monkeypatch.setattr(pj, "HISTORY_RECORDS", 10)       # "build" touched 7 records, each edit below 1
    for i in range(6):
        with again.transaction("test", f"edit {i}"):
            again.set("t0", pan=(i + 1) / 10)
    again.save(tmp_path)
    kept = [c.label for c in Project.load(tmp_path).undo_stack]
    assert kept == ["rename"] + [f"edit {i}" for i in range(6)]           # the oldest, biggest change was dropped


def test_adopt_records_whatever_differs_as_one_change():
    mine, theirs = song(1, 2), song(1, 2)
    with theirs.transaction("someone", "ignored label"):
        theirs.set("t0", name="Edited elsewhere")
        theirs.remove("n0_000")
    change = mine.adopt(theirs, "agent:x", "import")
    assert sorted(change.before) == ["n0_000", "t0"] and mine.dumps() == theirs.dumps()
    assert mine.undo().label == "import" and mine.get("t0")["name"] == "Track 0" and "n0_000" in mine.records
    assert mine.adopt(mine, "agent:x").before == {} and len(mine.undo_stack) == 1    # nothing differs, nothing recorded


def test_query_filters_and_limits():
    p = song(2, 8)
    assert [t["id"] for t in p.query("track")] == ["t0", "t1"]
    assert len(p.query("note", clip="c1")) == 8
    assert [n["id"] for n in p.query("note", clip="c1", limit=2)] == ["n1_000", "n1_001"]
    assert p.query("note", clip="c1", pitch=36)[0]["start"] == 0.0


def test_new_tracks_and_devices_get_the_next_order_and_fresh_ids():
    p = Project.new()
    with p.transaction("test"):
        a, b = p.add("track", name="A"), p.add("track", name="B")
        d1 = p.add("device", track=b, plugin={"format": "vst3"})
        d2 = p.add("device", track=b, plugin={"format": "vst3"})
        mid = p.add("track", name="Between", order=0.5)   # an insert touches no other line
    assert [t["name"] for t in p.query("track")] == ["A", "Between", "B"]
    assert (p.get(d1)["order"], p.get(d2)["order"]) == (0.0, 1.0)
    assert len({a, b, mid, d1, d2}) == 5 and a.startswith("t") and d1.startswith("d")


# ---- blobs -------------------------------------------------------------------------------
def test_blobs_are_stored_once_by_content_and_checked(tmp_path):
    ref = pj.put_blob(tmp_path, b"plugin state bytes")
    assert pj.put_blob(tmp_path, b"plugin state bytes") == ref and ref.startswith("sha256:")
    assert pj.get_blob(tmp_path, ref) == b"plugin state bytes"
    assert len(list((tmp_path / "blobs").iterdir())) == 1
    (tmp_path / "blobs" / ref.split(":")[1]).write_bytes(b"tampered")
    with pytest.raises(ProjectError):
        pj.get_blob(tmp_path, ref)
    with pytest.raises(ProjectError):
        pj.get_blob(tmp_path, "sha256:../../etc/passwd")
