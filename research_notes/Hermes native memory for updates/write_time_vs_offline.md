# Write-time vs offline (overnight) handling of changed facts in LLM agent memory (2025–2026 evidence)

Scope note: this builds on `research_notes/Agent memory for changing facts/`. Those notes already hold Mem0, Letta sleep-time, LangMem, Zep/Graphiti, A-MEM, LongMemEval basics, StaleBench, Merge Without Measure, MoM, MELD, Memory-R1, MemoryAgentBench FactConsolidation and the Salesforce resolver. They are referenced here only where needed and not repeated. Everything below is new material.

Flags used: **[VENDOR]** = authors benchmark their own system or product. **[CN-MODEL]** = the paper used a Chinese model in experiments (cited for evidence only, not as a component to adopt). Hosts gorilla.cs.berkeley.edu and huggingface.co were blocked in this session, so the BFCL memory blog and the Hugging Face paper pages were not read.

## 1. Is there direct evidence comparing write-time (online) updates with deferred/offline consolidation for knowledge-update accuracy?

### Takeaway
Still no clean head-to-head study that holds model and data fixed and varies only "resolve at write time" vs "resolve offline". The closest evidence points the same way: offline passes save cost but do not raise accuracy, and sometimes lower it. Two factors matter more than timing. First, whether the resolver sees the source conversation and the old entry together. Second, whether the live memory is a small, self-maintained, bounded notes file. A bounded notes file loses knowledge-update accuracy even for frontier models, and a bigger budget does not fix it.

