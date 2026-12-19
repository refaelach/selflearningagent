# Prompts and mechanisms LLM memory systems use to supersede outdated facts

Source snapshot (all cloned or fetched 2026-12-19):
- mem0ai/mem0 @ `01e7109` (2026-12-16) — `mem0/configs/prompts.py`, `mem0/memory/main.py`, `docs/migration/*.mdx`
- getzep/graphiti @ `cdb6ff9` (2026-12-18) — `graphiti_core/prompts/dedupe_edges.py`, `graphiti_core/prompts/extract_edges.py`, `graphiti_core/utils/maintenance/edge_operations.py`, `graphiti_core/edges.py`
- agiresearch/A-mem @ `ceffb86` (2025-12-12) — `agentic_memory/memory_system.py`
- langchain-ai/langmem @ `fe6d15e` (2026-12-14) — `src/langmem/knowledge/extraction.py`, `docs/docs/concepts/conceptual_guide.md`
- letta-ai/letta tag `0.16.0` (raw files) — `letta/functions/function_sets/base.py`, `letta/prompts/system_prompts/sleeptime_v2.py`. Note: the current `main` branch of letta-ai/letta no longer has these Python paths (404); the tag is the last place I could read them.
- docs.letta.com could not be reached from this sandbox (network blocked).

---

## 1. Mem0: extraction prompt, update prompt (ADD/UPDATE/DELETE/NONE), retrieval, and the move to ADD-only

### Takeaway
Mem0's classic ("v2") pipeline makes two LLM calls: (1) extract facts, (2) compare each fact with the **top-10 most similar** existing memories and output ADD / UPDATE / DELETE / NONE per memory. As of SDK v2.0.0 (2026-04-14) the default pipeline ("V3") **dropped UPDATE and DELETE**. It is one ADD-only call that adds `linked_memory_ids`, and it leaves "which fact is current" to retrieval ranking. The old update prompt is still in the file but deprecated.

### Cited Findings

