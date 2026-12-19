# RL / SFT for learned memory management, and Nous Research's Atropos

Researched 2026-12-19. Scope: can a ~8B Llama-3.1-family model learn add/update/delete/no-op (or Hermes-style add/patch/remove) from logged trajectories, and which rewards need no answer key.

## 1. Memory-R1: exact setup

### Takeaway
Memory-R1 is the most direct precedent. It trains an ADD/UPDATE/DELETE/NOOP Memory Manager on **LLaMA-3.1-8B-Instruct** with PPO/GRPO from only **152 QA pairs**. Its reward is **exact match against gold answers**, so it is an oracle reward: not allowed inside our sleep loop, possible only as a flagged offline one-time step.

### Cited Findings
- Two agents. A Memory Manager picks ADD, UPDATE, DELETE or NOOP per extracted fact. An Answer Agent filters retrieved memories and answers. Both are fine-tuned with PPO or GRPO — [arXiv 2508.19828v5](https://arxiv.org/html/2508.19828v5)
- Backbones: LLaMA-3.1-8B-Instruct, plus Qwen-2.5-Instruct at 3B, 7B and 14B. Headline comparisons use LLaMA-3.1-8B and Qwen-2.5-7B. The LLaMA results are usable for us; the Qwen results are not (project rule) — [arXiv 2508.19828v5](https://arxiv.org/html/2508.19828v5)
- Data: 152 training QA pairs, 81 validation and 1,307 test questions, all from LoCoMo (adversarial subset excluded). MSC and LongMemEval are used only zero-shot — [arXiv 2508.19828v5](https://arxiv.org/html/2508.19828v5)
- Memory Manager reward: exact match of the **frozen** Answer Agent's answer (computed from the updated memory bank) against the gold answer. An LLM-judge reward was tried; it favoured verbose answers and scored lower on F1 and BLEU-1 — [arXiv 2508.19828v5](https://arxiv.org/html/2508.19828v5)
- Training setup:
  - verl framework, batch size 128, prompt length up to 4096 tokens, response length up to 2048.
  - PPO learning rates: actor 1e-6, critic 1e-5.
  - Hardware: mostly 4×H100 80GB (8×H100 for 14B).
  - Wall-clock training time was not in the part of the paper I read.
  - [arXiv 2508.19828v5](https://arxiv.org/html/2508.19828v5)
- LoCoMo overall results, LLaMA-3.1-8B (F1 / BLEU-1 / LLM-judge) — [arXiv 2508.19828v5](https://arxiv.org/html/2508.19828v5):

  | Method | F1 | BLEU-1 | Judge |
  |---|---|---|---|
  | Mem0 | 30.41 | 22.22 | 45.68 |
  | A-Mem | 29.20 | 24.40 | 44.76 |
  | MemoryOS | 35.04 | 27.99 | 48.20 |
  | Memory-SFT (behaviour cloning from GPT-5 trajectories) | 42.81 | 32.98 | 58.76 |
  | Memory-R1-PPO | 41.05 | 32.91 | 57.54 |
  | Memory-R1-GRPO | 45.02 | 37.51 | 62.74 |

- Knowledge-update category (LongMemEval, zero-shot), LLaMA-3.1-8B, F1 / BLEU-1 / Judge — [arXiv 2508.19828v5](https://arxiv.org/html/2508.19828v5):
  - Base: 36.0 / 27.9 / 51.3
  - PPO: 46.4 / 43.1 / 55.1
  - GRPO: 38.5 / 35.5 / 52.6

  So on knowledge updates, GRPO adds little for LLaMA. The bigger gain comes from PPO.
- The paper's headline relative gains changed between versions (v1/v2 vs v4/v5) because the evaluation setup changed. Cite the version used — [search summary of arXiv versions](https://arxiv.org/abs/2508.19828v4)
- Code: the extracted paper text gave no official repository link. A third-party framework, MemFactory, claims built-in support for Memory-R1 — [MemFactory arXiv 2603.29493](https://arxiv.org/html/2603.29493v2)

### Inferences
- The key design to copy is **"reward the manager by whether a frozen reader can answer from the edited memory."** The manager is trained only through the downstream answer.
- Gold answers can be swapped for **self-generated quiz answers taken from the raw log**, which the model sees while writing the quiz but not while answering. That matches our existing self-quiz gate. No paper verifies this swap for Memory-R1 specifically (see section 3).
- Memory-SFT (distilling a strong teacher's operations) comes close to RL: 42.8 vs 45.0 F1. A cheap first step could be SFT on operations chosen by a strong teacher in the Claude Code session, run offline and flagged. That still uses an outside model as teacher; whether it counts as an "oracle" is the owner's call.
- 152 examples on 4×H100 suggests a one-time offline run is affordable. GPU-hours are not reported, so I cannot give a cost.

### Gaps
- Exact GPU-hours and wall-clock time for Memory-R1 (not in the 100k characters read; the last 3k were not read).
- Whether official code exists (abstract page not checked directly).
- Whether the gain holds on Hermes's free-text MEMORY.md (patch/remove on text spans) rather than Memory-R1's fact-entry store. No paper tests a notes-file format like Hermes's.

## 2. Other 2025–2026 RL-for-memory work

### Takeaway
Every strong result uses **answer-key rewards (EM or an LLM judge against gold answers)**, and nearly all run on **Qwen** backbones. Memory-R1 is the only one with a published Llama-3.1-8B result. Gains are real: +8 to +15 points over Mem0/A-Mem-style prompting.

### Cited Findings
- **Mem-α** (arXiv 2509.25911, Sept 2025):
  - Model and training: Qwen3-4B, GRPO with no KL term, verl, 8 rollouts per group. Qwen3-8B was tried and performed worse — [arXiv 2509.25911](https://arxiv.org/html/2509.25911v1)
  - Memory: core memory (a single paragraph, update only), plus semantic and episodic memory (insert, update, delete) — [arXiv 2509.25911](https://arxiv.org/html/2509.25911v1)
  - Reward: r = QA accuracy (reference answers via a frozen Qwen3-32B RAG reader) + tool-call success rate + β·compression + γ·operation validity (Qwen3-32B as LLM judge) — [arXiv 2509.25911](https://arxiv.org/html/2509.25911v1)
  - Data and compute: 562 training instances (from 4,139), up to about 30k tokens each. 32×H100 for about 3 days, roughly 2,300 GPU-hours (my estimate), 205 steps — [arXiv 2509.25911](https://arxiv.org/html/2509.25911v1)
  - Results: MemoryAgentBench average 0.592, vs long-context 0.461, RAG-top2 0.502, MemAgent 0.198, MEM1 0.071. Trained on about 30k tokens, it generalizes to about 474k. Code, data and model: [github.com/wangyu-ustc/Mem-alpha](https://github.com/wangyu-ustc/Mem-alpha) — [arXiv 2509.25911](https://arxiv.org/html/2509.25911v1)
  - Results exist only for Qwen, which we cannot use.
- **AgeMem** (arXiv 2601.01885, ACL 2026, Alibaba):
  - Model and tools: Qwen2.5-7B-Instruct and Qwen3-4B-Instruct; no Llama. Six tools: long-term Add/Update/Delete; short-term Retrieve/Summary/Filter — [arXiv 2601.01885](https://arxiv.org/html/2601.01885)
  - Training: step-wise GRPO over a 3-stage curriculum, on the HotpotQA training set only — [arXiv 2601.01885](https://arxiv.org/html/2601.01885)
  - Reward: an LLM judge scores the answer (0–1), plus context and memory-quality terms (LLM-scored) — [arXiv 2601.01885](https://arxiv.org/html/2601.01885)
  - Results: 5-benchmark average 41.96 vs Mem0 37.14 (Qwen2.5-7B); 54.31 vs A-Mem 45.74 (Qwen3-4B). RL adds about 8.5 points over the same system without RL — [arXiv 2601.01885](https://arxiv.org/html/2601.01885)
  - Code is built on Trinity-RFT: [github.com/y1y5/AgeMem](https://github.com/y1y5/AgeMem) — [search result](https://github.com/y1y5/AgeMem)
  - Results exist only for Qwen.
- **Memory as Action / MemAct** (arXiv 2510.12635, ACL Findings 2026): in-context delete/insert editing of the agent's own working context, trained with a new algorithm, DCPO, that splits trajectories at each edit. Their RL-trained 14B matches models 16× larger with 51% shorter context. Code: github.com/ADaM-BJTU/MemAct — [arXiv 2510.12635](https://arxiv.org/html/2510.12635v2). This is working-memory curation, not a persistent notes file; I did not verify the backbone.
- **MEM1** (arXiv 2506.15841, MIT; NeurIPS 2025 workshop, ICLR 2026): the agent rewrites one internal state per turn, trained with RL on the task reward only, with no memory-specific reward. MEM1-7B gets 3.5× the performance at 3.7× less memory than Qwen2.5-14B-Instruct on 16-objective multi-hop QA — [arXiv 2506.15841](https://arxiv.org/html/2506.15841v2). Qwen-based.
- **MemAgent and ReSum**: my search returned no sourced details. From memory, not verified this session: MemAgent (arXiv 2507.02259) is an overwrite-memory RL reader on Qwen2.5; ReSum (arXiv 2509.13313) is periodic summarization for web agents on Qwen-based models. Treat as unverified.
- **ReasoningBank** (Google, ICLR 2026):
  - Not RL, but a no-ground-truth memory method. After each task the agent judges its own trajectory with an LLM judge and extracts success insights or failure lessons as memory items — [Google Research blog](https://research.google/blog/reasoningbank-enabling-agents-to-learn-from-experience/)
  - Results: +8.3 points success on WebArena and +4.6 on SWE-Bench-Verified vs a memory-free agent, with Gemini-2.5-Flash — [Google Research blog](https://research.google/blog/reasoningbank-enabling-agents-to-learn-from-experience/)
  - Counter-evidence: an independent study found 52.9% (Gemini) and 59.5% (GPT) of entries labelled "success" came from trajectories the real evaluator marked failed — [arXiv 2606.15017 (snippet only, not verified)](https://arxiv.org/pdf/2606.15017)

### Inferences
- If we must use non-Chinese models, Memory-R1's LLaMA-3.1-8B row is the only direct evidence. Mem-α (Qwen3-4B) and AgeMem show the method generalizes across designs, but give no Llama numbers.
- Mem-α's two reward terms that need no answer key, **tool-call success** and **compression**, are cheap and gate-compatible. Its "validity" term needs a judge model.

### Gaps
- No 2025–2026 paper found that trains a **Llama-3.1-8B / Hermes-3-8B** memory manager on its **own deployment logs**.
- MemAgent and ReSum details are unverified.

## 3. Self-supervised rewards (no external answer key)

### Takeaway
There is now direct evidence that **self-supervised memory rewards work**. MemTrain (June 2026) masks entities in raw text and rewards the model for recovering them after several rounds of memory updates. With no labels it lifts memory-QA from about 21% to 45–56%, and it adds up to +17.7 points when followed by normal training. This is the closest published analogue to our held-out self-quiz gate. Its results exist only on Qwen.

### Cited Findings
- **MemTrain** (arXiv 2606.03197; Peking University + Samsung Research Beijing) — [arXiv 2606.03197](https://arxiv.org/pdf/2606.03197):
  - Two proxy tasks over **unlabelled** Wikipedia:
    1. End-to-end masked reconstruction: recover masked entities after multiple memory-update rounds.
    2. Intermediate memory recall (IMR): reconstruct masked earlier information from intermediate memory states.
  - Trained jointly with GRPO.
  - Setup: verl, KL 1e-3, DAPO-style filtering of all-0 / all-1 groups, 8k context (1k reserved for memory), batch 32, G=8 rollouts, 300 steps, lr 1e-6, about 30k documents of 24k–40k tokens.
  - Backbones: Qwen3-4B-Instruct-2507 and Qwen2.5-7B-Instruct only.
  - "MemTrain alone ... trained entirely without labeled supervision" raises average performance from 21.97% to 56.15% (Qwen3-4B) and from 20.80% to 45.41% (Qwen2.5-7B).
  - As initialization before MemAgent/MEM1 post-training: up to +17.67 points.
  - Ablation: dropping IMR lowers the average from 70.31% to 63.28%. The end-to-end reward alone "does not provide sufficient supervision for identifying and preserving critical information."
- **RWML** (Reinforcement World Model Learning, arXiv 2602.05842): rewards an agent for predicting next states, scored by semantic similarity to what actually happened, using the agent's own interactions — [arXiv 2602.05842](https://arxiv.org/html/2602.05842v1). Self-supervised, but not about memory.
- **Next-query prediction** (OnePred, arXiv 2605.23668): rewards memory by how well it predicts the user's actual next query. That needs only the log, but the paper scores it with an LLM judge, and the reward reaches earlier memory updates only through a broadcast trajectory-level advantage — [search snippet, not opened](https://arxiv.org/pdf/2605.23668)
- An open Atropos feature request asks for a "ground-truth-free reward" via execution-score calibration. It shows interest; nothing was built — [Atropos issue #480](https://github.com/NousResearch/atropos/issues/480)
- **Self-judged success** (ReasoningBank) works on average, but labels are noisy: more than half of "success" labels were wrong in one independent check (section 2).

### Inferences
- **Recommended reward for us (gate-compatible):** "predict held-out parts of the same day's log from memory only." It needs no outside answer key. Concretely:
  - Take a day's Hermes trajectory, mask or hold out later turns or facts, and let the manager edit MEMORY.md from the earlier part.
  - A **frozen** base model then answers cloze questions about the held-out facts, reading only the edited memory.
  - Reward = cloze accuracy (string match on the masked entity), plus tool-call success and minus memory length (Mem-α terms), plus a retention term (old cloze items still answerable).

  This is MemTrain's objective transplanted onto our own logs. It fits the "held-out self-quiz + retention" rule if the cloze items are produced mechanically (masking), not by the tested model.
- Knowledge updates need a specific twist: cloze items where the **later** value is correct (old fact masked out, new fact asked). Otherwise the reward favours append-only memory. This is an inference; no paper isolates it.
- Weak point: string-match cloze rewards reward verbatim copying. MemTrain's compression limit (1k-token memory) is what forces real selection, so a hard size cap on MEMORY.md is needed.

### Gaps
- No paper found that applies MemTrain-style self-supervision to a **Llama** model or to a **free-text notes file** with patch/remove.
- No evidence yet on whether self-supervised rewards specifically improve **contradiction handling** (update/delete), as opposed to retention.

## 4. Atropos: what it is, Hermes link, trainers, GPUs

### Takeaway
Atropos is Nous's async RL **environment microservice** framework: environments score rollouts and a separate trainer consumes them. **The repo was archived on 4 July 2026 (read-only, no further fixes)**. The **current hermes-agent code (15 Dec 2026 clone) no longer ships the RL/Atropos environments or tools**; only a docs link and a doctor warning remain. Building on Atropos today means building on unmaintained code.

### Cited Findings
- Architecture — [github.com/NousResearch/atropos](https://github.com/NousResearch/atropos):
  - An API server (`run-api`, port 8000) queues scored data and serves batches.
  - Environments run as separate services and POST scored groups to `/scored_data`.
  - The trainer is external and pulls batches from `/batch`.
  - ManagedServer is recommended for token and logprob tracking.
- Trainers: a bundled example trainer, Axolotl (plugin), and Tinker (tinker-atropos). verl is not mentioned — [github.com/NousResearch/atropos](https://github.com/NousResearch/atropos)
- Environments: GSM8K, MMLU, games, RLAIF/judge, multi-turn deepresearch, code (MBPP/HumanEval), multimodal, and **tool calling** (`tool_calling_server.py`, reported BFCL parallel 10%→46% and simple 21%→51.75%). **No memory environment is listed** — [github.com/NousResearch/atropos](https://github.com/NousResearch/atropos)
- Offline modes: `atropos-sft-gen` (SFT data with rejection sampling), `atropos-dpo-gen`, `process` (inference-only rollouts to JSONL plus HTML), `evaluate`, `view-run` — [github.com/NousResearch/atropos](https://github.com/NousResearch/atropos)
- GPUs: writing and testing environments needs no GPU. A GPU is needed only for local vLLM/SGLang inference or training. Needs Python 3.10+ and an OpenAI-compatible endpoint — [github.com/NousResearch/atropos](https://github.com/NousResearch/atropos)
- Archived "by the owner on Jul 4, 2026"; no official successor found. A community fork exists (c0wb0yp0tat0/atropos) — [search results](https://github.com/NousResearch/atropos/activity); [fork](https://github.com/c0wb0yp0tat0/atropos)
- Hermes integration as it was (third-party mirrors and docs, not the official site):
  - `HermesAgentBaseEnv` extended `atroposlib.BaseEnv`.
  - Training was GRPO + LoRA through Tinker (cloud), with rl_* agent tools, and needed `TINKER_API_KEY` and `WANDB_API_KEY`.
  - One fork's README said the RL integration was "not yet functional."
  - [DeepWiki](https://deepwiki.com/NousResearch/hermes-agent/10.5-rl-training-environments); [hermesagent.org.cn mirror](https://hermesagent.org.cn/en/docs/user-guide/features/rl-training)
- Local clone check (hermes-agent at /tmp/claude-0/s/442390396837/scratchpad/hermes, commit dated 15 Dec 2026):
  - No `environments/` folder, no rl_* tools, no `atroposlib` dependency, no `rl-training.md` feature doc.
  - Remaining traces: the learning-path doc still links to Atropos; `hermes_cli/doctor_platform.py:456` warns "Python 3.11+ recommended for RL Training tools (tinker requires >= 3.11)"; CONTRIBUTING.md lists atroposlib/tinker in its SHA-pinning table.
  - Source: local inspection, this session.
- Trajectories still exist natively — local docs `apps/docs/content/en/developer-guide/trajectory-format.md`:
  - `save_trajectories` writes ShareGPT JSONL (`trajectory_samples.jsonl` / `failed_trajectories.jsonl`) with from = system/human/gpt/tool.
  - `batch_runner.py` adds tool_stats and completed/partial flags.
- Hermes's memory tool (local `tools/memory_tool.py`):
  - Offers `add`, `patch`, `remove` and a batch `operations` list. `replace` is no longer offered to the model.
  - Background-review forks are **blocked from patch/remove (add only)**, a fail-closed gate (#105921).
  - Relevance: by default, Hermes's own unattended review can never delete or correct a stale fact.
- **hermes-agent-self-evolution** (separate Nous repo):
  - Uses DSPy + GEPA prompt evolution over skills, tool descriptions and prompts, using execution traces or session history as eval data.
  - It changes prompts and text, not weights. Roughly $2–10 per run via API calls (secondary source).
  - Skills (phase 1) are the only implemented part.
  - [GitHub](https://github.com/NousResearch/hermes-agent-self-evolution); [dev.to summary](https://dev.to/docdavkitty/hermes-agent-self-evolution-nous-research-ships-genetic-prompt-optimization-with-dspy-gepa-2i3g)
- **Hermes 4 training** used Atropos for rejection sampling against roughly 1,000 task-specific verifiers, including an agentic tool-use environment with interleaved reasoning and tool calls. This is synthetic, verifier-filtered data, not the deployed agent's own trajectories. Scale figures conflict between secondary sources (about 5M samples / 19B tokens vs about 60B tokens) — [Hermes 4 report arXiv 2508.18255](https://www.arxiv.org/pdf/2508.18255); [dev.to analysis](https://dev.to/ji_ai/dataforge-atropos-and-a-30k-token-guillotine-reverse-engineering-hermes-4s-training-stack-4fpa)

### Inferences
- Atropos is an environment and rollout API plus scoring; it does not train by itself. Our memory reward (section 3) could be written as an Atropos `BaseEnv`. But with the repo archived and Hermes having removed its integration, verl or TRL directly is the lower-risk path. Memory-R1, Mem-α and MemTrain all used **verl**.
- The useful Hermes-native assets are (a) the ShareGPT trajectory dump and (b) the memory tool's add/patch/remove schema. These are the training data and action space. Atropos is optional.
- Nobody publicly reports training a Hermes-Agent model on **its own** deployment trajectories. Nous's "self-evolution" is prompt-level (GEPA), not weight-level.

### Gaps
- The official Hermes docs host (hermes-agent.nousresearch.com) was blocked by this session's network, so I could not read the official RL page or confirm when or why RL was removed. It has to be allowed in network settings to check.
- Why Atropos was archived, and whether Nous moved to another internal framework: not found.
- Whether Tinker supports Llama-3.1-8B / Hermes-3-8B LoRA today: not verified.

## 5. Cost and practicality for an 8B memory manager

### Takeaway
Reported compute ranges from **4×H100** (Memory-R1, LLaMA-3.1-8B, 152 examples; time not stated) to **about 2,300 H100-hours** (Mem-α, 4B, 30k-token episodes). A one-time offline LoRA/GRPO run on an 8B model with short episodes is plausibly tens of GPU-hours. That figure is an inference, not reported.

### Cited Findings
- Memory-R1: 4×H100 80GB for 3B–8B, 8×H100 for 14B; batch 128; 4k prompt / 2k response — [arXiv 2508.19828v5](https://arxiv.org/html/2508.19828v5)
- Mem-α: 32×H100 × about 3 days, 205 steps, batch 32 — [arXiv 2509.25911](https://arxiv.org/html/2509.25911v1)
- MemTrain: 300 GRPO steps, batch 32 × 8 rollouts × 8 IMR samples, 8k context; GPU count not extracted — [arXiv 2606.03197](https://arxiv.org/pdf/2606.03197)
- AgeMem: compute not stated — [arXiv 2601.01885](https://arxiv.org/html/2601.01885)

### Inferences
- Cost is driven by episode length: Mem-α's 30k-token episodes vs Memory-R1's 4k prompts. One Hermes day of facts fits in short episodes, so Memory-R1-scale compute is the better guide.
- A nightly RL run is unlikely to be affordable or stable. Offline one-time training (flagged) plus a nightly self-supervised **gate** is the realistic split.
- Order of attack, cheapest first:
  1. Prompt-level (GEPA-style) tuning of the memory instructions, scored by the self-quiz.
  2. Rejection-sampling SFT: sample N memory edits, keep those that score best on the masked-cloze reward. This is Atropos's `sft-gen` idea, doable with plain scripts.
  3. GRPO with LoRA via verl.

### Gaps
- No reported GPU-hours for any Llama-3.1-8B memory-manager RL run.
- No cost figure for Tinker-based Hermes RL.
