# Plan (rewritten 2026-12-13): tools perceive, critics judge, the LLM chooses

Replaces the Stage 3 design of the 2026-12-05 plan after the first real delivery was rejected
(parts did not fit what was written; one preset for every option). Evidence and sources:
`docs/research/reports/LLM music production understanding.md`. Stages 0-2 and 4-5 of the old
plan (device clones, mirror, Recs delivery, recorder) stand as built.

## The loop

    Live set --mirror (read-only, ~0.5 s)--> sandbox copy (document)
      --render + ears, where the producer is focused--> cards (set / section / track)
      --LLM reads cards, proposes a few edits--> forks of the copy
      --render each fork--> gates --> note judge --> audio critic
      --survivors, possibly none--> Recs group, at a boundary --> outcomes --> training data

The LLM never reads raw notes or audio. The sandbox measures, tries and scores.

## Pieces, in build order, each with its gate

| # | Build | File | Gate to move on |
|---|---|---|---|
| 1 | Ears: the Max for Live analysis (bands, level, stereo, role, masking) run on sandbox stems per track per bar, reusing `harness/bands.py`, `masking.py`, `perception_roles.py` | `daw_project/ears.py` | Same numbers as the harness code on the same audio; a section of the 81-track set heard in under 60 s cold |
| 2 | Stem cache keyed by a fingerprint of each track (its clips, notes, devices, keys) | `ears.py` | After a one-track edit only that track re-renders |
| 3 | Cards: section card (roles, who plays in which bars, levels, crowded bands, the written riff) and part card (role, on top of whom, level against role, clashes, nearest sound) | `ears.py`, `fit.arrangement` | The producer agrees the section card describes the section |
| 4 | Hard gates before any judge: one sound for a whole batch; a sound that is already playing; a full role with nothing replaced; tones outside the section's; judged no better than generic; deliver nothing when nothing passes | `daw_project/gates.py` | Replay of the rejected delivery is blocked |
| 5 | False-accept test for the note judge (generated, generic and rejected lines); refit | `judge_bench.py` | At most 10% of wrong lines score inside the range that admits 60% of real parts |
| 6 | Bass-group event grid (one row per sound: slot, length, movement) as the unit the LLM edits | `daw_project/grid.py` | Edits apply and round-trip; 95% keep what they were told to keep |
| 7 | Rendered preset index of the producer's own presets, ranked against the song's palette | `daw_project/palette.py` | His real preset in the top 5 of 50 at least 40% of the time |
| 8 | Edit-based candidates seeded from his sets | `search.py` | Beat the template lines in blind pairs |
| 9 | Audio fit critic trained on his stems (same-song hard negatives), then a mix critic trained on corrupted renders | `daw_project/critic.py` | Real stem first of 9 at least 50%; 90% of planted faults score lower |
| 10 | Context follows focus: three cached layers, speculative preparation, cancel the search on a focus change | `live_mirror.py`, `ears.py` | Cards current within 1 s; prepared context ready on 80% of focus changes |
| 11 | Delivery at boundaries (stop, save, section change), pull by default | `recs.py` | No placement during playback or recording |
| 12 | Personal weights from keep / edit / delete; LoRA fine-tune of the small model on filtered runs | `trajectory.py` | Beats the unpersonalised judge on held-out pairs |
| 13 | Empty-song mode: the catalogue stands in for the context | | Retrieval on beats retrieval off in blind pairs |

Pass marks are proposals tied to published figures; none is validated on bass music.

## Standing rules

- Nothing is delivered to a real set unless every gate passes and the judges separate the candidates.
- Every judge earns its place on a held-out test from the producer's own sets (`judge_bench.py`, `stem_bench.py`).
- The harness never saves, plays or records in the producer's set without an OK.

## Where it stands (2026-12-14)

Steps 1 to 6 built and measured (see `daw_project/README.md`). Step 7 built and FAILS its gate
(0.18 to 0.25 against 0.40): sounds are taken from the song's own rows until a measure passes.
Step 8 in part: edit-based candidates exist and pass the gates; they are not ranked and no blind
pairs have been heard.
