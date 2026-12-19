# Benchmark evidence: how agent memory handles facts that change (knowledge updates / stale facts)

Scope note: all 2026 papers below are arXiv preprints, not peer reviewed, unless stated. StaleBench says it was accepted to Findings of EACL 2027. Several papers (StaleBench, MoM, Obsolete Facts) used Chinese open models (Qwen, GLM) as readers or agents. That matters only for this project's own builds (CLAUDE.md bans them); it does not make the findings wrong. Vendor-run numbers are flagged **[VENDOR]**.

## 1. LongMemEval: knowledge-update (KU) results per system, and what the paper recommends

### Takeaway
The original LongMemEval paper gives very few per-category KU numbers. Most per-system KU numbers come from vendor reports, and with a GPT-4o reader they cluster at 78–95%. The KU grader counts an answer as correct if it gives the old value next to the new one, so KU scores flatter systems that never decide which value is current.

### Cited findings
- **LongMemEval paper, Table 7 (human evaluation of commercial chatbots), KU column:** ChatGPT (GPT-4o-mini) 0.667; ChatGPT (GPT-4o) 0.833; Coze (GPT-3.5-turbo) 0.375; Coze (GPT-4o) 0.208. — [LongMemEval, arXiv 2410.10813](https://arxiv.org/html/2410.10813)
- LongMemEval Appendix B: ChatGPT "often modifies recorded information when it compresses history," which loses information. Coze's errors come mostly from not recording some sessions at all. These are described as general failures, not KU-specific. — [LongMemEval](https://arxiv.org/html/2410.10813)
- LongMemEval Appendix E.5: about 10% of correct answers came without correct retrieval, "mostly of the question type knowledge-update." The retriever found the new fact but missed the old one. — [LongMemEval](https://arxiv.org/html/2410.10813)
- **KU grading rule (Figure 10 / judge prompt):** a response "that contains some previous information along with an updated answer" is correct as long as the updated answer is the required one. — [LongMemEval](https://arxiv.org/html/2410.10813); the same prompt is reproduced in [Hindsight Appendix A.4.3](https://arxiv.org/pdf/2512.12818)
- The paper's main tables for long-context models, RAG designs and reading strategies (Figure 3, Tables 3, 8–10) report overall scores only, with no KU breakdown. — [LongMemEval](https://arxiv.org/html/2410.10813)
- **Recommendations, with numbers:**
  - Fact-augmented key expansion (key = value + extracted user facts): recall@k up 9.4% and final accuracy up 5.4% on average across models.
  - Time-aware query expansion: recall on temporal-reasoning questions up 11.3% (rounds) and 6.8% (sessions) when GPT-4o extracts the time range. Gains are much smaller with Llama 3.1 8B.
  - Session decomposition into rounds helps QA. Fact extraction as the stored value hurts overall QA but helps multi-session reasoning.
  - Chain-of-Note reading with JSON formatting: up to about 10 points better than the weakest reading setup (GPT-4o).
  — [LongMemEval](https://arxiv.org/html/2410.10813)
- **Zep paper, Table 3, KU row [VENDOR: Zep AI]:** gpt-4o-mini: full context 76.9%, Zep 74.4% (Zep lower). gpt-4o: full context 78.2%, Zep 83.3%. The paper reports relative deltas (−3.36%, +6.52%), not percentage points. — [Zep, arXiv 2501.13956](https://arxiv.org/html/2501.13956)
- Zep/Graphiti mechanism: bi-temporal edges (t_valid/t_invalid, t_created/t_expired). When an LLM detects a contradiction, Graphiti sets the old edge's t_invalid and keeps the history. It never deletes. — [Zep](https://arxiv.org/html/2501.13956)
- **Hindsight paper, Table 3 (LongMemEval-S, 500 questions), KU row [VENDOR: Vectorize.io]:** Full-context GPT-4o 78.2; Full-context OSS-20B 60.3; Zep (GPT-4o) 83.3; Supermemory GPT-4o 88.5; Supermemory GPT-5 87.2; Supermemory Gemini-3 89.7; Hindsight OSS-20B 84.6; Hindsight OSS-120B 92.3; Hindsight Gemini-3 94.9. The Zep, full-context GPT-4o and Supermemory rows are copied from Supermemory's own report, not rerun. The judge is GPT-OSS-120b for Hindsight rows and GPT-4o for the copied rows, so the rows are not strictly comparable. — [Hindsight, arXiv 2512.12818](https://arxiv.org/pdf/2512.12818)
- Supermemory's report headlines "100% knowledge update," but its results table gives 89.74% KU for a Gemini-3-Pro configuration. The two figures come from different configurations. [VENDOR] — [Supermemory research](https://supermemory.ai/research/longmembench.md) (via search snippet)
- No LongMemEval KU number for Letta/MemGPT was found. The Zep paper says MemGPT could not be evaluated on LongMemEval. — [Zep](https://arxiv.org/html/2501.13956)
- **Independent KU numbers (MoM paper, Table 3, KU subset n=78, Qwen3-4B agent):** MemoryOS 60.3% accuracy with 19.4% stale answers. P-Mem turn read: 69.2% / 23.6% stale. P-Mem turn read + provenance prune: 65.4% / 10.9% stale. — [MoM, arXiv 2609.25054](https://arxiv.org/html/2609.25054)
- **MoM Table 4 (all 500 LongMemEval-S questions; "superseded" class n=75):** long-context 40.0; Mem0 37.3; MemoryOS 53.3; HippoRAG-v2 58.7; P-Mem 62.7. With a 4B agent, Mem0 does worse on superseded facts than raw long context. — [MoM](https://arxiv.org/html/2609.25054)

### Inferences
- With a strong reader (GPT-4o class), full context already reaches about 78% on KU. Memory layers add about 5–17 points, and most of that evidence is vendor-run.
- Because the grader accepts "old and new" answers, LongMemEval KU cannot tell a system that resolves the current value from one that dumps every version. Treat KU scores as an upper bound on real update handling.

### Gaps
- No independent, same-reader, same-judge LongMemEval KU table covering Mem0, Zep, Letta and full context was found.
- Mem0's 2026 self-reported LongMemEval figure (94.4 overall) has no per-category KU breakdown in the sources seen.

## 2. StaleBench (arXiv 2611.19752): findings, fixes and their costs

### Takeaway
Storing every version and ranking by similarity returns the stale value about half the time. Time-reranking fixes the top-1 slot, but old versions still fill the top-5, and readers get confused unless dates are shown. The fixes that worked best key every fact to its entity on both write and read: retention keeps only the current value per key, with entity resolution applied to queries too. Deployed systems as installed performed poorly, often worse than plain cosine search.

### Cited findings
Single author (S M Mahbub Murshed), November 2026, 892 real updating facts from TempLAMA/Wikidata. Accepted to Findings of EACL 2027 per arXiv comments. — [StaleBench](https://arxiv.org/abs/2611.19752)
- **Table 2 (retrieval, 468 test facts):** BM25 store-all cur@1 0.400, stale@1 0.592. Cosine store-all cur@1 0.464, stale@1 0.530. Cosine + time-rerank cur@1 0.925, but contam@5 stays 0.974. Cosine + recency-weight 0.784. Reconsolidation (threshold overwrite) 0.859, contam@5 0.137. Lexical-key overwrite 0.972, contam@5 0.000. Keep-latest oracle 0.979. — [StaleBench](https://arxiv.org/html/2611.19752)
- **Table 4 (reader accuracy, no dates shown, qwen2.5:14b / glm-4.6):** cosine store-all 0.558/0.611; + time-rerank 0.329/0.677; threshold overwrite 0.874/0.872; read-path key without overwrite 0.327/0.684; symmetric key (read + write) 0.983/0.979; oracle 0.985/0.981. **With dates shown, almost every policy reaches 0.93–0.98** (for example, time-rerank goes from 0.329 to 0.957 on qwen). — [StaleBench](https://arxiv.org/html/2611.19752)
- Headline result: the read-path-key and symmetric-key policies return the same top-1 statement on all 468 queries. Without dates, reader accuracy still differs by 65.6 points (qwen) and 29.5 points (glm), because stale versions in the top-5 contaminate the answer. Standard current@1 and current@5 miss this; the new Contamination@5 metric catches it. — [StaleBench](https://arxiv.org/html/2611.19752)
- **Table 3 (anchor-free: queries name the entity by alias, a = 1):** exact-match (gazetteer) overwrite collapses from 0.972 to 0.169, a 65.8-point keying deficit. Embedding-threshold overwrite falls to 0.513 (31.4 deficit). Fuzzy linker 0.714 (11.3). Linker + alias table 0.776 (5.1). Symmetric key 0.831. Symmetric key + alias table 0.912. Overwriting depends entirely on entity resolution being right. — [StaleBench](https://arxiv.org/html/2611.19752)
- Making the fuzzy linker's entity inventory bigger (468 to 2,995 entries) raised its deficit from 11.3 to 28.6 points: more entities mean more false links. — [StaleBench](https://arxiv.org/html/2611.19752)
- **Table 5 (deployed systems, n=150 facts, anchored; cur@1 by text / contam@5 / reader):** Mem0 2.0.11: 0.480 / 0.947 / 0.627. Mem0 0.1.118: 0.573 / 0.593 / 0.720. Graphiti as returned: 0.347 / 0.947 / 0.593. Graphiti with valid edges first: 0.833 / 0.120 / 0.893. LangMem (qwen): 0.773 / 0.173 / 0.833. ERASE (glm): 0.953 / 0.060 / 0.980. Cosine store-all: 0.460 / 0.973 / 0.573. Symmetric key: 1.000 / 0.007 / 1.000. — [StaleBench](https://arxiv.org/html/2611.19752)
- **Per-system failure modes:**
  - Mem0 2.0.11: the ADD/UPDATE adjudication is absent from ingestion, and about 62% of memories carry an id naming a different entity than their text.
  - Mem0 0.1.118: UPDATE relabels a memory without rewriting its text, so a "current" id can sit on superseded text. Attribution-based scoring overstates it by 34 points.
  - Graphiti: invalidation fires on write (157 of 179 supersessions), but default search ignores validity, so as installed it scores below cosine.
  - Neither Mem0 release returns a validity timestamp.
  — [StaleBench](https://arxiv.org/html/2611.19752)
- **Over-deletion (ERASE with qwen):** 147 deletions and 88 rewrites against 1,395 keeps. It deleted facts about entities the new arrival never mentioned, and 13.3% of facts lost every version. — [StaleBench](https://arxiv.org/html/2611.19752)
- **Costs:** no latency, token or dollar costs are reported per fix. Retention cuts storage from 995 to about 467 slots. ERASE costs one LLM call per arrival. The LLM tracks used 30,818 model calls in total. — [StaleBench](https://arxiv.org/html/2611.19752)

### Inferences
- The cheapest large win is showing dates to the reader (no write-time logic needed). The most robust win is a canonical entity key used on both write and read.
- Write-time overwrite is only as good as its entity resolution. When queries use aliases, it can be worse than keeping everything plus a time-rerank.
- Only 150 facts and a single reader per system in the deployed-systems track. The author calls this his narrowest evidence.

### Gaps
- No dollar, latency or token cost per fix, despite "Pricing the Fix" in the title (at least in the parts read).

## 3. "Merge Without Measure" (arXiv 2612.15556): findings

### Takeaway
None of six shipping memory systems states an error rate for its "same fact / same entity" decisions, and none can undo a merge from its own store. On LongMemEval KU, "keep both, newer first" tied with "delete the old one" overall, but the tie hides two opposite effects: deletion wins on current-value questions and loses on history questions.

### Cited findings
Izgorodin & Timoshina, September 2026, arXiv preprint (cs.DB). Code and doc review; no memory system was run. — [Merge Without Measure](https://arxiv.org/abs/2612.15556)
- **Write-time handling per system:**
  - Mem0 2.0.15: MD5 exact-duplicate check and an entity gate at cosine ≥ 0.95, but no conflict decision; both facts are stored.
  - Graphiti 0.29.3: MinHash/LSH auto-merge at Jaccard ≥ 0.9; below that an LLM decides; contradicted edges get `invalid_at`.
  - Letta: agent edits strings in place; letta-code reflection runs every 25 steps; git keeps prior states but no merge record.
  - GraphRAG v3.1.1: exact uppercase string match; an LLM rewrites the summary.
  - Cognee v1.4.1: uuid5 of the lowercased name; blind overwrite.
  - LangMem 0.0.30: an LLM chooses insert, update or delete over the top-5; the loser is destroyed and `created_at` reset.
  — [Merge Without Measure](https://arxiv.org/html/2612.15556)
- Merge Accountability Criteria (error rate stated? merge reversible? threshold derived from an error budget?): 15 of 16 applicable cells negative, 1 partial (letta-code, via git). Every threshold examined is a hardcoded constant. — [Merge Without Measure](https://arxiv.org/abs/2612.15556)
- **LongMemEval KU paired run (78 questions, GPT-4o grader):** store-both-rank-newer 78.2% vs invalidation-as-deletion 80.8%, p = 0.83, a tie. Current-value stratum: deletion wins 11:0 (p = 0.0010). Lookback stratum: deletion loses 1:10 (p = 0.0117). — [Merge Without Measure](https://arxiv.org/html/2612.15556)
- **Failure evidence cited (mostly single reports):**
  - Graphiti #1101: a paraphrase was classified as a contradiction (false positive; unconfirmed).
  - Graphiti #1666: a user test scored 7/15 on the stock schema and 1/3 on a clear contradiction.
  - Graphiti's merge record is computed and then discarded (IS_DUPLICATE_OF edge removed in PR #927).
  - Mem0 #4896: storing both memories is "intentional."
  - Mem0 #5438: the entity gate ignores type (Apple company vs fruit). This is predicted, not observed.
  — [Merge Without Measure](https://arxiv.org/html/2612.15556)

### Inferences
- Deleting at write time trades history questions for current-value questions. Keeping versions with validity marks avoids choosing that trade up front.

### Gaps
- The full setup of the paired run (which reader produced the outputs) was in a truncated part of the page.

## 4. MemoryAgentBench, MoM, and other 2025–2026 conflict/temporal benchmarks

### Takeaway
On synthetic "fact overwritten" streams (FactConsolidation), almost every off-the-shelf memory system scores below long context, and multi-hop after an update is near zero. Systems that record arrival order or supersession explicitly do much better: in MoM, plain order tags on raw facts got 94%. Even when the newest fact is retrieved, one stale version in context is enough to flip a 7B reader to the old answer.

### Cited findings
- **MemoryAgentBench Table 3, FactConsolidation (selective forgetting), GPT-4o-mini backbone unless named; single-hop / multi-hop %:** GPT-4o long context 60/5; GPT-4o-mini long context 45/5; GPT-5-mini 78/28; Claude-3.7-Sonnet 43/2; BM25 48/3; text-embed-3-large 28/4; HippoRAG-v2 54/5; Mem0 18/2; Cognee 28/3; **Zep 7/3**; MemGPT 28/3; MIRIX 14/2. — [MemoryAgentBench, arXiv 2507.05257](https://arxiv.org/html/2507.05257)
- MemoryAgentBench conclusions: "all methods fail on the multi-hop situation (with achieving at most 28% accuracy)." Reasoning model o4-mini reached 100 (6K) and 61 (32K) single-hop, and 80 (6K) and 14 (32K) multi-hop. — [MemoryAgentBench](https://arxiv.org/html/2507.05257)
- **MoM / P-Mem (Qin & Lu, September 2026, preprint), Table 7, FactConsolidation (n=100 per cell; single 6k / 64k; multi 6k; stale rate 6k):**

  | System | Single 6k | Single 64k | Multi 6k | Stale 6k |
  |---|---|---|---|---|
  | Long context | 32 | 31 | 2 | 79.7% |
  | Mem0 | 36 | 45 | 5 | 43.8% |
  | Graphiti/Zep | 15 | 32 | 1 | 18.8% |
  | Graphiti/Zep, 35B extractor | 77 | 86 | 18 | — |
  | Raw facts top-12 | 71 | 72 | 17 | 37.5% |
  | Raw facts + order tags | 94 | 94 | 14 | 6.3% |
  | P-Mem state read | 95 | 95 | 41 | 4.7% |
  | P-Mem + iterative readout | 96 | 94 | 53 | 3.1% |

  — [MoM, arXiv 2609.25054](https://arxiv.org/html/2609.25054)
- **MoM revision chains (Table 6, n=140): current-value accuracy at 1 / 2 / 4 / 8 revisions:** write-time commit 100/100/100/100. Raw top-10 retrieval 100/72.9/42.9/25.0. Raw + [t=i] order tags 100/97.9/80.0/64.3. Raw in oracle order 100/100/98.6/94.3. Read-time resolution degrades as versions pile up, mainly because similarity ranking scrambles the order. — [MoM](https://arxiv.org/html/2609.25054)
- **MoM reversibility (Table 8): recovery after a wrong update is retracted:** commit with retention 100%; commit without retention (CRUD overwrite) 0%; raw archive 92%; Graphiti/Zep 0% (93.8% wrong). — [MoM](https://arxiv.org/html/2609.25054)
- **MoM conflict probe:** P-Mem flagged the conflict in 100% of cases, with 97.9% accuracy after resolution. Raw store 57.1% after resolution. Graphiti/Zep 39.3%. — [MoM](https://arxiv.org/html/2609.25054)
- MoM read cost (Table 5): long context about 106k tokens per query at 27.0% accuracy; MemoryOS about 11k at 45.8%; P-Mem about 3k at 52.6%. — [MoM](https://arxiv.org/html/2609.25054)
- **Obsolete Facts paper (arXiv 2610.36308, PALM workshop, October 2026):**
  - With the latest fact plus 3 unrelated statements, a Qwen2.5-7B reader was 100% correct. Swapping one unrelated statement for the obsolete version dropped it to 44.6% (33/74). Qwen3-14B dropped from 100% to 87.8%.
  - All 50 harmful flips chose the stale value.
  - A larger retrieval budget hurt: conflict accuracy fell from 25.7% (64 tokens) to 12.2% (512), even though the latest fact was retrieved 100/100 times.
  - The paper tested no fixes; it proposes, untested, marking superseded facts inactive while keeping their provenance.
  — [When Retrieval Is Not Enough](https://arxiv.org/html/2610.36308v1)
- MemConflict (arXiv 2605.20926, May 2026, preprint): six memory systems show "uneven strengths across conflict types." Answer correctness often diverges from how well supporting memories are retrieved and ranked, and performance degrades with longer histories, more distractors and larger conflict distances. The abstract gives no numbers or system names. — [MemConflict](https://arxiv.org/abs/2605.20926)
- Other 2026 preprints seen only as search snippets (not verified, no numbers taken):
  - MemTransit (2608.03699) scores the update action chosen and the resulting store contents.
  - Multi-Agent Memory Inconsistency (2611.22245): conflict detection fell from 16.2% to 13.2% under delegation.
  - STALE (2605.06527).
  - RegimeCouncil (2611.22113).
  - Beyond Downstream QA (2610.22209) argues benchmarks should inspect the memory store, not only the answers.
  — [search results](https://arxiv.org/abs/2611.22245)
- LoCoMo has no knowledge-update category. Its vendor numbers (for example, Mem0 self-reports 92.5) are overall scores. [VENDOR] — [Mem0 blog](https://mem0.ai/blog/ai-agent-memory-benchmark) (via search snippet)

### Inferences
- Explicit ordering metadata (timestamps or sequence tags shown to the reader) is the single cheapest, best-supported fix across MoM, StaleBench and Obsolete Facts.
- Off-the-shelf Mem0 and Zep do badly on clean overwrite streams in independent tests (MemoryAgentBench, MoM), even though Zep's vendor KU numbers on LongMemEval look good.

### Gaps
- LoCoMo provides no update-specific evidence.
- MemConflict's per-system numbers were not retrieved.

## 5. Write-time updating vs keeping all versions and resolving at read time

### Takeaway
Neither pure approach wins. Destructive overwrite is fast and clean when entity matching is right, but it cannot answer history questions, cannot be undone, and fails badly on alias mismatches. Keeping everything and letting the reader sort it out goes stale as versions accumulate. The best-supported design is a hybrid: commit the current value at write time, keep the displaced versions marked superseded with timestamps, read the current value by default, and show dates.

### Cited findings
- Write-time materialization lost to read-time pruning on natural conversational histories (LongMemEval KU, n=78): materialized state with a 4B writer scored 52.6% (33.3% stale); with a 35B extractor 61.5% (20.4% stale); turn read + provenance prune 65.4% (9.3% stale). The authors blame extraction coverage: the writer misses facts mentioned in passing. — [MoM Table 10](https://arxiv.org/html/2609.25054)
- On clean keyed revision streams, write-time commit holds 100% at 8 revisions, while read-time reassembly falls to 25%. — [MoM Table 6](https://arxiv.org/html/2609.25054)
- Pruning superseded items on every query cut overall accuracy from 52.6% to 45.6%: aggregation questions fell from 29.3 to 15.2, though stale answers fell from 27.4% to 12.9%. Gating the prune by question intent recovers most of the loss. — [MoM Table 9](https://arxiv.org/html/2609.25054)
- Delete vs keep-both: tie in aggregate (80.8 vs 78.2, p = 0.83). Deletion wins current-value questions 11:0 and loses lookback questions 1:10. — [Merge Without Measure](https://arxiv.org/html/2612.15556)
- Symmetric entity keying with retention (only the current value is returned) gave the best reader accuracy (0.983). Keeping all versions under the same key without retention gave 0.327 without dates and 0.983 with dates. — [StaleBench Table 4](https://arxiv.org/html/2611.19752)
- Write-time write cost (MoM Table 11, per history of about 47.5 sessions): 47.5 extraction LLM calls, about 150k write tokens, about 11–13 s ingestion. — [MoM](https://arxiv.org/html/2609.25054)

### Inferences
- For this project, a separate "memory organizer" pass (write-time or sleep-time consolidation) is supported only if it (a) keeps old versions marked superseded rather than deleting them, (b) stores a valid-from date on every fact, and (c) uses a canonical entity key. A raw append-only ledger with no keys or dates is the weakest arm in every benchmark above.

### Gaps
- No benchmark found that directly tests an asynchronous "sleep-time" organizer agent against inline write-time updating on the same data.

## 6. Failure modes: false contradictions, deleting valid facts, missed updates

### Takeaway
All three failure modes are documented. Missed updates are the most common: invalidation is computed but ignored at read time, or the edit never reaches the stale entry. Over-deletion is real for LLM-driven editors. False-positive contradictions are reported anecdotally, but no system publishes a rate.

### Cited findings
- **Missed updates:**
  - Graphiti computes invalidation on 157 of 179 supersessions, but default search ignores it (cur@1 0.347).
  - Mem0 2.0.11 skips ADD/UPDATE adjudication at ingestion.
  - ERASE's edit "never reaches the stale entry" when queries use aliases.
  — [StaleBench](https://arxiv.org/html/2611.19752)
- **Deleting valid facts:** ERASE (qwen) deleted facts about entities the new input never mentioned, and 13.3% of facts lost every version. — [StaleBench](https://arxiv.org/html/2611.19752)
- **Irreversible errors:** after a wrong update is retracted, CRUD overwrite recovers 0% and Graphiti/Zep 0%; commit with retention recovers 100%. — [MoM Table 8](https://arxiv.org/html/2609.25054)
- **False-positive contradictions and merges:**
  - Graphiti #1101: a paraphrase was flagged as a contradiction.
  - Graphiti #1666: 1/3 correct on a clear contradiction.
  - Mem0's entity gate ignores type.
  - No system states a false-merge rate.
  — [Merge Without Measure](https://arxiv.org/html/2612.15556)
- **Entity-linking false links:** making the entity inventory bigger raised the linker's deficit from 11.3 to 28.6 points. — [StaleBench](https://arxiv.org/html/2611.19752)
- **Reader-side staleness:** even with the latest fact present, one stale distractor cut a 7B reader from 100% to 44.6%. — [Obsolete Facts](https://arxiv.org/html/2610.36308v1)
- **Text/id mismatch:** Mem0 0.1.118 UPDATE relabels a memory without rewriting its text. — [StaleBench](https://arxiv.org/html/2611.19752)

### Inferences
- Any organizer agent should log every merge or supersession decision, and be able to undo it, because published systems cannot and their error rates are unknown.

### Gaps
- No measured false-positive contradiction rate for any production system. Only anecdotes and small user tests exist.
