"""gates.py: a batch is held back for the reasons the first real delivery should have been."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gates  # noqa: E402


def item(name, **over):
    base = {"name": name, "sound": None, "replaces": [], "with_section": 1.0, "judged": 0.9,
            "card": {"silent": False, "on_top": 0.2, "role": "bass", "role_mates": ["a"]}}
    return {**base, **over}


def test_a_good_batch_passes_and_each_rule_blocks_what_it_names():
    assert gates.check([item("a", sound="t1"), item("b", sound="t2")], playing={"t9"}) == {"pass": ["a", "b"], "blocked": {}, "deliver": True}
    crowd = {"silent": False, "on_top": 1.0, "role": "bass", "role_mates": ["x", "y", "z"]}
    found = gates.check([item("same 1", sound="t1"), item("same 2", sound="t1")], playing={"t1"})
    assert not found["deliver"] and all("every option uses the same sound" in why and any("already playing" in w for w in why) for why in found["blocked"].values())
    found = gates.check([item("stacked", card=crowd), item("silent", card={"silent": True}), item("off", with_section=0.6),
                         item("generic", judged=0.5), item("fine", sound="t3")], playing={"t1"}, generic=0.75)
    assert found["pass"] == ["fine"] and found["deliver"]
    why = found["blocked"]
    assert "on top of 3 bass tracks" in why["stacked"][0] and "no sound" in why["silent"][0] and "60%" in why["off"][0] and "0.50 over a generic line, under the 0.75" in why["generic"][0]
    assert gates.check([item("instead", sound="t1", replaces=["t1"])], playing={"t1"})["pass"] == ["instead"]   # replacing the track it borrows from
    assert gates.check([item("swap", card=crowd, replaces=["t1"])])["pass"] == ["swap"]                         # stacked like the part it replaces: not an addition
    assert "only 10% of it differs" in gates.check([item("copy", replaces=["t1"], changed=0.1)])["blocked"]["copy"][0]
    line = [(27, 0.0, 1.0, 100), (27, 2.0, 1.0, 100)]
    assert gates.changed(line, line) == 0.0 and gates.changed(line, [(39, 0.0, 1.0, 100), (27, 2.0, 0.5, 100)]) == 0.25      # an octave is not a change; half a note is
    assert gates.changed(line, [(28, 0.0, 1.0, 100)]) == 1.0 and gates.changed([], []) == 0.0
    assert gates.check([item("alone", sound="t1")], playing=set())["pass"] == ["alone"]                          # one option is not "the same sound for all"
    assert gates.check([item("unscored", with_section=None, judged=None)])["deliver"] and gates.check([]) == {"pass": [], "blocked": {}, "deliver": False}
