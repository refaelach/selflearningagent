# Small open LLMs (7–8B) as the memory organizer when facts change

Scope note: researched 2026-12-19. Project rule: no Chinese models (DeepSeek, Qwen, Kimi, GLM, MiniMax) in any role. Results that use them are reported but marked **[NOT USABLE: Chinese model]**.

## 1. How 7–8B models perform as the memory-update/extraction LLM in Mem0, Letta, Zep, LangMem, A-MEM and similar systems

### Takeaway
Untrained 7–8B models are weak memory managers. On LoCoMo with Llama-3.1-8B as the backbone, off-the-shelf Mem0 scores about 30 F1 and A-Mem about 29. The best-documented fix is training the manager (see Q2). Mem0 itself has since dropped LLM-decided UPDATE/DELETE in favor of an ADD-only design.

### Cited Findings
- On a Llama-3.1-8B-Instruct backbone, LoCoMo overall scores (F1 / BLEU-1 / LLM-judge) were: LoCoMo-RAG 11.41 / 8.71 / 13.62; A-Mem 29.20 / 24.40 / 44.76; Mem0 30.41 / 22.22 / 45.68; MemoryOS 35.04 / 27.99 / 48.20. — [Memory-R1, arXiv 2508.19828v5, Table 1](https://arxiv.org/html/2508.19828v5)
- Same table, Qwen-2.5-7B backbone: Mem0 30.61 / 23.55 / 53.30 and A-Mem 26.08 / 21.78 / 40.78 **[NOT USABLE: Chinese model]**. These scores are close to Llama-8B's, so Llama-3.1-8B is not a handicap compared with the Qwen 7B. — [Memory-R1](https://arxiv.org/html/2508.19828v5)
- The Memory-R1 authors report that an untrained manager mistook a second dog adoption for a contradiction. It issued DELETE + ADD and fragmented the memory, where one UPDATE should have merged both dogs. In a second case it treated a fondness for turtles as incompatible with an allergy and deleted related memories. The paper attributes both to the "vanilla" LLM manager and does not give its size. — [Memory-R1, App. A.1](https://arxiv.org/html/2508.19828v5)
- Mem0's April 2026 algorithm uses "Single-pass ADD-only extraction -- one LLM call, no UPDATE/DELETE. Memories accumulate; nothing is overwritten." Current state is handled at retrieval: "time-aware retrieval that ranks the right dated instance for queries about current state." Reported scores went from 71.4 to 92.5 on LoCoMo and from 67.8 to 94.4 on LongMemEval. These are platform numbers, with "proprietary optimizations not available in the open-source SDK." — [mem0 README](https://github.com/mem0ai/mem0)
- A Mem0 GitHub issue confirms that OSS v3 no longer emits UPDATE/DELETE events from add(). — [mem0 issue #4956 (search snippet)](https://github.com/mem0ai/mem0/issues/4956)
- Mem0's own LongMemEval table of extraction models runs from GPT-5 down to Gemma 4 31B, with Llama 4 Maverick at 88.6%. No 8B row was found. The repo notes that both the extraction model and the judge model affect results. — [mem0ai/memory-benchmarks (search snippet)](https://github.com/mem0ai/memory-benchmarks)
- A-MEM's paper ran Llama 3.2 1B/3B locally through Ollama, using LiteLLM to manage structured output. It reports 1.1 s per memory operation on Llama 3.2 1B versus 5.4 s with GPT-4o-mini. The extracted table is garbled, so per-size F1 numbers are unreliable. — [A-MEM, arXiv 2502.12110](https://arxiv.org/pdf/2502.12110)
- Graphiti (Zep's engine) docs say it "works best with LLM services that support Structured Output." They warn that other services "may result in incorrect output schemas and ingestion failures. This is particularly problematic when using smaller models." Contradictions are handled by temporal invalidation of edges (invalid_at), which keeps history. — [Graphiti README / PyPI](https://pypi.org/project/graphiti-core)
- Letta's leaderboard scores memory read, write and update through tool calls. Among open-weights models its page names Llama 3.1 405B as best overall. The ranking is undated and has no 8B data. — [Letta leaderboard benchmarks](https://docs.letta.com/leaderboard/benchmarks)
- MemLoRA ran Mem0's pipeline. With Gemma2-27B doing every stage the composite score was L 38.6 / J 39.1. With Gemma2-2B doing every stage untrained it fell to L 29.1 / J 24.9. Moving only extraction and update to the 27B raised the 2B pipeline to L 34.7 / J 34.8. — [MemLoRA, arXiv 2512.04763](https://arxiv.org/html/2512.04763v1)
- A competitor paper (ProMem) tested Llama3.1-8B and says Mem0's aggressive summarization lost details: it reports Mem0 below plain RAG on "Memory Integrity". Treat this as a competitor claim. — [ProMem, arXiv 2601.04463 (search snippet)](https://arxiv.org/pdf/2601.04463)
- On StateMemBench (tracking state that changes), a 9B backbone drifts to stale values 61–70% of the time whatever the memory layer (long-context, Mem0, BM25 or StateMem). The authors conclude that "for a weak answerer the memory layer barely changes the outcome." The 9B model there is Qwen-3.5-9B **[NOT USABLE: Chinese model]**, but it is the closest size data point on state tracking. — [StateMemBench, arXiv 2608.19652](https://arxiv.org/pdf/2608.19652)

### Inferences
- An off-the-shelf 8B model given Mem0-style prompts to free-form ADD/UPDATE/DELETE should be expected to make destructive mistakes: false contradictions that lead to DELETE.
- Mem0's move to ADD-only plus time-aware retrieval points the same way. Even with frontier models, the vendor chose to stop letting the LLM decide overwrites.
- Model size on the reader/answer side matters too. A small model can misuse a correct memory store (StateMemBench).

### Gaps
- No published Mem0, Zep, LangMem or Letta ablation was found that uses Llama-3.1-8B, Hermes-3-8B, Mistral-7B or Gemma as the extraction/update LLM, with per-operation error rates (false DELETE / false UPDATE).
- No data was found on Hermes 3 8B specifically in a memory role.
- LangMem: no small-model results found.

## 2. Small models trained specifically to manage memory (results by size, base models)

### Takeaway
Training works and needs little data. An RL-trained Llama-3.1-8B manager (Memory-R1) beat all prompt-only systems on LoCoMo, using 152 training QA pairs. Distilled LoRA adapters (MemLoRA) let a 2B Gemma beat a 27B Gemma teacher run untrained. Note: several such systems use Qwen bases.

### Cited Findings
- **Memory-R1** (ACL 2026) has two parts. A Memory Manager picks ADD / UPDATE / DELETE / NOOP. An Answer Agent filters memories before answering. Both are trained with PPO or GRPO, using only 152 training QA pairs from LoCoMo (81 validation, 1307 test). The reward is exact match of a frozen answer agent's output. — [Memory-R1](https://arxiv.org/html/2508.19828v5)
- Base models: Llama-3.1-8B-Instruct (usable) and Qwen-2.5-Instruct 3B/7B/14B **[NOT USABLE: Chinese model]**. — [Memory-R1, App. D](https://arxiv.org/html/2508.19828v5)
- Llama-3.1-8B results (F1 / B1 / J): Memory-SFT 42.81 / 32.98 / 58.76; Memory-R1-PPO 41.05 / 32.91 / 57.54; Memory-R1-GRPO 45.02 / 37.51 / 62.74. Mem0 on the same model scored 30.41 / 22.22 / 45.68. — [Memory-R1, Table 1](https://arxiv.org/html/2508.19828v5)
- Ablation on Llama-3.1-8B: without RL on the Memory Manager, GRPO falls from 45.0 to 37.5 F1. With GPT-4o-mini as the manager the gains are bigger (+19.72 F1 vs. +10.10 with Llama-3.1-8B). The manager's own ability still limits the result. — [Memory-R1, Sec. 4.4](https://arxiv.org/html/2508.19828v5)
- Supervised fine-tuning (Memory-SFT, 42.81 F1) came close to RL (45.02) on Llama-8B. Plain SFT on good traces captures most of the gain. — [Memory-R1, Table 1](https://arxiv.org/html/2508.19828v5)
- Qwen size sweep, overall F1 base → GRPO: 3B 24.18 → 40.45; 7B 29.36 → 41.31; 14B 36.91 → 44.40 **[NOT USABLE: Chinese model]**. The trained 3B beats the untrained 14B. The paper's two tables report different Qwen-7B GRPO numbers (41.31 vs 43.14). — [Memory-R1, Table 3](https://arxiv.org/html/2508.19828v5)
- Caveat: Memory-R1's memory bank was first built by GPT-4o-mini, so the 8B manager edits a bank that a stronger model extracted. — [Memory-R1, Sec. 4.1](https://arxiv.org/html/2508.19828v5)
- **MemLoRA** distills a separate LoRA adapter for each memory operation (extraction, update, generation) from a teacher (Gemma2-27B or GPT-OSS-120B). Students were Gemma2-2B and Qwen2.5-0.5B/1.5B/3B. — [MemLoRA](https://arxiv.org/html/2512.04763v1)
- MemLoRA Gemma2-2B with all experts reached L 44.5 / J 47.2, up from L 29.1 / J 24.9 base. That beats the Gemma2-27B teacher run untrained in the Mem0 pipeline (L 38.6 / J 39.1) and matches GPT-OSS-120B's judge score (J 48.9). Fine-tuning also cut update output from 87.35 to 54.75 tokens, since base small models are verbose. — [MemLoRA](https://arxiv.org/html/2512.04763v1)
- MemLoRA authors found the teacher emits unnecessary NONE operations on old memories. They filtered training data to updates tied to new extractions. Small models also need short prompts because of limited context capacity. — [MemLoRA](https://arxiv.org/html/2512.04763v1)
- **LightMem** splits online memory work across three small models (Controller, Selector, Writer). The Selector does "metadata-constrained prefiltering followed by semantic-consistency based re-ranking." Long-term consolidation runs offline on a large-context model. Reported gain is about +2.5 average F1 on LoCoMo, with 83 ms median retrieval latency. Base models were not confirmed. — [LightMem, arXiv 2604.07798](https://arxiv.org/html/2604.07798v1)

### Inferences
- A Llama-3.1-8B manager fine-tuned (SFT, then optionally GRPO) on a few hundred labeled update decisions is the most evidence-backed small-model route. Memory-R1 is the only published 8B memory-manager result on a usable base model.
- A sleep/dream loop could produce SFT data for the organizer. The project's "no oracle in the loop" rule would need a self-supervised reward rather than gold QA. Memory-R1's reward uses gold answers, so it does not fit the project rule as-is.
- Splitting one operation per adapter or prompt (MemLoRA, LightMem) suits small models better than one big prompt.

### Gaps
- MemAgent, a commonly cited RL memory agent, was not researched in depth. The researcher's understanding is that it is Qwen-based, but this was not verified this session.
- No trained memory manager on Mistral-7B, Gemma-2/3-9B or Phi was found.

## 3. Small models over- (or under-) predicting "contradiction/changed", and what reduces it

### Takeaway
Both errors are documented, and which one you get depends on setup. In memory managers and NLI filters the common error is false contradictions: Memory-R1's examples, and NLI precision of 0.37–0.38 on neutral pairs. But Llama-3.1-8B asked to find conflicts in a whole document set barely flags any (recall 0.01). The levers with evidence are:
- a key-first, same-topic candidate step;
- a pairwise judgment;
- a calibrated contradiction gate (DeBERTa NLI);
- training the manager.

### Cited Findings
**Error direction**
- Llama-3.1-8B judging contradictions across a set of documents: Basic prompt accuracy 0.380, precision 0.812, recall 0.01. Chain-of-thought raised it to accuracy 0.482, precision 0.699, recall 0.301. All models were "highly conservative" (under-flagging) in this many-documents setup. CoT helped Claude and Llama-8B but hurt Llama-70B (−26%). — [Contradiction Detection in RAG Systems, arXiv 2504.00180](https://arxiv.org/html/2504.00180v1)
- In the same study, pair contradictions were the easiest type. Llama-70B Basic got about 0.89 on them, while self-contradictions scored 0.006–0.456. — [arXiv 2504.00180](https://arxiv.org/html/2504.00180v1)
- Memory-manager false contradictions: untrained managers issued DELETE on compatible facts (second dog; turtles vs allergy). — [Memory-R1](https://arxiv.org/html/2508.19828v5)
- StateMemBench includes "anti-trap" scenarios, where a fact appears to change but stays valid. These test "over-eager invalidation." Anti-trap accuracy was high for most methods. StateMem's dependency propagation over-propagated on anti-traps with the 9B backbone (−12.5 pp). — [StateMemBench](https://arxiv.org/pdf/2608.19652)

**NLI cross-encoder as the contradiction gate**
- MELD's merge decision uses three signals: claim-key identity first, then embedding similarity (all-MiniLM-L6-v2), then an NLI gate (cross-encoder/nli-deberta-v3-small). Results were macro-F1 0.845 and a false-merge rate of 0.013, with conflict precision 0.76 and recall 0.96. — [MELD, arXiv 2608.16357](https://arxiv.org/pdf/2608.16357)
- MELD ablation: key only, macro-F1 0.100; key + embedding, 0.315 with false-merge 0.090 ("silently merges high-similarity contradictions"); key + embedding + NLI, 0.845 with false-merge 0.013. "The inference gate, not the embedding, is the contradiction guard." DeBERTa-v3 kept false merges ≤0.013, against 0.026–0.038 with RoBERTa NLI. — [MELD](https://arxiv.org/pdf/2608.16357)
- MELD on naturalistic HotpotQA pairs: the NLI caught 8/8 value-swapped contradictions but over-flagged neutrals (precision 0.381). Gating conflicts only on near-identical pairs dropped conflict recall to 0.23. A low relatedness floor raised it to 0.96. Calibrated thresholds (θ_merge 0.90, σ_lo 0.12) did not transfer to a different encoder (mpnet). — [MELD](https://arxiv.org/pdf/2608.16357)
- An open-source project, Memory Guardian, runs microsoft/deberta-v3-small-mnli locally (about 500 MB) for memory conflict detection, with a default contradiction threshold of 0.8. — [memory-guardian README (search snippet)](https://raw.githubusercontent.com/rishipratap10/memory-guardian/main/README.md)
- An NLI-only contradiction detector on legal text had recall 81.6% but precision 37.3%. A hybrid NLI + LLM reached F1 89.5%. — [LegalWiz, arXiv 2510.03418 (search snippet)](https://arxiv.org/pdf/2510.03418)
- In a conflict-aware RAG paper, NLI false positives concentrated on "not enough info" pairs (flagged 30.7% vs 11.3% for supports). — [arXiv 2611.41367 (search snippet; not fetched)](https://arxiv.org/pdf/2611.41367)
- Evidence-conflict predictions are sensitive to input order, so scoring both orders is a safeguard. — [ECon, arXiv 2410.04068 (search snippet)](https://arxiv.org/pdf/2410.04068)

**Structured output**
- Graphiti warns that small models produce wrong schemas without native structured output. — [Graphiti](https://pypi.org/project/graphiti-core)
- Tested on Llama-3-8B-Instruct and Gemma-2-9B among others: strict format restrictions (JSON mode) can lower reasoning accuracy, and the drop grows with stricter constraints. For classification tasks, JSON constraints sometimes helped. The authors suggest decoupling reasoning from formatting (reason in free text, then convert). — [Let Me Speak Freely?, EMNLP 2024 Industry](https://arxiv.org/pdf/2408.02442)

**Judge calibration**
- Search snippets (papers not fetched) say that:
  - majority voting / self-consistency reduces variance but not systematic bias;
  - few-shot calibration of small judges is judge-specific and can cause anchoring;
  - a regression correction fitted on a small human-labeled set sharply reduced judge error.

  Attribution to specific papers is uncertain. — [arXiv 2510.11822](https://arxiv.org/pdf/2510.11822.pdf), [arXiv 2602.21368](https://arxiv.org/pdf/2602.21368)

### Inferences
- What decides the error direction is the question you ask. Small models under-flag when told to scan many documents for conflicts. They over-act (DELETE) when handed one new fact plus a list of loosely related memories and told to choose an operation. A good design narrows each decision to one new fact vs one same-key candidate.
- Best-supported pipeline for false positives:
  1. Match on an exact entity/attribute key first.
  2. Fall back to embedding similarity with a low relatedness floor.
  3. Gate "contradiction" with a DeBERTa-v3 NLI cross-encoder.
  4. Calibrate its threshold on a small labeled set from your own domain.
  5. Treat flagged conflicts as "supersede, keep history," never hard-delete.
- Asking for the current value ("what is X's city now?") rather than yes/no is plausible, since it turns judging into extraction. But no direct measurement was found.
- Use JSON constraints for the final decision field only. Let the model reason, or quote the evidence, in a free-text field first.

### Gaps
- No study was found that directly measures 7–8B false-positive "changed" rates as the number of candidate memories in context grows.
- No head-to-head of "ask for current value" vs "yes/no contradiction" prompts.
- No measured effect of self-consistency voting on memory-update accuracy for small models.

## 4. Code-enforced "latest wins" ordering + LLM topic matching vs LLM-only rewriting

### Takeaway
There is strong evidence for a deterministic last-write rule once facts are keyed. A frozen, zero-learning "newest statement per (subject, relation) wins" resolver beats published LLM memory agents on MemoryAgentBench conflict resolution. Mem0 and an enterprise system (LongMemOS) both moved overwrite decisions out of the LLM. The hard part left for the LLM is mapping text to the right key. Dependent and derived facts also need extra handling.

### Cited Findings
- Salesforce AI Research (NeurIPS 2026 workshop) ran a frozen zero-learning resolver: parse each fact, keep the greatest position per (subject, relation) key, answer by lookup or composition. It scored 80.25% on MemoryAgentBench's Conflict Resolution split (74.5% held-out). Single-hop was 88–100% at every length. At 262K tokens it scored 88 single-hop / 36 multi-hop, above every main-table system in the benchmark's v1 (at most 60 / 7). The camera-ready's GPT-5-mini scored 78 / 28. — [Pakhomov & Nijkamp, arXiv 2610.09193](https://arxiv.org/pdf/2610.09193)
- Same paper: Gemini 2.5 Pro reading the whole list scored 75.0% (SH 90.0%, MH 60.0%), and a BM25 retrieval agent scored 35.6%. Most remaining failures are items whose gold answer the last-write graph can't reach, i.e., benchmark ambiguity. — [arXiv 2610.09193](https://arxiv.org/pdf/2610.09193)
- The authors caution that this holds "true of this split, not of conflict resolution in general, for which last-write-defeating probes exist" (StateMemBench). — [arXiv 2610.09193](https://arxiv.org/pdf/2610.09193)
- StateMem gets its gains from explicit state units plus supersession: 0.174 → 0.298, then 0.363 with recompute guidance. Unit extraction alone recovers little. As a single-call wrapper over six memory backends it lifted current-state accuracy by +32 to +67 points, with +15 to +32 attributed to structure rather than extra context. (Backbones: DeepSeek-V4-Flash and Qwen-3.5-9B **[NOT USABLE: Chinese models]**; the method itself is model-agnostic.) — [StateMemBench](https://arxiv.org/pdf/2608.19652)
- StateMemBench failure types that plain last-write misses: "sequence" errors (a derived value is not recomputed after an input changes) and "salience" errors (a more-mentioned but superseded value wins). — [StateMemBench](https://arxiv.org/pdf/2608.19652)
- Mem0 (April 2026) is ADD-only: nothing is overwritten, and time-aware retrieval ranks the right dated instance. — [mem0 README](https://github.com/mem0ai/mem0)
- LongMemOS uses an append-only store with monotonic sequence numbers, no LLM on the write path, explicit supersedes version chains (Active vs Superseded), and optional async consolidation off the critical path. It self-reports 95.40% on LongMemEval-S and 91.00% / 10.00% on MemoryAgentBench conflict resolution single-hop / multi-hop. This is a vendor self-report from one company. — [LongMemOS, arXiv 2612.04831](https://arxiv.org/pdf/2612.04831)
- Graphiti/Zep also keeps old facts and marks them invalid (invalid_at) rather than deleting. — [Graphiti](https://pypi.org/project/graphiti-core)

### Inferences
- Recommended split for a small model:
  - **LLM job:** extract (entity, attribute, value, timestamp) and decide which existing key a new fact maps to. That is topic matching, a classification task small models handle better.
  - **Code job:** order by timestamp/sequence, apply latest-wins per key, keep superseded history, never hard-delete.
- An LLM pass is still needed for derived values (recompute) and for "anti-traps." Additive facts (a second dog) must become a new key or a list value, not an overwrite. This is where few-shot examples help most.

### Gaps
- No controlled comparison was found of a 7–8B model doing LLM-only rewriting vs the same 8B doing key-matching plus code latest-wins on the same data.

## 5. Recommended prompt patterns for small models in memory consolidation

### Takeaway
Evidence favors short, single-purpose prompts over one long "smart memory manager" prompt. Good practices:
- one operation per call or adapter;
- show the model only the same-key or same-topic candidates;
- constrain the output schema;
- examples that include "no change" and additive (not contradictory) cases.

Most of this is supported indirectly. No source benchmarks prompt variants for 8B memory managers head-to-head.

### Cited Findings
- MemLoRA keeps prompts short for small models because of limited context capacity, and uses separate experts per operation (extraction / update / generation). — [MemLoRA](https://arxiv.org/html/2512.04763v1)
- Mem0's update prompt format asks for JSON with id, text, event (ADD/UPDATE/DELETE/NONE) and old_memory for each retrieved memory. — [MemLoRA's description of Mem0](https://arxiv.org/html/2512.04763v1)
- LightMem's Selector filters by metadata first, then re-ranks for semantic consistency before the writer sees candidates. — [LightMem](https://arxiv.org/html/2604.07798v1)
- Native structured output is strongly advised for small models (Graphiti). Reason in free text before a constrained field to avoid losing reasoning quality (Let Me Speak Freely). — [Graphiti](https://pypi.org/project/graphiti-core); [arXiv 2408.02442](https://arxiv.org/pdf/2408.02442)
- CoT raised Llama-3.1-8B's contradiction recall from 0.01 to 0.301 in the multi-document setting. — [arXiv 2504.00180](https://arxiv.org/html/2504.00180v1)
- MELD's "same-enough" decision order is exact claim-key identity, then embedding similarity, then NLI non-contradiction and context check. It "never silently resolves a detected contradiction." — [MELD](https://arxiv.org/pdf/2608.16357)

### Inferences
Suggested prompt for an 8B organizer (synthesis, not measured):
1. Give it one new fact and at most 1–5 same-key candidates retrieved by code.
2. Ask: "Which candidate (if any) is about the same thing?" and "What is the current value?"
3. Output a fixed enum: SAME_KEY_NEW_VALUE / ADDITIONAL_VALUE / UNRELATED / DUPLICATE. Code then applies latest-wins.
4. Include few-shot examples of additive facts (second pet) and compatible facts (likes turtles + allergy). These are the documented false-contradiction cases.

### Gaps
- No published A/B of prompt patterns (pairwise vs list, enum vs free JSON, current-value vs yes/no) for 7–8B memory managers was found.
