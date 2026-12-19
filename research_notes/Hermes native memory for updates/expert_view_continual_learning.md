# Expert view: continual / test-time learning for deployed LLM agents, and how to test it

Scope note: researched 2026-12-19. Primary sources preferred. Numbers are as reported by the authors unless marked otherwise. iclr.cc was not reachable from this session (network allowlist), so ICLR 2026 pages were read only via search snippets.

## 1. State of the art (2025–2026): what each approach does, and what works with an off-the-shelf 8B Llama

### Takeaway
The field has split into two camps: (a) new architectures that learn at test time inside the weights (Titans, ATLAS, HOPE, TTT-E2E, memory layers). These need pretraining from scratch and are not usable with Hermes 3 8B. (b) Methods that add learning to a frozen pretrained model: text memory or harness evolution, plus "distill context into a small trained artifact" (Cartridges, Knowledge Modules, SEAL-style self-edits). Our nightly LoRA belongs to (b). The best-evidenced recipe in (b) is **context distillation on self-generated synthetic data, not plain next-token SFT**.

### Cited Findings
**New-architecture camp (needs pretraining; not drop-in for Llama-3.1-8B)**
- Titans (Google, Behrouz/Zhong/Mirrokni) adds a neural long-term memory module that is updated at test time. Authors report beating Transformers and linear RNNs and scaling to >2M context on needle-in-haystack. NeurIPS 2025. — [arXiv 2501.00663](https://arxiv.org/abs/2501.00663)
- An independent reimplementation ("Titans Revisited") found Titans "does not always outperform established baselines due to chunking". — reported via search snippet of [arXiv 2510.09551](https://www.arxiv.org/pdf/2510.09551) (not opened)
- ATLAS (Behrouz et al., May 2025; ICML 2026) improves Titans' memory. Self-reported "+80% accuracy in 10M context length of BABILong". — [arXiv 2505.23735](https://arxiv.org/abs/2505.23735); [PMLR](https://proceedings.mlr.press/v306/behrouz26b.html)
- Nested Learning / HOPE (Google, NeurIPS 2025) treats a model as nested optimization problems that update at different frequencies ("continuum memory system"). HOPE is a self-modifying Titans variant. Google reports lower perplexity and better common-sense accuracy than Transformers and modern RNNs, and good needle-in-haystack results. The blog explicitly targets catastrophic forgetting. — [Google Research blog, 7 Nov 2025](https://research.google/blog/introducing-nested-learning-a-new-ml-paradigm-for-continual-learning/). No independent replication found.
- TTT-E2E (Dec 2025): a standard Transformer with sliding-window attention keeps doing next-token prediction on its context at inference, "compressing the context it reads into its weights". It needs a **meta-learned initialization** (gradients of gradients at training time). The 3B model scales like full attention; per NVIDIA it is 2.7x faster at 128K and 35x faster at 2M. It is weaker on needle-in-haystack exact recall. — [arXiv 2512.23675](https://arxiv.org/abs/2512.23675); [DeepLearning.AI summary](https://www.deeplearning.ai/the-batch/test-time-training-end-to-end-ttt-e2e-retrains-model-weights-to-handle-long-inputs)
- Sparse memory finetuning (Meta FAIR, Oct 2025) updates only the memory-layer slots that a batch activates most. On a stream of facts, NaturalQuestions dropped 89% after full finetuning, 71% after LoRA and 11% after sparse memory FT, while it learned the new facts as well as full FT. — [arXiv 2510.15103](https://arxiv.org/abs/2510.15103). An independent replication (0.5B model, MedMCQA) confirms the stability gain but finds a smaller task gain (+2.5 pp) than LoRA or full FT. — [arXiv 2605.03229](https://arxiv.org/html/2605.03229). It requires a model with memory layers. I did not verify whether such a Llama-3.1-8B checkpoint exists.
- M+ / MemoryLLM (ICML 2025) adds a latent memory pool inside the transformer plus a co-trained retriever. Retention grows from <20k to >160k tokens. Sources disagree on the backbone (the arXiv text says Llama-2-7B; an alphaXiv summary says Llama-3.1-8B). It needs special training, so it is not drop-in for Hermes. — [arXiv 2502.00592](https://arxiv.org/abs/2502.00592)

**Frozen-or-lightly-adapted pretrained model camp (usable today with an 8B Llama)**
- Cartridges / self-study (Stanford Hazy Research; ICML 2025 workshop oral, ICLR 2026). The method trains a small KV cache per corpus on **synthetic conversations about the corpus**, using a **context-distillation objective**. "Naive next-token prediction on the corpus is not competitive with ICL." It matches ICL quality with 38.6x less memory and 26.4x higher throughput. Cartridges can be composed at inference without retraining. Code is public. — [Hazy Research blog](https://hazyresearch.stanford.edu/blog/2025-06-08-cartridges); [arXiv 2506.06266](https://arxiv.org/abs/2506.06266); [GitHub](https://github.com/HazyResearch/cartridges)
- Knowledge Modules (Microsoft Research; COLM 2025) store each document's knowledge in a LoRA. They are trained with **Deep Context Distillation**: the LoRA model matches the logits *and hidden states* of a teacher that has the document in context. This beats next-token prediction and pre-instruction training. It was tested on **Llama-3.1-8B** and Phi-3 3B (QuALITY, NarrativeQA). Each document has its own module, so deleting a fact means deleting its module, and the authors report KM+RAG synergy. — [arXiv 2503.08727](https://arxiv.org/abs/2503.08727); [MSR page](https://www.microsoft.com/en-us/research/publication/training-plug-and-play-knowledge-modules-with-deep-context-distillation/)
- SEAL (MIT; NeurIPS 2025): the model writes its own "self-edits" (synthetic training data plus hyperparameters). SFT makes them persistent, and RL trains better self-edits, rewarded by the updated model's downstream score. On no-passage SQuAD, knowledge incorporation rises 33.5% -> 47.0%. On an ARC subset with Llama-3.2-1B, SEAL reaches 72.5% vs 20% for TTT without RL (oracle TTT 100%). — [arXiv 2506.10943](https://arxiv.org/abs/2506.10943). The method is model-agnostic, but its RL outer loop is expensive.
- Sleep-time compute (Letta + UC Berkeley, Apr 2025): between queries, the model pre-computes inferences over the stored context and writes them back as text. No weights change. It cuts the test-time compute needed for the same accuracy about 5x on Stateful GSM-Symbolic and Stateful AIME. Gains are largest when future queries are predictable from the context. It shipped as "sleep-time agents" in Letta 0.7.0. — [arXiv 2504.13171](https://arxiv.org/html/2504.13171v1); [Letta blog](https://letta.com/blog/sleep-time-compute)
- Harness continual learning (Aug–Sep 2026): the model is frozen and the prompts, memories, tools, skills and routing evolve. The paper names "harness-level forgetting" and proposes **guarded evolution**: an optimizer proposes a harness update, and an evaluator commits it only if it improves the current task *and* keeps historical retention. It reports >10% relative gains in several settings. — [arXiv 2608.19013](https://arxiv.org/abs/2608.19013)
- "Are Self-Evolving Agents Continual Learners?" (Oct 2026) tests ReasoningBank, GEPA and Meta-Harness on drifting streams (BIRD, BFCL, ScienceWorld). Self-evolution raises aggregate scores, but "higher plasticity consistently comes at the cost of stability". Global prompt/workspace edits overwrite earlier knowledge. Similarity retrieval suffers "retrieval collision when similar queries require conflicting workflows". The authors call these methods "incomplete continual learners". — [arXiv 2610.25858](https://arxiv.org/abs/2610.25858)

**Frontier-lab statements**
- Google/DeepMind: the main outputs are Titans/ATLAS/Nested Learning (above) and the "priming" paper (section 3).
- I found no Anthropic or OpenAI research paper on continual learning for deployed LLMs in this search. Their public framing (if any) was not verified.

### Inferences
- **Where our design fits:** nightly LoRA on self-generated Q&A + "dreams" is a member of the Cartridges / Knowledge-Module / SEAL family: amortize context into parameters offline. Two lessons from that family transfer directly:
  1. Train with **context distillation**: the teacher is the same Hermes with the (correct, current) text memory in its prompt, and the student is Hermes+LoRA without it. Plain SFT on Q&A is weaker. The weights then inherit whatever the memory says, so the memory becomes the single source of truth and the weights cannot "know" a superseded value unless the memory still shows it.
  2. Keep adapters **modular** (per-day or per-topic), so a stale adapter can be dropped instead of overwritten. This follows the KM "delete the module" property.
- The self-supervised keep/discard gate (held-out self-quiz + retention vs base) matches the "guarded evolution" pattern of the harness-CL paper. It is standard practice, not an oddity of our design.
- Sleep-time compute is the cheapest night-time step and needs no weights: the night rewrites the text memory, for example into a consolidated "current state" sheet. It is a natural first stage before any LoRA.
- None of the new-architecture methods (Titans, ATLAS, HOPE, TTT-E2E, memory layers, M+) can be bolted onto Hermes 3 8B without pretraining or major retraining. For a small team they are context, not options.

### Gaps
- I did not open the HOPE paper to check whether weights or code are public, or whether it was tested on fact updates.
- I did not verify whether Cartridges' published experiments include Llama-3.1-8B (the code is model-generic).
- SEAL's knowledge-incorporation base model was not verified from the abstract, so do not assume it was a Llama.
- Anthropic/OpenAI positions on continual learning: none found.

## 2. What experts call the core difficulty

### Takeaway
The core difficulty is the **stability–plasticity trade-off**: learning new things while not breaking old things. For facts specifically, three findings recur: (1) weights absorb new facts slowly and leak them into unrelated contexts; (2) LoRA forgets less but also learns less; (3) in text memory the failure is not missing data, it is **failing to treat the newer fact as superseding the older one**. Evaluation is itself named as a core problem, because the order of experience changes results.

### Cited Findings
- An ICML 2026 position paper (Dagstuhl 2025, 24 authors including van de Ven, Aljundi and Mundt) argues that the field's focus on in-weight learning keeps catastrophic forgetting unsolved. Its proposal: in-context learning for rapid adaptation and knowledge accumulation, in-weight learning for "stable updates to model capabilities", joined in modular memory architectures. — [arXiv 2603.01761](https://arxiv.org/abs/2603.01761) (position paper; no experiments)
- New-knowledge fine-tuning examples are "learned significantly slower" than known ones. Once learned, they "linearly increase the model's tendency to hallucinate". Early stopping or filtering unknown examples reduces the risk. The authors conclude that LLMs mostly get facts from pretraining and fine-tuning teaches them to *use* knowledge. — [Gekhman et al., EMNLP 2024, arXiv 2405.05904](https://arxiv.org/abs/2405.05904)
- RAG consistently beat unsupervised fine-tuning for injecting both known and new knowledge. Models struggle to learn new facts by fine-tuning, and many paraphrases of each fact help. — [Ovadia et al., EMNLP 2024, arXiv 2312.05934](https://arxiv.org/abs/2312.05934)
- Google DeepMind's "priming" result: learning a new fact makes the model apply it in unrelated contexts. The amount is predictable from the keyword's pre-training token probability, and the effect holds across PaLM-2, Gemma and Llama. Stepping-stone augmentation and "ignore-k" update pruning cut priming 50–95%. — [arXiv 2504.09522, ICLR 2025](https://arxiv.org/abs/2504.09522)
- LoRA vs full FT: "LoRA achieves less forgetting, it learns less" (Biderman et al. 2024, cited in the Meta paper). In the fact-stream test, LoRA still lost 71% on NaturalQuestions. — [arXiv 2510.15103](https://arxiv.org/abs/2510.15103). A 2026 paper argues that LoRA updates are global and change the representation of all tokens. — [arXiv 2604.05248](https://arxiv.org/pdf/2604.05248)
- LongMemEval knowledge-update failure analysis (SAGE paper, 13 audited errors): 7/13 were top-10 ranking failures and 4/13 structural-reachability failures. The conclusion is that "the newer fact often exists but isn't used". It is ranked below the old one, or is present but "not treated as superseding the stale fact". — [arXiv 2605.12061](https://arxiv.org/pdf/2605.12061) (via search snippet; small sample)
- Path dependence: the same experience helps or hurts depending on order and content, strong forward transfer does not guarantee retention, and later experience can reshape earlier gains. — [PATH-Bench, arXiv 2608.01149](https://arxiv.org/abs/2608.01149)

### Inferences
- Our symptom (memory and weights both answer the old value) matches these known failure modes, so it is not a bug unique to us:
  - Weights: the old and new values are both in the training data, and nothing in SFT encodes "later wins". With LoRA learning slowly and Gekhman's hallucination effect, the model can blend or keep the old value.
  - Text memory: SAGE's finding says supersession must be explicit (keys, timestamps, "current value" slots). It should not be inferred at read time or by an LLM judge comparing free-text lines. A weak 8B judge producing false positives is consistent with this.
- This points to resolving supersession **at write time with structure** (entity/attribute key -> latest value, plus history), not by a separate judge. Another researcher covers write-time updates in detail.

### Gaps
- I found no 2025–2026 survey specifically on continual learning for LLM *agents* whose recommendations I could verify. The 2024 surveys (arXiv 2402.01364, 2404.16789) and a June 2025 generative-model CL survey (arXiv 2506.13045) were seen only as titles.

## 3. Is "text memory for fast facts + weights for slow skills" (complementary learning systems) the consensus?

### Takeaway
Yes, as far as there is a consensus. The 2026 ICML position paper, the fact-injection evidence, and how production agents ship (Letta, harness-CL) all point to: **volatile, exact facts in explicit external memory; weights only for slow, general, stable things** (skills, formats, style, domain priors). The evidence against putting weekly-changing facts into weights is strong and quantitative. There is no good evidence for it.

### Cited Findings
- The position paper's split is "ICL for rapid adaptation and knowledge accumulation; IWL for stable updates to model capabilities". — [arXiv 2603.01761](https://arxiv.org/abs/2603.01761)
- Evidence against volatile facts in weights:
  - fine-tuning learns new facts slowly and raises hallucination — [Gekhman](https://arxiv.org/abs/2405.05904)
  - RAG beats fine-tuning for knowledge injection — [Ovadia](https://arxiv.org/abs/2312.05934)
  - new facts leak (priming) — [DeepMind](https://arxiv.org/abs/2504.09522)
  - LoRA forgets 71% on a fact stream — [Meta](https://arxiv.org/abs/2510.15103)
- Evidence that facts *can* go into parameters when the recipe is right:
  - Cartridges match ICL on long-context QA using context distillation on synthetic conversations — [arXiv 2506.06266](https://arxiv.org/abs/2506.06266)
  - Knowledge Modules work on Llama-3.1-8B and are deletable — [arXiv 2503.08727](https://arxiv.org/abs/2503.08727)
  - SEAL raises no-context SQuAD 33.5 -> 47.0 — [arXiv 2506.10943](https://arxiv.org/abs/2506.10943)
  - None of these test **facts that change over time**: all inject a static document.
- Even frozen-weight memory has its own forgetting and collision problems, so text memory is not free. — [arXiv 2610.25858](https://arxiv.org/abs/2610.25858); [arXiv 2608.19013](https://arxiv.org/abs/2608.19013)
- Long-context baselines "remain highly competitive" with dedicated memory systems. — [EvoMemBench, arXiv 2605.18421](https://arxiv.org/pdf/2605.18421) (via search snippet)

### Inferences
- For "who handles support this week", the expert answer is text memory with explicit supersession. It is close to unanimous in the evidence above.
- For weights, the useful jobs are: (a) skills and procedures learned from the day (how to use tools, user's formats), and (b) at most a **distilled copy of the current memory**, made by context distillation from the memory, so the weights never become a second, conflicting source of truth.
- Our "Hermes+sleep 21 vs plain 23" result is what this literature predicts if the LoRA is trained on raw day facts including superseded ones. This is an inference, not shown.

### Gaps
- I found no paper that directly tests nightly parametric consolidation of **changing** facts against a text memory with supersession. This appears to be an open question, and potentially our contribution.

## 4. How an ML researcher would design and judge our experiment

### Takeaway
With 60 questions and one run per arm, we cannot detect anything smaller than about 11 questions (~18 pp). A 10-question swing between two runs of the same system is expected noise (binomial SD of the difference between two independent 60-question runs is about 5.5 questions). The fix is: deterministic or repeated decoding, paired per-question analysis, several independent days (the night is the unit of replication), a pre-registered primary metric on the changed-fact questions, and ablations that isolate each component.

### Cited Findings
- **Paired differences:** compare models on per-question score differences, not on totals. It is "a 'free' reduction in estimator variance". SE_paired = sqrt(SE_A² + SE_B² − 2·SE_A·SE_B·Corr). — [Miller, Anthropic, arXiv 2411.00640](https://arxiv.org/html/2411.00640v1)
- **Resample each question K times** (or score by token probability). Var ratio = (1+2/K)/3, so K=4 halves variance and the limit is −2/3. In the paper's example (n=198), K=1->10 cuts the minimum detectable effect from 13.2% to 7.5%. Do not treat K·N answers as independent. — [same](https://arxiv.org/html/2411.00640v1)
- **Power formula:** n = (z_α/2 + z_β)² · (ω² + σ_A²/K_A + σ_B²/K_B) / δ². Detecting 3 pp needs ~1,000 questions. — [same](https://arxiv.org/html/2411.00640v1)
- **Clustered SEs:** when questions share a source (a passage, or in our case a day/scenario), clustered SEs can be up to 3x the naive ones (DROP 1.34 vs 0.44). — [same](https://arxiv.org/html/2411.00640v1)
- **Small-n caution:** CLT error bars "usually dramatically underestimate uncertainty" below a few hundred datapoints. Use Bayesian or other simple alternatives; a Python library (bayes_evals) is provided. — [Bowyer, Aitchison, Ivanova, ICML 2025 position, arXiv 2503.01747](https://arxiv.org/abs/2503.01747)
- **Order effects:** results depend on the order and content of experience, so evaluate under controlled helpful and interfering histories. — [PATH-Bench](https://arxiv.org/abs/2608.01149)
- **Measure both sides:** improvement *and* retention, forgetting, generalization, and knowledge conflict. — AgentMemoryBench, ICLR 2026, via search snippet ([iclr.cc](https://iclr.cc/virtual/2026/10012519), not reachable from this session); also [arXiv 2610.25858](https://arxiv.org/abs/2610.25858)

**Own power calculation** (McNemar, two-sided α=0.05, power 0.8; p_d = fraction of questions where the two arms disagree. Our p_d is unknown, but the 23 vs 33 rerun implies it is at least 10/60 ≈ 0.17.)

| gain to detect | p_d=0.15 | p_d=0.25 | p_d=0.35 |
|---|---|---|---|
| 3 questions / 60 (5 pp) | 469 q (~8 days) | 783 q (~13 days) | 1,097 q (~18 days) |
| 5 questions / 60 (8.3 pp) | 168 q (~3 days) | 281 q (~5 days) | 394 q (~7 days) |
| 6 questions / 60 (10 pp) | 116 q (~2 days) | 194 q (~3 days) | 273 q (~5 days) |
| 10 questions / 60 (16.7 pp) | 40 q (~1 day) | 69 q (~1 day) | 97 q (~2 days) |

(Computed in this session with the standard McNemar sample-size formula. "Days" assumes 60 independent questions per day. Since questions within a day are clustered, real requirements are higher, so treat these as lower bounds.)

### Inferences
Recommended protocol, as an ML reviewer would ask for it:
1. **Kill decoding noise first.** Use greedy decoding at exam time, or K=3–5 samples per question scored as the mean. Then rerun plain Hermes twice on the same day. If it still swings ~10 questions, the noise is in the harness (tool calls, memory writes during the day), and that must be fixed or seeded before any comparison.
2. **Pair everything.** Same day transcript, same exam, same seeds for every arm. Report per-question McNemar and a paired bootstrap or Bayesian interval. Do not compare totals.
3. **The unit of replication is the night.** Use ≥5 distinct simulated days (different scenarios and change patterns), and ideally 2–3 LoRA training seeds per night. Analyze with day as a cluster, e.g. a mixed-effects logistic model with a question-in-day random effect, or a cluster bootstrap over days.
4. **Pre-register one primary endpoint:** accuracy on **changed-fact questions** ("what is the current value?"). Report stale-answer rate (answered the old value) separately from wrong-other. Secondary endpoints: stable facts, skills, and retention vs base on a general set.
5. **Ablation ladder** (each arm paired, every arm reported, including losers):
   - (a) plain Hermes
   - (b) plus text memory only
   - (c) plus night-time memory rewrite, no weights (sleep-time compute)
   - (d) (c) plus LoRA on Q&A SFT (current method)
   - (e) (c) plus LoRA by context distillation from the corrected memory
   - (f) LoRA trained with superseded facts removed vs kept
   - (g) gate on vs gate off
   - (h) oracle memory (Claude-written correct current-state sheet) as an upper bound, for report cards only per CLAUDE.md
6. **Multi-night test.** One night cannot show consolidation or forgetting. Run 3–5 consecutive days with facts that change across days, and measure backward transfer and forgetting as in PATH-Bench and AgentMemoryBench.
7. **Effect size before p-values.** Decide the smallest gain worth shipping (e.g. +5 changed-fact questions), size the experiment from the table, and say "not detected at this power" rather than "no effect".

### Gaps
- Our true discordance rate p_d and the within-day intra-class correlation are unknown. Two repeated runs of each arm on one day would estimate both and make the power table concrete.

## 5. Which existing benchmarks fit "an agent learns over days"

### Takeaway
No public benchmark matches nightly weight consolidation over simulated days. The closest pieces are LongMemEval's knowledge-update category (changed facts, but small), AgentMemoryBench (has a knowledge-conflict mode and measures forgetting), MemoryAgentBench (incremental multi-turn input; includes conflict resolution per its framing), and Evo-Memory / EvoMemBench (streaming test-time learning). The best plan is to keep our own day simulator as the primary test and add one external benchmark slice as a sanity check.

### Cited Findings
- **LongMemEval** (ICLR 2025): 500 hand-made questions over five abilities, one being **knowledge updates**. Self-reported KU scores vary widely; for example, MutMem reports 67/72 = 93.1%. Critics note that per-category sizes are "prohibitively small" with 500 questions in total. — [arXiv 2410.10813](https://arxiv.org/abs/2410.10813v2); [MutMem 2608.02843](https://arxiv.org/pdf/2608.02843); [ConvoMem critique, via snippet](https://arxiv.org/html/2511.10523v1)
- **MemoryAgentBench** (arXiv 2507.05257) chunks long-context datasets and feeds them incrementally. It evaluates memory agents (MemGPT, MIRIX), long-context agents and RAG agents in one framework. — [arXiv 2507.05257](https://arxiv.org/html/2507.05257v3)
- **Evo-Memory** (Wei et al., Nov 2025; authors include Ed H. Chi): 10 datasets restructured into sequential task streams, with 10+ memory modules unified. It provides the ExpRAG baseline and the ReMem method. — [arXiv 2511.20857](https://arxiv.org/abs/2511.20857)
- **EvoMemBench** (NeurIPS 2026) is organized by within- vs cross-episode scope and knowledge vs execution content. It reports long-context baselines "remain highly competitive". — [arXiv 2605.18421](https://arxiv.org/pdf/2605.18421) (via snippet)
- **AgentMemoryBench** (ICLR 2026) has five modes: improvement, retention, forgetting, generalization, **knowledge conflict**. — [ICLR page](https://iclr.cc/virtual/2026/10012519) (snippet only; site not reachable here)
- **PATH-Bench** (2026) runs probe tasks under helpful and interfering histories and reports forward/backward transfer and forgetting. — [arXiv 2608.01149](https://arxiv.org/abs/2608.01149)
- LoCoMo: not researched in this pass.

### Inferences
- For our changed-facts problem, the most relevant external slices are **LongMemEval-KU** and the **AgentMemoryBench knowledge-conflict mode**. Both test text memory, not weights, so they are useful for checking our memory stage against published numbers.
- Our own simulator is more relevant than any public benchmark. To be credible it needs more days, more changed-fact questions per day (aim for ≥20 per day), and the multi-day protocol above.

### Gaps
- I did not verify the exact composition or the size of the knowledge-conflict split of MemoryAgentBench and AgentMemoryBench.
- I did not check whether any of these benchmarks have been used with a parametric (LoRA) memory arm.