### Cited Findings
- **LightMem (ICLR 2026), online "soft update" vs offline parallel "OP-update" (its sleep-time phase), LongMemEval-S overall accuracy, Table 2 [VENDOR][CN-MODEL: Qwen3-30B, GLM-4.6]:**
  - GPT-4o-mini: 64.29 → 64.69 (+0.40); 67.78 → 65.39 (−2.39); 68.64 → 67.07 (−1.57).
  - Qwen3-30B: 61.95 → 62.34 (+0.39); 70.20 → 65.14 (−5.06); 68.69 → 67.34 (−1.35).
  - So the offline update was never clearly better, and in 4 of 6 configurations it was worse.
  - The paper has no dedicated ablation and gives no KU breakdown for the OP-update rows. It defends soft updates only with one case study: an LLM "might incorrectly interpret them as a conflict and delete the older memory entry." — [LightMem, arXiv 2510.18866v4](https://arxiv.org/html/2510.18866v4)
- **LightMem per-category KU (n=78), Table 7, GPT-4o-mini / Qwen3-30B:**
  - LightMem 83.12 / 66.67; Full Text 76.92 / 76.92; Mem0 70.12 / 28.57; A-MEM 64.11 / 76.93; LangMem 66.67 / 67.95; MemoryOS 48.72 / 61.54.
  - Temporal: LightMem 67.18 / 54.20; Full Text 31.58 / 33.08.
  - With the Qwen backbone, LightMem trails full text on KU. — [LightMem](https://arxiv.org/html/2510.18866v4)
- **Cost of LightMem's offline step:** with GPT-4o-mini (r=0.7, th=512), online is 28.25k tokens, 18.43 calls and 283.76 s. OP-update adds 83.44k tokens, 125.47 calls and 496.03 s. Mem0 on the same setup costs 1,152.62k tokens and 811.57 calls. — [LightMem](https://arxiv.org/html/2510.18866v4)
- **"Long-Term Agent Memory through Complementary Curation and Consolidation" (Oct 2026) [VENDOR]:**
  - Curation runs once per finished session (not per turn) into episodic entries plus (entity, relation, object, time, context) tuples. A separate offline consolidation clusters memories with HDBSCAN, and an LLM MERGEs or DELETEs entries that are "outdated, conflicting, or superseded."
  - Adding the offline consolidation **lowered** LoCoMo LLM score: 0.835 → 0.823 (gpt-4o-mini) and 0.902 → 0.892 (gpt-4.1-mini). It saved storage (16.3% compression at min_cluster_size=10). — [arXiv 2610.39790](https://arxiv.org/html/2610.39790v1)
- **Same paper, LongMemEval-S with gpt-4.1-mini:** KU 0.902 vs full context 0.769 vs Nemori 0.795. Temporal 0.858 vs 0.602 vs 0.722. Average 0.855. A Qwen3-8B backbone scored 0.762 overall on LoCoMo [CN-MODEL]. — [arXiv 2610.39790](https://arxiv.org/html/2610.39790v1)
- **All-Mem (Mar 2026):** minimal online writes per turn, plus a periodic offline Split/Merge/Update pass that archives rather than deletes.
  - Online 2.38 s/turn. Offline 12.79 s per event (about 59.9 turns per event), which is 0.21 s/turn amortized, about 9% of online cost.
  - No run disables offline consolidation. Removing Merge drops LoCoMo 4o-J from 54.63 to 52.08.
  - All archived units stayed reachable (0% unreachable). No KU breakdown in the part read. GPT-4o-mini backbone. — [All-Mem, arXiv 2603.19595](https://arxiv.org/html/2603.19595v1)
- **Supersede (Jun 2026). The closest analogue to Hermes's MEMORY.md:**
  - Setup: the agent rewrites a bounded notes field (B = 300 chars) after each session. Raw sessions are never re-fed. The answer must come from the notes alone.
  - LongMemEval KU oracle split (n=78), full context vs bounded memory: gpt-4.1-mini 82% → 63% (p = 0.0035); gpt-4.1 91% → 64%; gpt-5.4 92% → 77% (p = 0.0033).
  - With a longer history (about 2 → 48 sessions, gpt-4.1-mini, n=25), accuracy falls 68% → 28%.
  - Giving 24× more memory (about 7,150 chars) leaves it at 28%. The larger memory changed answers but "helped and hurt in equal measure." — [Supersede, arXiv 2606.27472](https://arxiv.org/pdf/2606.27472)
- **Supersede on synthetic updates:** templated "X now Y" updates are saturated, with frontier models at 100% in full context via "a last-mention scan." The failure only shows on real, paraphrased updates. — [Supersede](https://arxiv.org/pdf/2606.27472)
- **Supersede on production systems:** it cites OpenAI's self-reported 75.1% success on its own time-sensitive "updating outdated context" evaluation (up from 9.4% in 2024). It also notes that Gemini docs say profile updates can lag by days. Second-hand claim; primary not checked. — [Supersede](https://arxiv.org/pdf/2606.27472)
- **HaluMem (Nov 2025) [VENDOR: MemTensor, the authors of MemOS]:** memory-update accuracy, HaluMem-Medium / Long:
  - MemOS 62.11% / 65.25%; Zep 47.28% / 37.35%; Mem0 25.50% / 1.45%; Mem0-Graph 24.50% / 1.47%; Supermemory 16.37% / 17.01%; Memobase 5.20% / 4.10%.
  - Update hallucination stays below 1.2%. Omission (an update that should have happened but didn't) is above 50% for most systems.
  - The authors blame extraction coverage: "if pre-update memories are never extracted, related updates cannot be processed." — [HaluMem, arXiv 2511.03506v3](https://arxiv.org/html/2511.03506v3)
- **MemReader (Apr 2026) [VENDOR: MemTensor][CN-MODEL: Qwen3-4B/0.6B]:** a *write-time* active extractor.
  - In a ReAct loop it thinks, then picks a tool: write/update, buffer (defer incomplete info), retrieve history to disambiguate, or ignore.
  - On HaluMem-Medium, MemReader-4B-GRPO reports update correctness 94.55% and omission 5.12%, vs MemOS 62.11% / 37.48%.
  - The authors say MemReader-4B leads LongMemEval KU and temporal. The extracted table was garbled, so per-category numbers are not verified. — [MemReader, arXiv 2604.07877](https://arxiv.org/pdf/2604.07877)
- **Ground Truth First (Jul 2026) [VENDOR: releases Veracium]:**
  - Write-stage quality is "a strong correlate" of downstream quality: questions backed by weakly written facts failed 24% vs 2% for clean writes. "Even the best write path damages ∼15% of facts."
  - A budgeted curated map that led at 3 weeks lost recall of evicted early content by 9 weeks (96.3% → 72.2%).
  - A layered design (unbounded provenance-preserving store + LLM-curated budgeted view + per-question retrieval) was best (96.8% short horizon). Answerer: Claude Haiku 4.5. — [Ground Truth First, arXiv 2607.21962](https://arxiv.org/pdf/2607.21962)
- **EvalMem / DynaMem-Bench (Sep 2026):**
  - Across 7 systems, accuracy on facts re-asked after they were rewritten fell from 63.0% (pre-flip) to 51.5% (post-flip).
  - "Retrieval-driven systems (EverMemOS, GAM) suffer the largest drops because their stores append rather than supersede records." Systems with recency- or salience-weighted indices lost less.
  - The rollback subset was hardest (47.3%). Retrieval was the most common failure layer on LoCoMo (22.1% vs encoding 7.7% and generation 6.5%). [CN-MODEL: Qwen3-30B used as an alternate backbone] — [EvalMem, arXiv 2609.22231](https://arxiv.org/pdf/2609.22231)
- **"Learning What to Remember" (Jun 2026), a methodological warning (search snippet only, not opened):** consolidation scores swing depending on whether the consolidator can see the future query. Under a blind policy, a topic-similarity baseline kept 28.6% of gold evidence offline and 14.3% streaming on LongMemEval-S. — [arXiv 2606.12945](https://arxiv.org/html/2606.12945)

### Inferences
- The evidence does not support "move fact replacement overnight" as an accuracy win. Offline passes in LightMem and 2610.39790 were neutral to slightly negative on accuracy and justified by cost or storage.
- Our offline organizer's failure (false retirements on shared generic words) fits a pattern seen across these papers. The resolver lacked the source context (flat lines only) and used a weak candidate signal (see Q2). Running at night was not the main problem.
- Write-time resolution is supported when (a) the writer can look up the existing entry (MemReader's retrieve tool, HaluMem's "extraction coverage" diagnosis) and (b) the live memory is not the only store. Supersede shows that a small self-maintained notes file, which is exactly the MEMORY.md pattern, loses KU accuracy at every model size. The losses grow with conversation length, and a bigger budget does not help.
- The design most consistent with all of this:
  - At write time, append dated, sourced records to an unbounded log, tied to the turn they came from.
  - Fold them into "current state" deterministically.
  - Render a budgeted view (MEMORY.md) from that state, rather than letting the agent hand-edit the capped file.
  - Keep any offline pass for cheap, reversible housekeeping (merges, canonical keys), and give it the source turns, not only flat lines.

### Gaps
- No paper isolates timing (online vs offline) with the same model, prompt and data on a KU benchmark. This is still an open experiment our project could run.
- LightMem reports no KU breakdown for its OP-update rows. All-Mem's full ablation (its Appendix H) was not read.
- Supersede's 24× memory result is n=25 on one model (gpt-4.1-mini). It has no 8B, non-Chinese-model data.
- MemReader's LongMemEval KU numbers could not be read from the PDF.

## 2. Keyed / slot memory ((entity, attribute) → value with timestamps) and event sourcing: does a key schema reduce false supersessions vs free-text matching?

### Takeaway
Keys make the "pick the newest" step nearly error-free. They also remove the need for similarity thresholds, which are close to useless for telling a contradiction from a paraphrase. But they move the error into extraction: wrong subject, wrong predicate, wrong slot, or no key at all for free prose. No paper reports a measured false-supersession rate for keyed vs free-text memory. The indirect evidence says keyed beats similarity-matched *when the key is right*. On real conversational updates (LongMemEval KU), deterministic keyed resolution only ties LLM judgment. Event-sourcing papers for agents are architectural, with no benchmark numbers.

### Cited Findings
- **Similarity cannot separate contradictions from duplicates:**
  - On 98 labelled pairs (likely synthetic), cosine AUROC for "duplicate vs rest" was 0.5926.
  - Mean cosine: contradiction 0.8119, *higher* than duplicate 0.7998. Merge 0.9381, novel 0.4773.
  - The best duplicate-threshold precision was 0.667 at recall 0.3125 (τ = 0.98). — [MemStrata, arXiv 2606.26511](https://arxiv.org/html/2606.26511)
- **MemStrata's keyed rule [CN-MODEL: Qwen2.5-Coder-7B answerer, 3B judge]:**
  - A deterministic (subject, relation) supersession rule over LLM-extracted triples, with no similarity threshold and no LLM on the read path.
  - Evolving-knowledge accuracy 0.95–1.00 vs naive RAG 0.20–0.47.
  - Stale-fact error (forced answer) about 0–0.03 vs RAG 0.15–0.40.
  - On a free-prose benchmark, extraction produced a key for only about 44% of scenarios, and MemStrata scored 0.62 vs an LLM-rerank RAG at 0.74 (coverage gap). It is about 97% clean on structured code_mutation data.
  - No measured false-supersession rate. Entity canonicalization is listed as future work. — [MemStrata](https://arxiv.org/html/2606.26511)
- **"Don't Ask the LLM to Track Freshness" (May 2026), MemoryAgentBench FC single-hop, gpt-4o-mini, average over 6K–262K:**
  - Direct answer 67.2; extract candidates + LLM picks newest 76.0; extract + deterministic max 78.0.
  - On contested items (≥2 candidates, n=205), deterministic was correct 95.6% vs LLM 89.8%. gpt-4o SH 94.8; multi-hop 30.2 (4o-mini) / 51.5 (4o).
  - On **LongMemEval KU (n=45)**: structured 57.8% vs direct 64.4% (p = 0.45, a tie).
  - Spot-checked failures: wrong-subject confusion 25%, predicate semantic gap 25%, empty extraction 10%, missing from top-10 10%. In other words, errors sit in extraction and retrieval, not in the max. — [arXiv 2606.01435](https://arxiv.org/html/2606.01435)
- **Mis-slotting destroys permanent facts:** in Ground Truth First, only 120/161 (75%) of anchor facts landed in the expected volatility class. "A permanent allergy filed into a functional health_state slot was superseded by a passing cold. Lifecycle machinery operating correctly on mis-slotted facts silently destroys permanent knowledge." — [Ground Truth First](https://arxiv.org/pdf/2607.21962)
- **Showing superseded versions can backfire:** prose-inline history ("now X; previously Y") beat explicit bi-temporal versioned edges on knowledge-update-past questions (79/81 vs 72/81). The reason: "rendering superseded edges puts stale values back into the answerer's view."
  - With soft-invalidation and supersession pointers, the curated map scored 120/123 on KU and the hybrid 121/123 (42/42 on current-value questions). — [Ground Truth First](https://arxiv.org/pdf/2607.21962)
- **DISCERN ("preserve at write, resolve at read", Nov 2026) [VENDOR]:**
  - Schema-free entity–attribute–value extraction at write time, bitemporal soft-invalidation, and an immutable per-actor event log from which all views can be rebuilt.
  - Confusable entities are linked (0.6·Jaccard(names) + 0.4·cosine above a threshold) but never merged.
  - On its ENT-310 benchmark, DISCERN's **currency (KU) was 0.900, below** the simpler extract-retrieve and RAG baselines (0.975). Entity resolution was 0.800 vs 0.333–0.400.
  - No false-merge rate and no keyed-vs-free-text ablation. Backbone: Claude Sonnet 4.6. — [DISCERN, arXiv 2611.15729](https://arxiv.org/html/2611.15729v1)
- **Event sourcing for agents:**
  - "The Log is the Agent" (May 2026) models graph state as "a deterministic fold over an append-only event log." It explicitly offers architectural, not empirical, contributions. — [arXiv 2605.21997](https://arxiv.org/abs/2605.21997)
  - ESAA (Feb 2026): "current state is a projection of these events." — [arXiv 2602.23193](https://arxiv.org/html/2602.23193v1)
  - ESAA-Conversational and PROJECTMEM apply the same pattern to coding-agent memory. No KU benchmarks were found in the search results. — [arXiv 2606.23752](https://arxiv.org/pdf/2606.23752); [arXiv 2606.12329](https://arxiv.org/pdf/2606.12329)
- **Append without supersede is the worst arm in dynamic tests:** in EvalMem, append-only retrieval stores lost the most after a value flip (GAM −10.6 pp, EverMemOS −11.4 pp, static to dynamic). — [EvalMem](https://arxiv.org/pdf/2609.22231)

### Inferences
- Our false positives ("owner" shared across unrelated facts) come from using lexical overlap as the candidate signal. MemStrata shows even embeddings sit near chance (AUROC 0.59) at telling "changed" from "restated." Word overlap is very likely worse, though no paper measured that directly.
- A key requirement (same subject *and* same attribute) would block "owner of X" from retiring "owner of Y" by construction. It cannot fix a wrong key. So the key should include the entity (who or what), not only the attribute word.
- Volatility matters too. Permanent facts (allergy, legal name) should not be retirable by a transient-slot write.
- Event sourcing (append everything, fold to current state, keep the log) is the cleanest way to make every supersession reversible. Merge Without Measure (prior notes) found almost no system reversible. The evidence for event sourcing is design argument plus the "archive, don't delete" results (All-Mem, GTF), not a KU benchmark.
- For a 7–9B model, the safest division of labour seen in this evidence:
  - The LLM only extracts (entity, attribute, value, quote, turn).
  - Code does the "newest per key wins" fold.
  - The rendered view shows only the current value (optionally with a short "was: …" inline). It does not list all versions.

### Gaps
- No study reports a false-supersession rate (valid facts wrongly retired) for keyed vs free-text designs. This is the exact number our project needs, and it would have to be measured in-house.
- No paper tests attribute-only keys vs entity+attribute keys.
- The event-sourcing agent papers report no benchmark numbers.

## 3. How do production systems decide which old entry a new statement replaces, and what precision/recall numbers exist?

### Takeaway
Production and near-production systems use one of three strategies:
1. An LLM judge over embedding-retrieved candidates (Mem0, Graphiti; see prior notes).
2. A canonical-key rule with no threshold (MemStrata, the Salesforce resolver, LongMemOS).
3. Link-but-never-merge entity families (DISCERN).

Published precision/recall for the "which entry does this replace" decision is still rare. The few numbers that exist come from research prototypes, not production vendors. They show similarity thresholds are poor, and key-based decisions are reliable only once the key is extracted correctly.

### Cited Findings
- **Duplicate-threshold precision ceiling:** precision never reached 0.95 across τ = 0.80–0.98 (best 0.667 at recall 0.3125). The surprise-gated "LLM verify" variants still leaked stale facts 25–60% of the time in the abstention regime, which the authors attribute to unreliable similarity-based contradiction calls. — [MemStrata](https://arxiv.org/html/2606.26511)
- **Deterministic vs LLM choice among candidates for the same key:** 95.6% vs 89.8% correct on contested items. At 262K tokens both got 57 of 59 contested items right. — [arXiv 2606.01435](https://arxiv.org/html/2606.01435)
- **Entity-family linking (no merge):** DISCERN reports entity-resolution accuracy 0.800 vs 0.333–0.400 for extract-retrieve, RAG-agentic and HippoRAG2. Removing its `find_similar_entities` tool raised over-commitment from 0.21 to 0.28. — [DISCERN](https://arxiv.org/html/2611.15729v1)
- **Lifecycle metadata is often missing in backends:** readers judging whether a stored record is outdated dropped when given the backends' own metadata: GPT-4.1 mini 0.73 → 0.60, Haiku 4.5 0.82 → 0.71, cosine lookup 0.75 → 0.59. "The backends tested omit or misstate this information." — [Knowing the Store, arXiv 2610.04794](https://arxiv.org/abs/2610.04794)
- **Commercial systems on update correctness (HaluMem, vendor-run by a competitor of the systems tested) [VENDOR]:** Zep 47.28%, Mem0 25.50%, Supermemory 16.37%, MemOS 62.11% (Medium). — [HaluMem](https://arxiv.org/html/2511.03506v3)
- **Production labs run background rewriters:** Supersede reports that OpenAI ("Dreaming"), Anthropic and Google all run background processes that rewrite user memory, and that none publish a benchmark or methodology. — [Supersede](https://arxiv.org/pdf/2606.27472)

### Inferences
- No vendor publishes precision/recall for its supersession decision (this matches Merge Without Measure in the prior notes). Any threshold we pick should be calibrated on our own labelled pairs, with false retirements counted explicitly.
- When choosing between an LLM judge over similar candidates and a key rule, the evidence favours keys plus deterministic selection for current-value questions. An LLM is still needed for key extraction and for non-current-value questions (aggregation, "what was it before").

### Gaps
- No production system (Mem0, Zep, Letta, OpenAI, Anthropic) has published precision/recall for "this new statement replaces that old entry."
- MELD's numbers (prior notes) remain the only conflict P/R pair found for a hybrid key+embedding+NLI gate.

## 4. What fails with small models at write time, and what mitigations work?

### Takeaway
Small models fail at write time in four documented ways:
- malformed or invalid tool arguments, often repeated unchanged after an error;
- leaving memory empty or over-generic;
- losing superseded values in a bounded self-maintained memory;
- giving up after errors.

Mitigations with evidence: train or distill the writer (SFT, then GRPO), have the model reason before a constrained tool call, validate arguments in the harness and retry there, and keep the live memory as a rendered view rather than something the model hand-edits. A bigger memory budget alone did not help in the one study that tested it. No study measured behaviour on "memory full" capacity errors specifically, which is our failure.

### Cited Findings
- **Mem-α (Sep 2025) [CN-MODEL: Qwen3-4B/8B; Qwen3-32B as validity judge]:**
  - Memory has three parts: core (≤512 tokens, update only), semantic and episodic (insert/update/delete).
  - Qwen3-8B "repeatedly produced malformed arguments" (for example `memory_type='semantic_memory'`). Renaming the valid values did not help, and it scored below the 4B.
  - The untrained Qwen3-4B "left core memory empty and kept only one generic semantic entry."
  - Validation average: untrained 4B 0.389, gpt-4.1-mini in the same framework 0.517, RL-trained Mem-α-4B 0.642.
  - On MemoryAgentBench, Mem-α 0.592 vs long-context 0.461 and RAG-top2 0.502.
  - The reward included the fraction of successfully executed tool calls. Conflict resolution was *excluded* from training. — [Mem-α, arXiv 2509.25911](https://arxiv.org/html/2509.25911v1)
- **"Retry, Repeat or Quit" (Dec 2026). 15 local models from 0.36B to 8B, including Llama 3.1 8B:**
  - Pooled: invalid calls were repeated unchanged 41.0% of the time. Models quit after 65.9% of outages and retried only 22.4%.
  - Llama 3.1 8B repeated 21% of wrong-to-repeat failures with verbatim errors. Redacting the failed call *raised* its repetition to 61% but raised its task success from 67% to 83%.
  - "No-repeat" instructions and loop guards had no significant effect. The authors recommend validating arguments before execution and having the harness, not the model, retry. Capacity and quota errors were not studied. — [arXiv 2612.08648](https://arxiv.org/html/2612.08648)
- **Bounded self-maintained memory, small model [CN-MODEL: Qwen2.5-3B]:** untrained held-out KU accuracy under bounded notes was 9.0%. GRPO on a supersession reward raised it to 16.7% (13/78, single run, still rising). — [Supersede](https://arxiv.org/pdf/2606.27472)
- **A bigger memory budget did not help:** 24× budget, 28% → 28% (gpt-4.1-mini, n=25). — [Supersede](https://arxiv.org/pdf/2606.27472). In contrast, a *budgeted* curated view evicted early content over a long tenure (96.3% → 72.2%), while an unbounded store behind the budgeted view did not. — [Ground Truth First](https://arxiv.org/pdf/2607.21962)
- **Write-time active extractor with structure-focused training [VENDOR][CN-MODEL]:**
  - MemReader-4B is trained to emit a `<think>` trace, then a well-formed `<tool_call>`.
  - SFT warm-start data was filtered by JSON validation and tool-call checks. The GRPO reward checks that tags are closed, the tool block is complete and the arguments parse.
  - A distilled 0.6B "passive extractor" is aimed at "schema-consistent structured outputs."
  - The tool set includes buffer (defer incomplete info) and retrieve (look up history before writing). — [MemReader](https://arxiv.org/pdf/2604.07877)
- **Llama 3.1 8B on BFCL multi-turn (search snippet only, not verified):** one paper reports Llama3.1-8B-Instruct at 9.3% overall on BFCL multi-turn. BFCL v4 has a memory category with KV-store, vector-store and recursive-summarization backends, but its results page was blocked here. — [search result pointing to arXiv 2601.19914](https://arxiv.org/pdf/2601.19914)

### Inferences
- Our run (memory full after 3 minutes, 49 failed writes) combines two documented failures. The memory is bounded and self-maintained (Supersede), and small models handle tool errors poorly: they repeat invalid calls or quit (Retry/Repeat/Quit).
- The evidence suggests not relying on Hermes 3 8B to manage a 2,200-char file by hand across a 9-hour day. Better options:
  - (a) Let the model emit structured facts (or let a per-turn reviewer emit them) into an append-only store that cannot "fill up."
  - (b) Have code fold the store into current state and render MEMORY.md within the cap, prioritizing by recency and importance.
  - (c) On a write error, have the harness handle it (dedupe, evict, retry) instead of returning a "full" error to the model.
- If a per-turn reviewer is used, the MemReader pattern (think → retrieve existing entry → write/update/buffer/ignore) is the best-evidenced shape for a small writer. Its numbers are vendor-run on a Chinese base model, so they only show that the pattern can work, not that it will on Hermes 3 8B.
- Training (SFT on good traces, then GRPO) is the only lever with consistent gains for small writers (Mem-α, Supersede, MemReader, and Memory-R1 in prior notes). Every one of these used a Qwen base except Memory-R1 (Llama-3.1-8B).

### Gaps
- No study of how small models react to "memory full / capacity exceeded" tool errors.
- No Hermes 3 8B or Llama-3.1-8B number for memory-tool write accuracy (BFCL memory page blocked; not found elsewhere).
- No direct test of a per-turn reviewer model vs the main agent writing its own memory.

## 5. Newest benchmarks for knowledge updates / temporal fact changes, and which method families score best

### Takeaway
Since the prior round, the new update-focused benchmarks are Supersede (bounded-memory KU, also an RL environment), DynaMem-Bench (in EvalMem), HaluMem (update accuracy, hallucination and omission), Memora/FAMA (penalizes using invalidated memory), Ground Truth First's corpus (facts with validity intervals, KU-past questions) and FR-Bank (is a record outdated?). Across them, the best-scoring families are (1) keyed extraction with deterministic newest-wins resolution on clean version streams, (2) trained write-time managers, and (3) hybrid stores that keep raw or episodic evidence plus a curated current view. Commercial plug-in memories (Mem0, Zep, Supermemory) score low on update metrics in independent and competitor-run tests. Full context remains a strong baseline on short histories.

### Cited Findings
- **Supersede env:** LongMemEval KU under bounded memory, with a programmatic "current value" reward and an optional stale penalty. Built on verifiers / prime-rl; code at github.com/Vrin-cloud/supersede. — [Supersede](https://arxiv.org/pdf/2606.27472)
- **DynaMem-Bench (EvalMem):** state flips, cascades and rollbacks, with "trap answers" for stale values. Post-flip accuracy averaged 51.5% vs 63.0% pre-flip. Rollback was the hardest subset (47.3%). TiMem led LoCoMo and DynaMem; EverMemOS led LongMemEval-S, so "no single memory system dominates." — [EvalMem](https://arxiv.org/pdf/2609.22231)
- **HaluMem [VENDOR]:** separate extraction, update and QA scores. Medium update accuracy: MemOS 62.11, Zep 47.28, Mem0 25.50. On the Long split, Mem0 falls to 1.45. — [HaluMem](https://arxiv.org/html/2511.03506v3)
- **Memora / FAMA (ACL Findings 2026, search snippet only):** weeks-to-months conversations. FAMA = max(0, MPA − λ·(1 − FAA)), which penalizes answers that rely on invalidated memory. The authors report frequent reuse of invalid memory across 4 LLMs and 6 memory agents. — [arXiv 2604.20006](https://arxiv.org/abs/2604.20006); [ACL Anthology](https://aclanthology.org/2026.findings-acl.1337/)
- **Ground Truth First corpus:** script-first facts with validity intervals and volatility classes, about 380 questions across 15 types, at 3- and 9-week horizons. Rankings invert with history length (a provenance-typed graph rises to 90.4% at 9 weeks; the budgeted map falls on evicted content). — [Ground Truth First](https://arxiv.org/pdf/2607.21962)
- **FR-Bank ("Knowing the Store"):** 148 questions on whether a stored record is outdated, judged from store metadata. — [arXiv 2610.04794](https://arxiv.org/abs/2610.04794)
- **Best reported scores by family, all self-reported unless noted:**
  - Keyed + deterministic (MemoryAgentBench FC-SH at 262K): gpt-4o 93, gpt-4o-mini 82. Published baselines: long context 60, HippoRAG-v2 54, MemGPT 28, Mem0 18, Zep 7. — [arXiv 2606.01435](https://arxiv.org/html/2606.01435)
  - Session-level hybrid curation (LongMemEval-S KU, gpt-4.1-mini): 0.902 vs full context 0.769. — [arXiv 2610.39790](https://arxiv.org/html/2610.39790v1)
  - LightMem (LongMemEval-S KU, GPT-4o-mini): 83.12. — [LightMem](https://arxiv.org/html/2510.18866v4)
  - Trained write-time extractor (HaluMem update): MemReader-4B 94.55% [VENDOR][CN-MODEL]. — [MemReader](https://arxiv.org/pdf/2604.07877)
  - Full context on LongMemEval KU oracle: 82–92% (gpt-4.1-mini to gpt-5.4). — [Supersede](https://arxiv.org/pdf/2606.27472)
- **Benchmark-design caveat:** templated synthetic updates are saturated (100% with full context), so only real, paraphrased updates separate systems. — [Supersede](https://arxiv.org/pdf/2606.27472)

### Inferences
- For our in-house exam:
  - Test current-value questions *and* past-value and aggregation questions. Deletion-style and pruning-style policies trade one against the other (see MoM and Merge Without Measure in the prior notes).
  - Include paraphrased updates, not only "X is now Y."
  - Include unrelated facts that share generic words (our "owner" case) as distractors.
  - Count false retirements as a first-class metric, as HaluMem does with omission and hallucination, and as FAMA does with its invalid-memory penalty.
- No method family has been shown on a 7–9B non-Chinese model on these new benchmarks. Any claim for Hermes 3 8B needs our own run.

### Gaps
- No 2026 per-category LongMemEval KU leaderboard was found. The LongMemEval-V2 leaderboard says "entries coming soon."
- Memora/FAMA per-system numbers were not read; only search snippets were seen.
- Evo-Memory (Google DeepMind, arXiv 2511.20857) was checked. It benchmarks experience reuse in task streams, not fact supersession, so it is not used here.
