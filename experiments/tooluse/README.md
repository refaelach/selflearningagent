# Tool-use pilot: does sleep make the agent better at office work done through tools?

The office manager's own list (from the partner's family office, a staffing company for foreign
construction workers) gave four processes: medical forms, workers who ran away, salary advances
and month-end payroll. `days.py` turns them into five workdays.

- `office.py`: the company's systems as 12 ordinary tools: Medical WhatsApp group, inbox and
  email, workers sheet, the authority's departure report, Rav-Kav passes and health policies,
  payroll and reminders. Realistic replies and errors; nothing tells the agent they are not real.
  All people and numbers are made up. `office_plugin/` plugs them into Hermes as an ordinary
  plugin (stock Hermes shows plugin tools through its tool_search bridge).
- `days.py`: what arrives each morning, what the office manager (Orly) writes, WhatsApp style
  (typos, small talk, corrections), and the answer key (written in the Claude Code session).
  Each process is explained once; later days only say "handle the inbox". Graded on the
  office's state, not on what the agent says. `CHATTER_REVIEW.md` lists it all for review.
- `run.py`: two arms, both full stock Hermes (every default tool, SOUL.md with the company's
  identity line, background memory/skill review, past-chat search, default compression), each
  agent as its own Unix user. The dreamer arm adds the dreamer plugin. Five days, exams on
  days 3 and 5 in fresh sessions on a copy of the office and home.
- The night (dreamer) is started by Hermes itself: when the day's session ends, the dreamer
  plugin hands the whole session to the model server, which sleeps on what the world told the
  agent (the manager's messages, the group, emails, the authority's replies) and practises the
  agent's own tool calls that worked (`sleepcycle/toolpractice.py`). A held-out share of those
  calls gates the new adapter. No answer key in the night.

Known limits, before any result:
- A call that runs without error can still be wrong. Practice repeats it.
- 5 days and 14 exam tasks is a pilot: too small for a significance test on its own.
- Practice examples use a short system prompt (role line + only the tools called that day), not
  Hermes's full one, to fit the 4096-token training length.

```
python experiments/tooluse/run.py --out /opt/run/tooluse
```

## Results

Four runs on one g6e.xlarge (L40S). The first three were stopped early; all are reported.

| Run | What happened |
|---|---|
| v2 | Day 1: 0/7 for both. Office tools hidden behind Hermes's tool_search bridge; the agent guessed argument names and every write failed. Stopped. Fix: tool_search off for both arms. |
| v2b | Tools worked (4 writes), but Hermes stamped the real date (Dec 2026) while the office lives in Jan 2027. Stopped. Fix: office clock for both arms. |
| v2c | Day 1: hermes 1/7, dreamer 0/7. Night 1 kept an adapter (recall 0 -> 0.6). Day 2: dreamer 0/10 vs hermes 4/10; it called a tool that does not exist, handed work to background helpers, ran code. Night 2 ran out of GPU memory. Stopped. Fixes: behaviour gate, token budget per micro-batch. |
| v2d | Full 5 days, below. |

v2d, office tasks solved (graded on the office's state):

| Day | hermes | dreamer | Night before (dreamer) |
|---|---|---|---|
| 1 | 1/7 | 0/7 | none yet |
| 2 | 4/10 | 1/10 | night 1 kept nothing |
| 3 | 1/6 | 1/6 | night 2 kept nothing |
| Exam day 3 | 0/5 | 1/5 | night 3 kept an adapter, recall 0.1 -> 0.4 |
| 4 | 0/11 | 0/11 | night 4 kept nothing |
| 5 | 0/4 | 0/4 | |
| Exam day 5 | 1/14 | 1/14 | night 5 kept an adapter, recall 0.08 -> 0.15 |

Totals over the five workdays: hermes 6/38, dreamer 2/38. Exams: hermes 1/19, dreamer 2/19
(paired test p = 1.0 on both exams). No measurable gain from sleep.

What the run shows:
- **Noise.** On days 1-2 the dreamer had no adapter, so both arms were the same agent; they
  still scored 1 vs 0 and 4 vs 1. One day's score says little.
- **Behaviour gate works.** It rejected at least 7 candidates over 5 nights (lowest score 0.0); no made-up
  tool appeared on any day. Two nights (3 and 5) kept an adapter.
- **The agent model is the bottleneck.** In the day-5 exam the plain agent answered 6 of 14
  tasks with "no worker with serial 12345": it made up an ID instead of searching by name.
  Neither arm can learn the office through tools it cannot drive.
- **Side effect of the kept adapters: the dreamer got passive.** Days 4-5: 0 tool calls.
  Exam day 5: 10 calls vs 17, and answers like "You should add an 800 NIS advance" instead of
  adding it. Likely cause: what the night trains on is mostly spoken answers (quiz, dreams),
  and only 0-2 tool calls a day. The gate's 4-6 probes per night are too few to catch it (night
  3 passed at 0.83; on day 4's requests the same adapter agreed with base on 2 of 4).
- **Reliability.** One dreamer exam reply was empty after retries (slow server, client gave up).
- **General knowledge** (570 MMLU questions): base 64.7%, after night 3 65.1%, after night 5 62.8%.

## Next: v3, a stronger agent model

Same pilot, both arms on Mistral Small 3.1 24B (owner approved 2026-12-21) instead of Hermes 3 8B:
`--agent mistral-small-3.1-24b`. Served and trained in 4-bit (QLoRA, language model only).
Tool calls keep the text protocol the server already speaks (signatures in the system prompt,
`<tool_call>` JSON out; a native `[TOOL_CALLS]` list is read too). Before day 1 the run checks
that the model calls the office tools in that form (`tool_smoke.json`) and stops if not. Hermes
waits up to an hour per reply (both arms). Behaviour probes now carry over from earlier days (up
to 30), so the gate sees more than one day's 4-10 requests.
