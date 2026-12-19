# Dedicated memory-manager agents (sleep-time / background / offline memory organizers)

Method note: Source code was read from fresh shallow clones (letta-ai/letta `archive` branch = retired Letta V1 server; letta-ai/letta-code = current Letta; langchain-ai/langmem; NousResearch/hermes-agent; mem0ai/mem0), cloned 2026-12-19. File paths below are repo-relative. Three hosts were blocked by this session's network policy and could not be fetched: docs.letta.com, langchain-ai.github.io (LangMem docs, read from the repo's `docs/` folder instead), finisky.github.io (a Claude Code auto-dream write-up).

## 1. Letta / MemGPT sleep-time agents (and the newer Letta Code "reflection" subagent)

### Takeaway
Letta runs a second, background agent whose only job is memory. It gets the transcript of turns since it last ran and edits the primary agent's shared memory blocks. It uses narrow tools (`memory_replace`, `memory_insert`) plus a whole-block rewrite tool (`memory_rethink`) whose contract is "keep everything still true, drop what is outdated or inconsistent." Current Letta (Letta Code) replaced this with a "reflection" subagent. It edits a git-backed memory filesystem and is told outright to revise in place, "not an append to a log," and to "resolve contradictions in favor of the latest evidence."

### Cited Findings
**Architecture (Letta V1 server, `archive` branch)**
- Turning on sleep-time makes two agents: a primary agent and a sleep-time agent. The sleep-time agent shares the primary's memory blocks and edits them asynchronously, so "the primary agent can read from this memory whenever, without having to wait for the sleep-time agent to finish its reasoning." Shipped in Letta 0.7.0 — [Letta blog: sleep-time compute](https://letta.com/blog/sleep-time-compute); [Letta sleep-time docs (search snippet; page blocked here)](https://docs.letta.com/guides/agents/architectures/sleeptime/index.md)
- With sleep-time on, the primary agent's base tools shrink to `send_message`, `conversation_search`, `archival_memory_search`. Memory-editing tools go to the sleep-time agent (`BASE_SLEEPTIME_CHAT_TOOLS` vs `BASE_SLEEPTIME_TOOLS`) — `letta/constants.py` lines 132–135, [letta-ai/letta archive branch](https://github.com/letta-ai/letta/tree/archive)
- **When it runs:** after a primary-agent turn. If `sleeptime_agent_frequency` is set, a per-group turn counter is bumped and the background task runs only when `turns_counter % sleeptime_agent_frequency == 0`. If the frequency is None it runs every turn. The group stores `last_processed_message_id` so each run sees only the new messages — `letta/groups/sleeptime_multi_agent_v4.py` lines 139–160, [letta archive](https://github.com/letta-ai/letta/tree/archive)
- **What it reads:** all primary-agent messages after `last_processed_message_id`, stringified and wrapped in this verbatim user message: "You are a sleeptime agent - a background agent that asynchronously processes conversations after they occur. IMPORTANT: You are NOT the primary agent. You are reviewing a conversation that already happened between a primary agent and its user … Your primary role is memory management. Review the conversation and use your memory tools to update any relevant memory blocks with information worth preserving. Check your memory_persona block for any additional instructions or policies." — `sleeptime_multi_agent_v4.py` lines 215–240, [letta archive](https://github.com/letta-ai/letta/tree/archive)
- **System prompt (verbatim excerpts, `letta/prompts/system_prompts/sleeptime_v2.py`):** "You are Letta-Sleeptime-Memory … You run in the background, organizing and maintaining the memories of an agent assistant who chats with the user." / "you can use your precise tools to make narrow edits (additions, deletions, and replacements), and you can use your `rethink` tool to reorganize the entire memory block at a single time. You goal is to make sure the memory blocks are comprehensive, readable, and up to date." / "do not write "today" or "recently", instead write specific dates and times" / "You should continue memory editing until the blocks are organized and readable, and do not contain redundant and outdate information, then you can call a tool to finish your edits." / "Not every observation warrants a memory edit, be selective in your memory editing, but also aim to have high recall." — [letta archive](https://github.com/letta-ai/letta/tree/archive)
- **Tools (verbatim docstrings, `letta/functions/function_sets/base.py`):**
  - `memory_rethink(label, new_memory)`: "completely rewrite the contents of a memory block. Use this tool to make large sweeping changes (e.g. when you want to condense or reorganize the memory blocks), do NOT use this tool to make small precise edits".
  - Older `rethink_memory(new_memory, target_block_label)`: "new_memory should contain all current information from the block that is not outdated or inconsistent, integrating any new information, resulting in a new memory block that is organized, readable, and comprehensive."
  - `memory_replace(label, old_string, new_string)`: for precise edits. Its own example is a changed fact: `memory_replace(label="human", old_string="Their name is Alice", new_string="Their name is Bob")`. Passing an empty new_string deletes.
  - `memory_insert(label, new_string, insert_line=-1)`.
  - `memory_finish_edits()`: "Call … when you are finished making edits (integrating all new information) into the memory blocks."
  - Source: [letta archive](https://github.com/letta-ai/letta/tree/archive)
- **Changed facts under this design:** "Danny handles customer service" → either `memory_replace(old_string="Danny handles customer service", new_string="Shira handles customer service (Danny quit, <date>)")` or a `memory_rethink` of the whole block that leaves out the outdated line (per the rethink docstring above) — inferred from the tool contracts in [letta archive](https://github.com/letta-ai/letta/tree/archive)
- Community guidance (not official) says sleep-time does "consolidation, not complex reasoning" and can run on a cheaper model — [Letta forum](https://forum.letta.com/t/sleeptime-agents-for-memory-consolidation-best-practices-guide/154)

**Current Letta (letta-code): "reflection" subagent**
- The letta-ai/letta README says the V1 server is retired (`archive` branch) and current source lives in letta-code — [letta-ai/letta README](https://github.com/letta-ai/letta)
- Reflection subagent frontmatter: "Background agent that reflects on recent conversations to update memory and maintain skills". Tools are Bash and Edit, sandbox `memory-write`. It edits `$MEMORY_DIR` (a git repo "Memory Filesystem") and must commit. Uncommitted edits "are not successful memory persistence" — `src/agent/subagents/builtin/reflection-v2.md`, [letta-code](https://github.com/letta-ai/letta-code)
- **Trigger:** setting `reflectionTrigger` = "off" | "step-count" | "compaction-event". Default is `"step-count"` with `reflectionStepCount: 25` — `src/settings-manager.ts` lines 160–161, `src/reflection-settings.ts`, [letta-code](https://github.com/letta-ai/letta-code)
- **Input:** one transcript, or a multi-transcript manifest. Slices marked `mode: "replay"` "were already reflected before and are intentionally included for another pass; use them for deduplication, contradiction resolution, and cross-session pattern extraction." / "When reviewing multiple transcripts, prefer patterns supported across sessions, resolve contradictions in favor of the latest evidence, and avoid recording one-off task state." — `reflection-v2.md`, [letta-code](https://github.com/letta-ai/letta-code)
- **Priority order (verbatim list):** "1. Mistakes and corrections … 2. Preferences and patterns … 3. New facts worth retaining — project details, team info, environment details … 4. Contradictions — anything that conflicts with what's currently stored in memory 5. Reusable procedures". Also "Convert relative dates to absolute ones. If nothing survives, make no changes and do not commit." — [letta-code](https://github.com/letta-ai/letta-code)
- **Anti-ledger rules (verbatim, `skills/builtin/letta/maintaining-core-memory/SKILL.md`):** "Core memory is the agent's prompt, refined over its lifetime. Treat each change as a revision of that prompt, not an append to a log: the usual edit sharpens, merges, or replaces an existing principle". Also "Check that a change does not contradict an existing line; resolve the conflict instead of adding both." and "Adding the principle while keeping the old rules is a log with a summary on top." — [letta-code](https://github.com/letta-ai/letta-code)
- **Anti-ledger rules (verbatim, `maintaining-deferred-memory/SKILL.md`, section "Write analysis, not logs"):** "Revise the file in place when new evidence arrives. Fold the new event into the analysis; never append a dated entry, a quote, or an incident narrative; the commit carries the event." / "When the file you are updating is already a log, convert it: write the analysis the entries support and delete the entries." / "Keep one home per subject. Update the existing file instead of adding a near-duplicate, and replace stale conclusions where they live." — [letta-code](https://github.com/letta-ai/letta-code)
- History is kept by git commits, not by keeping old lines in memory (commit types `fix` = "correcting a mistake or bad memory") — `reflection-v2.md`, [letta-code](https://github.com/letta-ai/letta-code)

**Measured gains (sleep-time compute paper)**
- Lin, Snell, Wang, Packer, Wooders, Stoica, Gonzalez, "Sleep-time Compute: Beyond Inference Scaling at Test-time," arXiv 2504.13171, 17 Apr 2025. ~5x less test-time compute for the same accuracy on Stateful GSM-Symbolic and Stateful AIME. Accuracy "up to 13%" (Stateful GSM-Symbolic) and "18%" (Stateful AIME) higher when sleep-time compute is scaled. 2.5x lower average cost per query on Multi-Query GSM-Symbolic. Efficacy correlates with how predictable the query is — [arXiv 2504.13171](https://arxiv.org/abs/2504.13171)

### Inferences
- The paper measures precomputing inferences over a fixed context (math problems), not organizing a chat agent's memory. Its numbers support "offline thinking pays off" in general. They are not a measurement of the memory-organizer role itself.
- Letta moved from per-turn block edits (V1) to a batched (every 25 steps), git-versioned reflection subagent with strong "revise in place, never append" rules. This is evidence that practitioners found append-style memory degrades.

### Gaps
- The default `sleeptime_agent_frequency` value in Letta Cloud docs could not be confirmed (docs.letta.com blocked). The code default is None (runs every turn).
- I found no published Letta evaluation comparing sleep-time memory editing against inline editing on a conversational memory benchmark.

## 2. LangMem (LangChain) background memory manager

### Takeaway
LangMem has a "memory manager": an LLM loop that reads the conversation plus the existing memories and emits insert / patch / remove operations until it calls `Done`. It can run in the hot path or as "subconscious" background reflection, debounced through a `ReflectionExecutor`. Its prompt says to consolidate, keep things consistent, weigh recency, and remove incorrect memories. Deletes are off by default in the basic manager and on in the store-backed manager.

### Cited Findings
- **Default prompt, verbatim excerpts (`src/langmem/knowledge/extraction.py`, `_MEMORY_INSTRUCTIONS`):** "You are a long-term memory manager maintaining a core store of semantic, procedural, and episodic memory." / "**Compare & Update** - Attend to novel information that deviates from existing memories and expectations. - Consolidate and compress redundant memories to maintain information-density; strengthen based on reliability and recency; maximize SNR by avoiding idle words. - Remove incorrect or redundant memories while maintaining internal consistency" / "Caveat uncertain or suppositional information with confidence levels (p(x))" / "Prioritize retention of surprising (pattern deviation) and persistent (frequently reinforced) information, ensuring nothing worth remembering is forgotten and nothing false is remembered. Prefer dense, complete memories over overlapping ones." — [langchain-ai/langmem](https://github.com/langchain-ai/langmem)
- **Stop tool:** `Done`: "Only call this tool once you are done forming & consolidating memories. Before that, continue to refine existing memories by patching and removing them or create new ones." — `extraction.py`, [langmem](https://github.com/langchain-ai/langmem)
- **Operations and defaults:**
  - `create_memory_manager(..., enable_inserts=True, enable_deletes=False)`. Deletes come back as `RemoveDoc` and are dropped from the result.
  - The store-backed `MemoryStoreManager` defaults to `enable_deletes=True` and `query_limit=5`. It searches the store for related memories (including "query_limit timespans starting from the most recent") before updating, and supports extra `phases`.
  - `max_steps` defaults to 1.
  - Source: `extraction.py`, [langmem](https://github.com/langchain-ai/langmem)
- **Hot path vs background (verbatim, `docs/docs/concepts/conceptual_guide.md`):**
  - Table: "Active | Higher [latency] | Immediate | During Response | Critical Context Updates" vs "Background | None | Delayed | Between/After Calls | Pattern Analysis, Summaries".
  - Hot path "adds perceptible latency to user interactions, and it adds one more obstacle to the agent's ability to satisfy the user's needs."
  - "'Subconscious' memory formation refers to the technique of prompting an LLM to reflect on a conversation after it occurs (or after it has been inactive for some period) … without slowing down the immediate interaction or adding complexity to the agent's tool choice decisions. This approach is perfect for ensuring higher recall of extracted information."
  - Source: [langmem repo docs](https://github.com/langchain-ai/langmem/blob/main/docs/docs/concepts/conceptual_guide.md)
- **Profiles vs collections (changed-facts relevance):** collections require the system to "reconcile new information with previous beliefs, either _deleting_/_invalidating_ or _updating_/_consolidating_ existing memories. If the system over-extracts, this could lead to reduced precision … If it under-extracts, this could lead to low recall." Profiles follow "a strict schema" and are updated in place — [conceptual guide](https://github.com/langchain-ai/langmem/blob/main/docs/docs/concepts/conceptual_guide.md)
- **Debounce:** `ReflectionExecutor.submit(payload, after_seconds=0, thread_id=...)` queues reflection. A newer submit for the same thread cancels the pending one ("Handles local reflection tasks with queuing and cancellation support"). The quickstart points to "Delayed Memory Processing" to "debounce (aka avoid redundant) work" — `src/langmem/reflection.py`; `docs/docs/background_quickstart.md`, [langmem](https://github.com/langchain-ai/langmem)

### Inferences
- With LangMem defaults (`create_memory_manager`, deletes off), "Danny quit, Shira handles CS" would be handled by patching the Danny memory in place. A delete-and-insert would lose the delete unless `enable_deletes=True`. A profile schema (a `customer_service_owner` field) makes the change a simple overwrite.

### Gaps
- I found no published LangMem benchmark numbers comparing background against hot-path memory.

## 3. Hermes Agent (Nous Research) background memory review

### Takeaway
Hermes uses a hybrid. The main agent has a `memory` tool it can call inline. In addition, every N user turns (default 10) it forks a copy of itself on a daemon thread. The copy replays the conversation and decides whether to save or update memory or skills. It writes straight to two small capped files (USER.md and MEMORY.md) with add/replace/remove/patch operations, without touching the main conversation. A separate idle-triggered "Curator" maintains skills.

### Cited Findings
- **Architecture (verbatim module docstring, `agent/background_review.py`):** "After every turn `AIAgent.run_conversation` may spawn a daemon thread that replays the conversation snapshot in a forked AIAgent and asks 'should any skill/memory be saved or updated?'. Writes go straight to the memory + skill stores; the main conversation and prompt cache are never touched. The fork inherits the parent's live runtime (provider, model, credentials, cached system prompt) so it hits the same prefix cache, and runs under a dispatch-side tool whitelist." — [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent)
- **When:** `memory.nudge_interval` defaults to 10 user turns (`agent/agent_init.py` line 1118/1152; `hermes_cli/config_defaults.py` line 1264). `_turns_since_memory` is incremented per user turn and a review is triggered when it reaches the interval (`agent/turn_context.py` lines 871–881). Skills have a separate `creation_nudge_interval` (default 10, counted in tool iterations) — [hermes-agent](https://github.com/NousResearch/hermes-agent)
- **Memory review prompt (verbatim, `_MEMORY_REVIEW_PROMPT`):** "Review the conversation above and consider saving to memory if appropriate. Memory has TWO distinct stores — pick the right one for each fact: • USER.md … who the user is … • MEMORY.md … facts about the ENVIRONMENT you operate in … One fact goes to ONE store, never both … Save only facts GROUNDED in this conversation — a user message or tool result you can point to. Never infer the user's traits, skill level, role, mood or preferences from topic, tone or tools used, and never turn a one-off request into a standing preference … If unsure, leave it out — a wrong fact misleads every future session. If something stands out, save it once, in the right store … If nothing is worth saving, just say 'Nothing to save.' and stop." — [hermes-agent](https://github.com/NousResearch/hermes-agent)
- Code comments record failure modes that shaped the prompt. Without the routing block, "the reviewer wrote profile data into MEMORY.md and the same lesson into both stores until both hit their size limits (#30220)". Without a grounding rule, "the reviewer saved trait guesses and one-off requests as standing facts" — `background_review.py` ~lines 443–458, [hermes-agent](https://github.com/NousResearch/hermes-agent)
- **Store and operations:**
  - Character caps: `memory_char_limit` 2200 and `user_char_limit` 1375.
  - Actions are `add`, `replace` (old_text selects an entry; "whole entry becomes: {content}"), `remove`, `patch` (span replace), applied as an atomic `operations` batch.
  - Tool description (verbatim): "a single call can remove/patch stale entries to free room AND add new ones … IF FULL: an add is rejected with the current entries shown. Reissue as ONE batch that removes or shortens enough stale entries and adds the new one together." / "SKIP: … task progress, completed-work logs, temporary TODO state (use session_search for those)."
  - Source: `tools/memory_tool.py` lines 56, 106–117, 376–395, [hermes-agent](https://github.com/NousResearch/hermes-agent)
- **In-place correction rule for skills (verbatim, `_LESSON_LAYER_BLOCK`):** "Fix the skill in place when it is wrong: edit the sentence that misled, do not append 'UPDATE: actually...' underneath it." and "The same lesson learned twice is ONE rule." — [hermes-agent](https://github.com/NousResearch/hermes-agent)
- **Curator (verbatim, `agent/curator.py`):** "Inactivity-triggered (no cron daemon): when the agent is idle and the last run is older than `interval_hours`, `maybe_run_curator()` … optionally forks an AIAgent that may pin/archive/consolidate/patch skills … never delete, only archive (recoverable) … the fork uses the auxiliary client and never touches the main session's prompt cache." The curator's fork has memory and skill nudges disabled (`_memory_nudge_interval = 0`) — [hermes-agent](https://github.com/NousResearch/hermes-agent)
- A cold `/review` can run the reviewer over a stored transcript after the cached agent was evicted (idle hour) — `gateway/session_cold_review.py`, [hermes-agent](https://github.com/NousResearch/hermes-agent)

### Inferences
- In Hermes, "Danny quit, Shira handles CS" would be a single `replace` op whose old_text matches the Danny entry. The hard character cap forces stale entries out instead of letting them pile up.
- The reviewer uses the same model as the main agent (inherits the runtime). The Curator uses an "auxiliary client". So Hermes does not require a separate model, but it does use a separate session (fork).

### Gaps
- I found no Hermes-published measurements of the background review's effect.

## 4. Anthropic (Claude Managed Agents "dreams", memory, Claude Code auto-dream) and OpenAI ChatGPT memory

### Takeaway
Anthropic ships an offline consolidator as a product: "dreams" in Claude Managed Agents (research preview, announced 6 May 2026). A dream reads a memory store plus 1–100 past session transcripts and writes a new, separate memory store. In it, duplicates are merged and "stale or contradicted entries replaced with the latest value." The input is never modified. Anthropic's Nov 2026 engineering post gives the clearest argument and numbers for moving memory writing out of the main agent. OpenAI has published only product-level descriptions.

### Cited Findings
- **Dreams, verbatim:** "Agents write to their memory stores as they work, but these writes are local and incremental: over many sessions a memory store accumulates duplicates, contradictions, and stale entries." / "A dream reads an existing memory store alongside past session transcripts, then produces a new, reorganized memory store: duplicates merged, stale or contradicted entries replaced with the latest value, and new insights surfaced." / "The input store is never modified, so you can review the output and discard it if you don't like the result." — [Claude Docs: Dreams](https://platform.claude.com/docs/en/managed-agents/dreams)
- Dreams are asynchronous jobs that "typically take minutes to a few hours". Optional `instructions` steer synthesis. "The pipeline is a synthesis pass over the inputs, not an editor applied to the text of the store", so line-targeted directives "generally produce no change". The dream runs as an observable session. Cost "scales roughly linearly with the number and length of input sessions." A Cookbook recipe shows how to build a custom dream with your own prompts and models — [Claude Docs: Dreams](https://platform.claude.com/docs/en/managed-agents/dreams)
- Customer claim (press, not peer reviewed): Harvey reported completion rates up about sixfold when dreaming helped agents retain lessons — [The New Stack](https://thenewstack.io/anthropic-agent-memory-dreaming/) (via search summary)
- **"The components of agent memory," Anthropic Engineering, 6 Nov 2026 (Lance Martin), verbatim:** "logging notes in the moment inevitably draws Claude's attention away from its main task." / "In contrast, dreaming can push memory creation to the background". Dreaming lets Claude "look _backward_ and use compute to organize its memory". On drift: "a note that's wrong from the start or that drifts as the environment changes"; "The transcript gave Claude a ground truth to validate its memory against." — [Anthropic Engineering](https://anthropic.com/engineering/components-of-agent-memory)
- **Measured results in that post:**
  - "As we scaled dreaming from two sessions to 128, performance on the 25 questions grew from 13% to 48% of graded criteria".
  - Wiki plus search: "aggregate score rose from 54% to 61% as that wiki grew".
  - Contract facts: concurrent agents writing a shared table captured "41 of the 57 facts (72%)". With one agent owning each page, "100% of the criteria could be met".
  - Pokémon: with an uncorrected wrong note, "Claude dropped back onto that earlier route three times".
  - Salience rule "record only failures" made Opus 5 and Opus 4.7 lose "much of the performance boost".
  - Earlier model wrote "413 memory files across 225 folders and earned one badge" vs a newer one with "nine files in two folders" and four badges.
  - Source: [Anthropic Engineering](https://anthropic.com/engineering/components-of-agent-memory)
- **Claude Code auto-dream:** third-party reports describe a background consolidation that prunes stale entries, merges duplicates, converts relative to absolute dates, and resolves contradictions in memory files. Reported gates are ≥24h since the last run and ≥5 sessions, plus a manual `/dream`. Rollout behind a server flag is reported. No official Anthropic doc was found — [MindStudio blog](https://www.mindstudio.ai/blog/what-is-claude-code-autodream-memory-consolidation); [DEV: akari_iku](https://dev.to/akari_iku/does-claude-code-need-sleep-inside-the-unreleased-auto-dream-feature-2n7m) (third-party; treat as unconfirmed)
- **OpenAI ChatGPT:** two layers, "saved memories" (explicit) and "reference chat history". Help pages say chat-history-derived information "can change as ChatGPT updates what is most useful to remember". Plus/Pro can "automatically manage saved memories", keeping relevant details prioritized and "moving less important ones to the background". A memory summary is "automatically updated with new context". No mechanism (separate model or offline job) is published — [OpenAI Help: Memory FAQ](https://help.openai.com/en/articles/8590148-memory-faq); [OpenAI Help: reference saved memories](https://help.openai.com/en/articles/11146739-how-does-reference-saved-memories-work); [OpenAI blog](https://openai.com/index/memory-and-new-controls-for-chatgpt/)

### Inferences
- Anthropic's design choice ("output is a new store; input untouched; review then swap") is a safety pattern for an organizer. It avoids an organizer silently destroying good memory.
- The contract-facts result (72%→100% with a single owner per page) supports having one writer per memory region. It does not compare inline vs offline directly.

### Gaps
- The exact dream pipeline prompt is not published (the Cookbook recipe may contain an example prompt; not fetched).
- I found no official Anthropic doc for Claude Code auto-dream. finisky.github.io (which reportedly quotes its prompt) was blocked here.
- OpenAI publishes no architecture or evaluation for memory consolidation.

## 5. Auto-Dreamer and similar offline-consolidation papers (2025–2026)

### Takeaway
Research has moved from prompted organizers to trained ones. Auto-Dreamer (May 2026) trains an offline consolidator with RL that rewrites a region of memory into a smaller replacement set. Memory-R1 trains a dedicated ADD/UPDATE/DELETE/NOOP manager and shows prompted managers misclassify updates. Mem0 and LightMem use a separate update stage, and LightMem defers consolidation to "sleep time". Several of these depend on Qwen models, which this project forbids.

### Cited Findings
- **Auto-Dreamer** (Ye, Liu, Wang, Yu, Zhao, Liu, McAuley, You; arXiv 2605.20616, 20 May 2026):
  - Design: a learned offline consolidator that separates fast per-session acquisition from slow cross-session consolidation, inspired by complementary learning systems.
  - It reads a selected working region of a typed memory bank as read-only evidence, with bounded tool calls to inspect entries and provenance-linked source trajectories. It writes "a fresh, compact replacement set" that supersedes the region.
  - Trained with GRPO on end-to-end agent performance, on ScienceWorld only.
  - Results: +7 points over fixed, RL-trained, and prompted memory baselines on ScienceWorld, with a 12× smaller active memory bank. It keeps leading on held-out ALFWorld (6× less memory) and WebArena.
  - Base models are not named in the abstract.
  - Source: [arXiv 2605.20616](https://arxiv.org/abs/2605.20616)
- **Memory-R1** (Yan et al.; arXiv 2508.19828, v5 14 Jan 2026):
  - Design: a dedicated Memory Manager agent picks ADD/UPDATE/DELETE/NOOP per new fact. Prompts are adapted from Mem0. DELETE applies when new info "contradicts the memory" and UPDATE when it is "totally different". Trained with PPO/GRPO on 152 QA pairs.
  - Failure of the prompted (vanilla) manager: it read "adopted another dog named Scout" as contradicting "adopted a dog named Buddy" and issued two DELETEs plus an ADD. The RL manager issued one UPDATE.
  - LoCoMo with LLaMA-3.1-8B: Mem0 F1 30.41 / J 45.68 vs Memory-R1-GRPO F1 45.02 / J 62.74.
  - Ablation removing the RL-trained manager (GRPO): F1 45.0→37.5, J 62.7→52.9.
  - Backbones: LLaMA-3.1-8B-Instruct and Qwen-2.5 (3B/7B/14B). **Qwen use is forbidden in this project; the LLaMA results stand alone.**
  - Source: [arXiv 2508.19828 HTML v5](https://arxiv.org/html/2508.19828v5)
- **Mem0** (arXiv 2504.19413): extract → update pipeline. Update prompt (verbatim, `mem0/configs/prompts.py`): "You are a smart memory manager which controls the memory of a system. You can perform four operations: (1) add into the memory, (2) update the memory, (3) delete from the memory, and (4) no change." and "**Delete**: If the retrieved facts contain information that contradicts the information present in the memory, then you have to delete it." Reported results: 26% relative LLM-judge improvement over OpenAI memory, 91% lower p95 latency, and >90% token savings vs full context — [arXiv 2504.19413](https://arxiv.org/abs/2504.19413); [mem0ai/mem0](https://github.com/mem0ai/mem0)
- **LightMem** (Fang et al., ICLR 2026; arXiv 2510.18866):
  - Design: new entries are stored with timestamps for immediate "soft" updates. Re-organization, de-duplication and abstraction are deferred to offline "sleep-time".
  - LongMemEval: +2.09%–6.40% accuracy over the strongest baseline with GPT.
  - LoCoMo: +6.10%–29.29%.
  - Total tokens up to 38× lower (GPT) including offline work; online-only up to 105.9× lower.
  - Sleep-time benefit is shown in case studies; no isolated ablation number was found.
  - Also reports Qwen results (forbidden here; GPT results stand alone).
  - Versions differ (v1 figures differ from v4).
  - Source: [arXiv 2510.18866 v4](https://arxiv.org/html/2510.18866v4)

### Inferences
- Memory-R1's Buddy/Scout failure is a direct cautionary case for changed facts. A prompted organizer can over-apply "contradiction → delete". Additive facts (second dog) need UPDATE; true replacements (Danny→Shira) need replace. The organizer's prompt should spell out that difference with examples.

### Gaps
- Auto-Dreamer's base models, exact scores, and any inline-vs-offline comparison were not available from the abstract.
- No 2025–2026 paper found isolates "same model, same prompt, inline vs separate offline organizer" as the only variable.

## 6. Does a separate organizer session beat inline memory updates?

### Takeaway
The evidence leans toward a separate, background organizer. But it comes from design rationales, ablations of trained managers, and efficiency numbers. No clean head-to-head study was found. Production systems converge on a hybrid: the main agent may jot critical facts inline, and a separate pass consolidates, de-duplicates and replaces stale facts in place, often versioned or written to a copy.

### Cited Findings
- Attention cost of inline writes: "logging notes in the moment inevitably draws Claude's attention away from its main task … dreaming can push memory creation to the background" — [Anthropic Engineering](https://anthropic.com/engineering/components-of-agent-memory)
- Offline consolidation keeps improving as more sessions are fed in: 13%→48% of graded criteria going from 2 to 128 sessions — [Anthropic Engineering](https://anthropic.com/engineering/components-of-agent-memory)
- Incremental inline writes accumulate "duplicates, contradictions, and stale entries", which is the stated reason dreams exist — [Claude Docs: Dreams](https://platform.claude.com/docs/en/managed-agents/dreams)
- Hot-path memory "adds perceptible latency" and "one more obstacle". Background reflection gives "higher recall" without "adding complexity to the agent's tool choice decisions" — [LangMem conceptual guide](https://github.com/langchain-ai/langmem/blob/main/docs/docs/concepts/conceptual_guide.md)
- A dedicated trained manager beats having none: GRPO F1 45.0 vs 37.5 without the RL manager (LLaMA-3.1-8B) — [Memory-R1](https://arxiv.org/html/2508.19828v5)
- A learned offline consolidator beats prompted and fixed memory baselines by 7 points with 12× less memory — [Auto-Dreamer](https://arxiv.org/abs/2605.20616)
- Deferred (sleep-time) consolidation cuts online cost sharply (up to 105.9× fewer online tokens) while accuracy improves — [LightMem](https://arxiv.org/html/2510.18866v4)
- Sleep-time compute: ~5x less test-time compute at equal accuracy; gains depend on predictability — [arXiv 2504.13171](https://arxiv.org/abs/2504.13171)
- Practitioner convergence:
  - Letta strips memory-edit tools from the primary when sleep-time is on — [letta archive constants.py](https://github.com/letta-ai/letta/tree/archive)
  - Letta Code batches reflection every 25 steps — [letta-code](https://github.com/letta-ai/letta-code)
  - Hermes keeps an inline tool plus a forked reviewer every 10 turns — [hermes-agent](https://github.com/NousResearch/hermes-agent)
- Counterpoint and risk: a background reviewer without strict rules hoarded and misfiled facts (wrote the same lesson to both stores until full; saved trait guesses as facts) — [hermes-agent background_review.py comments](https://github.com/NousResearch/hermes-agent). Concurrent writers lost facts (72% vs 100% with single ownership) — [Anthropic Engineering](https://anthropic.com/engineering/components-of-agent-memory)

### Inferences
- Design pattern most supported across sources, for "Danny quit → Shira handles CS":
  1. A separate organizer reads the new transcript plus the current memory.
  2. It edits the existing line in place (replace or rethink), with an absolute date. It does not append a new ledger entry.
  3. It keeps history outside the live memory (git commits in Letta Code, the untouched input store in Anthropic dreams, `.bak` in reported Claude Code auto-dream).
  4. It runs batched (every N turns or when idle), with one writer per region.
- Every system that discusses it explicitly rejects an append-only ledger as the live memory: Letta Code "not an append to a log", Hermes "do not append 'UPDATE: actually...'", Anthropic dreams "replaced with the latest value". The ledger or event log survives only as raw history (transcripts, commits), which the organizer reads from.

### Gaps
- No controlled experiment found that holds the model and prompt fixed and varies only inline vs separate-session updating on a changing-facts benchmark. This is a real gap and a candidate experiment for this project.
