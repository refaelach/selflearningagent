# Harness choice for pre-built role agents (office manager first)

Researched 19 Dec 2026. Re-judged from scratch; the 15 Dec reasons (trajectory export, Atropos) were ignored.

## Bottom line

No candidate gives safe multi-tenancy inside one process. Hermes and OpenClaw both say in their security docs: one install = one trust boundary; isolate tenants with separate containers or OS users. So we build the multi-tenant layer ourselves either way. The real choice:
- **(a)** a ready-made assistant (channels, cron, approvals included), run as one container per tenant; or
- **(b)** a library, with the platform written by us.

## Ranked top 3

1. **Hermes Agent, one sandboxed container per tenant (keep it).** It is Python and MIT. It has a clean `MemoryProvider` plug-in for our fact log, and the built-in 2,200-char memory can be switched off. It has the best business channel set, including the **official WhatsApp Business Cloud API**, and it is already wired into our repo.
2. **A thin runtime of our own on Pydantic AI (v2).** True multi-tenancy, because we own the tenant id end to end. OpenTelemetry tracing is native, which suits the "measured savings" dashboard, and tool approval and durable runs are built in. Cost: we build channels, cron and calendar ourselves. OpenAI Agents SDK is a close substitute.
3. **OpenClaw (+ OpenClaw Enterprise once it reaches 1.0).** Biggest community and richest ops features: audit ledger, OTel/Prometheus plug-ins, memory slot, cron, approvals, and a Kubernetes control plane for tenants. Downsides are real (see below).

Not recommended:
- **Letta.** Its V1 server is retired and moved to an `archive` branch; the successor, Letta Code, is a CLI harness.
- **Claude Agent SDK.** Claude only, under Anthropic Commercial Terms, so it cannot reach the local 24B goal.
- **NanoClaw.** Good container-per-group design, but it is built on the Claude Agent SDK and is TypeScript.
- **Goose.** A desktop/CLI agent with no server mode.
- **smolagents.** A small code-agent library.

## Criteria table

Ratings: ✅ good, 🟡 partial, ❌ weak. Stars were read from GitHub on 19 Dec 2026 and are rough signals only.

| Candidate | Multi-tenancy | Pluggable memory + nightly job | Model-agnostic (vLLM LoRA, Bedrock) | Office-manager readiness | Measurement | Ops / business |
|---|---|---|---|---|---|---|
| **Hermes Agent** (Python, MIT, 274k★, v1.0.6) | 🟡 Per-tenant container required: "Profiles are not tenants" (SECURITY.md) | ✅ `MemoryProvider` ABC (prefetch, sync_turn, on_session_end, on_pre_compress…); built-in memory can be turned off; cron built in | ✅ Any OpenAI-compatible endpoint; per-profile model = per-tenant LoRA name. 🟡 Enforces a **64K context floor** | ✅ WhatsApp Cloud API (official) + Baileys, email, Slack, Teams, Telegram; Google Workspace skill; approvals; cron | 🟡 `/usage` cost tracking; Langfuse as a plug-in; no "intervention" metric | ✅ Python, very active. ❌ 8 VulDB CVEs in 2026 (max CVSS 7.3); VulDB says the vendor did not reply |
| **Own runtime on Pydantic AI** (Python, MIT, 22k★) | ✅ We own it | ✅ Our store is just a tool/dependency; Harness memory pkg is pre-1.0 | ✅ OpenAI-compatible, Bedrock, Ollama | ❌ No channels, calendar or cron: build or borrow | ✅ OTel-native (Logfire or any backend) | ✅ Python, MIT, fast releases; most engineering effort |
| **OpenClaw** (TypeScript, MIT, 396k★, 2026.12.15) | 🟡 "One trust boundary per gateway"; session tools see all sessions by default. OCE adds tenants but is pre-1.0 (518★) | 🟡 Exclusive memory slot (`registerMemoryCapability`); **Dreaming removed after 2026.12.15** | ✅ Many providers incl. vLLM. 🟡 ~17K-token system prompt reported; recommended list includes Chinese models (pin an allowlist) | 🟡 Many channels, but **WhatsApp is Baileys only** (unofficial, ban risk); IMAP email; cron; approvals | ✅ Metadata audit ledger, OTel + Prometheus plug-ins | ❌ TypeScript; many 2026 CVEs (one 9.9); 135k exposed instances reported |
| **OpenAI Agents SDK** (Python, MIT, 31k★) | ✅ Library, we own tenancy | ✅ Sessions (SQLAlchemy/Redis/Mongo) + memory pages | ✅ Chat Completions, LiteLLM/any-llm | ❌ No channels | ✅ Built-in tracing (OpenAI backend by default; can be redirected) | ✅ Active; OpenAI-first design |
| **LangGraph** (Python, MIT, 47k★) | ✅ Library; Store namespaces per user | ✅ Store + checkpointer interfaces | ✅ Via LangChain models | ❌ No channels | 🟡 Best with LangSmith (paid) | ✅ Mature; heavier abstractions |
| **Google ADK** (Python, Apache, 23k★) | ✅ Library; session/memory services | ✅ Memory-service interface (from 2025 docs, not re-checked) | 🟡 Gemini-optimised; others via LiteLLM | ❌ No channels | ✅ Built-in eval of trajectories | ✅ Bi-weekly releases |
| **CrewAI** (Python, MIT, 62k★) | 🟡 Library | 🟡 Memory not clearly pluggable | ✅ LiteLLM | ❌ | 🟡 Paid AMP; **telemetry on by default** | 🟡 Role-play abstraction is a poor fit |
| **Mastra** (TypeScript, 30k★) | 🟡 Library | ✅ Observational memory, storage adapters | ✅ | ❌ | ✅ Evals + observability | ❌ TypeScript; `ee/` code needs a paid licence |
| **smolagents** (Python, Apache, 31k★) | ❌ | ❌ Log-only memory | ✅ | ❌ | ❌ | 🟡 Slow (1.1k commits, big backlog) |
| **Goose** (Rust, Apache, 58k★, Linux Foundation AAIF) | ❌ Desktop/CLI | 🟡 | ✅ 85+ providers | 🟡 Recipes + cron scheduler | ❌ | ✅ Foundation-governed |
| **Letta** (Apache, 26k★) | ❌ V1 server retired | 🟡 Letta Code has `/sleeptime` | 🟡 | ❌ | ❌ | ❌ Direction changed |
| **Claude Agent SDK** (8.8k★) | 🟡 | 🟡 | ❌ Claude only (Anthropic, Bedrock, Vertex, Foundry) | 🟡 | 🟡 | ❌ Commercial Terms govern use |
| **NanoClaw** (TypeScript, MIT, 31k★) | ✅ Container per group | 🟡 Per-group folder memory | 🟡 Claude by default; local via OpenCode add-on | 🟡 Many channels; WhatsApp via Baileys | ❌ | 🟡 Small core, TypeScript |
| **Bedrock AgentCore** (managed, not open source) | ✅ MicroVM per session; memory namespaced per `actorId` | ✅ Self-managed memory strategies; or bring our own | ✅ Harness takes OpenAI-compatible `apiBase` (so our vLLM) | ❌ No channels | ✅ CloudWatch/OTel | 🟡 Runtime is in **Tel Aviv (il-central-1)**; Harness is not; usage-based pricing |
| **Strands / Agno / MS Agent Framework** (2026 options) | 🟡 Libraries/runtimes | 🟡 | ✅ | ❌ | ✅ OTel | Not studied in depth |

