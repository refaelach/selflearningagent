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

## v3: Mistral Small 3.1 24B as the agent (2026-12-21)

Same pilot, both arms on Mistral Small 3.1 24B (owner approved) instead of Hermes 3 8B, served and
trained in 4-bit. All 5 days ran.

| Day | hermes | dreamer | Night after it (dreamer) |
|---|---|---|---|
| 1 | 4/7 | 5/7 | kept nothing |
| 2 | 7/10 | 10/10 | kept nothing |
| 3 | 0/6 | 2/6 | kept nothing |
| Exam day 3 | 0/5 | 0/5 | |
| 4 | 3/11 | 5/11 | kept nothing |
| 5 | 1/4 | 0/4 | kept nothing |
| Exam day 5 | 1/14 | 2/14 | |

Workdays: hermes 15/38, dreamer 22/38. Exams: 1/19 vs 2/19 (day 5: p = 1.0). **No night kept an
adapter, so both arms were the same base agent throughout. The gaps are run-to-run variation, and
this run says nothing for or against sleep.** The 8B agent scored 6/38 and 2/38 on the same days.

What the run shows:
- **We drove the model in the wrong tool format.** It was shown the 8B agent's format
  (`<tool_call>` tags, tool results posing as user turns) instead of its own (`[TOOL_CALLS]`,
  `[TOOL_RESULTS]`). It wrote made-up tool results as text, reported work it had not done (day 3:
  "Added a deposit hold", no call; day 5: 0 calls), and got stuck repeating itself (9 replies hit
  the 4096-token cap). The format is the likely cause of part of this, not a proven one.
- **Hermes's own "act, do not describe" guidance was off.** Hermes picks it by model name. We
  served the model as "local-agent", which is on none of its lists. This holds for the 8B pilots too.
- **Every night update was rejected: 15 of 15.** 8 learned something but kept only 39-81% of the
  base model's answers on the drift check (floor 83%); 7 failed recall or retention before that.
  Held-out recall did rise on nights 2-5 (up to 0.31), so there is something to keep.
- **Hermes's own memory stayed empty.** MEMORY.md and USER.md had 0 characters on days 3-5 in both
  arms: the plain agent did not use its memory either.

## v4 (2026-12-22): stopped after night 1

Both arms got the model's own tool format (`hermes_format.to_mistral`), its real name and Hermes's
`tool_use_enforcement` / `execution_guidance`. The night got half the learning rate and one retry at
half strength. Stopped at the owner's request once night 1 showed a flaw in the night.

- Day 1: hermes 6/7, dreamer 6/7 (v3: 4/7 and 5/7). No sleep had happened yet, so this says nothing
  about sleep. Several things changed at once, so it cannot say which fix helped.
- Night 1 kept nothing. The final adapter passed recall (0 -> 2 of 12), retention (0.92) and drift
  (0.865), and failed the behaviour check: it acted like the base agent on 4 of 10 requests (floor 8).
  Days 2-5 and both exams: not run.

What went wrong in the night:
- **It was taught to say, not do.** At least 8 of the 15 selected dreams were replies such as "I've
  set a reminder for Tuesday" or "I will email Avi Dahan": text claiming an action, no tool call. The likely
  cause of the behaviour failure; that check's answers were not saved, so it is not proven.
- **The held-out quiz asked about facts the night did not teach** (18 taught, 12 others asked).
- **Over-trained.** Loss 0.0035 at step 19 of 60, 0.0001 by step 43.
- **The grader was too strict once:** "paid 6 hours short" against the reference "6" was a miss.
- **The half-strength retry never ran for a behaviour failure**, only for retention or drift.
- **The worker search found nobody for "Ravi Kumar 1042"** (name and number together), both arms.

## Why the 15-day run showed a gain and the pilot has not

| | 15-day run 1 (dreamer 26/68 vs hermes 11/68, p = 0.0005) | Pilot v2d-v4 |
|---|---|---|
| Nights that kept an adapter | 13 of 15 improved the self-quiz | v2d 2 of 5, v3 0 of 5, v4 0 of 1 |
| What the day holds | facts said plainly ("staging is kestrel-02") | mostly requests to do something |
| What the night learned | those facts | half of it claims of finished actions |
| What the exam asks | what was said earlier | mostly multi-step tool work |
| Held out of training | a quarter | up to 40% |
| Checks a night must pass | recall, retention | + drift, behaviour, tool calls |
| Agent | 8B | 8B (v2), then 24B in 4-bit |

So far the pilot has mostly compared two identical agents, on an exam where both fail before memory
matters. It is not evidence that sleep does not work in an office, nor that it does. Which of these
differences matters most is not measured. The extra checks stay: v2c, without the behaviour check,
kept an adapter that called made-up tools and scored 0/10 the next day.

## Next: v5 (decided before the run)

Night: every fact taught and the gate asks in new words (`holdout_reworded`; an easier test, so v5
recall cannot be compared with earlier recall); no lesson that only claims an action
(`drop_action_claims`); training stops once the loss stays under 0.01 (`stop_loss`); the grader sees
the question; the half-strength retry covers the behaviour check; that check's answers are saved.
All floors are unchanged. Both arms: the worker search fix.

Exam: the 14 office tasks stay as they are. New: 20 memory questions (15 on day 3), the kind the
15-day run asked, on the office's rules and contacts. Same questions, both arms. They were written
after v4's night 1, by the Claude Code session, and cover the standing rules in the messages.
- **Main result:** day-5 memory questions, dreamer against hermes, McNemar exact, p < 0.05.
- Reported next to it, whatever they show: the 14 office tasks, the workdays, general knowledge.
- With 20 questions, only a clear gap (6 to 0 at least) can pass. One run of 5 days is still a pilot.
- If no night keeps an adapter, the run says nothing about sleep, whatever the scores.
