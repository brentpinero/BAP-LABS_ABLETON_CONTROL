# Synthesizer Sound Design and Preset Selection by LLM Agents (state as of Dec 2026)

Reading notes: numbers are quoted from the sources cited on the same line. Where I only saw an abstract or a search summary, the line says so. "Practitioner" marks non-academic sources. Items I could not source are in the Gaps of each section, not in Cited Findings.

## 1. Synth programming by models: sound matching, text-to-preset, preset embeddings

### Takeaway
Inverse synthesis works well in-domain on synthetic presets for synths of roughly 60 to 170 parameters, but degrades sharply on hand-made presets and out-of-domain audio, and almost all published work produces static parameters with no modulation routing. No peer-reviewed system that I found handles Serum or Vital at full parameter count (Serum has ~2,400 parameters per the project's own parse); the closest are AutoSynth (Helm, 133 parameters plus up to 13 modulation routes), Surge XT flow matching (165 parameters), and a DDSP modulation-extraction paper evaluated on Serum bass audio.

### Cited Findings

Sound matching / inverse synthesis
- Neural proxies (Combes et al., JAES Sept 2025): preset encoders map presets into a frozen audio model's embedding space. Synths: Dexed 100 params, Diva 173, TAL-NoiseMaker 59. Trained on 10M synthetic presets. Preset-retrieval MRR on synthetic presets 0.872 (Dexed), 0.808 (Diva), 0.967 (TAL-NM); on hand-crafted presets MRR falls to 0.124 (Dexed, -85.8%) and 0.455 (Diva, -43.7%). Hand-crafted sets: 27,609 Dexed, 9,000 Diva, 404 TAL-NM. — [arXiv 2509.07635](https://arxiv.org/html/2509.07635v1)
- Same paper: among AudioMAE, CLAP, DAC, EfficientAT, Music2Latent, OpenL3, PaSST, EfficientAT ranked best as the target audio representation for preset similarity; neural codec latents (DAC, M2L) ranked poorly; time-averaged embeddings beat frame-flattened ones. Only one MIDI note and one velocity were used. Code: github.com/pcmbs/synth-proxy. — [arXiv 2509.07635](https://arxiv.org/html/2509.07635v1)
- Same paper: adding an audio-embedding loss to a parameter loss improves audio metrics (Diva in-domain STFT 2.058 parameter-loss-only vs 1.811 with the "Switch" schedule); the authors state parameter-based losses are suboptimal and black-box synths are hard to train through because they are non-differentiable (finite-difference and SPSA alternatives are costly or unstable). — [arXiv 2509.07635](https://arxiv.org/html/2509.07635v1)
- Flow-matching inversion (Hayes, Saitis, Fazekas, ISMIR 2025): Surge XT, 2M random patches rendered with pedalboard; "Surge Simple" 92 params, "Surge Full" 165 params including discrete, routing and effects params. In-domain results on Surge Full: equivariant flow MSS 6.13 / RMS-envelope similarity 0.939, versus AST regression MSS 14.73 / 0.804, and VAE+RealNVP MSS 28.86 / 0.703. All models degrade on NSynth and FSD50K audio. — [arXiv 2506.07199](https://arxiv.org/html/2506.07199v1)
- Same paper, on why regression fails: many parameter settings give the same signal (k oscillators give k! equivalent permutations), so point-estimate regression averages across equivalent solutions; the authors say parameter-space distances are misleading under symmetry and use audio metrics only. The VAE baseline repeatedly collapsed to predicting average parameters. Code at benhayes.net/synth-perm; Surge XT is GPL. — [arXiv 2506.07199](https://arxiv.org/html/2506.07199v1); [ISMIR 2025 poster](https://ismir2025program.ismir.net/poster_7.html)
- AutoSynth (Wu, Chin, Lin, Zhang, Xia; arXiv Oct 2026): not an LLM; a 12-layer audio encoder (28M params) plus autoregressive "program" decoder emitting MIDI events, then fixed parameters, then modulation routes, for the open-source Helm synth (139 native params, 133 predicted, up to 13 routes, 128 bins per continuous value). Training: ~2M audio-program pairs seeded from only 274 factory presets (90% perturbations, 10% constrained random), then GRPO-style RL post-training with a mixed reward (CLAP, Basic Pitch features, AudioBox, wMFCC, SOT, MSS, RMS envelope). — [arXiv 2610.10774](https://arxiv.org/html/2610.10774v1)
- AutoSynth inversion results (lower is better): CLAP distance 0.37 vs 0.54 (Synth Permutations on Surge XT) and 0.49 (DDSynth-RL on Dexed) on a synth-like test set; on FSD50K 0.67 vs 0.69 and 0.70, i.e. almost no separation when the target is outside the synth's range. Ten sound-design professionals rated it highest for inversion. Authors' stated limits: cross-synth comparison is not like-for-like, legally usable preset data is scarce, aesthetic intent is not captured by metrics, and editability was shown only by video. — [arXiv 2610.10774](https://arxiv.org/html/2610.10774v1)
- Modulation extraction with DDSP (arXiv Oct 2025): states that existing sound matching is either "uninterpretable black boxes" or predicts framewise parameters without modulation shape or routing, and that about 98% of Serum's default-library presets use modulation. It recovers wavetable-position, filter and envelope modulation curves; evaluated on 44 minutes (880 clips) of Serum "Bass (Hard)" presets and on 52 modulation curves from Vital's default presets. Low-pass-filtered and spline curve parameterisations are more readable but cost matching accuracy (MSS 1.47 to 1.63 on their synth; 1.81 to 3.18 on the Engel DDSP architecture). Wavetable-position modulation was harder to extract than filter or envelope modulation. — [arXiv 2510.06204](https://arxiv.org/html/2510.06204v1)
- Sound2Synth (IJCAI 2022): Dexed FM synth; claims "first real-world applicable results on Dexed"; abstract gives no numbers. — [arXiv 2205.03043](https://arxiv.org/abs/2205.03043)
- A 2026 paper characterises Sound2Synth, InverSynth and Syntheon as targeting parameter recovery for specific synths (FM or Vital), trained on synthetic data and not generalising across synth architectures (seen via search summary of that paper only). — [search summary pointing to arXiv 2603.15905](https://arxiv.org/pdf/2603.15905)
- DiffMoog (2024): open-source differentiable modular synth with FM/AM, LFOs, filters, envelopes; the authors report convergence problems and difficulty estimating frequency with spectral losses. — [arXiv 2401.12570](https://arxiv.org/html/2401.12570v1); code [github.com/aisynth/diffmoog](https://github.com/aisynth/diffmoog)
- InverSynth (2018): CNN estimation of synth parameters from audio; original paper. — [arXiv 1812.06349](https://arxiv.org/pdf/1812.06349)
- DX7 audio-parameter shared embeddings (Braur and Finkelstein, DAFx 2026): a graph network whose message passing mirrors FM signal flow across the DX7's 32 algorithms; with held-out topologies it "substantially" beats two baselines at audio-to-preset retrieval. Abstract gives no numbers. — [arXiv 2608.18226](https://arxiv.org/abs/2608.18226)
- SynthCloner (Sept 2025): not parameter inference; a codec that transfers timbre and ADSR between audio clips. Built on SynthCAT: 250 Serum 2 timbres x 120 ADSR envelopes x 100 MIDI sequences, about 3M mono samples, ~2,500 hours. Timbre is modelled as time-invariant; LFO movement and effects are excluded. — [arXiv 2509.24286](https://arxiv.org/html/2509.24286v1)
- Open-source tool index (community gist): Syntheon (parameter inference), SerumRNN, Sound2Synth, preset-gen-vae (Dexed), SpiegeLib, torchsynth, SynthAX, deepvstprogrammers; commercial: Synplant/Genopatch, MicroMusic, Sistema. — [0xdevalias gist](https://gist.github.com/0xdevalias/5a06349b376d01b2a76ad27a86b08c1b)

Text-to-preset
- CTAG (2024): text-to-audio by iteratively optimising a virtual modular synth with only 78 parameters against a text prompt. — [arXiv 2406.00294](https://arxiv.org/pdf/2406.00294)
- In AutoSynth's text-driven comparison, CTAG has the best text-CLAP distance (0.519 vs AutoSynth 0.550 on the Gemini prompt set; 0.66 vs 0.77 on FSD50K) but lower AudioBox quality scores (content enjoyment 3.02 vs 3.76; production quality 6.89 vs 7.43). AutoSynth's text path generates audio first with a frozen text-to-audio model (Stable Audio 3 Medium) and then inverts it. — [arXiv 2610.10774](https://arxiv.org/html/2610.10774v1)
- A&R-CTAG / CTAG-FX (2026): GPT-4o turns a prompt into a retrieval query, the best-matching stored configuration seeds CTAG's optimisation (seen via search summary). — [arXiv 2610.08182](https://arxiv.org/pdf/2610.08182)
- SynthScribe (2023/24): LAION-CLAP text and audio search over synth sounds plus a user-steered genetic algorithm; no LLM generates the presets. — [arXiv 2312.04690](https://arxiv.org/html/2312.04690v2)
- LLM4FM (Juhan Nam group, ICML 2026 talk): LLMs generate DX7 patches from text or audio; introduces DX7Caps, described as the first dataset pairing DX7 patches with captions, and "Operator-Isolated Audio Grounding for CoT Distillation". The page gives no numbers. — [ICML 2026 listing](https://icml.cc/virtual/2026/77367)

### Inferences
- The practical ceiling in the literature is roughly 100 to 170 static parameters. Serum-scale spaces (thousands of values including wavetables, modulation matrix and FX) are untested in public work; expect to restrict any learned inverse model to a curated subset of parameters.
- The synthetic-to-hand-made gap (MRR 0.87 to 0.12 on Dexed) is the single most relevant number for a private library: models trained on random patches do not transfer to real presets, so real presets are worth far more than random samples for training and for evaluation.
- The best 2025-26 results come from generative (flow or autoregressive) models with audio-domain rewards, not parameter regression. This follows directly from the many-to-one mapping.
- Text-to-preset by "text → generated reference audio → inversion" (AutoSynth) is a pattern that reuses a strong inverse model; it inherits the inverse model's out-of-domain weakness.

### Gaps
- I found no paper named "Sound2Serum" and no 2025-26 peer-reviewed work on full-parameter Serum or Vital preset inference. "DDX7" and "SynthRL" were not located in this search; treat any claims about them as unverified.
- Syntheon's accuracy on Vital: not found. Its Vital support is asserted only second-hand.
- LLM4FM and DX7-GNN numbers were not visible (abstract/listing only).
- Numeric results for Sound2Synth and InverSynth were not extracted.

## 2. Can general LLMs reason about synth parameters directly? Do they need an audio loop?

### Takeaway
Evidence says capable LLMs carry real word-to-parameter knowledge for simple, standardised processors (EQ), are unreliable for less standardised ones (reverb) and for small local models, and cannot know what their output sounds like: the one study that measured an LLM-driven synth interface against rendered audio found 27 of 36 natural-language refinements produced no audible change. A render-measure-revise loop, or grounding in retrieved real presets, is needed; I found no published agentic system for Serum or Vital that closes that loop.

### Cited Findings
- LLM2Fx (Doh et al., WASPAA 2025), zero-shot text-to-parameters as JSON: on EQ, GPT-4o MMD 0.22, Llama-3.3-70B 0.24, Llama-3.1-8B 0.25, Llama-3.2-3B 0.27, Mistral-7B 0.30, Llama-3.2-1B 0.64; random parameters 0.53; CLAP-optimisation baseline (Text2FX, Chu et al.) 0.55; human ground-truth bound 0.09. — [arXiv 2505.20770](https://arxiv.org/html/2505.20770v2)
- Same paper, reverb: Mistral-7B 0.45 (best zero-shot, equal to the Text2FX baseline 0.45), Llama-70B 0.52, GPT-4o 0.70, random 0.75, ground-truth bound 0.05. So the biggest model was near random on reverb. — [arXiv 2505.20770](https://arxiv.org/html/2505.20770v2)
- Same paper, what context helps (Mistral-7B): few-shot examples cut reverb MMD from 0.45 to 0.28 and EQ to 0.23; giving the DSP code helped EQ (0.30 to 0.23) but hurt reverb (0.45 to 0.77); DSP audio features helped EQ slightly and hurt reverb; all combined gave 0.22 EQ and 0.27 reverb. Evaluation vocabulary was only 7 EQ words and 19 reverb words; single effect, single instrument. — [arXiv 2505.20770](https://arxiv.org/html/2505.20770v2)
- "Structural and Representational Agency in LLM-Driven Timbre Generation and Interpolation" (Cameron and Blackwell, arXiv Oct 2026): an LLM generates full Sylenth1 patches from text and predicts their position in a 7-dimensional AudioCommons timbre space. Predicting timbre coordinates for 52 concepts: gemma4:31b-cloud mean r = 0.729; local gpt-oss:20b r = 0.357, which was worse than always predicting the corpus mean. — [arXiv 2610.12532](https://arxiv.org/html/2610.12532v2)
- Same paper, end-to-end: of 36 natural-language refinement instructions, 27 produced no change beyond the noise floor; 9 produced perceptible change and 8 of those went the requested way. With the weaker model the parser failed and the system returned the unchanged state while reporting convergence. The interface's displayed position was off by 2.97 to 3.75 times the reachable range because it showed model predictions, not rendered audio. Re-rendering identical parameters varied a descriptor by up to 0.074 (mean 0.024). The authors' summary: the model describes sound it cannot perceive, so its coordinates are not measurements. No human participants. — [arXiv 2610.12532](https://arxiv.org/html/2610.12532v2)
- LLM2Fx-Tools (Dec 2025): general LLMs differ greatly at emitting valid tool calls for effect chains: Qwen3-4B base 73.7% tool-call success, Qwen2.5-Omni-7B 0.2%, Gemini 2.5 Flash 100%, fine-tuned Qwen3-4B 99.8%. Removing chain-of-thought dropped effect-selection accuracy from 80% to 67%. — [arXiv 2512.01559](https://arxiv.org/html/2512.01559v2)
- InstructFX2FX (arXiv June 2026, demo): for multi-turn text-guided effect refinement, CLAP-guided optimisation refines the existing parameter state rather than re-prompting the LLM each turn, to avoid parameter drift (search summary only). — [arXiv 2606.22005](https://arxiv.org/abs/2606.22005)
- Vendor write-up, practitioner-grade evidence (Sound Radix, Radical1 synth, ChatGPT): generating preset JSON from scratch failed on invalid block order, unsupported modulation routing, missing parameters and wrong IDs; giving the model one known-valid "omni" preset containing every block type and modulation source, and having it copy and adjust, made presets load consistently. No numbers, no audio evaluation. — [Sound Radix article](https://www.soundradix.com/articles/synth-presets-ai-generation-radical1/)
- TimberAgent (Mar 2026): retrieval-grounded effect-parameter control for a six-module guitar chain; 1,267 audio-text-parameter records; retrieval on texture (Gram-matrix) features of Wav2Vec2 layers beat CLAP retrieval on parameter cosine similarity (0.82 vs 0.57). No closed audio loop. In a listening test its output tied MusicGen for similarity to reference (42.3 vs 41.3, not significant). — [arXiv 2603.09332](https://arxiv.org/html/2603.09332v1)

### Inferences
- Direction-of-change requests ("more growl, less harsh") are the weak point: an LLM can name plausible parameters, but whether the change is audible, and in the right direction, has to be measured on rendered audio. The Sylenth1 study's 75% no-change rate is the best available warning.
- Model size matters and is not monotonic by task. A 4B-class local model should be assumed to need fine-tuning or few-shot retrieval of real presets before its parameter choices are trusted (Llama-1B and gpt-oss:20b both scored below trivial baselines in the two studies above).
- Structural validity is a separate problem from sonic quality and is solved by templates: edit a valid preset, never author the file from nothing.
- For multi-turn edits, keep the parameter state outside the LLM and apply deltas; re-generating the whole patch each turn drifts.

### Gaps
- No published agentic sound-design system with a render-measure-revise tool loop for Serum or Vital was found. No MCP server for either was found in this search.
- No controlled study of LLMs editing Vital JSON or Serum 2 JSON was found; evidence is by analogy from Sylenth1, DX7 and effects.
- A Vital forum post about a student-built AI preset generator exists but gave no technical detail: [forum.vital.audio](https://forum.vital.audio/t/we-made-an-ai-preset-generator-for-vital/15666).

## 3. Representations of timbre for an LLM

### Takeaway
Three kinds of representation exist: perceptual word dimensions, measured descriptors, and learned embeddings. The measured Audio Commons models have moderate-to-good validated correlation with listeners for a few attributes (roughness, brightness, depth); CLAP-style text-audio embeddings have weak validated correspondence with human timbre words (best model mean r about 0.12 to 0.16), so they are usable for coarse retrieval but not as a judge of "brighter" or "warmer".

### Cited Findings
- Timbre semantics research reports three recurring semantic dimensions, luminance, texture and mass, largely shared between Greek and English listeners (Zacharakis thesis); texture and luminance correlate most strongly with perceptual dissimilarity dimensions, mass does not. The review of record is Saitis and Weinzierl, "The Semantics of Timbre" (Springer Handbook of Auditory Research vol. 69, 2019). Seen via search summaries and abstracts. — [QMUL thesis record](https://qmro.qmul.ac.uk/xmlui/handle/123456789/7683?show=full); [Springer chapter](https://rd.springer.com/chapter/10.1007/978-3-030-14832-4_5)
- For synthesised (FM) sounds specifically, Hayes, Saitis and Fazekas (2022) found a five-factor semantic space; the first two factors mapped to luminance, texture and mass, the other three had no clear parallel (search summary). — [paper PDF](https://comma.eecs.qmul.ac.uk/assets/pdf/hayes_disembodied_2022.pdf)
- Audio Commons timbral models (Surrey; pip package `timbral_models`): first-prototype evaluation reported Spearman rho against listener ratings of 0.78 (depth), 0.74 (brightness), 0.84 (roughness); a second-prototype report says updated models did better and adds hardness (search summary of the deliverables). — [D5.3](https://audiocommons.github.io/assets/files/AC-WP5-Surrey-D5.3%20Evaluation%20report%20on%20the%20first%20prototypes%20of%20the%20timbral%20characterisation%20tools.pdf); [D5.7](https://audiocommons.github.io/assets/files/AC-WP5-Surrey-D5.7%20Evaluation%20report%20on%20the%20second%20prototypes%20of%20the%20timbral%20characterisation%20tools.pdf); [PyPI](https://pypi.org/project/timbral_models/0.3.0/)
- Independent check (Czedik-Eysenberg and Reuter, DAGA 2025): the Audio Commons roughness model correlated with human ratings at r = 0.671 (all stimuli) and 0.711 (one pitch condition); the sharpness output showed a strong pitch dependency; embedding similarity from five audio models aligned only partly with human ratings, best for brightness, with roughness correlations roughly -0.07 to 0.23 (search summary). — [DAGA 2025 paper](https://homepage.univie.ac.at/christoph.reuter/unterwegs/DAGA2025_Czedik-Eysenberg_Reuter_PAPER.pdf)
- "Do Joint Language-Audio Embeddings Encode Perceptual Timbre Semantics?" (Deng, Pardo, Pappas; NeurIPS 2025 workshop): text-audio cosine similarity vs ratings from 34 trained listeners on 16 descriptors over 61 instruments. LAION-CLAP had 12 of 16 descriptors positively correlated (best example r = 0.35 for "vigorous"); MS-CLAP and MuQ-MuLan 7 of 16 each. A later version reports mean descriptor-level r = 0.117 (LAION-CLAP), 0.027 (MS-CLAP), -0.011 (MuQ-MuLan) and says no model correlated strongly across the board. — [arXiv 2510.14249](https://arxiv.org/html/2510.14249v1); [NeurIPS listing](https://neurips.cc/virtual/2025/123771)
- Same paper, effects: as EQ or reverb intensity rises toward a SocialFX word's setting, LAION-CLAP similarity rose monotonically for 14 of 20 EQ words and 12 of 20 reverb words; but "warm" moved the wrong way for LAION-CLAP and MS-CLAP under both EQ and reverb. — [arXiv 2510.14249](https://arxiv.org/html/2510.14249v1)
- SocialFX (the word-to-effect-setting data behind Audealize): 4,297 vocabulary terms from 480+ participants; SocialEQ 1,595 parameter sets over 765 words; SocialReverb 6,772 sets over 3,535 words. After filtering for words with enough agreement, LLM2Fx kept only 7 EQ words and 19 reverb words. — [arXiv 2510.14249](https://arxiv.org/html/2510.14249v1); [arXiv 2505.20770](https://arxiv.org/html/2505.20770v2)
- For preset-to-preset similarity (not words), EfficientAT embeddings ranked best of seven pretrained audio models; CLAP was among those compared and not the best; codec latents were poor. — [arXiv 2509.07635](https://arxiv.org/html/2509.07635v1)
- For effect/processing style, purpose-built encoders exist and are used as metrics: AFx-Rep (from ST-ITO) and Fx-Encoder/FxEnc++; LLM2Fx chose FXenc as its evaluation space because it best separated matched from random settings. — [arXiv 2410.21233](https://arxiv.org/html/2410.21233v1); [arXiv 2505.20770](https://arxiv.org/html/2505.20770v2)
- Movement over time needs its own descriptors: the modulation-extraction paper uses RMS and spectral-flatness trajectories as stand-ins for unknown ground-truth modulation in Serum bass audio. — [arXiv 2510.06204](https://arxiv.org/html/2510.06204v1)

### Inferences
- A workable LLM-facing timbre record is numeric and layered: (a) Audio Commons-style scalars (brightness, roughness, depth, hardness, warmth, boominess, sharpness), (b) spectral band energies and centroid, (c) time-trajectory statistics (modulation rate and depth of loudness, centroid and flatness), plus (d) an embedding used only for nearest-neighbour search. Words should be derived from (a) to (c), since embeddings' word alignment is weak.
- Descriptor values are pitch-dependent (DAGA 2025), so compare sounds at the same note and level, and treat differences below the render noise floor (about 0.02 to 0.07 in AudioCommons units per the Sylenth1 study) as no change.
- Vocabulary agreement is narrow: only a few dozen effect words survive an agreement filter. Bass-music words (growl, neuro, yoi, reese) have no validated perceptual mapping in the literature I found.

### Gaps
- McAdams-style timbre-space (multidimensional scaling) results and their acoustic correlates (attack time, spectral centroid, spectral flux) were not retrieved directly in this session; the report writer should cite them from the Saitis and Weinzierl review or a primary source rather than from these notes.
- No validation of MERT or any timbre-specific encoder against human timbre words was found.
- D5.7 correlation figures were not extracted. Validation of Audio Commons "warmth" and "boominess" was not seen.
- No validated descriptor for "growl", formant movement or FM inharmonicity in bass-music sounds was found.

## 4. Palette coherence and mix-conditioned retrieval

### Takeaway
The only validated method family for "does this part fit this mix" is mix-conditioned stem retrieval (Stem-JEPA and its zero-shot successor): given a mix and an instrument label it ranks the true missing stem first 22 to 39% of the time on public sets. Nothing I found validates a measure of timbral palette coherence as such (complementary versus redundant, role-appropriate spectrum), and nothing retrieves a synth preset conditioned on a mix.

### Cited Findings
- Stem-JEPA (Riou et al., ISMIR 2024): predicts embeddings of compatible stems from a context mix, conditioned on a target instrument label; limited to four instrument classes. Frames compatibility as going beyond tonality and tempo to timbre and playing style. — [arXiv 2408.02514](https://arxiv.org/html/2408.02514v1)
- Zero-shot Musical Stem Retrieval (Riou et al., 2024/25): conditioning on free-text instrument descriptions via CLAP. MUSDB18: R@1 38.8, R@5 89.7, R@10 95.0. MoisesDB (2,585 stems, 38 instruments): R@1 22.0, R@5 49.5, R@10 57.8, median normalised rank 0.2%. Original Stem-JEPA: 33.0 and 9.9 R@1. When any stem of the right instrument category counts, R@1 is about 40%. Trained on a proprietary set of 20,000 multitracks (~1,350 h). — [arXiv 2411.19806](https://arxiv.org/html/2411.19806v2)
- Same paper: embeddings carry key (GiantSteps 60.0%), instrument/timbre (NSynth instrument 76.7%) and beat information (GTZAN beat F1 0.845); weak on under-represented instruments, wind and sound effects; stems from the same track are confused with each other. Code: github.com/SonyCSLParis/Stem-JEPA (licence not stated on the page I read). — [arXiv 2411.19806](https://arxiv.org/html/2411.19806v2)
- Diff-A-Riff (Sony CSL, 2024): latent diffusion that generates a single-instrument accompaniment for a given musical context, controllable by an audio reference (timbre), a text prompt, or both; 48 kHz pseudo-stereo. The abstract reports objective metrics and listening tests but no numbers; weight release not confirmed. — [arXiv 2406.08384](https://arxiv.org/abs/2406.08384)
- Retrieval over texture statistics (Gram matrices of mid-layer Wav2Vec2 features) beat CLAP for retrieving matching effect presets in TimberAgent (cosine 0.82 vs 0.57), a hint that texture-style features matter for timbre match. Guitar effects only, synthetic queries, near-duplicates in the data. — [arXiv 2603.09332](https://arxiv.org/html/2603.09332v1)

### Inferences
- Stem retrieval ranks "the stem that was actually there", which mixes harmony, rhythm and timbre. In the benchmarks the notes differ between candidates; for preset choice the notes are fixed and only timbre varies, which is a harder and untested use of these embeddings.
- Training data for stem retrieval is acoustic and band-oriented (MUSDB18, MoisesDB, proprietary multitracks). Performance on bass-music synth stems is unknown and should be measured on the user's own sets before relying on it; the project's own held-out test (commit "three signal-only judges ... none good enough") is consistent with this caution.
- Absent a validated coherence metric, a defensible approach is a hidden-stem test on the user's own projects: remove one synth stem, render candidate presets on the same MIDI, and check where the original preset ranks.

### Gaps
- No research found on judging complementary versus redundant timbre, or role-appropriate spectrum, with human validation.
- No mix-conditioned preset retrieval work found. Diff-A-Riff listening-test numbers and availability not confirmed.
- Stem-JEPA weights/licence not confirmed.

## 5. Bass-music specifics (practitioner sources, labelled)

### Takeaway
Practitioner sources agree that heavy bass sounds are built as processes rather than static patches: a simple source, continuous modulation of wavetable position and filter, staged distortion and multiband compression, then printing to audio and re-processing. The sub is kept clean and separate from the processed mid layer. A static preset file therefore captures only part of the sound.

### Cited Findings (all practitioner sources: magazines, vendor blogs, tutorials)
- Practitioner (MusicRadar / Future Music, 2017, neurofunk reese in Serum): movement comes from a slow, unsynced LFO on oscillator A's wavetable position; oscillator B (sine) amplitude-modulates A via the Warp "AM (from B)" mode with a slow-attack envelope raising the amount across each note; the filter is a modulated double notch; mono, legato, portamento on. — [MusicRadar](https://musicradar.com/how-to/how-to-create-a-tearing-neurofunk-dnb-reese-sound-in-xfer-records-serum)
- Same source: FX order matters. Heavy compression is placed after reverb so the bass swells between notes; then forceful distortion, EQ and widening; the noise oscillator feeds high-frequency fizz into the final distortion stage; the sub oscillator supplies low end. — [MusicRadar](https://musicradar.com/how-to/how-to-create-a-tearing-neurofunk-dnb-reese-sound-in-xfer-records-serum)
- Same source: the LFO is free-running, so every note sounds different; the advice is to record several minutes of a programmed riff as audio and chop out the best takes. — [MusicRadar](https://musicradar.com/how-to/how-to-create-a-tearing-neurofunk-dnb-reese-sound-in-xfer-records-serum)
- Practitioner (Computer Music walkthrough, via search summary): it is "extremely difficult - if not impossible" to get Noisia/Phace/Mefjus-style basslines straight from a synth without further processing and resampling; a separate growl layer is made to fill gaps in the main bassline. — [Computer Music via PressReader](https://www.pressreader.com/australia/computer-music/20180124/282703342505568)
- Practitioner (MusicRadar tutorial, via search summary): the sub oscillator is unrouted from the filter to keep it solid in the mix. — [MusicRadar](https://www.musicradar.com/tuition/tech/how-to-create-a-neurofunk-bass-sound-in-xfer-records-serum-640465)
- Practitioner (Sustance, Shogun Audio artist, Splice blog, in Serum 2): heavy distortion and widening on the full signal makes synths boomy or unfocused, so apply them only to "the mids and up" using Serum 2's multiband split; layer octaves on extra oscillators (octave up for a "heavy, screechy" sound, octave down for a "more controlled, restrained" one); add noise for grit; map octaves to macros. — [Splice blog](https://splice.com/blog/sustance-drum-and-bass-sound-design-tips/)
- Practitioner (Japanese producer note, via search summary): a traditional neuro bass chain is sine → add harmonics → compressor → EQ → compressor → EQ → compressor → EQ → compressor → clipper, with OTT-style multiband compression and noise mixed in before distortion. — [Scrapbox note](https://scrapbox.io/oimo/%E4%BC%9D%E7%B5%B1%E7%9A%84%E3%81%AANeurobass%E3%81%A3%E3%81%BD%E3%81%84%E9%9F%B3%E4%BD%9C%E3%82%8A%E3%82%92%E3%81%AA%E3%82%8B%E3%81%B9%E3%81%8FSerum%E5%86%85%E9%83%A8%E3%81%A7%E5%AE%8C%E7%B5%90%E3%81%95%E3%81%9B%E3%81%9F%E3%81%84)
- Practitioner (BassGorilla "super growl" tutorial, via search summary): a custom OTT preset is used as the multiband dynamics stage. — [BassGorilla](https://bassgorilla.com/serum-tutorial-super-growl-bass-in-ableton-live/)
- Practitioner course outline (EDMProd DnB Academy; content paywalled): separate lessons for OTT on basses, bass resampling and layering, sub processing and mid processing. — [EDMProd](https://edmprod.teachable.com/courses/1135170/lectures/24360432)
- Academic corroboration that modulation is central: about 98% of Serum default-library presets use modulation; Serum and Vital emphasise drawable modulation curves and routing to wavetable position and warp. — [arXiv 2510.06204](https://arxiv.org/html/2510.06204v1)

### Inferences
- For these genres the musically relevant unit is patch + modulation + macro automation + post-chain + (often) a resample. An agent that picks a preset but ignores macro automation and the downstream chain is choosing a fraction of the sound; candidate renders should include the automation and chain the track will use.
- Because free-running LFOs make each note different, a single short render is an unreliable sample of a preset; render several bars or several takes and summarise.
- Order-sensitivity (compression after reverb; noise before distortion; distortion only above the sub band) means effect ordering is part of the design, which matches the research finding that models are much better at choosing effects than ordering them (section 7).
- "Notes are secondary to modulation" is supported here indirectly (practitioner emphasis on movement and resampling; 98% modulation statistic); I found no source that states or measures it directly.

### Gaps
- No academic study of bass-music sound design practice was found. All specifics are practitioner tutorials, several seen only as search summaries; exact settings (unison counts, LFO rates, OTT amounts) were not in the text retrieved.
- No reputable source retrieved for "wobble" LFO-rate conventions, FM-specific growl recipes, or vowel/formant ("yoi") techniques; these remain unsourced here.
- The Joe Ford MusicRadar masterclass appeared in results but was not read.

## 6. Data: public preset datasets and what a private Serum library supports

### Takeaway
Public preset data with text is scarce and small: the largest hand-made collections are DX7 (about 28 to 31 thousand patches) and Diva (9,000); labelled sets are mostly computed descriptors, not human text. No public Vital or Serum corpus with descriptions was found. A private library of ~2,000 Serum 2 and ~6,600 Serum 1 presets is therefore comparable in size to the hand-made sets used in published work, and is large for a retrieval index but small for training a generator from scratch.

### Cited Findings
- Multi-Task Automatic Synthesizer Programming dataset (ICASSP 2023): Serum, Diva and TyrellN6 preset parameters with masks, mel spectrograms and preset names; ~18.8 GB; tagged Open on Zenodo. — [Zenodo 7686668](https://zenodo.org/record/7686668)
- Sylenth1-10KPresets (TISMIR): 292 factory presets + 10,000 parametrically generated variants = 10,292, each with seven AudioCommons descriptors (brightness, warmth, hardness, depth, sharpness, roughness, boominess) computed from rendered audio; CC BY 4.0; factory presets occupy compact structured regions of parameter space while random ones spread widely. — [TISMIR article](https://reference-global.com/article/10.5334/tismir.367)
- DX7 timbre dataset: 22.5 hours of audio from ~31K presets on an open DX7 clone; ~30.8 GB. — [Zenodo 4677102](https://zenodo.org/record/4677102)
- Surge pitch dataset: 3.4 hours from 2,084 presets of the open-source Surge synth. — [Zenodo 4677097](https://zenodo.org/record/4677097)
- Hand-crafted preset counts used in recent work: 27,609 Dexed, 9,000 Diva, 404 TAL-NoiseMaker. — [arXiv 2509.07635](https://arxiv.org/html/2509.07635v1)
- Helm ships 274 factory presets; AutoSynth expanded them to ~2M training pairs by perturbation and says legally usable synth-program data is scarce. — [arXiv 2610.10774](https://arxiv.org/html/2610.10774v1)
- SynthCAT: 250 Serum 2 timbres from commercial packs, ~3M samples, ~2,500 hours; licence not stated and dataset release not explicit. — [arXiv 2509.24286](https://arxiv.org/html/2509.24286v1)
- DX7Caps: described as the first dataset pairing DX7 patches with natural-language captions (size not given on the listing). — [ICML 2026 listing](https://icml.cc/virtual/2026/77367)
- Hugging Face `sixf0ur/ableton-racks-labeled`: Ableton presets with three prompt styles per entry (layman, technical, emotional) and a device-chain breakdown, intended for text-to-preset fine-tuning (search summary). — [Hugging Face](https://huggingface.co/datasets/sixf0ur/ableton-racks-labeled)
- torchsynth's synth1B1: one billion synthetic sounds from GPU modular synthesis (title-level; random patches, not hand-made). — [arXiv 2104.12922](https://arxiv.org/pdf/2104.12922)
- Formats. Vital presets are plain JSON text, large because wavetable data is embedded in each file. — [KVR thread](https://www.kvraudio.com/forum/viewtopic.php?p=7970138); [0xdevalias gist](https://gist.github.com/0xdevalias/5a06349b376d01b2a76ad27a86b08c1b)
- Serum 1 `.fxp` is an opaque VST chunk with no public spec; community reports say the chunk is zlib-compressed and files carry an "XfsX" marker. — [0xdevalias gist](https://gist.github.com/0xdevalias/5a06349b376d01b2a76ad27a86b08c1b)
- Serum 2 `.SerumPreset`: an "XferJson" marker and JSON header followed by a Zstandard-compressed CBOR payload; `serum-preset-packager` (CLI) converts to and from JSON but valid property values are not fully known and it does not read `.fxp`; `PySerum` generates Serum 2 JSON for that packager. Steve Duda has said the format is compressed JSON-like data he would like to open up later, not a priority. — [serum-preset-packager](https://hn.jakechampion.name/reader/https://github.com/KennethWussmann/serum-preset-packager); [PySerum](https://github.com/ThatMajd/PySerum); [0xdevalias gist](https://gist.github.com/0xdevalias/5a06349b376d01b2a76ad27a86b08c1b)
- Headless rendering: `serum2vital` loads Serum2.vst3 through DawDreamer, injects a `.SerumPreset`, reads parameters and renders; Surge XT datasets were rendered with pedalboard. — [serum2vital releases](https://github.com/btesser/serum2vital/releases); [arXiv 2506.07199](https://arxiv.org/html/2506.07199v1)

### Inferences (what ~2,000 Serum 2 + ~6,600 Serum 1 presets can support)
- Retrieval index: well within published scale. TimberAgent's whole corpus is 1,267 records; a rendered-audio index of ~8,600 presets with descriptor scalars, an audio embedding (EfficientAT-class per the proxy paper; CLAP for text queries with its weak word alignment noted) and preset-name/pack/category text is directly feasible and needs no training.
- Preset encoder / proxy: the proxy paper needed millions of synthetic presets and still lost 44 to 86% of MRR on hand-made ones; with ~8,600 real presets the realistic use is fine-tuning or evaluation on real presets, with perturbation-based augmentation (AutoSynth made 2M pairs from 274 presets) to reach training scale.
- Fine-tuning an LLM to emit full Serum patches: no public evidence it works at this parameter count; the nearest successes are DX7 (~150 params, LLM4FM, numbers unseen) and 26-parameter effect chains trained on ~100K examples (LLM2Fx-Tools). Fine-tuning on edits to a retrieved neighbour preset over a reduced parameter subset is the better-supported target.
- Text labels: none of the public sets supplies human descriptions at scale; captions would have to be generated (AutoSynth used an LLM for 100K descriptions; DX7Caps exists for FM) and should be grounded in measured descriptors rather than in the LLM's guess of the sound.
- Licensing: commercial preset packs are third-party copyrighted content; published work uses them for research (SynthCAT) without a stated licence. Local private use for indexing is a different matter from redistributing presets, renders or a model trained on them; this needs the user's own judgement and is not legal advice.

### Gaps
- NSynth size and licence were not retrieved in this session (commonly cited as ~306K notes, CC BY 4.0; unverified here).
- Licence terms of the Zenodo Serum/Diva/Tyrell set, DX7 and Surge sets were not read beyond "Open".
- No public Vital preset dataset with audio and text was found. Whether Serum 2 can import all Serum 1 `.fxp` state losslessly for a unified index was not checked.

## 7. Effects chains as sound design

### Takeaway
Models now choose effects reasonably (about 80% selection accuracy) but order them only moderately (order correlation ~0.55) and set parameters imprecisely; the best 2025 system is a fine-tuned 4B-class audio-LLM that scored 62.8 against a hidden reference at 81.5 in a MUSHRA test. Search-based methods (ST-ITO) work with any plugin, including non-differentiable ones, at the cost of many renders.

### Cited Findings
- LLM2Fx-Tools (Dec 2025): Qwen3-4B + Fx-Encoder++ audio encoder + LoRA, trained on 99,900 dialogues built from 2,119 MedleyDB tracks; 9 effect modules (compressor, distortion, reverb, delay, limiter, gain, 3-band EQ, stereo widener, panner), 26 parameters; chain length 1 to 9. — [arXiv 2512.01559](https://arxiv.org/html/2512.01559v2)
- Reverse-engineering results: effect-selection accuracy 80%, order correlation 0.56, parameter MAE 0.23 (normalised); Gemini 2.5 Flash zero-shot 78% / 0.54 / 0.32; regression and multitask baselines 55 to 61% with order correlation ~0; random 52%. — [arXiv 2512.01559](https://arxiv.org/html/2512.01559v2)
- MUSHRA (16 listeners): hidden reference 81.5, LLM2Fx-Tools 62.8, Gemini 2.5 Flash 56.5, DeepAFx-ST 54.8, no effects 39.1, multitask 34.9, regression 16.2. — [arXiv 2512.01559](https://arxiv.org/html/2512.01559v2)
- DeepAFx-ST (differentiable-effects style transfer) had the best spectral distance in that comparison (multi-resolution STFT 1.75 vs 3.13) because it is trained on a perceptual distance, yet scored lower with listeners. — [arXiv 2512.01559](https://arxiv.org/html/2512.01559v2)
- Authors' stated limits: one-to-many mapping (different chains sound alike), single-instrument sources only, unseen effect modules untested. — [arXiv 2512.01559](https://arxiv.org/html/2512.01559v2)
- ST-ITO (Steinmetz et al., ISMIR 2024): searches an effect chain's parameter space at inference with a gradient-free optimiser against a self-supervised style metric (AFx-Rep); handles effects unseen in training and non-differentiable plugins; code and benchmark at github.com/csteinmetz1/st-ito. — [arXiv 2410.21233](https://arxiv.org/html/2410.21233v1)
- Follow-up: adding a Gaussian prior over parameters to inference-time optimisation for vocal effects cut parameter MSE by up to 33% (16-listener test). — [arXiv 2505.11315](https://arxiv.org/abs/2505.11315)
- Text2FX baseline (CLAP-guided optimisation of EQ/reverb from text) was no better than random on EQ (0.55 vs 0.53 MMD) and equal to the best LLM on reverb (0.45). — [arXiv 2505.20770](https://arxiv.org/html/2505.20770v2)
- CTAG-FX (2026): converts a text-conditioned synth configuration into a fixed tone-shaping processor for external audio (title/summary level). — [arXiv 2610.08182](https://arxiv.org/pdf/2610.08182)

### Inferences
- Effect choice is the easy part; order and amounts are where a measurement loop earns its cost. For bass-music chains where order is the design (section 5), a 0.56 order correlation is not good enough to trust unverified.
- None of these systems covers the effects that define the genre: multiband upward/downward compression (OTT), multiband distortion, or resampling. Their module lists stop at a single compressor and a single distortion.
- ST-ITO's pattern (black-box plugin + learned similarity metric + gradient-free search) is the one that transfers to commercial plugins without retraining, and it is the effects analogue of a render-measure-revise loop for synth presets.

### Gaps
- No "Fx chain recognition" result on electronic/bass-music material was found. ST-ITO's own numeric results were not extracted. No licence stated for LLM2Fx-Tools code (paper is CC BY-NC-SA; a demo site is linked).

## 8. Evaluation

### Takeaway
Parameter distance is unreliable because many settings sound the same; spectral distances are the working standard but disagree with listeners often enough that claims need a listening check; no single audio loss is best across synth types. Retrieval-rank tests (hide a real preset or stem, see where it ranks) are the most reusable design, and their results collapse when moving from synthetic to hand-made presets.

### Cited Findings
- "Evaluating Sound Similarity Metrics for Differentiable, Iterative Sound-Matching" (Salimi, Hindle, Zaïane, 2025): states sound matching "is not yet a practical solution for sound-designers"; across 4 simple synths x 4 losses (1,200 trials), the best loss depended on the synth (soft-DTW on envelopes for AM synths, scale-invariant spectrogram MSE for subtractive, JTFS for additive); automatic rankings (MSS and parameter loss) each disagreed with blinded manual rankings in 3 of 16 cases; recommends confirming important results with listening tests. Two-parameter synths, in-domain targets only. — [arXiv 2506.22628](https://arxiv.org/html/2506.22628v2)
- Parameter distances are misleading under symmetry, so audio metrics (MSS, DTW-warped MFCC, spectral optimal transport, RMS-envelope similarity) are used instead. — [arXiv 2506.07199](https://arxiv.org/html/2506.07199v1)
- Hidden-preset retrieval: MRR 0.81 to 0.97 on synthetic presets falls to 0.12 to 0.46 on hand-made presets; the authors chose metrics "to avoid overly optimistic results". — [arXiv 2509.07635](https://arxiv.org/html/2509.07635v1)
- A metric optimised directly can mislead: DeepAFx-ST won on spectral distance and lost the listening test; AutoSynth reports that improvements held on a metric not in its reward (LanguageBind) as evidence against reward over-fitting. — [arXiv 2512.01559](https://arxiv.org/html/2512.01559v2); [arXiv 2610.10774](https://arxiv.org/html/2610.10774v1)
- Out-of-range targets flatten differences between systems (FSD50K CLAP distance 0.67 to 0.70 across three systems). — [arXiv 2610.10774](https://arxiv.org/html/2610.10774v1)
- Render noise floor: identical parameters re-rendered varied AudioCommons descriptors by up to 0.074; a system can report success with no audible change. — [arXiv 2610.12532](https://arxiv.org/html/2610.12532v2)
- Text-audio embedding scores as a judge of timbre words are weakly aligned with humans (mean r ≈ 0.12 best case). — [arXiv 2510.14249](https://arxiv.org/pdf/2510.14249)
- Dataset leakage: near-duplicate presets remained across TimberAgent's train/test split; the Sylenth1 set advertises "leakage-free" splits as a feature. Mean gains can hide small medians (mean L2 gain 15.77 vs median 0.12 per query). — [arXiv 2603.09332](https://arxiv.org/html/2603.09332v1); [TISMIR article](https://reference-global.com/article/10.5334/tismir.367)
- Typical listening-test sizes in this literature are small: 10 professionals (AutoSynth), 16 (LLM2Fx-Tools), 20 (SynthCloner), 26 (TimberAgent). — [arXiv 2610.10774](https://arxiv.org/html/2610.10774v1); [arXiv 2512.01559](https://arxiv.org/html/2512.01559v2); [arXiv 2509.24286](https://arxiv.org/html/2509.24286v1); [arXiv 2603.09332](https://arxiv.org/html/2603.09332v1)
- Stem-retrieval evaluation uses Recall@k and normalised rank of the held-out true stem. — [arXiv 2411.19806](https://arxiv.org/html/2411.19806v2)

### Inferences
- A sound evaluation for a preset-selection agent: (1) hidden-preset rank on the user's own hand-made presets (never synthetic), split by pack to avoid near-duplicate leakage; (2) hidden-stem rank in the user's own songs with MIDI held fixed; (3) for edits, a measured change above the render noise floor in the requested direction; (4) a small blind listening check on anything claimed as a win.
- Report medians and win/loss counts, not only means, and include a trivial baseline (corpus mean, random preset of the right category): two studies above found models below such baselines.
- Movement must be scored: static-spectrum metrics on one note miss LFO and envelope behaviour, which is most of the sound in this genre (section 5). Envelope/DTW-style and trajectory metrics are the ones shown to matter for modulated sounds.

### Gaps
- No benchmark for "fits the song" preset selection exists in the literature found; no unified cross-synth benchmark exists (AutoSynth's authors say one is needed).
- No study correlating any automatic metric with human judgement on bass-music sounds was found.
