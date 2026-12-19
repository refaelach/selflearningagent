# Updating a CHANGED fact inside model weights (LoRA / fine-tuning / editing / sleep-style consolidation)

Scope: how to make an 8B model (Hermes 3 8B, Llama-3.1) answer the new value ("Shira handles customer service") instead of the old one ("Danny") after nightly LoRA consolidation. Items marked **[not re-verified]** come from prior knowledge of the paper and were not opened in this session.

## 1. Evidence on fine-tuning for NEW vs UPDATED knowledge (override numbers)

### Takeaway
Plain fine-tuning (and plain LoRA) on a single new statement is a weak way to override a fact the model already holds: reported override scores are often 5–25% on held-out phrasings. It works when the training data is **many varied restatements/QA pairs** (LoRA then reaches about 97–99% on time-sensitive updates), or when the method **explicitly pushes down the old answer** (unlearn-then-learn, F-Learning, or DPO with the outdated value as the rejected answer).

### Cited Findings
- **Plain LoRA continued pretraining on the updated documents barely overrides old facts.** LoRA rank 32, 1–3 epochs, harmonic mean of efficacy and paraphrase success: GPT-J 8–12%, Llama-2-Chat 17–23%, Mistral-Instruct 8–25%, OLMo 10–15%. No model goes above 25%, and more epochs do not help. The authors conclude that "finetuning is insufficient to override pretraining-time knowledge". The same facts given in context (IKE) score 92–96%, and RAG with the gold documents scores 88–99%. — [LLMs as Repositories of Factual Knowledge, arXiv 2501.12774](https://arxiv.org/html/2501.12774)
- **With update-style instruction data, LoRA does override, and stays local.** On ChronoEdit (about 15k real time-sensitive changes; 1,388 modification examples, old object → new object), LLaMA-7B scores Reliability/Generalization/Locality of: LoRA on MLP 98.78 / 96.97 / 55.69; LoRA on attention+MLP 98.99 / 97.33 / 54.11; LoRA on attention only 43.73 / 45.03 / 46.51; full fine-tune 98.99 / 98.85 / 45.31; MEMIT 84.65 / 71.75; ROME 62.25 / 38.76. Rank 32 was best. On multi-hop questions after edits (MQuAKE-T): freeze-tuning 72.5, full fine-tune 71.0, LoRA 62.6, MEMIT 39.3. Each training example's input contains the **old value** and its output is the new value. The paper does not report whether the old answer persists, only locality. — [Time Sensitive Knowledge Editing through Efficient Finetuning, arXiv 2406.04496](https://arxiv.org/html/2406.04496)
- **Naive LoRA can cause "disruption without replacement"**: the old fact is forgotten but the new one is not learned. On Phi-3-mini with one conflicting fact (PyTorch developer, Meta → Google), vanilla LoRA gave 0% new-fact accuracy and 100% old-fact forgetting, with control facts falling to about 20%. Two-stage IA3 (first train "I am not sure…" and merge, then train the new answer) gave 98.5% new-fact accuracy, a 96% forget rate and 72% control accuracy. **Weak evidence**: one fact, one model, the test reuses the 20 training paraphrases, no seeds, not peer reviewed. — [Unlearn-then-Learn with IA3, arXiv 2508.07075](https://arxiv.org/html/2508.07075)
- **F-Learning ("forgetting before learning")**, ACL 2024: fine-tune on the OLD knowledge, subtract that parameter delta from the base, then fine-tune on the new knowledge. It beats direct fine-tuning on zsRE and COUNTERFACT (LLaMA2-7B, LLaMA-7B, BLOOM-7B), for both full fine-tuning and LoRA. Subtracting a LoRA delta works about as well as subtracting a full fine-tuning delta, and sometimes better. Side effect on LLaMA2-7B: GSM8K went from 2.35 to 1.44. A secondary site reports a hybrid (forget with LoRA, learn with full fine-tuning) as +9.20 Reliability and +6.11 Generality on COUNTERFACT; that figure was not verified in the paper. — [Ni et al., ACL 2024](https://aclanthology.org/2024.acl-long.310); [arXiv 2311.08011](https://arxiv.org/pdf/2311.08011); [secondary summary](https://www.allpcb.com/ar-SA/allelectrohub/f-learning-forget-then-learn-for-llm-knowledge-updates)
- **RAG beats unsupervised fine-tuning** for both known and new knowledge. On new current-events facts, plain fine-tuning even hurt Llama 2. Accuracy rose steadily with the number of paraphrases: "the knowledge must be repeated in numerous ways". — [Ovadia et al., EMNLP 2024, arXiv 2312.05934](https://arxiv.org/html/2312.05934v3)
- **Unknown facts are learned more slowly than known ones**, and once they are learned, hallucination rises roughly linearly (Gekhman et al., EMNLP 2024). Early stopping is the mitigation the paper proposes. — [arXiv 2405.05904](https://arxiv.org/abs/2405.05904)
- **Fine-tuning new facts quickly corrupts existing parametric memories; replay only partly helps** (Google DeepMind/ETH, COLM 2025, synthetic biographies). Hallucinations appear at the same time as knowledge is acquired. — [Zucchet et al., arXiv 2503.21676](https://arxiv.org/abs/2503.21676); [authors' poster](https://nicolaszucchet.github.io/assets/pdf/poster_how_do_language_models_learn_facts.pdf)
- **Learning one new fact can "prime" unrelated contexts** (it bleeds into them). The size of this effect can be predicted before training from the base model's token probability of the key word: a low-probability (surprising) keyword means more bleed. Two mitigations cut priming by 50–95% while keeping the new learning: "stepping-stone" text augmentation and "ignore-k" update pruning (Google DeepMind, ICLR 2025; tested on PaLM-2, Gemma and Llama). — [Sun et al., arXiv 2504.09522](https://arxiv.org/abs/2504.09522)
- **Contradicting known facts degrades recall.** Fine-tuning on poorly encoded facts harms downstream factuality, and fine-tuning on well-known facts does better. — [Holistic factual recall eval, arXiv 2404.16164](https://arxiv.org/pdf/2404.16164); [Understanding Finetuning for Factual Knowledge Extraction, arXiv 2406.14785](https://arxiv.org/pdf/2406.14785)
- **SYNAPSE (NeurIPS 2026)** inserts new event facts into Llama-3.1-8B, OLMo-3 and Gemma-3 in two stages: (a) mid-training on about 1,000-word synthetic news articles, then (b) DPO whose rejected answers include the **outdated object o_old**, abstentions and hallucinations. Results with 542 facts:
  - LoRA and single-layer fine-tuning baselines: 12.02% accuracy.
  - Graph-retrieval editors: 17.09%.
  - In-context ICE/IKE: 63.32% (Llama-3.1).
  - SYNAPSE: 73.67% (Llama-3.1), 64.92% (OLMo-3), 79.07% (Gemma-3).

  Loss-level analysis: the SFT baseline barely acquired the new facts (Δloss +0.09, 26.2% improved) and damaged 94.7% of known old facts (+0.81). SYNAPSE acquired them (−1.46, 93.8% improved) and damaged fewer (+0.47, 68.9%). The authors credit the contrastive DPO signal plus mixing in general preference data. Final alignment mix: 30% edit data, 20% unknown/abstention data, 50% general data. — [Parallel Universes / SYNAPSE, arXiv 2609.00184](https://arxiv.org/pdf/2609.00184)
- **Standard knowledge editors overwrite history.** MEMIT inserting "Biden is president" erases "Trump was the former president". The AToKe benchmark tests historical and current facts after an edit. METO edits the history and the new fact together and substantially improves historical recall without losing the new fact. — [History Matters, arXiv 2312.05497](https://arxiv.org/abs/2312.05497)
- **Self-edits (SEAL, NeurIPS 2025).** The model writes its own training data, which is then trained in with LoRA, with RL over downstream QA. No-context SQuAD accuracy went from 33.5% to 47.0%. Under sequential edits, earlier knowledge degrades; the authors list catastrophic forgetting as unsolved. — [Zweiger et al., arXiv 2506.10943](https://arxiv.org/html/2506.10943v2)
- **Active Reading (Meta, ICLR 2026).** The model self-generates varied study strategies and synthetic data for a document. Result: 66% on a Wikipedia-grounded SimpleQA subset, vs 15.92% for vanilla fine-tuning (+313% relative). FinanceBench: 26%, +160% relative. — [Lin et al., arXiv 2508.09494](https://arxiv.org/abs/2508.09494); numbers via [liner summary](https://liner.com/review/learning-facts-at-scale-with-active-reading) (not checked against the paper's tables)
- **Edits can be erased by later fine-tuning.** LoRA fine-tuning after a MEMIT edit reduced edit performance by 9.73 points on Llama-2. — [Can Fine-Tuning Erase Your Edits?, arXiv 2511.05852](https://arxiv.org/html/2511.05852v3)
- **Continual knowledge learning (CKL)** names three goals: keep time-invariant facts, update outdated ones, acquire new ones (Jang et al. 2022; TemporalWiki builds on it). — framing cited in [arXiv 2609.23916](https://arxiv.org/pdf/2609.23916) and [arXiv 2406.04496](https://arxiv.org/html/2406.04496)

### Inferences
- "Danny → Shira" is the hard case (a counterfactual against a confident memory), not the easy case (filling an empty slot). The literature consistently finds that one statement plus SFT leaves the old answer, or produces neither answer.
- The approaches that work all add at least one of two things: (a) **diversity**: many paraphrases and QA phrasings, ideally self-generated (Active Reading, SEAL, SYNAPSE); or (b) an **explicit negative signal on the old value**: DPO rejected = old value, unlearn-then-learn, or F-Learning subtraction.
- Our nightly gate (held-out self-quiz + retention vs base) should include a **"does it still say Danny?" probe** for every changed fact. Accuracy on "who handles CS?" alone misses the "neither" failure (disruption without replacement).

### Gaps
- No paper found tests an agent's *own* day-to-day changed facts in LoRA (everything uses benchmarks: zsRE, COUNTERFACT, ChronoEdit, fictional events).
- No head-to-head comparison found for an 8B Llama-3.1 + LoRA + SFT vs DPO-on-old-value under identical data. SYNAPSE is the closest, but its facts are inserted new events, not changes to the model's own prior memory.
- EntiGraph (synthetic continued pretraining, Yang et al. 2024, arXiv 2409.07431) QuALITY numbers not retrieved **[not re-verified]**.

## 2. Does naming the old value ("was A, now B") help or hurt vs only the new value?

### Takeaway
No direct ablation was found. The indirect evidence leans toward **including the old value, but as a negative or historical signal**: as the rejected side of a preference pair, or as a clearly time-stamped history line. It should not be one of many plain positive statements that repeat "Danny … customer service".

### Cited Findings
- SYNAPSE's best-performing recipe explicitly uses the "superseded fact from a similar but older, now-outdated event" as the **rejected** answer in DPO pairs, and it beats SFT on the same synthetic data in both acquisition and retention. — [arXiv 2609.00184](https://arxiv.org/pdf/2609.00184) (Appendix prompt and Table 9)
- ChronoEdit-style LoRA training puts the old value in the input and the new value in the output ("update instruction + old value → new value") and gets about 99% reliability and 97% generalization. Its effect relative to new-value-only inputs was **not ablated**. — [arXiv 2406.04496](https://arxiv.org/html/2406.04496)
- History-preserving editing (METO) trains the historical fact and the new fact jointly and improves historical recall while keeping the new fact. This supports a "was A (until date), now B" format when the agent should still be able to answer "who handled CS before?". — [arXiv 2312.05497](https://arxiv.org/abs/2312.05497)
- In O'Neill et al., the "varied examples" set (24 per fact) included a **"contrast with the common belief it disputes"** item among rewordings, Q&A and scenarios. Varied sets beat plain repetition by a wide margin: 46% vs 1% retention after 20 sequential writes. The contrast item was not ablated on its own. — [Can a LM Continually Learn Facts in its Weights?, arXiv 2607.11020](https://arxiv.org/html/2607.11020v3)
- Unlearn-then-learn (an explicit "don't know" target for the old question before the new target) beat direct LoRA in one weak study. — [arXiv 2508.07075](https://arxiv.org/html/2508.07075)
- O'Neill et al.: in 68.8% of wrong answers the model produced a *different trained fact* (interference). Repeated-statement facts that failed still kept about 69% of their log-prob gain, so the knowledge was present but not reached. — [arXiv 2607.11020](https://arxiv.org/html/2607.11020v3)

### Inferences
- Risk of a plain "Danny handled CS, now Shira does" SFT line: it keeps co-training "Danny" with "customer service", which may sustain the old association. This risk is not tested in any paper found; it follows from the interference result above and from the priming work ([arXiv 2504.09522](https://arxiv.org/abs/2504.09522)).
- Suggested format (inference):
  - The **positive** side should be new-value-only, many phrasings.
  - Use **one** time-stamped history line ("Until Dec 3, Danny handled CS; since Dec 3, Shira does").
  - Where training supports it, add a **preference pair** with "Danny" as the rejected answer to "Who handles CS now?".

### Gaps
- No controlled study found comparing (a) new-value-only, (b) "changed from A to B", and (c) contrastive/negative formats on override rate and old-value residue. This would be a cheap, valuable internal experiment.

## 3. How many paraphrases/repetitions; LoRA rank; LoRA vs full fine-tune

### Takeaway
Repetition of one sentence is nearly useless. **Diverse** restatements (tens per fact) are what make facts stick and survive later writes. LoRA can match full fine-tuning for knowledge **if rank is high enough and it targets the MLP layers**, but it generally learns less and forgets less.

### Cited Findings
- **Llama-3.1-8B-Instruct, LoRA rank 1 on the MLP, 10 epochs, lr 1e-3**, trained on 1–3,000 unknown DBpedia QA facts with 0, 1 or 10 paraphrases (or "HighlyKnown" facts) per fact:
  - Paraphrases speed convergence and raise the maximum number of facts learned.
  - Mixing in known facts best maximizes positive shifts and minimizes negative ones.
  - Every regime still lost more known facts than it gained.
  - MMLU dropped significantly with 10 extra samples.
  - Training skewed toward certain entities makes the model regress to a few over-represented answers.

  — [Pletenev et al., How Much Knowledge Can You Pack into a LoRA Adapter, arXiv 2502.14502](https://arxiv.org/pdf/2502.14502)
- **24 varied examples per fact vs repeated statements**, Qwen3-4B/8B, LoRA rank 16 on attention+MLP:
  - Strict retention after 20 sequential writes: 46% vs 1%, replicated as 36.8% vs 2.9%.
  - The format of the *later* writes mattered most (+37.6 points), more than the format of the original fact (−2.4, not significant).
  - SFT (46%) beat on-policy reverse-KL distillation (31%), forward-KL (27%) and off-policy distillation (13%).
  - O-LoRA did not clearly help (44.4–46.7%).
  - Cost: fresh-fact application fell from 83.3% to 73.9%, and a benchmark mix fell from 81.0% to 62.3% after 20 writes.

  These are non-allowed (Qwen) models used as *research subjects* only; the finding is about data format. — [arXiv 2607.11020](https://arxiv.org/html/2607.11020v3)
- Ovadia et al.: accuracy increases monotonically with the number of paraphrases for all models tested. — [arXiv 2312.05934](https://arxiv.org/html/2312.05934v3)
- **LoRA learns less and forgets less** (TMLR 2024 / ICLR 2025). In continued pretraining the gap to full fine-tuning is not closed even at high rank. Full fine-tuning learns perturbations of 10–100× higher rank. Forgetting is controlled by rank, and rank 256 can forget almost as much as full fine-tuning. — [Biderman et al., arXiv 2405.09673](https://arxiv.org/html/2405.09673v2); caveat in [LoRA vs Full Fine-tuning: An Illusion of Equivalence, arXiv 2410.21228](https://arxiv.org/pdf/2410.21228)
- **Rank ≥128 matches full CPT** for time-incremental knowledge acquisition on Llama-3.2-3B and Gemma-3-1B, with almost no capability cost (13-task macro-average within 0.01 of base). The knowledge-acquisition learning-rate optimum is about 10× away from the capability optimum. — [Time-Incremental CPT, arXiv 2609.23916](https://arxiv.org/pdf/2609.23916)
- **Target the MLP layers**: LoRA on attention only reached 43.7% reliability, vs about 99% for MLP or attention+MLP (rank 32, LLaMA-7B). — [arXiv 2406.04496](https://arxiv.org/html/2406.04496)
- Knowledge stored as an isolated sentence lacks "inner structure". Augmentation (paraphrases, related known facts) stores it more robustly and less disruptively (citing Allen-Zhu & Li, Physics of LMs). — [arXiv 2502.14502](https://arxiv.org/pdf/2502.14502)
- SYNAPSE: with 10% attention dropout, Llama-3.1-8B-Instruct SFT reached 70.54% total accuracy, much higher than other dropout settings. — [arXiv 2609.00184](https://arxiv.org/pdf/2609.00184)

### Inferences
- For one changed fact per night, a reasonable starting budget is **about 20–30 diverse items** (QA in several phrasings, a scenario, an application question, one history/contrast line). Include known-fact replay, and apply LoRA to the MLP (plus attention) layers. Rank 16–32 is usually enough for a handful of facts. Rank ≥128 is only supported for much larger corpora.
- The large drops in general ability in O'Neill and Pletenev argue for keeping our retention-vs-base gate strict, and for mixing general and known data into every night.

### Gaps
- No found paper gives a clean "N paraphrases → X% override" curve for an 8B Llama with LoRA on *conflicting* facts. The 24-example and 10-paraphrase figures concern new or counterfactual facts.

## 4. Sleep / consolidation-inspired LLM work and conflicting memories

### Takeaway
The sleep literature supports a two-stage design: fast episodic storage, then slow consolidation with replay and self-generated rehearsal. None of the papers found addresses **which of two conflicting memories wins**. Conflict resolution has to be designed explicitly, for example with timestamps, latest-wins, and negatives on the superseded value.

### Cited Findings
- **"Language Models Need Sleep"** (Behrouz, Hashemi, Javanmard, Mirrokni, Google; arXiv 2606.03979, June 2026). Two stages:
  - (1) Consolidation via "Knowledge Seeding": generalized distillation that combines on-policy distillation with RL-based imitation, moving memories into larger capacity.
  - (2) "Dreaming": the model uses RL to generate its own curriculum to rehearse new knowledge.

  The abstract claims gains on continual learning and knowledge incorporation. It does not discuss conflicting or updated facts or LoRA, and reports no numbers. The full paper was not read. — [arXiv 2606.03979](https://arxiv.org/abs/2606.03979)
- "Discovery by Dreaming" (arXiv 2607.16256) builds a LoRA pipeline on synthetic consolidation data (replay, LLM-generated counterfactuals, adversarial edge cases) and frames it as sleep. Only the abstract/snippet was seen. — [arXiv 2607.16256](https://arxiv.org/html/2607.16256v1)
- Replay partly protects existing facts during fine-tuning of new ones. — [Zucchet et al. poster](https://nicolaszucchet.github.io/assets/pdf/poster_how_do_language_models_learn_facts.pdf)
- Complementary learning systems / wake–sleep consolidation for continual learning (not LLM-specific). — [Semi-parametric Memory Consolidation, arXiv 2504.14727](https://arxiv.org/html/2504.14727); [Wake-Sleep Consolidated Learning, arXiv 2401.08623](https://arxiv.org/pdf/2401.08623)
- Surprise-prioritized replay for continual LLM learning (method not confirmed). — [SuRe, arXiv 2511.22367](https://arxiv.org/pdf/2511.22367)
- Sleep-time compute (Lin et al., Letta, 2025) precomputes inferences over context offline. It is about context, not weights **[not re-verified]**. — [arXiv 2504.13171](https://arxiv.org/abs/2504.13171)
- DeepMind: augmenting fine-tuning data with the model's own in-context inferences improves generalization of fine-tuned knowledge (e.g. reversals) (Lampinen et al. 2025) **[not re-verified]**. — [arXiv 2505.00661](https://arxiv.org/abs/2505.00661)

### Inferences
- Our "dreams" and self-quiz map onto Behrouz et al.'s "dreaming" and onto Active Reading / SEAL self-generated data. That part of the design is aligned with the field.
- What the field does not provide is conflict handling. Our advantage is that Hermes trajectories already carry **ground-truth change events** (memory-tool patch/remove with timestamps). These can define "old vs new" deterministically, without an 8B judge, which removes the false-positive problem we saw with small-model organizers.

### Gaps
- No paper found on how sleep/replay consolidation resolves two contradictory episodic memories in an LLM. The full text of 2606.03979 (numbers, any conflict experiments) was not accessed.

## 5. Practical design: final state only, or change events too?

### Takeaway
The evidence favors training mainly on the **final state** (positive, diverse), plus a **small, explicit change signal** that uses the old value only as history or as a negative. Do **not** replay old-state memories from earlier days.

### Cited Findings
- **Replay of stale data re-teaches the old value.** Nothing tests this directly, but replay is the standard retention tool ([Zucchet et al.](https://arxiv.org/abs/2503.21676); [arXiv 2609.23916](https://arxiv.org/pdf/2609.23916)), so replaying day-1 "Danny" items would counteract the update.
- In sequential writes, *later* writes interfere with *earlier* facts. Wrong answers are mostly other trained facts (68.8%). Varied later writes cut this interference sharply. — [arXiv 2607.11020](https://arxiv.org/html/2607.11020v3)
- Outdated-value negatives (DPO) gave the best acquisition plus retention among the methods tested. — [arXiv 2609.00184](https://arxiv.org/pdf/2609.00184)
- Joint history+new editing keeps both "who was" and "who is" answerable. — [arXiv 2312.05497](https://arxiv.org/abs/2312.05497)
- The old answer may persist even after the new one is learned, and editors and fine-tuning interact badly. — [arXiv 2511.05852](https://arxiv.org/html/2511.05852v3); [arXiv 2501.12774](https://arxiv.org/html/2501.12774)

### Inferences (proposed nightly recipe, not tested)
1. **Detect changes from trajectories, not from an LLM judge.** A Hermes memory `patch`/`remove` event with a timestamp marks the old entry as superseded. Build the fact table as latest-wins.
2. **Purge**: remove every replay, quiz and dream item that asserts the old value (Danny → CS) from tonight's mix and all future mixes.
3. **Positive set (final state only)**: about 20–30 diverse items for "Shira handles CS": several QA phrasings, an application question ("a customer complains, who do I route to?"), and a short scenario. Use self-generation (dreams/self-quiz), as in Active Reading / SEAL.
4. **One history line** with a date ("Danny handled CS until Dec 3; he left; Shira handles it since"), so "who used to…" still works.
5. **Negative signal on the old value**: either a DPO/ORPO pair (prompt "Who handles CS now?", chosen Shira, rejected Danny), as in SYNAPSE, or a F-Learning-style subtraction if DPO is too heavy. This is a training-pipeline change and needs testing.
6. **Gate additions**: per changed fact, measure (a) new-value rate on held-out phrasings, (b) **old-value residue rate**, (c) "neither" rate. Keep the retention-vs-base check, because the general-ability drops in the papers above are large.
7. **Fallback that the literature strongly supports**: keep the latest value in the in-context memory (Hermes memory / retrieval) regardless of weights. In-context and RAG override rates are 88–99%, vs 5–25% for plain fine-tuning ([arXiv 2501.12774](https://arxiv.org/html/2501.12774)). Weights are consolidation; context is the source of truth for recent changes.

### Gaps
- None of steps 3–6 has been validated on Hermes 3 8B. A small internal A/B is needed (final-state-only vs plus history line vs plus DPO negative), measuring old-value residue. Not run.
