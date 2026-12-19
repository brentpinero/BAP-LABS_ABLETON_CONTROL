"""trajectory.py: runs written down as training data, and what became of each delivered part."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent  # noqa: E402
import recs  # noqa: E402
import trajectory  # noqa: E402
from project import Project, ProjectError  # noqa: E402
from test_recs import Live, project_with_parts  # noqa: E402


def delivery():
    p = project_with_parts()
    return {"request": "bass", "at": 1.0, "parts": [dict(recs.part(p, f"part{n}", f"bass · {n + 1}"), track=f"part{n}") for n in range(2)]}


def in_live(part, index, **changes):
    clips = [dict(c, notes=[dict(n) for n in c["notes"]]) for c in part["clips"]]
    return {"index": index, "kind": "regular", "name": part["name"], "group": 0, "mute": True, "mixer": {"volume": part["volume"]},
            "clips": clips, **changes}


RECS = {"index": 0, "kind": "group", "name": "Recs (2 new)", "group": -1, "mute": False}


def test_parts_left_alone_are_untouched_and_a_missing_one_was_deleted():
    sent = delivery()
    found = trajectory.outcomes(sent, {"tracks": [RECS, in_live(sent["parts"][0], 1)]})
    assert [(p["name"], p["outcome"]) for p in found["parts"]] == [("bass · 1", "untouched"), ("bass · 2", "deleted")]
    assert found["rejected"] == ["bass · 2"] and found["preferred"] == [] and found["undecided"] == ["bass · 1"]


def test_unmuting_or_moving_a_part_out_keeps_it_and_edits_are_told():
    sent = delivery()
    moved = in_live(sent["parts"][0], 3, group=-1)
    edited = in_live(sent["parts"][1], 1, mute=False, mixer={"volume": 0.5})
    edited["clips"][0]["notes"][0]["pitch"] += 12                      # one note moved up an octave
    found = trajectory.outcomes(sent, {"tracks": [RECS, edited, {"index": 2, "kind": "regular", "name": "other", "group": -1}, moved]})
    first, second = found["parts"]
    assert first["outcome"] == "kept" and [c["what"] for c in first["changes"]] == ["moved out of Recs"]
    assert second["outcome"] == "kept" and [c["what"] for c in second["changes"]] == ["unmuted", "notes edited", "fader moved"]
    assert second["changes"][1] == {"what": "notes edited", "added": 1, "removed": 1} and found["preferred"] == ["bass · 1", "bass · 2"]


def test_an_edit_inside_recs_is_undecided_and_a_renamed_part_is_found_by_its_notes():
    sent = delivery()
    quieter = in_live(sent["parts"][0], 1, mixer={"volume": 0.3})
    renamed = in_live(sent["parts"][1], 2, name="my bass")
    found = trajectory.outcomes(sent, {"tracks": [RECS, quieter, renamed]})
    assert [p["outcome"] for p in found["parts"]] == ["edited", "edited"] and found["undecided"] == ["bass · 1", "bass · 2"]
    assert found["parts"][1]["changes"] == [{"what": "renamed", "to": "my bass"}]


def test_parts_alike_in_notes_or_name_are_not_mistaken_for_each_other():
    sent = delivery()
    sent["parts"][1]["clips"] = sent["parts"][0]["clips"]                     # two parts, the same notes, different sounds
    only_second = in_live(sent["parts"][1], 1)
    found = trajectory.outcomes(sent, {"tracks": [RECS, only_second]})        # the first was deleted: not "renamed" to the second
    assert [p["outcome"] for p in found["parts"]] == ["deleted", "untouched"]
    sent = delivery()
    sent["parts"][0]["index"] = 2                                             # an earlier delivery left the same name at 1
    older, newer = in_live(sent["parts"][0], 1), in_live(sent["parts"][0], 2, mute=False)
    found = trajectory.outcomes(sent, {"tracks": [RECS, older, newer, in_live(sent["parts"][1], 3)]})
    assert found["parts"][0]["changes"] == [{"what": "unmuted"}]
    sent = dict(delivery(), grouped=False)                                    # delivered with no Recs group: nothing was "moved out"
    loose = [in_live(p, n, group=-1) for n, p in enumerate(sent["parts"])]
    assert [p["outcome"] for p in trajectory.outcomes(sent, {"tracks": loose})["parts"]] == ["untouched", "untouched"]
    stranger = in_live(delivery()["parts"][0], 5, name="mine", group=-1)      # the producer's own track with the same notes
    assert trajectory.outcomes(delivery(), {"tracks": [RECS, stranger]})["parts"][0]["outcome"] == "deleted"


def test_a_script_run_is_written_down_with_its_code_result_and_engine_calls(tmp_path):
    Project.new().save(tmp_path)
    record = trajectory.Recorder(tmp_path)
    r = agent.execute(tmp_path, "t = song.add_track('Bass')\nsong.export_midi()\nresult = t", label="a bass track", record=record)
    assert r["ok"] and r["committed"]
    (step,) = record.events("step")
    assert step["schema"] == trajectory.SCHEMA and step["label"] == "a bass track" and "add_track" in step["code"]
    assert step["result"]["committed"] and step["result"]["changed"] >= 1 and step["set"]["track"] == 1
    assert [o["op"] for o in step["ops"]] == ["export_midi"] and step["ops"][0]["args"][0].endswith("characters>")   # the document is not kept
    agent.execute(tmp_path, "song.nothing_like_this()", record=record)                     # a failed script is a step too
    assert [s["result"]["ok"] for s in record.events("step")] == [True, False]


def test_a_delivery_and_what_became_of_it_reach_the_trajectory(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "GATE", lambda project, directory, tracks: {"pass": [project.get(t)["name"] for t in tracks], "blocked": {}})
    project_with_parts().save(tmp_path)
    live = Live([{"kind": "regular", "name": "Drums", "group": -1}, {"kind": "group", "name": "Recs", "group": -1}, {"kind": "regular", "name": "x", "group": 1}])

    class Connected:
        def __enter__(self): return live
        def __exit__(self, *a): return False

    record = trajectory.Recorder(tmp_path)
    r = agent.execute(tmp_path, "result = song.recommend(['line a', 'line b'], 'bass for the drop')", live=Connected, record=record)
    assert r["ok"], r
    assert [d["notes"] for d in r["result"]["delivered"]] == [4, 5] and r["result"]["side_effects"] == []
    (sent,) = record.events("delivery")
    assert sent["request"] == "bass for the drop" and [p["track"] for p in sent["parts"]] == ["part0", "part1"]
    assert len(sent["parts"][1]["clips"][0]["notes"]) == 5
    live.tracks = [t for t in live.tracks if not t["name"].endswith("· 2")]               # the producer deletes the second
    next(t for t in live.tracks if t["name"].endswith("· 1"))["mute"] = False              # and unmutes the first
    r = agent.execute(tmp_path, "result = song.recs_outcomes()", live=Connected, record=record)
    assert r["ok"], r
    assert len(r["result"]["preferred"]) == 1 and len(r["result"]["rejected"]) == 1
    assert record.events("outcome")[0]["preferred"] == r["result"]["preferred"]
    no_live = agent.execute(tmp_path, "result = song.recs_outcomes()", record=record)       # Live switched off: said, not crashed
    assert not no_live["ok"] and "DAW_LIVE_PUSH" in no_live["error"]
    dry = agent.execute(tmp_path, "result = song.recommend(['line a'], 'x')", live=Connected, dry_run=True)
    assert not dry["ok"] and "dry run" in dry["error"]


def test_parts_the_gates_block_never_reach_live_and_a_batch_with_none_left_is_withheld(tmp_path, monkeypatch):
    project_with_parts().save(tmp_path)
    live = Live([{"kind": "regular", "name": "Drums", "group": -1}, {"kind": "group", "name": "Recs", "group": -1}, {"kind": "regular", "name": "x", "group": 1}])

    class Connected:
        def __enter__(self): return live
        def __exit__(self, *a): return False
    record = trajectory.Recorder(tmp_path)
    first = lambda project, directory, tracks: {"pass": [project.get(tracks[0])["name"]], "blocked": {project.get(t)["name"]: ["held"] for t in tracks[1:]}}
    monkeypatch.setattr(agent, "GATE", first)
    r = agent.execute(tmp_path, "result = song.recommend(['line a', 'line b'], 'bass for the drop')", live=Connected, record=record)
    assert r["ok"] and len(r["result"]["delivered"]) == 1 and list(r["result"]["blocked"].values()) == [["held"]]
    sent = len(live.sent)
    monkeypatch.setattr(agent, "GATE", lambda project, directory, tracks: {"pass": [], "blocked": {project.get(t)["name"]: ["held"] for t in tracks}, "scores": {}})
    r = agent.execute(tmp_path, "result = song.recommend(['line a', 'line b'], 'again')", live=Connected, record=record)
    assert r["ok"] and r["result"]["withheld"] and r["result"]["delivered"] == [] and len(r["result"]["blocked"]) == 2
    assert len(live.sent) == sent                      # Live was not spoken to
    assert len(record.events("delivery")) == 1 and record.events("withheld")[0]["request"] == "again"
