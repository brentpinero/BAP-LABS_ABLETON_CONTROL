# Symbolic Music (MIDI/notes) and LLMs: capabilities, representations, evaluation (as of Dec 2026)

Reading notes on how to use this file:
- "Verified" = I read the paper page (arXiv HTML) or the abstract in this session. "Snippet" = seen only in a search-result summary. "Unverified" = recalled or second-hand, not checked in this session.
- Several 2026 arXiv IDs (2606.x–2611.x) were read directly and are real pages; they are preprints and mostly not yet peer reviewed.
- Almost all published representation comparisons are for models **trained or fine-tuned** on that representation. Evidence for which text format a **frozen frontier LLM reads/writes best in-context** is thin; the closest direct evidence is Libretto, Not that Groove, Decomposer and the ABC benchmarks.

---

## 1. Representations: which symbolic formats work best for LLMs, at what context cost

### Takeaway
There is no single winner: ABC is the cheapest (about 2.8 tokens/note, about 38% the length of REMI) and the format frontier LLMs parse most reliably, but it forces the model to add up durations to know where a note is, loses velocity and microtiming, and produces the weakest generations in two 2026 head-to-head training studies. For an agent that reads and edits a DAW clip, the evidence favours an **explicit-position bar/beat grid text** (absolute slot per note, one block per bar, chord label per bar) over ABC or raw MIDI events, with a separate performance layer for velocity and timing offsets.

### Cited Findings

