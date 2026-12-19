# Audio perception and mixing for an LLM agent working on a multitrack Live set (state as of Dec 2026)

Reading notes: "not re-fetched" means the source is cited from prior knowledge of a well-known paper or standard and the page was not opened in this session; treat those numbers as unverified. Practitioner sources are labelled [practitioner]. 2026 arXiv items are preprints unless a venue is given.

## 1. Audio-language models: what can they actually perceive about music production?

### Takeaway
As of late 2026, general audio-language models hear coarse musical content (genre, instrument family, rough timbre) but are unreliable on fine comparisons and on mix faults: most open models sit at chance when asked whether two clips differ, a general model scores 0.37 against 0.25 chance on opposite mix faults (too loud vs too quiet, muddy vs thin), and "listen and revise" loops with Gemini, GPT-4o-audio and Qwen3-Omni make mixes worse on average. Small trained critics and task-specific fine-tunes do far better than prompting a large model.

### Cited Findings

Text priors and benchmark validity
- MuChoMusic: 1,187 human-validated multiple-choice questions on 644 tracks; the authors themselves flag over-reliance on the language modality — [MuChoMusic, ISMIR 2024](https://arxiv.org/abs/2408.01337v1)
- Text-only LLMs with no audio reach up to 56.4% on MuChoMusic; OpenMU (fine-tuned from Llama 3 8B) scores below its own text-only base model; on the original benchmark only 2 audio-language models degrade significantly when audio is replaced with noise, and none falls to chance. The RUListening filter brings text-only models to chance — [Are you really listening? (2025)](https://arxiv.org/html/2504.00369v2)
- For Qwen-Audio and MU-LLaMA, a good MuChoMusic score does not imply the audio contributed much to the answer, although models can still localise key sound events — [Investigating Modality Contribution in Audio LLMs for Music (2025)](https://arxiv.org/html/2509.20641v2)

MIR-style tasks (CMI-Bench, ISMIR 2025, 14 tasks)
- All tested models fall far below supervised systems. Key detection (Giantsteps, gross-error score): Qwen2-Audio 8.28, MusiLingo 9.50, SALMONN 7.70, LTU 7.61, MU-LLaMA 7.56, Audio Flamingo 8.21, against 74.3 supervised. Beat tracking F: Qwen-Audio 23.69, Qwen2-Audio 7.50, the rest under 12, against 88.3. Instrument (NSynth): GAMA 58.37, Qwen2-Audio 37.62, MU-LLaMA 0.00, MusiLingo 0.00, against 78.2. Genre (GTZAN): Qwen2-Audio 72.07 against 83.9. Melody extraction: all under 6% against 72.3. Emotion regression R² negative for every model — [CMI-Bench](https://arxiv.org/html/2506.12285v2)
- The authors add that peak scores often coincide with training/test overlap, sequential tasks (beat, melody, technique) are "poorly handled by all evaluated models", and prompt interpretation is "fragile" — [CMI-Bench](https://arxiv.org/html/2506.12285v2)

General audio reasoning benchmarks
- MMAU test-mini music subset: Audio Flamingo 3 73.9, Gemini 2.5 Pro about 68.3 (71.6 overall) — [Step-Audio 2 report table](https://arxiv.org/pdf/2507.16632); Qwen2.5-Omni-7B 65.9 music — [Omni-R1](https://arxiv.org/pdf/2505.09439). Column order for Audio Flamingo 3 differs between sources; check headers before quoting.
- The Omni-R1 paper's title question ("Do you really need audio to fine-tune your audio LLM?") signals the same text-prior problem on MMAU — [Omni-R1](https://arxiv.org/pdf/2505.09439) (finding inferred from title and search summary; body not read)
- MMAR: music is the hardest modality; Qwen2.5-Omni 40.78% and Gemini 2.0 Flash 50.97% on music — [MMAR](https://arxiv.org/pdf/2505.13032)
- MMAU-Pro overall: Gemini 2.5 Flash 59.2%, Qwen2.5-Omni-7B 52.2%, Audio Flamingo 3 51.7% — [MMAU-Pro](https://arxiv.org/pdf/2508.13992)

Fine listening: can they hear a difference? (MusicListenBench, Nov 2026 preprint)
- Paired-clip same/different tasks on melody, chord quality, instrument and tempo, with a flip/stay control where a model that ignores the audio scores 50%. Flip/stay accuracy: Qwen2-Audio 50.7, Audio Flamingo 3 51.4, Phi-4-multimodal 49.1, Kimi-Audio 51.0, GPT-Audio-mini 49.6, GPT-Audio-1.5 52.1, Qwen2.5-Omni 61.2, Gemini 3.8 Flash 64.0, Gemini 2.5 Pro 74.2, humans (12 listeners) 87.0 — [MusicListenBench](https://arxiv.org/html/2611.29375)
- Timbre is the strongest dimension for Gemini (2.5 Pro 88.4 clean, 3.8 Flash 85.6) against 95.8 human; harmony is weakest (68.8 / 54.4 against 87.5) — [MusicListenBench](https://arxiv.org/html/2611.29375)
- On real recordings open models score 48.3-55.5% and Gemini 2.5 Pro 73.8% — [MusicListenBench](https://arxiv.org/html/2611.29375)
- A LoRA post-training run (GRPO, 10,000 items) lifts Qwen2.5-Omni to 99.0% clean and 86.0% flip/stay on rendered audio, but only 52.1 to 62.8% on real recordings, with a false-flip rate still 26.1%. Its EQ false-flip rate (±3 dB shelves at 200 Hz and 4 kHz) fell from 33.7% to 1.4% — [MusicListenBench](https://arxiv.org/html/2611.29375)
- Limits stated by the authors: single instruments or stems only, full mixes untested, all clips normalised to −23 LUFS so level differences are never tested — [MusicListenBench](https://arxiv.org/html/2611.29375)

Mix faults specifically
- MixJudge (Oct 2026 preprint) defines 11 vocal-mix issues: too loud, too quiet, muddy, thin, harsh, dull, too wet, too dry, over-compressed, under-compressed, masking; synthesised at mild/medium/severe with 18 recipes; 78,740 training examples from 236 MoisesDB and 134 MUSDB18-HQ songs; evaluated on 4,557 synthetic examples and 88 raw/professional vocal pairs from 23 MedleyDB songs — [MixJudge](https://arxiv.org/html/2610.30783)
- Opposite-issue "both poles" accuracy: adapted MixJudge 0.839, Qwen2.5-Omni 0.374, chance 0.250. Severity correlation 0.971 against 0.309. Full-order severity accuracy 0.922 against 0.239. Baselines also included frozen CLAP, Music Flamingo and Audio Flamingo Next; Gemini and GPT-4o-audio were not tested — [MixJudge](https://arxiv.org/html/2610.30783)
- MixJudge limits: vocal plus backing only, mono, stereo width and phase excluded, no human-rating correlation reported, 23 evaluation songs — [MixJudge](https://arxiv.org/html/2610.30783)
- In MixAgent's ablation, a prompted (untrained) Qwen3-Omni critic made corrections of which only 42-52% improved the mix, and mean error went up for all three feedback forms; final error 2.18-2.44 MRS against 2.17 with no refinement at all — [Agentic Music Post-Production, Oct 2026](https://arxiv.org/abs/2610.29093)
- For Qwen3-Omni, Gemini 3.8 Flash and GPT-4o-audio, three rounds of "Self-Critic" (write a critique, then revise) gave higher spectral error than "Self-Refine" for every model on both datasets, and neither consistently beat a single pass (e.g. GPT-4o-audio MedleyDB MSS 3.67 single-pass, 3.95 self-refine, 4.53 self-critic) — [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093)
- MixAssist (COLM 2025): 431 audio-grounded turns from 7 sessions with 12 producers. Fine-tuned Qwen-Audio ranked first by an LLM judge in 50.4% of cases (score 7.06/10), LTU 44.4% (6.48), MU-LLaMA 5.2% (1.46). In 100 human comparisons by 10 producers the generated reply was preferred 40%, the human expert 33%. The main complaint was missing audio analysis ("It would have been more helpful had it been able to analyze the audio", P5) — [MixAssist](https://arxiv.org/html/2507.06329v1)
- MixCards (Oct 2026 preprint): structured descriptions of multi-source scenes; best model about 60% on its card-field score — [MixCards](https://arxiv.org/html/2610.38276) (search summary only; not about music mixing)

Licence and local-run notes
- MuQ: code MIT, weights CC-BY-NC 4.0, 24 kHz input — [MuQ repo](https://www.github.com/tencent-ailab/MuQ)
- MERT-v1-330M model card lists CC-BY-NC 4.0 — [MERT-v1-330M](https://huggingface.co/m-a-p/MERT-v1-330M/blob/main/README.md?code=true)
- Music Flamingo is built on the 7B Audio Flamingo 3 backbone; NVIDIA publishes 7B checkpoints — [NVIDIA Music Flamingo page](https://research.nvidia.com/labs/adlr/MF). A secondary blog says the licence is NVIDIA's non-commercial research licence; not confirmed against the licence file — [blog](https://aiadoptionagency.com/?p=15310)

### Inferences
- For this application the audio-language model should not be the judge of level, balance, masking or dynamics. The published numbers put general models near chance on exactly the comparisons a mix decision needs (is A louder, duller, more compressed than B), and the two independent 2026 agent papers both found unprompted critique harmful.
- What these models are good for: coarse labelling that measurement cannot give cheaply (instrument family, role guess, timbre adjectives, genre), with Gemini-class models clearly ahead of open ones on timbre. Use them to annotate, not to adjudicate.
- Any audio-model judgement used in the agent needs a control of the MusicListenBench kind: swap the audio for a decoy or a level-matched alternative and check that the answer changes. Without it, text priors from track names will look like listening.
- Fine-tuning closes much of the gap on a narrow task with modest data (10k pairs; 78k synthetic states), but transfer from rendered or synthetic training audio to real recordings is weak (99% to 62.8%). A private corpus rendered from the user's own sets is the right training distribution.

### Gaps
- No benchmark found that tests audio-language models on full-mix faults (balance between several instruments, masking between named stems, stereo problems). MixJudge is vocal-vs-backing and mono.
- No published test of relative level perception by any audio-language model was found; MusicListenBench normalises loudness away.
- No results found for electronic or bass music specifically in any of these benchmarks; training data and test sets are Western pop/rock, MedleyDB, MoisesDB, MUSDB.
- Licence and Apple Silicon (MLX) run status for Qwen2.5-Omni, Qwen3-Omni and Audio Flamingo 3 not confirmed in this session; the search returned nothing usable.
- No MuChoMusic/CMI-Bench numbers found for Gemini 3.x or Qwen3-Omni.

## 2. Measured features as text vs learned embeddings vs raw audio

### Takeaway
The evidence favours a hybrid: measured descriptors as text for anything quantitative (levels, bands, dynamics, stereo), a small trained head over frozen embeddings for learned judgements, and raw audio into a general model only for coarse description. Text-only agents execute explicit mix instructions accurately but translate abstract perceptual goals badly, and simply adding measurements does not fix that; numerical, tool-level feedback beats verbal advice.

### Cited Findings

Features as text
- SAR-LM turns audio into text features (PANNs event tags, Whisper transcripts, MT3 notes, Chordino chords, Musicnn tags, emotion values) and lets an LLM reason over them. Overall MMAU 73.5 / MMAR 69.3 with Gemini 2.5 Pro as reasoner. On MMAU music, Gemini with symbolic features scores 64.97 against 72.46 for Gemini given the audio; music is the weakest category for symbolic input (speech 82.28). On MMAR music, symbolic features give 56.31 against a best reported baseline of 50.97 — [SAR-LM](https://arxiv.org/html/2511.06483)
- LLM2Fx (WASPAA 2025): text-only LLMs predict EQ and reverb settings from a word. EQ distance (MMD, lower is better): GPT-4o 0.22, Llama-3.3-70B 0.24, Mistral-7B 0.30, Llama-3.2-1B 0.64, the CLAP-optimisation baseline Text2FX 0.55, ground-truth bound 0.09, random 0.53. Adding DSP features of the audio to Mistral-7B moved EQ 0.30 to 0.27 but reverb 0.45 to 0.55; DSP code alone made reverb much worse (0.77); five few-shot examples gave 0.23 / 0.28; everything combined 0.22 / 0.27. No listening test; single tracks only — [LLM2Fx](https://arxiv.org/html/2505.20770v2)
- TOMORI (Oct 2026 preprint): a code-writing agent in REAPER that gets no audio, only project state as text, and may measure band levels with its own code or FFmpeg. 110 reference edits from one song in three instruction forms. Error reduction from explicit to abstract instruction: 83.8% to 33.9% (kimi-k3), 76.0% to 32.8% (claude-fable-5), 85.3% to 32.0% (deepseek-v4-pro). Under abstract instructions only about a fifth of parameters land within 0.01 of the reference; overshoot and extra, unrequested processing are the main failures. Agents chose to measure audio in only 7 of 990 deliveries; forcing measurement (28 cases) raised tool calls from 11.0 to 18.9 with no clear gain. The authors name "translation from measurements to edits" as a separate unsolved step — [TOMORI](https://arxiv.org/html/2610.25344v1)
- MixAgent compared three forms of critic feedback for the same repair: perceptual advice, tool-specific advice, and numerical corrections. After training, final error was 2.09, 1.98 and 1.75 MRS respectively; trained numerical corrections even beat oracle verbal advice written with access to the ground truth (1.87 / 1.78). The authors conclude that "converting verbal advice into settings remains difficult" — [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093)

Embeddings
- Production-style encoders are a separate family from content encoders. Fx-Encoder++ (ISMIR 2025) extracts per-instrument effect representations from a mixture, trained contrastively on identical random effect chains (EQ, delay, distortion, stereo imager, compression, limiter, reverb, gain); it beats FX-Encoder and AFx-Rep on MUSDB18 and MedleyDB, notably on bass and drums, but "suffers in the presence of novel timbral characteristics" — [Fx-Encoder++](https://arxiv.org/abs/2507.02273), [code](https://github.com/SonyResearch/Fx-Encoder_PlusPlus)
- A 2026 paper states that audio foundation models lack fine understanding of effects because effects are used as training augmentations, which makes the models invariant to them — [PEACE](https://arxiv.org/pdf/2610.03405) (claim seen in search summary; experiments not read)
- MixAgent's trained critic uses a frozen effects-aware encoder (RLAT) plus a trainable adapter into a 4B Qwen language model, not a general audio encoder — [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093)
- MixJudge is CLAP audio and text encoders plus role embeddings (backing, vocal, blend) and a fusion network; a frozen-encoder, fusion-only variant is also reported — [MixJudge](https://arxiv.org/html/2610.30783)
- TuneJury: a 2.8M-parameter MLP over frozen LAION-CLAP-Music and MERT-v1-330M embeddings, trained on about 17.5K human A/B pairs, 0.7086 pairwise accuracy on 2,035 test pairs; trained on generated music, not mixes — [TuneJury](https://arxiv.org/abs/2606.17006), [code](https://github.com/yonghyunk1m/TuneJury)
- Bandwidth limits: COCOLA takes 16 kHz mel input — [COCOLA](https://arxiv.org/html/2404.16969v4); Meta Audiobox Aesthetics was trained on mono 16 kHz audio, so one 2026 mixing paper reports it "only as a bandwidth-limited proxy" — [Sequential Stem Blending, ISMIR 2026](https://arxiv.org/abs/2608.05506); MuQ runs at 24 kHz — [MuQ repo](https://www.github.com/tencent-ailab/MuQ); MixJudge is 44.1 kHz mono — [MixJudge](https://arxiv.org/html/2610.30783)

Which features and what resolution
- Diff-MST's audio-feature style loss, which gave the best scores in its own evaluation, is built from RMS and crest factor (dynamics), stereo width and stereo imbalance (space), and a Bark spectrum (spectral balance) — [Diff-MST, ISMIR 2024](https://arxiv.org/html/2407.08889v1)
- The 2026 sequential-blending paper evaluates mixes on three signal features, tonal balance, time-varying RMS and crest factor, and conditions its model on the integrated loudness of the incoming stem and of the existing submix plus genre and instrument type — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506)
- FxNorm-automix normalises per stem type exactly five things: average magnitude spectrum (EQ), peak dynamics (compression), stereo panning spectrum, integrated loudness, and reverb (by augmentation) — [FxNorm-automix, ISMIR 2022](https://ar5iv.labs.arxiv.org/html/2208.11428)
- Analysis of 1,501 mixes of 10 songs found four main dimensions of variation between mixes: dynamics, treble, width and bass — [Wilson and Fazenda, JAES 2016](https://www.researchgate.net/publication/293637519_Perception_of_Audio_Quality_in_Productions_of_Popular_Music) (from search summary; paper not opened)
- The Mix Evaluation Dataset holds 180 mixes with parameter settings and close to 5,000 preference ratings — [De Man and Reiss, DAFx 2017](https://www.dafx17.eca.ed.ac.uk/papers/DAFx17_paper_49.pdf). A 2019 follow-up on 184 mixes of 19 songs found "virtually no correlation" between embedded low-level features and mean preference — [Colonel and Reiss, AES 147](https://joshreiss.github.io/documents/2019/20549.pdf) (search summary)
- Wichern et al. treat masking as loudness loss per instrument and per frequency band, and call masking "problematic" only when it is an outlier above the 95th percentile of the distribution for that instrument and band in expert mixes — [Wichern, Robertson, Wishnick, AES 141, 2016](https://aes2.org/publications/elibrary-page/?id=18450) (abstract only)

### Inferences
- A workable observation for the agent, drawn from what the successful systems actually condition on: per track and per group, integrated and short-term loudness, crest factor, a Bark or third-octave band spectrum (roughly 24-30 bands), stereo width and left/right imbalance, each as a time series at bar or beat resolution, plus role and instrument labels and the same measures for the submix the part must fit into. The literature gives the feature families; it does not give a validated band count or time step, so those numbers are a design choice to test.
- Features should be presented relative to context (this stem against the current submix, this section against the previous one, this track against the norm for its role), because every result above that worked used a comparison: stem vs submix loudness, deviation from per-role averages, outlier vs expert distribution.
- Absolute low-level features do not predict preference by themselves (Colonel and Reiss). Preference prediction needs either a reference (a target mix, the producer's own past mixes) or a trained head.
- Giving an LLM measurements is necessary but not sufficient (TOMORI, LLM2Fx reverb result). The step from "band 200-400 Hz is 4 dB above the role norm" to a parameter change needs either few-shot examples of measurement-to-move pairs or a trained critic that outputs numbers. Retrieval of similar past cases is the cheapest proven lever (see section 3).
- General content embeddings (CLAP, MERT, MuQ) are a poor fit for level, EQ and dynamics judgements unless a head is trained on top; effect-aware encoders (Fx-Encoder++, AFx-Rep, RLAT) are built for it but are trained on acoustic pop/rock stems and are documented to weaken on novel timbres, which is the normal case in bass music.

### Gaps
- No controlled study found that compares, on the same mixing task, an LLM given numeric descriptors against the same LLM given audio tokens against a head on embeddings. SAR-LM is the nearest and is about question answering, not mixing.
- No study found on the band or time resolution an LLM needs for mix decisions, nor on how well LLMs read long numeric tables such as masking matrices or onset maps.
- No direct measurement found of how CLAP, MERT or MuQ embeddings respond to level, EQ or sub-bass changes; the invariance claim rests on one 2026 statement not read in full.
- The full feature list and correlations in De Man et al. (AES 138, 2015) and Wilson and Fazenda (2016) were not retrieved; only the dimension names are cited.
- No evidence found on EnCodec or other codec tokens as an LLM input for mixing judgement.

## 3. Automatic mixing research: what works, how it is evaluated, where it fails

### Takeaway
Automatic mixing systems now approach human mixes on pop/rock stems in small listening tests, but every strong result depends on role or instrument labels, a reference or retrieved examples, and context (the existing submix). The 2026 results most relevant to this agent are that blending one stem into a fixed submix is a better-posed task than re-mixing everything, and that an LLM mixing agent only improves a mix when its critic is trained on outcomes and emits numbers.

### Cited Findings

Systems
- Differentiable Mixing Console (Steinmetz et al., ICASSP 2021) predicts parameters for a chain of effects per track and was the first widely used parameter-predicting deep mixer — [arXiv 2010.10291](https://arxiv.org/abs/2010.10291) (not re-fetched). In a 2025 comparison it is described as predicting only gain and panning — [MEGAMI](https://arxiv.org/html/2511.08040)
- FxNorm-automix (Sony, ISMIR 2022): trained on wet stems by normalising effects per stem type; large model trained on 1,505 private songs plus MUSDB18, four stems (vocals, drums, bass, other). Listening test with 14 professional engineers (mean 11.6 years), six songs: no significant difference from human mixes on Production Value and Excitement; on Clarity the two large models were rated above the human mix (p = 0.008, 0.013). Authors' caveats: "none of the mixes is consistently considered as very good", conservative panning, no low anchor, mostly rock and pop — [FxNorm-automix](https://ar5iv.labs.arxiv.org/html/2208.11428), [code](https://www.github.com/sony/FxNorm-automix)
- Diff-MST (ISMIR 2024): transformer controller plus differentiable console (gain, parametric EQ, compressor, pan), any number of unlabelled tracks, style taken from a reference mix; trained on MedleyDB (196 songs) and Cambridge.mt (535 songs) with MTG-Jamendo references; about 190M parameters. No listening test. No reverb, static settings only, degrades above the track count seen in training — [Diff-MST](https://arxiv.org/html/2407.08889v1)
- MEGAMI (Sony/Aalto, Nov 2025): diffusion over per-track effect embeddings, up to 14 unlabelled tracks, about 70M parameters plus a 9M effect processor; trained on about 20k internal wet songs. Kernel audio distance (AFxRep space) 5.21 against 11.77 for FxNorm-automix L and 38.08 for equal loudness. Listening test with 12 listeners on seven songs: approaches the human mix, wide confidence intervals, and plain equal-loudness summing did well on some songs. Time-invariant, no master-bus processing — [MEGAMI](https://arxiv.org/html/2511.08040), [code](https://github.com/SonyResearch/MEGAMI)
- Sequential Stem Blending (ISMIR 2026): a latent flow model that processes one stem conditioned on the current submix, the loudness of both, genre and instrument type. On the task of blending one stem into an existing submix, doing nothing (raw sum) beat both DMC and MEGAMI, because parallel models "have no mechanism to distinguish whether an input is already well-processed". Proposed model: highest median MUSHRA score in five of six examples (18 listeners, rock/pop/jazz). Stem order changes the result; drums, bass, guitar, keys, strings, vocals, other beat random order. Training degradations are the inverse of engineer decisions: boosting the bands the submix already occupies (masking), over-cutting, low-end mud, a 2-5 kHz harshness boost — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506)
- MixAgent (Sony/Rice, Oct 2026 preprint): grouping agent, planner, trained detector ("what to fix") and trained critic ("how to fix"), refining bottom-up from tracks to subgroups to full mix, guided by a reference mix. Inputs are unprocessed tracks with instrument labels. MedleyDB spectral error (MSS): MixAgent 2.83 against 3.67 for the best prompted baseline (GPT-4o-audio single pass). Listening test with 11 participants, 10 trials each: significantly above all three prompted LLM baselines (p < 0.001), which did not differ from one another, with "a substantial perceptual gap" still to the human mix — [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093), [demo](https://github.com/SonyResearch/Agentic_Music_Post-Production)
- MixAgent ablations: retrieved example plans (three by text match on track captions, one by audio match on the reference) cut achievable error from 2.13 to 1.08, against 1.71 for random examples, and raised effects per track from 1.6 to 3.8; text retrieval gave most of the gain. Bottom-up order 1.75 against top-down 1.82 and all-at-once 1.88. Letting a detector pick targets 1.75 against inspecting everything 1.87. Preference training on rendered outcomes improved numerical corrections by 8.4% over supervised training. With ground-truth-fitted parameters the same plans reach 0.90, so parameter estimation is the remaining gap. About 12 corrections per clip, two thirds of which reduce error — [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093)
- MixCritic, the training set for that critic: 45,657 repair critiques built from only 165 MedleyDB training examples by fitting effect parameters to the professional mix (GRAFX), corrupting some tracks with LLM-guessed parameters, and scoring repairs by how far the rendered audio moves back toward the fitted render — [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093)
- LLM2Fx-Tools (Dec 2025) extends LLM2Fx to infer a whole effect chain and parameters from unprocessed/processed audio pairs by tool calling — [LLM2Fx-Tools](https://arxiv.org/html/2512.01559v2) (search summary)
- RIME (Jul 2026 preprint, under review): rule-based generation of paired edit-instruction data (source audio, output audio, instruction) from any music dataset, with a toolkit and benchmark — [RIME](https://arxiv.org/pdf/2607.19605) (search summary)
- TOMORI results are in section 2 — [TOMORI](https://arxiv.org/html/2610.25344v1)

How it is evaluated
- Reconstruction against the one professional mix (multi-resolution STFT, multi-scale spectral), distribution distances in effect-embedding spaces (KAD/FAD on Fx-Encoder++, AFx-Rep, CLAP), Fréchet distance on tonal balance, RMS and crest factor, predicted-quality models (Audiobox, TuneJury), and small MUSHRA-style panels of 11-18 listeners on 6-10 items — [MEGAMI](https://arxiv.org/html/2511.08040), [Sequential Stem Blending](https://arxiv.org/abs/2608.05506), [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093)
- Mixing is one-to-many, so pairwise distance to a single reference is "not well-suited"; regression models drift to a conservative average mix — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506), [MEGAMI](https://arxiv.org/html/2511.08040)
- Objective and subjective results disagree: the sequential model had worse crest-factor and tonal-balance distances yet won the listening test — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506)

### Inferences
- The agent's real task (does this new part, sound or move fit what is already playing) is the stem-blending formulation, not full automatic mixing. That paper's central result applies directly: treat the existing submix as fixed context and adapt or judge only the incoming element; systems that re-process everything damage a context that was already fine.
- Information the agent needs, ranked by measured effect in these papers: (1) the existing submix as context; (2) role/instrument labels and grouping; (3) retrieved examples of how similar material was treated, matched by text description of the tracks; (4) a reference, which for this user can be the rest of the same song or his other finished sets (MixAgent trains on two excerpts of the same song as input and reference); (5) loudness of stem and submix.
- The MixCritic recipe is reproducible on a private corpus in the sandbox: take the producer's finished settings as the fitted target, corrupt one track's device parameters, render, and score candidate repairs by rendered distance back to the original. 165 source examples yielded 45k training items. This is the most direct published route from a small set of real Live sets to a trained critic.
- Mixing order matters and a domain order helps, which supports judging a candidate part against a submix built in dependency order (drums and bass first) rather than against the full mix only.
- Every system here is static or time-invariant. None models automation, sidechain movement or section-to-section change, which is where much of an electronic mix lives. Treat their results as evidence about static balance and tone only.

### Gaps
- No automatic-mixing or agent paper found that evaluates on electronic, bass or club music, or on synthesised stems where there is no "dry recording". Datasets are MedleyDB, MoisesDB, MUSDB18, Cambridge.mt and private pop/rock.
- Mix-Wave-U-Net, SonicMaster and Text2FX were not read in this session; Text2FX appears only as LLM2Fx's baseline number.
- DMC's own listening-test numbers were not re-fetched.
- MixAgent appendix results (detector accuracy, comparison with Diff-MST and StemFX, extra refinement passes) were not read; only the main text.
- No paper found on agents that judge or place a newly composed part (as opposed to processing existing stems) with mix criteria.

## 4. Masking and frequency slotting

### Takeaway
Two families of masking measures exist for multitrack audio: loudness-model measures (partial loudness, loudness loss) and cheaper spectral or codec-model ratios (masked-to-unmasked ratio, MPEG-style signal-to-mask). Systems that minimise them do reduce perceived masking in small tests, but the authors of the main study also concluded that existing objective measures are poor at quantifying perceived masking in music, and the most usable idea is Wichern's: flag only masking that is an outlier for that instrument and band relative to expert mixes.

### Cited Findings
- Hafezi and Reiss, "Autonomous Multitrack Equalization Based on Masking Reduction", JAES 63(5), 2015: evaluated with the masked-to-unmasked ratio on eight multitrack songs; autonomous systems reduced both perceived and objective masking; the authors concluded existing objective masking measures are ill-suited to quantifying perceived masking in multitrack music — [AES e-library 17637](https://aes2.org/publications/elibrary-page/?id=17637) (search summary of abstract)
- The masked-to-unmasked ratio originates in Aichinger et al., "Describing the transparency of mixdowns: the masked-to-unmasked ratio", AES 130, 2011 — cited in [Ronan et al.](https://arxiv.org/abs/1803.09960v3)
- Ronan et al. propose a multitrack masking metric based on the MPEG psychoacoustic model and minimise it with EQ and compression, with and without subgroups — [Automatic Minimisation of Masking in Multitrack Audio using Subgroups](https://arxiv.org/abs/1803.09960v3) (abstract-level only; full text fetch failed)
- Ward, Reiss and Athwal used a loudness and partial-loudness model for multitrack mixing — [AES 133, 2012](https://joshreiss.github.io/documents/2012/WardReissAthwal-AES133-Multitrackmixingusingamodelofloudnessandpartialloudness.pdf) (not opened)
- Wichern, Robertson and Wishnick (iZotope), AES 141, 2016: analysed mixes by experienced engineers with psychoacoustic masking models, measured masking as loudness loss, and defined problematic masking as outliers above the 95th percentile in instrument- and frequency-dependent distributions — [AES e-library 18450](https://aes2.org/publications/elibrary-page/?id=18450). iZotope holds a related patent on identifying and remediating masking — [US10396744](https://patents.google.com/patent/US10396744)
- Learned alternatives now exist for the vocal case: MixJudge includes "masking" as one of 11 issues and ranks severity with 0.971 correlation on synthetic data — [MixJudge](https://arxiv.org/html/2610.30783)
- The sequential-blending model is trained to undo a "masking boost" degradation that raises a stem in exactly the bands the submix occupies, so masking against context is learned implicitly from stem/submix spectral profiles — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506)
- Sidechain compression in electronic dance music has two distinct uses reported by producers: unmasking (making room for the kick) and a deliberate rhythmic "pumping" that changes level at regular intervals; it also shifts perceived timing and accentuation — [Brøvig-Hanssen et al., Music Theory Online 26.2, 2020](https://www.mtosmt.org/issues/mto.20.26.2/mto.20.26.2.brovighanssen.html) (interview-based and analytical, not a controlled listening test)
- [practitioner] If delay compensation is wrong, the bass ducks on the kick's release instead of its attack — [producer guide](https://adrianmilea.com/sidechain-compression/)

### Inferences
- A per-band, per-time-frame energy overlap matrix between the candidate stem and the submix (the spectral-ratio family) is cheap enough to compute on every render in an offline sandbox. A full partial-loudness model (Moore/Glasberg family) costs much more per frame; no source read here quantifies the cost, so treat "expensive" as received wisdom to be benchmarked.
- Because objective masking values do not map cleanly to perceived masking, the measure should be used relatively: compare a candidate's masking profile to the distribution found in the producer's own finished sets for that role and band (Wichern's outlier rule), not to an absolute threshold.
- In sidechained electronic material, masking must be measured after ducking and resolved in time: kick and sub overlap fully in frequency by design and are separated in time. A time-averaged spectrum will report severe masking where the mix is in fact correct. Frame resolution needs to be well under a beat (the duck lasts a fraction of one); this is an inference, not a published figure.
- Ducking depth and recovery time are part of the groove (pumping, perceived accent), so a mix move that changes them is an arrangement change, not only a balance change, and should be judged as such.

### Gaps
- Numbers from Wichern et al. (which instruments and bands mask most, effect sizes) are behind the AES paywall and were not retrieved.
- Listening-test size and results for Ronan et al. and the exact definition and compute cost of each metric were not retrieved.
- No validated masking measure found for sub-bass against kick, for dense synthesised layers, or for any electronic genre. No controlled perceptual study of ducking depth or timing found.
- No published compute-cost comparison of loudness-model masking against spectral ratios found.

## 5. Stem/context coherence judges and their limits

### Takeaway
COCOLA, PHALAR, Stem-JEPA and APA measure whether a stem belongs harmonically and rhythmically with a context, not whether it is well mixed, and their agreement with listeners is modest (Pearson 0.39 for PHALAR, 0.18 for COCOLA in PHALAR's test; 0.54 in COCOLA's own). They are trained on pop/rock and synthesised MIDI datasets at reduced bandwidth, and the COCOLA authors show that training on one dataset barely transfers to another, so in-domain training on the producer's stems is close to mandatory.

### Cited Findings
- COCOLA: contrastive model on pairs of disjoint stems from the same window; trained on MoisesDB, Slakh2100 and CocoChorales with MUSDB18-HQ held out; 16 kHz mel input, 5-second chunks, EfficientNet-B0 with a 512-d embedding; a harmonic/percussive variant gives two channels. Two-way accuracy on MUSDB18-HQ 90.43% (93.87% with harmonic/percussive split); with more candidates it falls to 78.02% (K=8), 70.32% (K=16), 54.33% (K=64) — [COCOLA](https://arxiv.org/html/2404.16969v4), [code](https://github.com/gladia-research-group/cocola)
- COCOLA human agreement: 41 participants, 0-4 coherence scale, Pearson r = 0.54 (p < 0.01) between mean opinion and COCOLA score. Models trained on a single dataset "perform only slightly better than random on other datasets" — [COCOLA](https://arxiv.org/html/2404.16969v4)
- PHALAR (May 2026 preprint): CQT input, learned spectral pooling and a complex-valued head, about 2.3M parameters against 5.2M for COCOLA, trained in 50 GPU-hours against 340; trained on MoisesDB, Slakh2100 and CocoChorales. Top-1 retrieval on MoisesDB at K=64: 70.87 against 41.84 for retrained COCOLA; at K=8: 86.79 against 75.81 — [PHALAR](https://arxiv.org/html/2605.03929), [code](https://github.com/gladia-research-group/phalar)
- PHALAR human agreement: 22 participants rated 880 items (49 bass and 49 drum clips from MUSDB18-HQ, generated and real) on a 1-5 scale; PHALAR Pearson 0.387, Spearman 0.414; COCOLA 0.181 and 0.153; the difference from Audiobox's content-enjoyment score was not significant (p = 0.123) — [PHALAR](https://arxiv.org/html/2605.03929)
- PHALAR's stated limits: tempo drift and rubato; "sustained ambient or incommensurable rhythmic content" with no stable phase reference; heavily compressed or lossy audio; Western popular training data, so stylistic micro-timing may be misjudged — [PHALAR](https://arxiv.org/html/2605.03929)
- Stem-JEPA: predicts the embedding of a compatible stem from a context mix, self-supervised on multitrack data; the first version was limited to four instrument classes, and a follow-up adds free-text instrument conditioning for zero-shot stem retrieval — [Stem-JEPA](https://arxiv.org/html/2408.02514v1), [Zero-shot Musical Stem Retrieval with JEPAs](https://arxiv.org/html/2411.19806v1)
- APA (Accompaniment Prompt Adherence): a training-free, set-level score built on Fréchet audio distance; compares a candidate set of context/stem pairs to a matched and a mismatched reference set, clipped to 0-1, computed on 5-second windows; a CLAP-based implementation is released; authors report good alignment with human judgement — [APA](https://arxiv.org/pdf/2503.06346)
- The COCOLA authors note that FAD favours a random accompaniment baseline because it measures quality, not coherence — [COCOLA](https://arxiv.org/html/2404.16969v4)

Evidence on adapting with small data
- PHALAR's size and training cost (2.3M parameters, 50 GPU-hours on public data) are the only published figures bearing on retraining — [PHALAR](https://arxiv.org/html/2605.03929)
- Small heads over frozen encoders work at modest scale elsewhere: TuneJury (2.8M-parameter head, 17.5K pairs) — [TuneJury](https://arxiv.org/abs/2606.17006); MixJudge's fusion-only variant on 370 songs expanded to 78,740 synthetic states, with each training group made of different states of the same 10-second clip so song identity cannot be a shortcut — [MixJudge](https://arxiv.org/html/2610.30783)
- Positive/negative construction used by these models: positives are time-aligned, instrument-disjoint submixes of the same track; negatives come from other tracks or other windows, and window overlap has to be tuned so near-coherent negatives are avoided — [PHALAR](https://arxiv.org/html/2605.03929), [COCOLA](https://arxiv.org/html/2404.16969v4)

### Inferences
- These judges answer "is this part in time and in key with the context". They are blind to level, tone and space by construction (COCOLA at 16 kHz mel; contrastive training encourages invariance to such things), so they complement mix measurements and cannot replace them.
- Expected weak points on bass-heavy electronic material, none of them tested in the papers: (a) 16 kHz mel front ends resolve the sub region coarsely, and the distinguishing content of a sub or reese bass is below about 150 Hz; (b) PHALAR's own limits list names sustained and ambient content, which covers pads, drones and long sub notes; (c) heavy compression and limiting, normal in this genre, is a named PHALAR weakness; (d) training corpora contain live drums, bass guitar and General-MIDI renders, not synthesised drops; (e) the hardest negatives in one producer's corpus (same key, same tempo, same sound palette, different song) are much closer than the cross-track negatives these models were trained on, and accuracy already drops steeply as candidates increase (COCOLA 90% at K=2 to 54% at K=64).
- For a private corpus the practical route is a small model trained or a head fitted on the producer's own stems with hard negatives built in the sandbox: same part shifted by a beat fraction, transposed, swapped for the same role from another section or song. PHALAR's CQT front end is the more suitable base because its frequency range and bins per octave can be set to cover sub-bass. This is a design inference; no paper reports such an adaptation.
- A correlation near 0.4 with listeners means these scores can rank obviously wrong candidates out, not pick between good ones. That matches the standing project requirement that scores which cannot separate candidates must not drive delivery.

### Gaps
- No paper found on fine-tuning or adapting COCOLA, PHALAR or Stem-JEPA to a small private corpus, and none evaluating them on electronic or bass music.
- PHALAR's sample rate and CQT range were not stated in the text read; code and checkpoint licences for COCOLA and PHALAR were not confirmed.
- Stem-JEPA's numerical results and any human-correlation figure were not retrieved; APA's human-agreement numbers were not retrieved.
- No coherence judge found that takes mix properties (level, masking) into account together with musical fit.

## 6. Loudness and dynamics targets, genre norms for electronic and bass music

### Takeaway
Streaming services normalise to about −14 LUFS integrated (Spotify, documented) and about −16 LUFS (Apple, per secondary sources), with a −1 dBTP ceiling advised, while club-oriented bass music is reportedly mastered far hotter, around −6 to −8 LUFS integrated, with everything below roughly 100-120 Hz kept mono. The genre figures come only from practitioner blogs; no measured corpus study was found.

### Cited Findings
- Spotify normalises to −14 LUFS integrated measured per ITU 1770; advises masters stay below −1 dBTP, and below −2 dBTP for masters louder than −14 LUFS — [Spotify for Artists: loudness normalization](https://support.spotify.com/artists/article/loudness-normalization/)
- Apple Music uses Sound Check, reported at −16 LUFS following AES TD1008; Apple's own support page gives no number — [MeterPlugs, 2022](https://www.meterplugs.com/blog/2022/03/23/apple-switch-to-lufs.html) [practitioner], [Apple support](https://support.apple.com/HT213479)
- YouTube uses about −14 LUFS and turns loud tracks down but does not turn quiet tracks up; YouTube does not publish the figure — [Production Advice](https://productionadvice.co.uk/youtube-loudness/) [practitioner]
- Loudness measurement standards: ITU-R BS.1770 (integrated loudness, true peak) and EBU R128 (short-term, momentary, loudness range) — [ITU-R BS.1770](https://www.itu.int/rec/R-REC-BS.1770), [EBU R128](https://tech.ebu.ch/publications/r128) (not re-fetched)
- [practitioner] Club-oriented drum and bass and dubstep masters: −6 to −8 LUFS integrated; "commonly in the −7 to −6 LUFS integrated region"; streaming-oriented bass music −7 to −8 LUFS — [KAN Samples](https://kansamples.com/blogs/learn/mastering-dnb-dubstep), [PresetDrive](https://www.presetdrive.com/blog/bass-music-mastering.html)
- [practitioner] A track-analysis tool uses −10 to −8 LUFS as its band for drum and bass — [TrackScore](https://trackscore.ai/blog/ideal-lufs-electronic-music)
- [practitioner] Keep content below 100-120 Hz mono for translation; in dubstep, drum and bass and some techno, sub-30 Hz content is kept for the physical feel on club systems but loads the limiter without adding perceived loudness on most playback — [Venia Mastering](https://veniamastering.studio/blog/electronic-music-mastering/)
- Mix-level dynamics features used in research as descriptors of a mix: RMS, crest factor — [Diff-MST](https://arxiv.org/html/2407.08889v1), [Sequential Stem Blending](https://arxiv.org/abs/2608.05506)

### Inferences
- Because streaming turns a −7 LUFS master down by about 7 dB, the streaming number is not a target for this genre; the loudness target is set by club and DJ-set comparability, and the useful reference is the producer's own finished masters and reference tracks, measured in the sandbox.
- For judging a new part inside an unfinished set, the relevant measures are relative: the part's short-term loudness against the submix in the same section, and the section's loudness and crest factor against neighbouring sections (drop against build), not absolute LUFS.
- A mono-compatibility check on the low band (correlation or side energy below about 120 Hz) is cheap to compute and matches stated genre practice; the exact crossover should be read off the producer's own sets.

### Gaps
- No peer-reviewed or measured-corpus source found for typical integrated loudness, peak-to-loudness ratio, loudness range or crest factor of released dubstep, drum and bass or other bass music. All genre numbers above are practitioner claims.
- No sourced peak-to-loudness-ratio figure found at all.
- No source found on per-section loudness contrast (build to drop) norms.
- Current (2026) Apple and YouTube normalisation behaviour not confirmed from first-party pages.

## 7. Evaluating mix quality without large listening tests

### Takeaway
The field itself evaluates on panels of 11-22 listeners over 6-10 excerpts, and no automatic proxy has been validated against human mix ratings: general quality predictors correlate weakly to moderately with human judgement on generated music, low-level features showed almost no correlation with mix preference, and in at least one 2026 mixing paper the objective metrics and the listening test ranked systems differently.

### Cited Findings
- Panel sizes actually used in recent mixing papers: 14 professional engineers, 6 songs, 25-second excerpts, three scales (Production Value, Clarity, Excitement) — [FxNorm-automix](https://ar5iv.labs.arxiv.org/html/2208.11428); 12 listeners (6 experienced), 7 songs, with wide confidence intervals and song-dependent results — [MEGAMI](https://arxiv.org/html/2511.08040); 18 listeners with musical background, 6 samples, MUSHRA-style 0-100 — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506); 11 participants, 10 trials, 0-100 scale with a random anchor and the human mix, Holm-corrected paired t-tests — [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093)
- MUSHRA is defined in ITU-R BS.1534 (hidden reference, anchors, 0-100 scale) — [ITU-R BS.1534](https://www.itu.int/rec/R-REC-BS.1534) (not re-fetched)
- Even human panels are noisy on fine musical distinctions: 12 listeners reached 87.0% on same/different pairs, with a 20.8% false-flip rate — [MusicListenBench](https://arxiv.org/html/2611.29375)
- Objective/subjective disagreement: the model with worse crest-factor and tonal-balance distances won the listening test; the authors conclude perceptual evaluation involves "listener taste and musical context that distributional metrics may not fully capture" — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506)
- Some reported metrics are biased toward the system under test because the system contains the metric's encoder (MEGAMI on Fx-Encoder++ and CLAP distances) — [MEGAMI](https://arxiv.org/html/2511.08040)
- Kernel Audio Distance is preferred over FAD in 2026 mixing work, described as better aligned with human judgement — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506)
- FAD correlates weakly with human preference on modern text-to-music output and depends on the embedding used — [A Tutorial on Generative Models for Music Audio, 2026](https://arxiv.org/pdf/2610.38252) (search summary)
- Audiobox Aesthetics correlations with human aesthetic ratings on songs ranged 0.408-0.662, against 0.912 for a model trained on the in-domain SongEval ratings — [SongEval](https://arxiv.org/abs/2505.10793) (via secondary summary; check tables). Its production-quality and content-usefulness axes correlate at r = 0.81 with each other — [Audiobox Aesthetics](https://arxiv.org/abs/2502.05139) (via secondary summary)
- Audiobox Aesthetics was trained on mono 16 kHz audio — [Sequential Stem Blending](https://arxiv.org/abs/2608.05506)
- TuneJury reaches 0.7086 pairwise accuracy against human A/B choices on generated music — [TuneJury](https://arxiv.org/abs/2606.17006)
- Low-level features of 184 mixes showed "virtually no correlation" with mean preference — [Colonel and Reiss, AES 147, 2019](https://joshreiss.github.io/documents/2019/20549.pdf) (search summary)
- Learned coherence scores against listeners: 0.54 (COCOLA, own test), 0.387 (PHALAR) — [COCOLA](https://arxiv.org/html/2404.16969v4), [PHALAR](https://arxiv.org/html/2605.03929)
- Outcome-based scoring without listeners: MixAgent scores a correction by how far the rendered audio moves toward a render with fitted professional parameters (multi-resolution STFT), and uses that to rank candidate corrections for preference training — [Agentic Music Post-Production](https://arxiv.org/abs/2610.29093)
- MixJudge evaluates "menu selection": which of several candidate mixes is acoustically closest to a held-out professional realisation (closer rate 0.727), while noting one professional mix "is not a unique best mix" — [MixJudge](https://arxiv.org/html/2610.30783)

### Inferences
- With one producer as the only listener who matters, the defensible evaluation design is: (1) hidden-truth tests built from his own sets (remove or corrupt a part or setting, ask the judge to prefer the original over decoys, report accuracy against chance, which needs no listeners); (2) a small blind A/B or MUSHRA-style check by the producer on the cases the judge is unsure about; (3) proxies used only for ranking out bad candidates, each first checked against (1).
- A proxy should be trusted only after it passes a flip/stay style control on the user's material: it must change when the audio changes in the relevant way and stay put when it changes irrelevantly. This is the lesson of MusicListenBench and RUListening applied to metrics.
- Wideband, stereo material makes Audiobox-type predictors (mono 16 kHz) structurally unable to see sub-bass, air and width, which are three of the four dimensions on which mixes were found to vary (dynamics, treble, width, bass).
- Small panels can separate clearly different systems (MixAgent against prompted LLMs at p < 0.001 with 11 people) but not close ones (three LLM baselines indistinguishable; MEGAMI against human mix within wide intervals). Expect the same from producer spot-checks: decisive on gross errors, inconclusive between good options.

### Gaps
- No study found that measures the correlation of any automatic metric (KAD, FAD, Audiobox, TuneJury, Fx-Encoder++ similarity, multi-resolution STFT) with human ratings of mixes specifically.
- No guidance found on the minimum panel size for mix evaluation beyond the sizes authors happened to use; BS.1534's recommendation on listener numbers was not re-read.
- No evaluation method found for "fit of a new part in an existing mix" as judged by the song's own producer; the nearest is the stem-blending MUSHRA test on three songs.