## Points that matter for our plug-ins

- **Per-tenant LoRA works with any harness except the Claude Agent SDK.** vLLM serves each adapter under its own model name, so the harness only needs a per-tenant model id. The real limits sit in vLLM: adapter paging and routing. No harness-side tenant isolation for adapters was found.
- **Text dreaming must be our own code.** OpenClaw removed Dreaming after release 2026.12.15 (docs/concepts/memory.md on main). Upgrades delete its machine files. Don't build on it.
- **Hermes 64K floor vs DictaLM.** DictaLM 3.0 24B context is 65K native per its report, but 32K per Featherless. If it is really 32K, Hermes refuses to start. Mistral Small 3.x (128K) is fine.
- **24B tool calling is unproven.** Artificial Analysis (via OpenRouter) reports Mistral Small 3.2 at τ²-Telecom 29.5%. No harness-specific benchmark at 24B was found, and the homelab bake-offs are anecdotes. Big system prompts (Hermes, OpenClaw) hurt small models; a thin own runtime has the smallest prompt.

## Hebrew

- No harness-level Hebrew blockers found. Hebrew quality is a model question.
- Neither Hermes nor OpenClaw ships a Hebrew UI. OpenClaw's UI does right-to-left only for Arabic and Persian. This matters little, because customers will see our UI and their chat apps.
- Not tested: Hebrew tool-call arguments with DictaLM. Hebrew also uses more tokens per word, which raises cost per agent-month.

## Real back-office production use

- No verified case of an open-source harness replacing an office manager in production.
- Evidence is vendor blogs and anecdotes, for example a CFO claiming 70% lower back-office cost with an unnamed stack.
- Klarna's reported rehiring of humans is the counter-example.
- Treat "replaces a role" as our hypothesis to prove, not a market fact.

## What would change the ranking

- **OpenClaw Enterprise reaches 1.0 and OpenClaw adds the official WhatsApp Cloud API.** OpenClaw would then move to #1 for ops, despite TypeScript.
- **Tenant count grows past ~50–100.** One container per tenant gets costly or slow to run, and the own Pydantic AI runtime (#2) becomes #1. Container density was not measured.
- **The 24B models fail Hermes' long prompt in our tests.** Same move: favour a thin own runtime with fewer tools.
- **Hermes security responsiveness.** If Nous keeps not answering CVE reports, that hurts any customer-facing pitch.
- **AgentCore.** It is a hosting choice, not a harness. Any of the top 3 can run on AgentCore Runtime in Tel Aviv if data residency matters.

## Could not verify

- **Blocked sites.** These would not resolve from this session: hermes-agent.nousresearch.com, openclaw.ai, docs.letta.com, dev.to, docs.nvidia.com, c3.unu.edu. The GitHub API was blocked too, so release dates and cadence are missing.
- **What was used instead.** GitHub pages, shallow clones (OpenClaw main 9d889fd and Hermes main 0d5dd17, both 19 Dec 2026), AWS docs and search snippets.
- **CVE status.** CVE lists come from aggregators (VulDB, NVD, Feedly); patch status was not checked.
- **OCE tenant design.** How OpenClaw Enterprise isolates tenants is not in its README. One community site says "gateway per tenant + OPA"; that is unconfirmed.
- **Weak figures.** The Microsoft Agent Framework star count (427) looks wrong. The Google ADK and LangGraph memory interfaces are from older docs.
- **Vendor-run comparisons.** These were flagged and given little weight: LangChain, Composio, Hostinger/IONOS (hosting sellers) and the AWS blogs.