**Token cost**
- ChatMusician Table 4: ABC 288.21 tokens/song (5.16 tokens/s); REMI 753.41 (12.84/s); MIDI-like 728.60 (12.42/s); EnCodec audio 12,577 (200/s). ABC is about 38% of the MIDI token formats. (Verified) — [ChatMusician, arXiv 2402.16153](https://arxiv.org/html/2402.16153)
- Agogic: PMT about 4.0 tokens/note; PerTok 6.8 tokens/note (single track); ABC 2.84 tokens/note; ABC is about 5x more compact than REMI per song, but "compactness alone buys nothing". (Verified) — [Agogic, arXiv 2608.03999](https://arxiv.org/html/2608.03999v1)
- MIDI-LLM (AMT tokens added to Llama 3.2 1B): exactly 3 tokens per note (arrival time 0–100 s at 10 ms; duration 0–10 s at 10 ms; joint instrument-pitch from 129 instruments x 128 pitches); 2,048-token training windows are about 30 s of multitrack music. (Verified) — [MIDI-LLM, arXiv 2511.03942](https://arxiv.org/html/2511.03942v1)
- Libretto's explicit-slot text grammar costs about 3.5x the characters of ABC for the same passage (1,176 vs 335 characters on its edit-locality test). (Verified) — [Libretto, arXiv 2606.22708](https://arxiv.org/html/2606.22708v1)

**ABC: arguments for**
- ChatMusician chose ABC because it is plain text that a standard LLM tokenizer handles, is compact, and encodes repetition and structure with repeat signs; the authors associate MIDI with quantisation problems and unstable rhythm. (Verified) — [ChatMusician](https://arxiv.org/html/2402.16153)
- MuPT (ICLR 2025) reports ABC is better than MIDI at modelling repeats and structure and better suited to LLM training; it uses a synchronised multi-track ABC. (Snippet; the SMT-ABC detail is unverified in this session) — [MuPT, ICLR 2025 proceedings](https://proceedings.iclr.cc/paper_files/paper/2025/file/73f6f8897896f7bda86ea7d1ebc1dc4f-Paper-Conference.pdf)
- NotaGen (IJCAI 2025): interleaved ABC; pre-trained on 1.6M ABC pieces, fine-tuned on about 9K classical pieces, then CLaMP-DPO reinforcement with CLaMP 2 as the judge; A/B listening test with 92 music-college participants. A secondary summary reports instrumentation-prompt adherence rising from 78.5% to 94.6% after CLaMP-DPO (unverified against the paper's tables). (Snippet) — [NotaGen, arXiv 2502.18008](https://arxiv.org/html/2502.18008v5)

**ABC: evidence against (2026)**
- Agogic trained Qwen3.5 backbones (0.8B–27B) on seven encodings with the same data and budget. Fréchet Music Distance at 0.8B (lower is better): PMT 159, PerTok 188, Beat-TSD 286, REMI 285, MIDI-Like 285, Structured tuples 287, ABC 406. Prompt-attainment: PMT 0.92, ABC 0.50. "ABC models produce half the polyphony of token models at every scale." Scaling the LLM from 0.8B to 27B barely moved FMD for any encoding (PMT 152–159, beat grids 272–286): representation mattered more than model size. (Verified) — [Agogic](https://arxiv.org/html/2608.03999v1)
- "Does Notation Matter?" trained 26 small (about 20M parameter) GPT-2/BERT models on PDMX. Generation JS score: MusicXML tokens 87.0–89.2, REMI+ 81.5, ABC 56.0. Listening test (16 participants, Bradley–Terry overall): MusicXML part-first 0.81, measure-first 0.60, REMI+ 0.51, ABC −1.40. Accompaniment-retrieval MAP: MusicXML 0.78–0.82, Octuple 0.75, REMI+ 0.72, ABC 0.60. Standard errors about ±0.33–0.36 overlap for many pairs and no significance tests are reported. (Verified) — [Poltronieri et al., arXiv 2610.34247](https://arxiv.org/html/2610.34247)
- Libretto's "encoding cost" analysis: to recover note onsets in ABC a reader must do 70 running additions (131 from scratch) on the test passage; a single duration edit in ABC forces 1,005 downstream onset re-derivations, against 0 in an absolute-slot grammar. The paper does not measure LLM accuracy per format, so this is an argument from arithmetic load, not a measured accuracy gain. (Verified) — [Libretto](https://arxiv.org/html/2606.22708v1)

**Explicit-position text grammars for agents**
- Libretto grammar: a header (key, meter, tempo, grid, bar count), a voice line, then one block per bar with a chord label in brackets; note token = pitch `@` onset-slot `>` duration-slots, e.g. `E4@1>1 F#4@2>1 G4@3>1`; simultaneous pitches joined with `+`; in a 16th grid in 4/4 the beats are slots 1, 5, 9, 13. It deliberately drops velocity, microtiming, timbre and unpitched percussion. Round trip on real Lakh files: 11 of 57,885 non-drum notes lost (0.019%); timing error median 0 ms, mean 3.1 ms; drums (21% of source notes on average) dropped. (Verified) — [Libretto](https://arxiv.org/html/2606.22708v1)
- Not that Groove gives LLMs drums as a six-line character grid (K, S, H, T, C, R), one character per 16th, `|` between beats, `-` silent, `O` hard hit, `o` soft hit. Best model passes 68% of unit-tested edits; velocity is two levels only and microtiming is not encoded. (Verified) — [Not that Groove, arXiv 2505.08203](https://arxiv.org/html/2505.08203)
- BeatEdit (trained encoder, not an LLM) finds a significant encoding x method interaction for editing: a beat-column encoding (16th resolution, position token + within-beat pattern token per pitch) supports edits, while MIDI-Like event streams fall below the no-edit baseline. Stated reason: atomic edit units, position-aligned source and target, bounded edit locality. (Verified) — [BeatEdit, arXiv 2607.11124](https://arxiv.org/html/2607.11124)

**JSON note lists**
- The only study found that has a frontier LLM emit JSON notes: GPT-4 wrote 16,250 eight-bar, four-track (melody, chords, bass, rhythm) pieces as JSON tuples (pitch, duration, velocity, start_time), converted with mido. GPT-4 classifying its own JSON zero-shot: genre F1 0.150 (chance 0.077), style F1 0.108 (chance 0.040). The output is rigid: 4/4 only, durations of 240/480/960 ticks only, fixed 120 BPM, three drum sounds; the LLM "relies on surface patterns" and sometimes ignores velocity. (Verified) — [Shin & Kaneko, arXiv 2507.12808](https://arxiv.org/html/2507.12808) (LREC 2026 version: [ACL Anthology](https://aclanthology.org/2026.lrec-1.733.pdf))
- No paper found compares JSON note lists against ABC or grid text for in-context generation. Agogic states it did not test JSON. (Verified) — [Agogic](https://arxiv.org/html/2608.03999v1)

**Performance-time vs beat-grid tokens (timing fidelity)**
- Agogic: beat-grid tokenisers have a median round-trip onset error of 53 ms; 10 ms performance-time tokens 2.3 ms. Coarsening PMT to 60 ms still left about a 67-point FMD advantage. The authors make no perceptual claim: an automatic listener preferred the micro-timed version 60% of the time on solo piano (p = 0.07) and not on folk material; a human study was still collecting. (Verified) — [Agogic](https://arxiv.org/html/2608.03999v1)
- MIDI-LLM's 3-token AMT representation has **no velocity**; the authors note text2midi does carry dynamics. (Verified) — [MIDI-LLM](https://arxiv.org/html/2511.03942v1)

**Score formats (MusicXML, LilyPond, code)**
- LilyBench (open-weight 14–22B models only): zero-shot LilyPond compile rate 48.6–79.3%; few-shot with three in-distribution demos cut compile rate to 19.9–45.2% while improving FMD (0.933→about 0.70–0.74); narrow hand-written demos pushed compile to 97–99.9% but made FMD worse (1.75–1.98). The best compiler (Codestral-22B) was the weakest understander. (Verified) — [LilyBench, arXiv 2606.08722](https://arxiv.org/html/2606.08722)
- Decomposer: frontier LLMs asked to turn MIDI (as text) into Strudel code compile 57–82% of the time and render music that is not faithful to the input (see section 3). (Verified) — [Decomposer, arXiv 2607.01849](https://arxiv.org/html/2607.01849v1)

**Multi-resolution / structural representations**
- TOMI (GPT-4o, electronic music, REAPER): the LLM does not write notes at all; it writes a sparse structure of sections, tracks, clips and transformations joined by "composition links" (section, clip, transformation, track), and clips are retrieved from a sample database (4,432 MIDI clips of which 209 are bass; 274,680 audio samples). With links: FAD-VGGish 3.51; "standalone LLM" placing clips directly: 5.84; random within the structure: 6.92; MusicGen: 5.31. Online listening survey with 73 responses favoured TOMI on most measures. (Verified) — [TOMI, arXiv 2506.23094](https://arxiv.org/html/2506.23094)
- Composer's Assistant 2 (trained T5-style model, REAPER): MIDI-like tokens on a grid of 24 ticks per quarter (12 valid onset positions per quarter), with control tokens per track or per track-measure. (Verified) — [CA2, arXiv 2407.14700](https://arxiv.org/html/2407.14700v1)
- MIDI-GPT (AAAI 2025): tracks are serialised one after another (not interleaved in time), which supports track-level and bar-level infilling; controls for instrument, style, note density, polyphony level, note duration. Abstract-level only; no numbers seen. (Verified abstract) — [MIDI-GPT, arXiv 2501.17011](https://arxiv.org/abs/2501.17011)

### Inferences
- The two properties that matter for a frozen LLM are different from those that matter for a trained model: (1) position must be readable without arithmetic (absolute slot or bar:beat:tick per note), and (2) edits must be local. ABC fails both; raw delta-time MIDI events fail both; a per-bar note list with absolute positions passes both. JSON with absolute `start` fields passes both too but is more verbose; nothing found measures the verbosity penalty.
- A sensible context budget follows from the numbers: about 3–4 tokens/note in a compact trained vocabulary, likely 8–15 text tokens/note for a readable `pitch@slot>dur:vel` string in a general LLM tokenizer (my estimate, not measured in any source). A 16-bar bass part in bass music is tens of notes, so the part itself is cheap; the expensive item is the other tracks, which argues for summaries of those (section 4).
- Because every beat-grid text format in the literature drops velocity and microtiming, a bass-music agent needs a second layer (per-note velocity plus offset in ticks, or a groove template applied by a tool).
- For "notes that are really sound-design stabs across patches", the unit of composition is closer to TOMI's (clip, track, transformation) link than to a note: which patch, which slot, how long, which automation gesture.

### Gaps
- No controlled study of **frozen frontier LLMs** (GPT-5, Claude Opus 4.x, Gemini 2.5/3) on the same generation or comprehension task across ABC vs grid text vs JSON vs MIDI-event text. Libretto argues from arithmetic cost only.
- CLaMP 2/3, text2midi, MusicLang, SymphonyNet: not re-read in this session. From MIDI-LLM's table: text2midi (0.27B) FAD 0.818, CLAP 18.7 on 896 MidiCaps test items vs MIDI-LLM 0.173 and 22.1 ([MIDI-LLM](https://arxiv.org/html/2511.03942v1)). No verified figures for CLaMP 3's MIDI text format, MusicLang's chord-conditioned tokens or SymphonyNet's multi-track BPE were collected.
- No measurement found of the token cost of piano-roll character grids for pitched polyphonic material in a general LLM (drum grids only).
- "Teaching LLMs Music Theory with In-Context Learning and Chain-of-Thought" (arXiv 2503.22853), which compares ABC, Humdrum, MEI and MusicXML on exam questions, returned HTTP 404 on its HTML page and was not read.

---

## 2. Music-theory and structural reasoning: benchmark scores and failure modes of frontier LLMs

### Takeaway
Frontier LLMs know music theory as facts (near-perfect on syntax and metadata, 58–70% on knowledge questions) but are weak at reasoning over an actual score: the best 2025 models reach only about 45–50% on bar-level and score-level tasks, about 25% F1 at spotting a wrong bar, and under 40% on harmony and form questions. The repeated failure is **locating things in time** (which bar, which beat), followed by harmony and form over long spans.

### Cited Findings
- **MusicTheoryBench** (372 four-option questions: 269 knowledge, 98 reasoning; chance 25%): GPT-4 zero-shot 58.2% knowledge and 25.6% reasoning (chance level). Best GPT-4 prompting: knowledge 69.9% (CoT + 5-shot), reasoning 39.5% (role-play + 5-shot). ChatMusician (fine-tuned LLaMA2-7B): 39.5% and 26.3%. (Verified) — [ChatMusician](https://arxiv.org/html/2402.16153)
- **ZIQI-Eval** (over 14,000 items, 10 categories, 56 subcategories, 16 LLMs): GPT-4 F1 63.04 (comprehension) and 54.31 (generation); most models 30–50. Text questions about music, not score reading. (Snippet) — [ZIQI-Eval, arXiv 2406.15885](https://arxiv.org/html/2406.15885v1)
- **ABC-Eval** (Sept 2025; 1,086 samples, 10 sub-tasks, 7 models). GPT-5 best overall at 55.02; GPT-5-mini 53.51; DeepSeek-reasoner 52.01; Gemini-pro 51.25. By level for GPT-5: basic syntax 96.50, segment-level 44.73, sequence-level 44.60. Per task for GPT-5: bar count 93 (GPT-5-mini 99, Gemini-pro 66, DeepSeek-chat 30); bar sequencing 59.66 (Kendall tau mapped to 0–100); next-bar prediction 50.42; **error detection macro-F1 24.12** (best of all models 27.22); emotion 34.17, composer 30.21, genre 30.30 (near 25% chance). (Verified) — [ABC-Eval, arXiv 2509.23350](https://arxiv.org/html/2509.23350)
- **MSU-Bench** (Nov 2025; 1,800 human-curated QA pairs from 150 complete scores; 450 per level). ABC text input, overall accuracy: Gemini 2.5 Pro 49.44, ChatGPT-5 47.28, ChatGPT-5-mini 43.72, Claude Sonnet 4 42.61, Grok 4 42.61, Claude Opus 4 41.28. By level for Gemini 2.5 Pro: onset information 65.33, notation and note 56.00, chord and harmony 38.67, texture and form 37.78. Claude Opus 4: 57.11 / 36.89 / 35.56 / 35.56. Score images (PDF) are far worse: best is Claude Opus 4 at 24.22; ChatGPT-5-mini 7.33. Stated failure modes: models "frequently struggle to correctly identify bar positions"; hallucinated content not in the score; fewer than 10% of items stay correct through all levels by Level 2. (Verified) — [MSU-Bench, arXiv 2511.20697](https://arxiv.org/html/2511.20697v4)
- **LilyBench** (open-weight 14–22B models, LilyPond input): bar-count exact match 0.000–0.030, with median absolute error of 37–56 bars; models default to typical phrase lengths (16, 24, 32, 40). Error-detection macro-F1 0.005–0.041. Yet composer and genre recognition reach 0.76–0.96 (likely from metadata and style cues). (Verified) — [LilyBench](https://arxiv.org/html/2606.08722)
- **WildScore** (EMNLP 2025; reasoning over score images): the search summary gives GPT-4.1-mini a figure of 52.0 in one table and notes GPT-4.1-mini writes valid ABC but "reliability drops in extended sequences, with omissions or repeated bars". (Snippet; metric not confirmed) — [WildScore, arXiv 2509.04744](https://arxiv.org/pdf/2509.04744v2)
- **Grounding on real MIDI** (Decomposer, 2026): asked to reproduce input MIDI as Strudel code, zero-shot onset F1 on Lakh was Claude-Opus-4.6 0.28, GPT-5.5 0.27, Gemini-3.5-Flash 0.22 (0.50–0.57 on synthetic data); compile rates 0.57–0.82. A fine-tuned 8B model reached onset F1 0.60 on Lakh and 0.73 on synthetic. Authors: real MIDI "requires stronger input grounding than general-purpose LLMs provide". (Verified) — [Decomposer](https://arxiv.org/html/2607.01849v1)
- **Self-consistency**: GPT-4 could label the genre of its own JSON compositions with only F1 0.150 (13 genres). (Verified) — [Shin & Kaneko](https://arxiv.org/html/2507.12808)
- **Prompt sensitivity**: ABC-Eval reports that even simple tasks are sensitive to prompt wording. (Verified) — [ABC-Eval](https://arxiv.org/html/2509.23350)
- **Reasoning models help with counting**: DeepSeek-chat 30 vs DeepSeek-reasoner 91 on ABC bar counting. (Verified) — [ABC-Eval](https://arxiv.org/html/2509.23350)
- **MuChoMusic** is an audio-language benchmark (1,187 questions), not symbolic; a survey summary says it exposes over-reliance on text cues and weak temporal interpretation. (Snippet) — [survey, arXiv 2506.12958](https://arxiv.org/pdf/2506.12958)

### Inferences
- The benchmark pattern (syntax about 95%, counting good only with reasoning, bar localisation and error detection poor, harmony/form under 40%) says: do not ask the LLM to derive position, key, chords, or form from raw notes. Compute them with tools and hand them over as labelled facts; let the LLM spend its ability on choice and judgement.
- Error-detection F1 of about 25% means an LLM is a poor proof-reader of its own notes in text form. Any check for wrong notes, out-of-range notes, overlaps or clashes with other tracks should be a deterministic tool, not a self-review pass.
- The 0.22–0.28 onset F1 for copying real MIDI through code shows that even transcription-level faithfulness is not safe when the LLM re-emits a whole passage. Edits should be expressed as operations on existing notes (move, delete, add, transpose) and not as a full rewrite.
- No benchmark tests polyphonic voice leading or multi-track interaction with frontier models; the benchmarks are mostly single-staff or piano ABC. Failure rates on a 70-track Live set should be assumed worse.

### Gaps
- No published symbolic benchmark scores were found for the late-2026 frontier (Claude Opus 4.8, GPT-5.5, Gemini 3.x) other than Decomposer's MIDI-to-Strudel table and Libretto's agent results.
- No benchmark isolates **rhythm** reasoning (syncopation, swing, polymetre) for LLMs in symbolic form; MSU-Bench Level 1 "onset information" (best 65%) is the closest.
- An EAIM 2026 (AAAI workshop) paper reported in a search summary to show multimodal LLMs handle MIDI text well but fail on audio could not be opened (OpenReview blocked): [link](https://openreview.net/attachment?id=hKE8tQzueC&name=pdf). Unverified.
- MIDI-LLaMA (arXiv 2601.21740) reportedly beats an ABC-only baseline on understanding using MusicBERT MIDI embeddings; not read. [link](https://arxiv.org/pdf/2601.21740)

---

## 3. Context-conditioned writing: infilling, accompaniment, editing vs generating, and whether analysed context helps

### Takeaway
The measured gains come from three places: giving the model explicit controls or constraints taken from the context (rhythm, pitch range, density), framing the job as an edit of existing material rather than a blank-page generation, and wrapping generation in a score-then-revise loop with retrieval of real examples. Each of these roughly doubles or triples success in the studies that measured it; none of the studies is on bass music.

### Cited Findings

**Controls derived from context improve fit to a held-out part**
- Composer's Assistant 2, 5,000 Lakh examples per task: note F1 for whole-track infill rose from 31.65 (CA1) to 70.74 (CA2 large with all controls); random-measure infill 52.59→77.01; last-bar fill 53.74→78.34. Pitch-class-histogram entropy difference fell 50.53→14.69 on track infill. The authors say pitch-range and rhythmic conditioning had the largest effect on F1 and model size only a minor one (per-control ablation numbers not published). Note that the controls here are computed from the ground-truth part, so this is an upper bound on what "knowing the right rhythm and range" buys. (Verified) — [CA2](https://arxiv.org/html/2407.14700v1)
- CA2 control set: horizontal onset density (6 bins), vertical onset density (5), rhythmic interest (3), average pitch classes per onset (5), step/leap propensity (7), pitch range strict/loose per track or per track-measure, 1D and 2D rhythmic conditioning (give the rhythm, model picks pitches). (Verified) — [CA2](https://arxiv.org/html/2407.14700v1)
- MIDI-LLM: for infilling, the text prompt has "minimal influence"; the surrounding MIDI context dominates. (Verified) — [MIDI-LLM](https://arxiv.org/html/2511.03942v1)
- Agogic: a decode-time constraint roughly doubled caption adherence (instrument F1 0.28→0.60; correct key 0.16→0.35) with no loss in distributional fit; free generation follows captions weakly. (Verified) — [Agogic](https://arxiv.org/html/2608.03999v1)

**Accompaniment and infilling by trained models reach "not distinguishable in short clips"**
- Anticipatory Music Transformer: paired human comparison of 20-second accompaniments against the human-composed original found no significant preference (p = 0.194 reported in a secondary summary); the plain autoregressive baseline was strongly disfavoured. (Snippet; numbers from secondary summaries) — [AMT, arXiv 2306.08620](https://arxiv.org/pdf/2306.08620)
- CA2 listening study: 28 volunteers, 18 snippets of about 16 bars (6 real, 12 co-written with the system), rated 0–4 on rhythmic correctness, pitch correctness, memorability and overall. None of 8 paired t-tests was significant after Holm–Bonferroni correction; uncorrected, "overall" for the system without controls was p = 0.039 and memorability p = 0.052. (Verified) — [CA2](https://arxiv.org/html/2407.14700v1)

**Editing beats regenerating, up to a point**
- BeatEdit (beat exact match on changed beats): accompaniment editing 0.480 vs best generative baseline 0.278; error correction 0.726 vs about 0.39; segment completion 0.436 vs 0.069 for an anticipatory autoregressive model. 33 raters gave edit methods MOS 4.13–4.21 vs 3.05–3.25. Limit: at near-complete rewriting editing drops to 0.045–0.090; "the task reverts to generation" when no draft survives. Test data is synthetic corruption of real pieces. (Verified) — [BeatEdit](https://arxiv.org/html/2607.11124)
- Not that Groove (zero-shot LLM edits of one-bar drum grooves; 1,116 test pairs from 8 seed grooves; 31 drummer-labelled dev pairs): best model (gpt-4.1 family) passes 68% of unit tests; unit tests agree with a professional drummer at 89% true-positive and 94% true-negative. Failure modes: malformed grids; over-literal edits (reducing a swing groove to two notes to satisfy "fewer notes"); misreading "last 8th note" as grid positions. A 32B reasoning model (QwQ-32B) was rated "good" by the drummer more often than gpt-4.1-mini (21 vs 16 of 31). (Verified) — [Not that Groove](https://arxiv.org/html/2505.08203)
- ABC-LLM (Llama 3.1 8B + LoRA on 496,038 operation records; five operations on a persistent ABC lead sheet): the unadapted LLM produced an admissible score in 29.37% of 1,750 turns and complied in 72% of those; adapted, 99.37% and 98%. Adapted inpainting kept 8,886 of 9,043 non-target bars unchanged; chord addition kept 4,639 of 4,644 melody bars. Common base-model failure: "Add chords" responses that also changed the melody. Irish monophonic tunes only; no human evaluation. (Verified) — [arXiv 2609.34994](https://arxiv.org/html/2609.34994)

**Score-then-revise loops and retrieval with a frontier agent (Claude Code, Opus 4.8)**
- Libretto: gap filling in real songs passed its gates in 6/51 cases single-shot and 20/51 (39%) with up to three feedback rounds; 33/51 improved. Full-piece generation: 10/16 single-shot, 15/16 with the loop. Retrieval of similar real pieces on vs off for full pieces: 6/8 vs 2/8. Feedback is given in musician words ("less sparse", "reduce harmonic instability"), not as metric targets; the best candidate so far is kept. Without retrieval the agent's pop/rock output collapsed to the 5th percentile of mean note duration; failed gap fills averaged 4.36 extreme axes vs 2.25 for passes. Gradual morphing between pieces passed 11/21. Validation uses the authors' own 29-axis statistical gates on a 314-song Lakh subset; **no listening study**; no ablation isolating the feedback. (Verified) — [Libretto](https://arxiv.org/html/2606.22708v1)
- TOMI: a rule-based validator returns error reports to GPT-4o for iterative repair of the structure; structured links beat the same LLM placing clips directly (FAD 3.51 vs 5.84). (Verified) — [TOMI](https://arxiv.org/html/2506.23094)
- ComposerX (2024, multi-agent GPT-4, ABC): reported to raise GPT-4's composition quality over single-agent prompting. (Snippet) — [ComposerX, arXiv 2404.18081](https://arxiv.org/pdf/2404.18081)

**Does analysed context beat raw notes?**
- Direct ablation not found. Indirect support: (a) LLMs cannot reliably locate bars or infer harmony from raw notation (section 2); (b) Libretto places key, meter, tempo and a chord label per bar in the text itself and feeds back corpus-relative descriptors; (c) CA2's largest gains come from explicit rhythm and range conditioning; (d) in-context examples moved GPT-4 music reasoning from 25.6% to 38.0%. — [MSU-Bench](https://arxiv.org/html/2511.20697v4), [Libretto](https://arxiv.org/html/2606.22708v1), [CA2](https://arxiv.org/html/2407.14700v1), [ChatMusician](https://arxiv.org/html/2402.16153)
- Counter-evidence on few-shot examples: in LilyBench three in-distribution demos improved distributional fit but halved compile rate, and narrow demos made output valid but generic. (Verified) — [LilyBench](https://arxiv.org/html/2606.08722)

### Inferences
- For "write an alternative bass part for this section", the strongest supported recipe is: (1) tools extract key, chord per bar, kick/snare grid, existing bass rhythm, register per track and density per bar; (2) the LLM is given these plus the existing part and asked for **edits or a variation with a stated rhythm skeleton and pitch range**; (3) a deterministic checker scores the result against the song's own statistics (not a generic corpus) and returns plain-language feedback; (4) keep best of N rounds. Libretto's 12%→39% and CA2's 32→71 F1 are the supporting numbers, with the caveat that neither is on electronic music.
- Retrieval should come from the producer's own set and sets like it (other sections, other bass clips), since Libretto's retrieval gain came from grounding in real pieces of the same genre, and general corpora lack bass music (section 4).
- LLM edits satisfy the letter of an instruction while breaking style (the two-note swing groove). Checks must include "what must be preserved" as well as "what must change", as in ABC-LLM's operation contracts.
- "Indistinguishable from human in a 16–20 second clip" results are for trained infilling models on pop/classical MIDI with General MIDI sounds. They do not transfer to a claim about frontier LLMs or about bass music.

### Gaps
- No study found that ablates **analysed context vs raw notes** for a frozen frontier LLM writing a part into an existing multitrack.
- No study found on LLM (or any model) writing **bass parts into multitrack electronic music** with evaluation by producers.
- No published per-control ablation for CA2.
- AMT figures were not checked against the paper's own tables in this session.

---

## 4. What is specific to electronic/bass music that general symbolic corpora lack; EDM/bass-music MIDI corpora

### Takeaway
No public symbolic corpus of bass music (dubstep, drum and bass, bass house, etc.) was found, and the academic literature on how bass-music parts are composed is very thin; the one active project (RITMO, Oslo) works from producers' Ableton Live sets and argues groove in this music lives in continuous sound (spectral, dynamic and spatial change), not only in note onsets. General MIDI corpora and every text representation surveyed here encode pitch, onset and duration only, so they cannot represent the things that carry a bass-music "line": patch choice per hit, modulation and automation, and timbre contrast between answering sounds.

### Cited Findings
- RITMO project "Groove design in Bass music" (Baptiste Bacot): studies how producers design groove; hypothesis that bass music aims to engage attention and expectation rather than simply make people move; argues for extending the duration-based view of rhythm so that continuous sounds carry groove through spectral, dynamic and spatial dimensions; method is analysis of a corpus of professionally produced **Ableton Live sets** plus fieldwork in Norway, the UK and Germany. No publications listed on the page. (Verified) — [RITMO project page](https://www.uio.no/ritmo/english/people/postdoctoral-fellows/baptistb/groove-design-in-bass-music.html)
- Generative Electronica Research Project (Eigenfeldt & Pasquier, about 2011–2013): hand-transcribed corpus in four genres (Breaks, Drum and Bass, Dubstep, House) driving the GESMI generator; the authors report automatic transcription was "good enough to get published... but not good enough to use" (one beat transcription found 31 unique kick and 40 snare patterns). Corpus not confirmed public. (Snippet) — [eContact! 14.4 article](https://econtact.ca/14_4/eigenfeldt_generativeelectronica.html); [project page](https://www.metacreation.net/projects/generative-electronica-research-project)
- TOMI's electronic-music MIDI clip database holds only 209 bass clips out of 4,432 MIDI clips, against 274,680 audio samples; the system leaves sound design and mixing unsupported. (Verified) — [TOMI](https://arxiv.org/html/2506.23094)
- GigaMIDI (TISMIR 2025): 1,437,304 unique MIDI files, 5.3M tracks, 1.8B notes; 7M loops of 1–8 bars detected in non-expressive tracks; 31% of tracks flagged as expressively performed. No bass-music genre coverage confirmed. (Snippet) — [GigaMIDI, arXiv 2502.17726](https://arxiv.org/abs/2502.17726v1); [dataset card](https://huggingface.co/datasets/Metacreation/GigaMIDI)
- A proprietary MIDI collection (UMD-600MB) lists an EDM category with Trance, House, Synthwave, Dance and Arcade sub-genres; no dubstep or bass-music label. (Snippet) — [Zenodo record](https://zenodo.org/records/14560336)
- All text representations reviewed drop timbre; Libretto explicitly abstracts away velocity, microtiming, original timbre and drums; MIDI-LLM has no velocity. (Verified) — [Libretto](https://arxiv.org/html/2606.22708v1); [MIDI-LLM](https://arxiv.org/html/2511.03942v1)
- Leads not read (PDF could not be parsed here): a NIME 2019 paper on generating bass lines for drum loops (search summary: House and Soca) — [Zenodo PDF](https://zenodo.org/records/3672928/files/nime2019_paper040.pdf); an ISMIR 2023 paper reported in a search summary as a pipeline for transcribing electronic-music bass lines after source separation — [ISMIR archive PDF](https://archives.ismir.net/ismir2023/paper/000059.pdf). Both unverified.
- Practitioner-level (not academic): production guides describe dubstep bass as a sub layer for weight plus a mid-bass layer for movement, wobble as an LFO on filter cutoff, and distinguish sub-weight minimalism (UK dubstep) from "bright, distorted, highly articulated bass sound design" (brostep). (Snippet; practitioner source) — [orphiq guide](https://orphiq.com/resources/what-is-dubstep); [Melodigging](https://www.melodigging.com/genre/dubstep)

### Inferences
- Knowledge the agent needs that Lakh-style corpora cannot teach: (a) a bass "note" is often a trigger for a patch whose pitch may be fixed or irrelevant, so the composition variables are *which sound, when, how long, how it moves*; (b) lines are frequently one or two pitch classes, with interest carried by rhythm and timbre change; (c) phrases are built as call and response between contrasting sounds, usually across separate tracks, so the "bass part" is a multi-track object; (d) automation and modulation curves are part of the composition; (e) the sub layer follows different rules from the mid layer (sustained, monophonic, tied to kick placement). These points are my synthesis from the practitioner sources and the project brief; no academic source was found that states or measures them.
- The representation for this agent should therefore be an **event list across the bass group**: (track/patch, start slot, length, pitch, velocity, optional automation gesture tag), plus per-patch descriptors of how each sound behaves (short stab, sustained growl, pitched or not), because the LLM cannot hear the patches. This is closer to TOMI's link tuples or a drum-grid (one row per sound) than to a pitched staff.
- The drum-grid format that LLMs edit at 68% unit-test pass (Not that Groove) is a natural fit for a multi-patch call-and-response bass phrase: one row per patch, one column per 16th (or finer), symbols for hit strength and length.
- Since no corpus exists, the producer's own sets are the corpus. The RITMO project independently chose Ableton Live sets as its primary data for the same reason.

### Gaps
- No peer-reviewed analysis found of call-and-response bass phrasing, one-note basslines, or rhythm-as-melody in bass music; no symbolic dataset of dubstep/DnB/bass-house parts; no study of automation as a compositional parameter in symbolic generation.
- Whether the Eigenfeldt/Pasquier transcribed corpus is obtainable was not established.
- No evidence found on how well LLMs use text descriptions of patches (for example "short metallic stab", "sustained growl") to choose which sound answers which.

---

## 5. Rhythm and groove: microtiming, swing, velocity

### Takeaway
Groove has been modelled successfully only by trained models using a fixed 16th-note grid with three values per cell (hit, velocity, timing offset), from the Groove MIDI Dataset (over 13 hours of professional drumming); general LLMs have been tested only on coarse grids with two velocity levels and no microtiming. Performance-time tokens reproduce timing statistics better than beat grids, but no perceptual benefit has been shown yet.

### Cited Findings
- Groove MIDI Dataset / GrooVAE (ICML 2019): "over 13 hours of recordings by professional drummers" aligned with "fine-grained timing and dynamics information"; the headline task is humanisation (turning a quantised score into a performance) and inverting transformations such as quantisation and voice removal. (Verified abstract only) — [Gillick et al., arXiv 1905.06118](https://arxiv.org/abs/1905.06118)
- GrooVAE's representation is a 16th-note grid with, per drum voice per step, a hit bit, a velocity and a continuous timing offset; the dataset has 1,150 MIDI files and over 22,000 measures. (Unverified in this session; from the dataset's public description) — [Magenta Groove dataset page](https://magenta.tensorflow.org/datasets/groove)
- Beat-grid tokenisations quantise onsets with a median round-trip error of 53 ms vs 2.3 ms for 10 ms performance-time tokens; onset inter-onset-interval divergence from real music: PerTok 0.011, PMT 0.032, ABC 0.079, REMI 0.152, MIDI-Like 0.160. Perceptual benefit unproven (automatic listener preference 60%, p = 0.07, piano only). (Verified) — [Agogic](https://arxiv.org/html/2608.03999v1)
- CA2 reports "groove similarity" of 99.97 for its outputs vs 97.84 for CA1: the metric is saturated and does not separate systems. Its grid allows 12 onset positions per quarter note (so triplets and 32nds but no free microtiming). (Verified) — [CA2](https://arxiv.org/html/2407.14700v1)
- GigaMIDI defines three heuristics to tell performed from grid-entered MIDI: distinct note velocity ratio (DNVR), distinct note onset deviation ratio (DNODR), and note onset median metric level (NOMML); NOMML performs best (a source reports 100% classification accuracy, self-reported and not checked). (Snippet) — [GigaMIDI](https://arxiv.org/abs/2502.17726v1)
- LLM drum-groove editing used only hard/soft hits and no timing offsets; a single professional drummer validated the dev set. (Verified) — [Not that Groove](https://arxiv.org/html/2505.08203)
- Bass-music groove research argues groove qualities also sit in spectral, dynamic and spatial change of continuous sounds, not only in onset timing. (Verified, project description) — [RITMO](https://www.uio.no/ritmo/english/people/postdoctoral-fellows/baptistb/groove-design-in-bass-music.html)
- JSON-emitting GPT-4 "sometimes ignores features like velocity". (Verified) — [Shin & Kaneko](https://arxiv.org/html/2507.12808)

### Inferences
- An LLM should not be asked to write tick-level microtiming or fine velocity curves as numbers: there is no evidence it can, and some that it ignores velocity. The safer split is LLM chooses grid positions and accent pattern (strong/weak/ghost); a tool copies timing offsets and velocity shape from the set's own drums or existing bass clips (a groove template extracted from the song), as GrooVAE-style humanisation does with a trained model.
- In much bass-heavy electronic music the notes sit hard on the grid and feel comes from note length, envelope, sidechain and modulation rate. For this genre "groove" checks should include gate length relative to the kick and modulation rates in note values, not only onset swing. (My inference; supported in spirit by the RITMO framing.)
- Grid resolution must be chosen per clip (16ths, 16th triplets, 32nds); CA2's 12-per-quarter grid is a practical precedent that covers both.

### Gaps
- No verified study of **drum-conditioned bass generation** in symbolic form for electronic music (NIME 2019 lead unread). The bass-given-drums direction is mostly studied in audio.
- No measurement of frontier LLMs writing swing or microtiming offsets in text.
- GrooVAE listening-test numbers were not retrieved.

---

## 6. Evaluation: objective metrics, held-out-part ranking, listening tests, and their weak points

### Takeaway
The field uses three families: reconstruction against a held-out part (note F1, beat exact match), distribution or descriptor similarity (FMD, JS/overlap of feature histograms, groove and pitch-class statistics), and small listening tests. Each has a known blind spot: reconstruction punishes valid alternatives, distribution metrics cannot score one clip and can be gamed by bland output, and listening tests are small, short-clip and poorly standardised. None has been validated for bass music.

### Cited Findings

**Reconstruction of a held-out part**
- CA2: note-onset F1, precision, recall on 5,000 masked examples per task (random measures, whole track, last bar); pitch-class-histogram entropy difference; groove similarity. Groove similarity saturates at 99.97. (Verified) — [CA2](https://arxiv.org/html/2407.14700v1)
- BeatEdit: beat exact match on perturbed beats, note-level F1, mean pitch error, plus FMD; authors note synthetic corruption means the metrics "reward recovering the specific original". (Verified) — [BeatEdit](https://arxiv.org/html/2607.11124)
- Decomposer: onset F1, frame F1, instrument F1 between input and re-rendered MIDI, plus compile rate and an LLM rubric. (Verified) — [Decomposer](https://arxiv.org/html/2607.01849v1)

**Distribution and descriptor metrics**
- Fréchet Music Distance (2024/25): embedding-based distance between sets of symbolic pieces; its authors say it needs validation by listening tests with musicians and is sensitive to the embedding model. A later paper notes Fréchet distances have sample-size and model-dependent bias. (Snippet) — [FMD, arXiv 2412.07948](https://arxiv.org/html/2412.07948v1); [arXiv 2607.27909](https://arxiv.org/pdf/2607.27909v1)
- LilyBench shows the two families disagree: narrow, well-formed output got the best JS descriptor similarity (89.44) and the worst FMD (1.75–1.98); "JS can be gamed by narrow but well-formed outputs, while FMD does not localise which musical property changed"; recommends reading compile rate, JS and FMD side by side. (Verified) — [LilyBench](https://arxiv.org/html/2606.08722)
- Libretto: 29 descriptor axes (rhythm, harmony, melody, texture, form, within-song variation), each a percentile against a frozen 314-song corpus; values at or below the 5th or at or above the 95th percentile count as "extreme". Real songs themselves average 3.4 extreme axes (90th percentile: 7), so a zero-extremes rule would reject real music. Adds a copy-risk score (passing fills 0.233, flagged 0.383). Axes carry weak genre signal (8-genre accuracy 0.384, about 3.1x chance). No human validation. (Verified) — [Libretto](https://arxiv.org/html/2606.22708v1)
- ABC-LLM: overlap area and KL divergence of feature distributions vs a reference corpus, chord-tone ratio, and tonic-relative longest-common-subsequence similarity for memorisation, with held-out data as the baseline copy rate (15.6–27.6% of real held-out tunes exceed 0.8 similarity). The authors call these "formative descriptors, not quality scores" and note ceiling effects for in-scale metrics. (Verified) — [arXiv 2609.34994](https://arxiv.org/html/2609.34994)
- Agogic: FMD, onset-IOI Jensen–Shannon divergence, caption attainment; the authors state the result is distributional and make no perceptual claim. (Verified) — [Agogic](https://arxiv.org/html/2608.03999v1)
- TOMI (audio output): FAD with two embeddings plus inter-phrase latent similarity for structure. (Verified) — [TOMI](https://arxiv.org/html/2506.23094)
- A 2025 survey notes symbolic evaluation is less standardised than audio, with many papers defining their own metrics. (Snippet) — [arXiv 2509.00051](https://arxiv.org/pdf/2509.00051)

**Instruction/unit-test checks**
- Not that Groove: automated unit tests per instruction, validated against one professional drummer (true positive 89%, true negative 94%); authors say tests are necessary, not sufficient (cannot judge style). (Verified) — [Not that Groove](https://arxiv.org/html/2505.08203)
- ABC-LLM reports *admission* (output parses and is checkable) separately from *compliance given admission*, so that a small well-behaved subset is not mistaken for reliability (base model: 29% admitted, 72% of those compliant). (Verified) — [arXiv 2609.34994](https://arxiv.org/html/2609.34994)

**Listening tests**
- Designs seen: CA2 — 28 volunteers, 18 snippets of about 16 bars, 0–4 ratings on rhythm, pitch, memorability, overall, paired t-tests with Holm–Bonferroni ([CA2](https://arxiv.org/html/2407.14700v1)); BeatEdit — 33 raters, 1–5 MOS ([BeatEdit](https://arxiv.org/html/2607.11124)); Poltronieri et al. — 16 participants, pairwise, Bradley–Terry scores, overlapping errors ([arXiv 2610.34247](https://arxiv.org/html/2610.34247)); TOMI — 73 online responses, 5-point scale, 12 compositions, 25% professionals ([TOMI](https://arxiv.org/html/2506.23094)); ChatMusician — pairwise preference 76% over GPT-4, Wilcoxon p = 2.7e-6 ([ChatMusician](https://arxiv.org/html/2402.16153)); NotaGen — A/B against human compositions, 92 music-college participants ([NotaGen](https://arxiv.org/html/2502.18008v5)); AMT — paid pairwise judgements of 20-second clips ([AMT](https://arxiv.org/pdf/2306.08620)).
- A 2026 review of ISMIR 2020–2025 music-generation user studies found protocols vary widely and are "rarely specified in enough detail to be reproduced"; 284 rating items reduce to six dimensions: Rhythm, Melody, Audio, Composition, Structure, Lyrics. (Verified abstract) — [arXiv 2611.21809](https://arxiv.org/abs/2611.21809)
- "Accompaniment Prompt Adherence" (2025) proposes a measure specifically for whether a generated accompaniment follows its context; not read. (Snippet, title only) — [arXiv 2503.06346](https://arxiv.org/pdf/2503.06346)

### Inferences
- Held-out-part ranking (hide the real part, ask whether a judge ranks the real part above generated or shuffled alternatives) is not reported as a named protocol in the sources read; the nearest are CA2's masked-track F1 and the Poltronieri accompaniment-retrieval MAP (best 0.82). For a judge of bass parts, retrieval-style scoring (does the judge pick the real part for this section out of parts from other sections or songs?) is the better-supported design because it does not punish valid alternatives the way note F1 does.
- Note F1 against the producer's own part is nearly meaningless for an agent whose job is to write an *alternative*: a good alternative scores low by design. Use it only to test context-reading (can the system predict a hidden part given strong controls).
- Corpus-percentile gating (Libretto) transfers if the reference corpus is the song or the producer's own sets; a pop/rock corpus would flag a one-note sub line as "degenerate". The fact that real songs average 3.4 extreme axes shows thresholds must be calibrated on real examples of the target style.
- Every listening test above uses short clips (15–20 s or about 16 bars) with general listeners or students, rendered with neutral sounds. For bass music the patch is most of the result, so tests must be in the real mix with the real sounds, judged by producers of the genre; none of the surveyed studies does this.
- Report admission and compliance separately (ABC-LLM) for the agent: how often is the output a valid, in-range, non-overlapping clip, and separately how often does a valid one meet the brief.

### Gaps
- No study found correlating note F1, groove similarity or pitch-class metrics with human ratings for infilled or accompaniment parts.
- No validated objective metric exists for timbre-driven, multi-patch bass phrases; no listening-test protocol for bass music was found.
- The full text of the user-study review (arXiv 2611.21809) and of the 2025 evaluation survey (arXiv 2509.00051) was not read; only abstracts or summaries.