**Classic fact-extraction prompt (verbatim excerpt)**: `FACT_RETRIEVAL_PROMPT`, mem0/configs/prompts.py lines 15–61 — [GitHub](https://github.com/mem0ai/mem0/blob/main/mem0/configs/prompts.py)
```
You are a Personal Information Organizer, specialized in accurately storing facts, user memories, and preferences. Your primary role is to extract relevant pieces of information from conversations and organize them into distinct, manageable facts. ...
Types of Information to Remember:
1. Store Personal Preferences: ...
2. Maintain Important Personal Details: ...
3. Track Plans and Intentions: ...
...
Here are some few shot examples:
Input: Hi.
Output: {"facts" : []}
Input: There are branches in trees.
Output: {"facts" : []}
Input: Hi, I am looking for a restaurant in San Francisco.
Output: {"facts" : ["Looking for a restaurant in San Francisco"]}
Input: Yesterday, I had a meeting with John at 3pm. We discussed the new project.
Output: {"facts" : ["Had a meeting with John at 3pm", "Discussed the new project"]}
Input: Hi, my name is John. I am a software engineer.
Output: {"facts" : ["Name is John", "Is a Software engineer"]}
Input: Me favourite movies are Inception and Interstellar.
Output: {"facts" : ["Favourite movies are Inception and Interstellar"]}
...
- Today's date is {datetime.now().strftime("%Y-%m-%d")}.
...
- Create the facts based on the user and assistant messages only. Do not pick anything from the system messages.
```
(Note: these facts carry no dates. "Yesterday … 3pm" becomes "Had a meeting with John at 3pm", which loses the date.)

**Classic memory-update prompt (verbatim)**: `DEFAULT_UPDATE_MEMORY_PROMPT`, prompts.py lines 176–324 — [GitHub](https://github.com/mem0ai/mem0/blob/main/mem0/configs/prompts.py)
```
You are a smart memory manager which controls the memory of a system.
You can perform four operations: (1) add into the memory, (2) update the memory, (3) delete from the memory, and (4) no change.
...
Compare newly retrieved facts with the existing memory. For each new fact, decide whether to:
- ADD: Add it to the memory as a new element
- UPDATE: Update an existing memory element
- DELETE: Delete an existing memory element
- NONE: Make no change (if the fact is already present or irrelevant)

1. **Add**: If the retrieved facts contain new information not present in the memory, then you have to add it by generating a new ID in the id field.
2. **Update**: If the retrieved facts contain information that is already present in the memory but the information is totally different, then you have to update it.
If the retrieved fact contains information that conveys the same thing as the elements present in the memory, then you have to keep the fact which has the most information.
Example (a) -- if the memory contains "User likes to play cricket" and the retrieved fact is "Loves to play cricket with friends", then update the memory with the retrieved facts.
Example (b) -- if the memory contains "Likes cheese pizza" and the retrieved fact is "Loves cheese pizza", then you do not need to update it because they convey the same information.
...
Please keep in mind while updating you have to keep the same ID.
3. **Delete**: If the retrieved facts contain information that contradicts the information present in the memory, then you have to delete it. Or if the direction is to delete the memory, then you have to delete it.
4. **No Change**: If the retrieved facts contain information that is already present in the memory, then you do not need to make any changes.
```
Worked few-shot examples in the same prompt (verbatim structure):
- ADD: Old `[{"id":"0","text":"User is a software engineer"}]` + facts `["Name is John"]` → id 0 NONE, id 1 "Name is John" ADD.
- UPDATE: Old `[0 "I really like cheese pizza", 1 "User is a software engineer", 2 "User likes to play cricket"]` + facts `["Loves chicken pizza", "Loves to play cricket with friends"]` → `0 "Loves cheese and chicken pizza" UPDATE (old_memory: "I really like cheese pizza")`, `1 NONE`, `2 "Loves to play cricket with friends" UPDATE`.
- DELETE: Old `[0 "Name is John", 1 "Loves cheese pizza"]` + facts `["Dislikes cheese pizza"]` → 0 NONE, 1 DELETE.
- NONE: Old `[0 "Name is John", 1 "Loves cheese pizza"]` + facts `["Name is John"]` → both NONE.

**Wrapper that builds the update call**: `get_update_memory_messages()`, prompts.py lines 406–466 — [GitHub](https://github.com/mem0ai/mem0/blob/main/mem0/configs/prompts.py). It inserts "Below is the current content of my memory which I have collected till now…" plus the retrieved memories, then the new facts. Output schema: `{"memory":[{"id","text","event": "ADD|UPDATE|DELETE|NONE","old_memory"}]}`. Rules: "If there is a deletion, the memory key-value pair should be removed from the memory." So DELETE is a hard delete in the classic path.

**How candidates are retrieved (paper)**: For each candidate fact, Mem0 fetches the **s = 10** most similar memories by embedding. The LLM then picks the operation through a tool call ("we leverage the LLM's reasoning capabilities to directly select the appropriate operation"). Extraction also gets a rolling conversation summary S and the last **m = 10** messages — [arXiv 2504.19413](https://arxiv.org/html/2504.19413)
- Mem0g (graph variant): "An LLM-based update resolver determines if certain relationships should be obsolete". Obsolete relations are marked invalid "rather than physically removing them to enable temporal reasoning" — [arXiv 2504.19413](https://arxiv.org/html/2504.19413)
- The paper has no knowledge-update benchmark or ablation of the update step. On the LoCoMo temporal category (J score), Mem0g scored 58.13, Mem0 55.51 and Zep 49.31 — [arXiv 2504.19413](https://arxiv.org/html/2504.19413) (vendor-reported).

**Current (V3) default: ADD-only**
- Changelog, v2.0.0 dated 2026-04-14: "Replaced 2-LLM-call pipeline with additive extraction using `ADDITIVE_EXTRACTION_PROMPT`. Memories accumulate via `linked_memory_ids`: no more UPDATE/DELETE events" — [docs/changelog/sdk.mdx](https://github.com/mem0ai/mem0/blob/main/docs/changelog/sdk.mdx)
- Migration guide: "Single-pass ADD-only (one LLM call, no UPDATE/DELETE)". Also: "The previous algorithm used two LLM calls: one to extract candidate facts, one to decide ADD/UPDATE/DELETE actions against existing memories. The new algorithm collapses this into a single call that only adds. The model spends its capacity on understanding the input rather than diffing against existing state." And: "When information changes, the new fact is stored alongside the old one. Retrieval handles ranking: the most relevant, current information surfaces first." `custom_update_memory_prompt` is "Deprecated" — [docs/migration/oss-v2-to-v3.mdx](https://github.com/mem0ai/mem0/blob/main/docs/migration/oss-v2-to-v3.mdx)
- Platform guide: "When information changes (e.g., a user moves from New York to San Francisco), both facts are preserved with temporal context… the new algorithm handles this at retrieval time instead" — [docs/migration/platform-v2-to-v3.mdx](https://github.com/mem0ai/mem0/blob/main/docs/migration/platform-v2-to-v3.mdx)
- Vendor-reported gains: LoCoMo 71.4 → 91.6 and LongMemEval 67.8 → 93.4 — [oss-v2-to-v3.mdx](https://github.com/mem0ai/mem0/blob/main/docs/migration/oss-v2-to-v3.mdx). These numbers are self-reported, and the release also changed retrieval (hybrid semantic + BM25 + entity), so the gain cannot be credited to ADD-only alone.
- V3 code path (`mem0/memory/main.py` ~lines 918–960): it fetches the last 10 messages, runs one vector search over the **whole new message batch** with `top_k=10`, maps UUIDs to "0","1",… ("anti-hallucination"), then makes one LLM call with `ADDITIVE_EXTRACTION_PROMPT` — [main.py](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py)
- `ADDITIVE_EXTRACTION_PROMPT` change-handling text (verbatim) — [prompts.py ~L468+](https://github.com/mem0ai/mem0/blob/main/mem0/configs/prompts.py):
  ```
  This applies especially to **transitions and changes**. When the user describes changing, switching, replacing, stopping, or trying something new in place of something else, the memory MUST capture the transition — what the new state is AND what it replaces or changes from. ...
  Bad: "User prefers oat milk lattes"
  Good: "User switched from almond milk to oat milk lattes after developing an almond sensitivity"
  ...
  When the change is explicitly temporary or a trial, capture that too — "for a month", "trying out", "testing" — these signal the old arrangement may resume.
  ```
  and
  ```
  ## Memory Linking
  When extracting a new memory, check if it relates to any Existing Memory. Add related Existing Memory IDs to "linked_memory_ids". Link when:
  - **Same entity/topic** ...
  - **Updated preference**: A changed or evolved opinion on something previously captured
  - **Continuation** ...
  - **Contradiction**: New information that conflicts with an existing memory
  ```
  plus the date rule: "CRITICAL: "User went to Paris last week" is useless 6 months later. "User went to Paris the week of May 15, 2023" is meaningful forever. Always ground relative references to specific dates." (Dates are resolved against an "Observation Date", not the current date.)
- OSS still has explicit expiry: `expiration_date` (YYYY-MM-DD); "Expired memories are hidden from search and get_all unless show_expired is True" — [main.py](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py)

### Inferences
- Mem0 has moved from "decide at write time" to "store everything with a timestamp and a 'switched from X' phrasing, then rank at read time". Write-time overwrite is no longer its default.
- In V3 the "this supersedes that" signal is pushed into the memory text itself ("switched from A to B") and into `linked_memory_ids`. Nothing marks the old memory as stale. Whether the reader then picks the newest fact depends on retrieval plus the answering LLM.

### Gaps
- No independent ablation found that isolates ADD-only vs ADD/UPDATE/DELETE on knowledge-update questions.

---

## 2. Zep / Graphiti: contradiction prompt, bi-temporal fields, edge invalidation

### Takeaway
Graphiti extracts subject–predicate–object "edges", each with a `fact` sentence. For each new edge it runs **two small hybrid searches** (top 10 each): same-endpoint edges (duplicate candidates) and any semantically similar edges (invalidation candidates). One small-model LLM call returns `duplicate_facts` and `contradicted_facts` indices. **Deterministic date logic** then sets `invalid_at`/`expired_at`. Nothing is deleted. The prompt is deliberately conservative about calling something a contradiction.

### Cited Findings
- **Contradiction/dedupe prompt (verbatim)**: `graphiti_core/prompts/dedupe_edges.py::resolve_edge` — [GitHub](https://github.com/getzep/graphiti/blob/main/graphiti_core/prompts/dedupe_edges.py)
  ```
  system: You are a fact deduplication assistant. NEVER mark facts as contradicted unless the new fact explicitly makes the old fact false.
  user:
  NEVER mark facts as duplicates if they have key differences, particularly around numeric values, dates, or key qualifiers.

  Only mark a fact as contradicted when the NEW FACT and the existing fact cannot both be true.
  Do NOT treat additional activity, progress, status, or project-update facts as contradictions of role,
  ownership, responsibility, membership, or assignment facts. A person doing work on a project is
  compatible with that person remaining responsible for, owning, leading, or being the DRI for the project.
  ...
  <EXISTING FACTS> {existing_edges} </EXISTING FACTS>
  <FACT INVALIDATION CANDIDATES> {edge_invalidation_candidates} </FACT INVALIDATION CANDIDATES>
  <NEW FACT> {new_edge} </NEW FACT>
  ...
  2. CONTRADICTION DETECTION:
     - Determine which facts the NEW FACT directly contradicts from either list.
     - A contradiction requires explicit evidence that the old fact stopped being true or was replaced,
       such as clear termination, replacement, transfer, or mutually exclusive current-state language.
     - Do NOT infer contradiction from recency alone, episode dates, meeting dates, weekly snapshots,
       section headings such as "updates" or "status changes", or a new event involving the same entities.
     ...
  <EXAMPLE>
  EXISTING FACT: idx=0, "Alice joined Acme Corp in 2020"
  NEW FACT: "Alice joined Acme Corp in 2020"
  Result: duplicate_facts=[0], contradicted_facts=[] (identical factual information)

  EXISTING FACT: idx=1, "Alice works at Acme Corp as a software engineer"
  NEW FACT: "Alice works at Acme Corp as a senior engineer"
  Result: duplicate_facts=[], contradicted_facts=[1] (same relationship but updated title — contradiction, NOT a duplicate)

  EXISTING FACT: idx=2, "Bob ran 5 miles on Tuesday"
  NEW FACT: "Bob ran 3 miles on Wednesday"
  Result: duplicate_facts=[], contradicted_facts=[] (different events on different days — neither duplicate nor contradiction)
  </EXAMPLE>
  ```
  Output schema: `EdgeDuplicate{duplicate_facts: list[int], contradicted_facts: list[int]}`.
- **Candidate retrieval** (`gather_edge_candidates`, edge_operations.py ~L399–469): (a) related edges come from a hybrid BM25 + cosine search with RRF, filtered to the same two endpoint nodes (`pair_search_filter`). (b) invalidation candidates come from the same hybrid search with no filter, minus (a). Default limit is `DEFAULT_SEARCH_LIMIT = 10` (`search/search_config.py`). Before calling the LLM, an exact normalized-text match on the same endpoints short-circuits to "duplicate". The call uses `model_size=ModelSize.small` — [edge_operations.py](https://github.com/getzep/graphiti/blob/main/graphiti_core/utils/maintenance/edge_operations.py)
- **Deterministic temporal resolution** (`apply_temporal_invalidation` / `resolve_edge_contradictions`, ~L771–840). A contradicted older edge gets `invalid_at = new.valid_at` and `expired_at = now`. If a contradicting candidate's `valid_at` is **later** than the new edge's, the *new* edge is expired instead, so out-of-order ingestion works. Edges whose validity windows don't overlap are left alone — [edge_operations.py](https://github.com/getzep/graphiti/blob/main/graphiti_core/utils/maintenance/edge_operations.py)
- **Field definitions** (`graphiti_core/edges.py`): `expired_at` = "datetime of when Graphiti marked the edge as invalidated (transaction time)"; `valid_at` = "datetime of when the fact became true; future-tense plans/promises use the episode reference time rather than the future occurrence date"; `invalid_at` = "datetime of when the fact stopped being true; soft deadlines are not invalid_at" — [edges.py](https://github.com/getzep/graphiti/blob/main/graphiti_core/edges.py)
- **Timestamp-extraction prompt** (`extract_edges.py::extract_timestamps`, verbatim excerpt): "You extract temporal bounds from facts. NEVER hallucinate dates." / "Resolve relative expressions ("last week", "2 years ago", "yesterday") using REFERENCE TIME. If the fact is ongoing (present tense), set valid_at to REFERENCE TIME… Do NOT use a soft deadline ("by March 2026"…) as invalid_at… If a change or end is expressed, set invalid_at to the relevant time." — [extract_edges.py](https://github.com/getzep/graphiti/blob/main/graphiti_core/prompts/extract_edges.py)
- **Paper**: Zep "implements a bi-temporal model": timeline T is event order and T′ is ingestion order. Four timestamps: t′created / t′expired (system) and tvalid / tinvalid (real world). The system "employs an LLM to compare new edges against semantically related existing edges to identify potential contradictions", and "Graphiti consistently prioritizes new information when determining edge invalidation." LongMemEval knowledge-update scores: gpt-4o full-context 78.2% vs Zep 83.3%; gpt-4o-mini full-context 76.9% vs Zep 74.4% — [arXiv 2501.13956](https://arxiv.org/html/2501.13956)

### Inferences
- Graphiti splits the job in two. The LLM answers only a narrow pairwise question ("can both be true?"), and code applies the timeline rules. The prompt's long "do NOT" list shows false contradictions (over-invalidation) were the main failure seen in practice.

### Gaps
- No published error rate for the contradiction classifier itself.

---

## 3. A-MEM: Zettelkasten-style memory evolution

### Takeaway
A-MEM's "evolution" step looks at the **5 nearest neighbours** of a new note and can strengthen links or rewrite the neighbours' *context and tags*. It does not supersede or delete fact content, so it is not a mechanism for handling changed facts.

### Cited Findings
- `find_related_memories(note.content, k=5)` feeds the evolution prompt (memory_system.py ~L605–612). Every `evo_threshold` (default 100) evolutions it consolidates (rebuilds the index) — [memory_system.py](https://github.com/agiresearch/A-mem/blob/main/agentic_memory/memory_system.py)
- Evolution prompt (verbatim excerpt): "You are an AI memory evolution agent responsible for managing and evolving a knowledge base. Analyze the the new memory note according to keywords and context, also with their several nearest neighbors memory… determine: 1. Should this memory be evolved?… 2. What specific actions should be taken (strengthen, update_neighbor)? 2.1 If choose to strengthen the connection, which memory should it be connected to?… 2.2 If choose to update_neighbor, you can update the context and tags of these memories…" Output: `{"should_evolve", "actions":["strengthen","update_neighbor"], "suggested_connections", "tags_to_update", "new_context_neighborhood", "new_tags_neighborhood"}` — [memory_system.py](https://github.com/agiresearch/A-mem/blob/main/agentic_memory/memory_system.py)

### Inferences
- A-MEM is useful as a linking/organizing pattern, but it has no notion of "current vs outdated".

### Gaps
- None material.

---

## 4. Other systems with explicit supersede logic

### Takeaway
Three families: (a) Mem0-style ADD/UPDATE/DELETE/NOOP classifiers, which Memory-R1 trains with RL; (b) **edit tools on a small always-in-context document** (Letta `memory_replace`/`memory_rethink`, LangMem "profiles"), often run by a **separate background memory agent**; (c) temporal invalidation (Graphiti, Mem0g).

### Cited Findings
- **Memory-R1** (arXiv 2508.19828): a Memory Manager "learns structured operations, including ADD, UPDATE, DELETE, and NOOP", trained with PPO/GRPO on "only 152 training QA pairs" — [arXiv abs](https://arxiv.org/abs/2508.19828). Its prompt (Appendix C.1) opens "You are a smart memory manager which controls the memory of a system", the same as Mem0's. The reward is the frozen Answer Agent's exact match, `R_answer = EM(y_pred, y_gold)`. The motivating failure: "A vanilla system misinterprets this as a contradiction, issuing DELETE+ADD and overwriting the original memory". The trained model instead issues one UPDATE (adopting a second dog should not delete the first) — [arXiv html v5](https://arxiv.org/html/2508.19828v5). Caveat: the Introduction says +28% F1 over "Mem0", but Table 1 puts GRPO at 45.02 F1 vs MemoryOS 35.04 (+28.5%) and Mem0 30.41 (~+48%), so the paper mislabels its baseline. Candidates come from `TopK(fi, M)` with K unspecified.
- **Letta (MemGPT) edit tools** (letta 0.16.0 `letta/functions/function_sets/base.py`) — [raw](https://raw.githubusercontent.com/letta-ai/letta/0.16.0/letta/functions/function_sets/base.py):
  - `memory_replace`: "replace a specific string in a memory block with a new string. This is used for making precise edits. Do NOT attempt to replace long strings…" Example: `memory_replace(label="human", old_str="Their name is Alice", new_str="Their name is Bob")`. An empty `new_str` deletes.
  - `memory_insert`: insert at a line (default end).
  - `memory_rethink`: "completely rewrite the contents of a memory block. Use this tool to make large sweeping changes (e.g. when you want to condense or reorganize the memory blocks)…" Arg `new_memory`: "The new memory contents with information integrated from existing memory blocks and the conversation context."
  - `memory_apply_patch`: unified-diff patches anchored on content, not line numbers.
- **Letta sleep-time memory agent** (separate background agent; `sleeptime_v2.py`, verbatim excerpt): "You run in the background, organizing and maintaining the memories of an agent assistant who chats with the user… You goal is to make sure the memory blocks are comprehensive, readable, and up to date. When writing to memory blocks, make sure to be precise when referencing dates and times (for example, do not write "today" or "recently", instead write specific dates and times…). You should continue memory editing until the blocks are organized and readable, and do not contain redundant and outdate information, then you can call a tool to finish your edits… Not every observation warrants a memory edit, be selective in your memory editing, but also aim to have high recall." — [raw](https://raw.githubusercontent.com/letta-ai/letta/0.16.0/letta/prompts/system_prompts/sleeptime_v2.py)
- **LangMem**: the default manager prompt, verbatim excerpt from `_MEMORY_INSTRUCTIONS`: "2. **Compare & Update** – Attend to novel information that deviates from existing memories and expectations. – Consolidate and compress redundant memories to maintain information-density; strengthen based on reliability and recency… – Remove incorrect or redundant memories while maintaining internal consistency… ensuring nothing worth remembering is forgotten and nothing false is remembered." The manager loops calling patch/remove/create tools until it calls `Done`. Deletes are **off by default** (`enable_deletes: bool = False`) — [extraction.py](https://github.com/langchain-ai/langmem/blob/main/src/langmem/knowledge/extraction.py)
- **LangMem profiles vs collections**: "Profiles are a single document that represents the current state, like a user's main goals… When new information arrives, it updates the existing document rather than creating a new one. This approach is ideal when you only care about the latest state." Collections are unbounded and searched at runtime — [conceptual_guide.md](https://github.com/langchain-ai/langmem/blob/main/docs/docs/concepts/conceptual_guide.md)

### Inferences
- "One agent whose only job is organizing memory" is a shipped, named pattern: Letta sleep-time agents. LangMem's background memory manager is similar. Both work on a **small current-state document** with edit/rewrite tools, not an append-only ledger.

### Gaps
- MemOS, Cognee and ChatGPT's memory: not researched in this pass (tool-call budget, and some doc hosts are blocked). No verbatim prompts collected.

---

## 5. Key design choice: pairwise/topic-local comparison vs "did anything later change this?" over long context

### Takeaway
Every production system found compares a new fact with a **small retrieved set (5–10 similar items)**. None asks the model to scan a long log for later changes. Independent evidence (the PI-LLM proactive-interference study) shows LLMs are **bad at picking the latest value from a long stream of updates**, and prompting does not fix it. That supports topic-local comparison, or keeping only current state in context.

### Cited Findings
- Candidate set sizes: Mem0 s = 10 ([paper](https://arxiv.org/html/2504.19413)); Mem0 V3 top_k = 10 ([main.py](https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py)); Graphiti 10 + 10 ([search_config.py](https://github.com/getzep/graphiti/blob/main/graphiti_core/search/search_config.py)); A-MEM k = 5 ([memory_system.py](https://github.com/agiresearch/A-mem/blob/main/agentic_memory/memory_system.py)).
- **Proactive interference (PI-LLM, arXiv 2506.08184)**: the setup streams key–value updates and asks for the final value; 46 keys, 3–400 updates per key; models from 0.6B to ~637B. Accuracy "declines log-linearly toward zero as interference accumulates", and errors come from "retrieving previously overwritten values". At 400 updates per key, mid-size models fall to ~0%. llama4-maverick scores ~100% tracking 2 keys and <5% tracking 46. Prompting "Forget all the previous updates to key" gave <10 pp gain (negative for gpt-4.1-mini). Chain-of-thought did not help. "Model size—not context window length—is the primary factor that underlies robustness to interference." Context length had no significant effect (p = 0.886) — [arXiv 2506.08184](https://arxiv.org/html/2506.08184)
- LongMemEval knowledge updates: Zep beat full context with gpt-4o (83.3 vs 78.2) but not with gpt-4o-mini (74.4 vs 76.9) — [arXiv 2501.13956](https://arxiv.org/html/2501.13956). So topic-local structure helps, but the gain is not uniform.
- LongMemEval's own design advice: store values at "round" granularity; "further compression into individual user facts harms overall performance due to information loss"; adding extracted facts to retrieval keys gave "9.4% higher recall@k" and "5.4% higher accuracy" — [arXiv 2410.10813](https://arxiv.org/html/2410.10813)
- Failure modes of pairwise classifiers: false DELETE+ADD on compatible facts (Memory-R1's "second dog" example, [arXiv 2508.19828](https://arxiv.org/html/2508.19828v5)) and false contradictions (the list of "Do NOT" rules in Graphiti's prompt, [dedupe_edges.py](https://github.com/getzep/graphiti/blob/main/graphiti_core/prompts/dedupe_edges.py)). Pairwise also misses changes when retrieval fails to surface the old fact. That is why Graphiti adds an endpoint-filtered search alongside the semantic one.

### Inferences
- A ledger replayed in context ("read all the lines and figure out which ones were later changed") is exactly the PI-LLM setup, and it degrades as updates pile up. The better pattern: at write or "sleep" time, compare each new fact with a few same-entity/same-attribute memories, mark the loser invalid with dates, and put only **current** facts in context.

### Gaps
- No head-to-head benchmark found that compares "pairwise update at write time" with "long-context reconcile" on the same data.

---

## 6. Structured representations (EAV / SPO + timestamps) vs free-text notes

### Takeaway
Structure makes superseding mechanical. Same subject plus same predicate (or attribute slot) plus a later `valid_at` means the old value gets `invalid_at`. Free text needs an LLM judgment for every pair. The leading systems combine the two: a structured key (endpoints/entity) with a natural-language `fact` sentence and timestamps.

### Cited Findings
- Graphiti edges = (source node, target node, `fact` text, `valid_at`, `invalid_at`, `expired_at`, episodes). Candidates are filtered by **same endpoints** before the LLM sees them — [edges.py](https://github.com/getzep/graphiti/blob/main/graphiti_core/edges.py), [edge_operations.py](https://github.com/getzep/graphiti/blob/main/graphiti_core/utils/maintenance/edge_operations.py)
- LangMem "profile" = one schema'd document (e.g. a Pydantic `UserProfile`) that is overwritten field by field; "ideal when you only care about the latest state" — [conceptual_guide.md](https://github.com/langchain-ai/langmem/blob/main/docs/docs/concepts/conceptual_guide.md)
- Mem0 V3 went the other way: free-text memories, change captured in words ("switched from X to Y"), plus `linked_memory_ids` and dates — [prompts.py](https://github.com/mem0ai/mem0/blob/main/mem0/configs/prompts.py)
- Mem0g: graph relations are marked invalid, not deleted, "to enable temporal reasoning" — [arXiv 2504.19413](https://arxiv.org/html/2504.19413)

### Inferences
- For a small agent: keep a current-state "profile" (slots), plus an append-only dated history that is not shown by default. A separate organizer pass (sleep-time) updates the slots by comparing each new fact only with the slot or the few facts it touches.

### Gaps
- No controlled study found comparing EAV/SPO with free-text notes specifically on knowledge-update accuracy.
