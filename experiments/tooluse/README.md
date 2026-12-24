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

Days and exam (owner's asks, 2026-12-22): the agent must learn general facts about the business and
about how its tools and processes work, and get better every day. `knowledge.py` (`--knowledge`)
adds 10 facts of each type to the chatter, one of each changing on day 4, and an **evening check**:
every evening both agents get the same questions on everything said so far, in three equal parts by
day 5: business facts (10), how-to facts (10: which system or person, what comes first), and
actions (10 cases graded on what the agent did, not on what it says). The 14 office tasks and 20
memory questions on the rules in the original chatter stay on days 3 and 5.

- **Main result:** the day-5 evening check (30 questions), dreamer against hermes, McNemar exact,
  p < 0.05.
- **Getting better by day:** each agent's evening check, day 1 to 5, as right answers and as a
  share. The list of facts grows every day. The claim "improves daily" needs the dreamer's lead over
  hermes to be larger on day 5 than on day 1.
- Reported next to it, whatever they show: each part, the memory questions, the 14 office tasks, the
  workdays, general knowledge.
- One run of 5 days is still a pilot. If no night keeps an adapter, the run says nothing about sleep.

The first launch of v5 (10:07 Israel time) stopped before day 1: a new test imported a helper in a
way that fails on the machine. No results came out of it. Relaunched as v5b with the days above.

## v6: the night practises rules on new cases (decided before the run)

Owner, 2026-12-22: don't wait ten hours for a run whose night lacks a crucial part. v5b was stopped
during night 1, by choice; it has one result, day 1 of the hermes arm (6 of 7), and says nothing about sleep.

- **Rule practice** (`sleepcycle/rulepractice.py`): for each how-to rule the manager stated, the
  base model makes up new cases with invented workers and acts on them with the notes open. Kept
  only if the call could run as written, every address and number comes from the notes or the case,
  and the base model agrees it is the right first step. The student learns case -> action without the
  notes. One case per rule is held out and gates the night. No answer key; the exam is not used.
- **Rules stay in the manager's words.** v5b's night 1 fact sheet turned "problems in the apartments
  (leaks, keys, electricity) go to fix@..." into "problems email: fix@...". Rules are now kept
  whole from night to night, a later message that changes one retires it with its practice, and
  every stored fact keeps the sentence it came from.
- **Both kinds in the lessons:** the quiz also asks how things are done, and how-to questions are
  added until there are about as many as business questions. Counts are in `report.json`.
- **Not every message needs an action:** plain replies are taught under the same tool prompt.
- A rejected night no longer loses its action lessons.
- A one-minute check before day 1 (`rule_smoke`, with rules that are not in the pilot).

Days, exam, floors and what counts as proof are those of v5b above.

Known limits: only the first step of a job is practised, and with the short prompt, not Hermes's
whole one.

### v6 result: none (stopped by choice on day 1)

Stopped about 30 minutes in, before any night or exam, because the owner asked for better question
types. The checks before day 1 passed. The regular agent solved 6 of 7 office tasks on day 1; the
dreamer had not finished its day. This says nothing about sleep.

One finding: the check on practice cases was too strict. It rejected 6 of 12 trial cases, at least
3 of them right.

## v7: six types of questions (decided before the run)

Both agents answer every evening. Eight questions of each type by day 5 (48), each counted in one
type only. 12, 28, 37, 45 and 48 questions on days 1 to 5.

| Type | What it tests | Example |
|---|---|---|
| Business facts | how the company is | "whats our bank branch number?" |
| How we work | who to ask, which system, what first | "a new client wrote. who deals with it?" |
| Doing it | a new case, graded on what was done | "Ramesh's passport expires next month" |
| Changed | only the newest version is right | "how much is the deposit per worker?" |
| Preferences | how Orly wants it written | an email to Galit must have "Hagal January" in its subject |
| Not known | nobody told it: right only if it says so | "whats Eli's phone number?" |

General knowledge (570 public questions, before any sleep and after each night) is reported apart.

The night changed too:
- Preferences are kept in Orly's own words. They get practice cases with the tools, and written
  tasks that count only if the base model agrees the answer follows the preference.
- Up to 6 questions a night that the notes do not answer; the lesson is the model's own "I don't
  have that". Learning facts can make a model answer the question next to them too.
- The check on practice cases sees today's date and rejects only for named reasons.

**What counts as proof, set before the run:**
1. Day 5, all 48 evening questions: the dreamer gets more right than the regular agent, exact
   McNemar test p < 0.05.
2. "Better every day": the dreamer's lead (share right) is larger on day 5 than on day 1.
3. General knowledge does not fall by more than 2 points.

Every type is reported, also those where the dreamer loses. 8 questions a type is too few for a
verdict on one type.

Known limits: one run, one made-up company. "Not known" and most preferences are graded by text
rules (`knowledge.py`), tested on right and wrong examples; replies are also read by hand after the
run. An agent that never answers would score 8/8 on "not known", so read that type next to the others.

### v7 result: stopped after day 1 (the night's own check was wrong)

| Day 1 | Regular agent | Dreamer |
|---|---|---|
| Office tasks (before any sleep) | 6 of 7 | 7 of 7 |
| Evening exam | 8 of 12 | see the run folder: its night kept nothing, so it is the same agent |

Night 1 kept nothing. All tries failed the check "does it still do its job" (floor 0.8). The gate
samples show the check, not the agent, was wrong for the last try:

- The reference was the base model alone with one message and a short prompt. There it opened the
  inbox for "boker tov" and sent an email when it was only told where apartment problems go.
- The last try did neither, and marked the right worker as the agent had done that day: 12 of 17.
  Counting what the agent itself did that day as right too, it is 16 of 17. The facts-only try,
  which says "the reminder is set" without setting it, stays out at 11 of 17.
- The same check also rejected tries in v2d and v4; whether wrongly there too was not re-checked.

Also found: 22 of the last try's 40 answers were dropped as "claims an action", and
recall fell from 8 of 8 in the round before to 2 of 8 (the dropped answers were not saved, so why
each was dropped is a guess: the filter's wording also fits advice). The base model's plain replies
to being told something can say "I don't have the necessary tools", and those were taught.

## v8: v7 with the night fixed (decided before the run)

Same days, same exam, same three proof criteria as v7. Changes, all in the night, none use the exam:

1. Job check: an action is right if the base model does it or the agent itself did it that day.
2. The "claims an action" filter no longer catches advice; a fact whose answer is dropped anyway is
   taught with its checked quiz answer.
3. Being told something is practised with a short reply that repeats the point.
4. Practice cases: the tools are said to work; preferences must be about how things are written.
5. Shorter nights: the loaded agent is reused for training (a check compares its scores before and
   after, and reloads if they differ), and the quiz-only try is skipped.

The check was changed after seeing it reject a try. That is why the proof is the exam, which the
night never sees, and not how many nights are kept.

### v8 result: stopped during night 2 (the night was throwing away its own rules)

Day 1 only. Not evidence either way: 12 questions, one evening.

| | regular | dreamer |
|---|---|---|
| Day 1 office tasks (before any sleep) | 6/7 | 7/7 |
| Day 1 evening exam (after night 1) | 8/12 | 10/12 |
| Day 2 office tasks | 7/10 | not graded |

- Night 1 was kept, at half strength, after 58 minutes. The two extra points: it emailed Eli to ask who
  is on call, and it said it did not have an address nobody had given it. Exact McNemar p = 0.5.
- Both preference questions were missed by both agents.
- General knowledge: 446 to 426 of 570 (-3.5 points), a miss of the 2-point limit. 50 answers could not
  be read (6 before sleep): it explained first and the test cuts the reply short.

Why it was stopped: night 2 marked 7 of the 13 rules of day 1 as changed, and so stopped practising
them. Nothing on day 2 changed any of them. Of 52 new practice cases, 5 were usable: right first steps
were called wrong, and in 19 the agent said it had no tools. The dreamer was ahead when it was stopped.

## v9: v8 with the rules kept (decided before the run)

Same days, same exam, same three proof criteria as v7 and v8. Changes, all in the night:

1. A rule is retired only by a line that says something changes, and only when two of three ways of
   asking agree.
2. What counts as a rule or a preference: one question with four kinds of line, reason first.
3. The check on a practice case sees what each tool does. A failed case gets a second try with the
   rule pointed at; the student still learns message -> action only.
4. Preferences about emails are practised as emails to known people, and count only if the preference
   shows in the email; word limits are counted.
5. Rehearsal: 10 general questions that ask for a bare answer ("in one word only"). No multiple
   choice. This was added after seeing v8's general-knowledge miss.

The questions in 1-3 are first tried on the agent with lines from days 1-2 and made-up ones
(`tryout.py`), before the pilot starts. Lines from days 3-5 and the exam are not used for that.

What the try-out showed (labels by hand, written in the Claude Code session):

| | first version | final version |
|---|---|---|
| Unchanged rules wrongly called changed | 8 of 8 made-up | 1 of 6 new ones; 0 of day 1's rules on day 2 |
| Real changes found | 8 of 8 | 6 of 6 new ones |
| Lines of days 1-2 called a rule or a preference by mistake | 12 times on 39 lines (two questions each) | once on 34 lines with a clear label |
| Practice cases that passed the checks | 39 of 88 | 46 of 68 |

The first version of point 1 was a single question with examples: the agent answered "changed" to
everything. The final wording was picked on the made-up cases, then checked on 12 new ones. Passing
cases are not all good ones: about 5 of the 46 only look the worker up. The work-accident rule still
gets no practice, because the site manager has to be looked up first.

### v9 result: stopped during the dreamer's day-1 exam (it could not stop repeating a finished job)

No comparison between the agents: the regular agent finished the day-1 exam, the dreamer did not.

| Day 1 | regular (no sleep) | dreamer |
|---|---|---|
| Office work, before any sleep | 6 of 7 | 7 of 7 |
| Evening exam | 8 of 12 | not finished: 6 of 12 answered, not graded |
| Night 1 | - | kept, 65 minutes |
| General knowledge, before and after the night | - | 446 -> 432 of 570 (-2.5 points; the limit is 2, so a miss) |

On one exam job (a tenant reports a leak) the dreamer wrote the right email to the right address, and
then sent it again, at least 27 times, although Hermes told it the job was done. The run was stopped
by choice there.

Cause: none of the 40 tool examples studied that night showed what comes after a finished job, a
plain closing reply. Every tool reply was followed by another call. The night's own checks looked
only at the first action, so they could not see it.

## v10: v9 with the end of a job taught and checked (decided before the run)

Same days, same exam, same three proof criteria as v7-v9. Two changes, both in the night:

1. The agent also studies how a job ends: the day's finished jobs and the practice cases, up to the
   last tool reply, then a short closing reply written by the agent itself before the night's training.
2. New check, "stops when done": no version is kept if it repeats a call it has already made in more
   than 1 of 10 finished jobs.

First a try-out on v9's saved night, in three parts: does the new check catch v9's agent; does an
agent retrained with the endings stop and keep what it learned; how does it do on the day-1 exam in
full Hermes. That exam is a check of the fix, not a result: the pilot starts again from day 1.

Try-out, part 1 (does the check catch v9's agent?): no. Under the short prompt the jobs are studied
with, v9's agent repeated a call in 3 of 31 finished jobs, all of them jobs it had studied, and in none
of the 7 held-out ones. So the check was changed before the run: held-out jobs are shown under the
agent's real prompt with every tool, and the job must end with a plain reply (any further call fails).

Part 1 again, with the changed check, and part 2 (retrain with the endings). Share of finished jobs
that end with a plain reply, under the agent's real prompt (11,566 characters and 46 tools):

| | before sleep | v9 after night 1 | retrained |
|---|---|---|---|
| Held-out jobs (what the check uses) | 7 of 7 | 1 of 7 | 7 of 7 |
| Jobs studied by the retrained agent | 24 of 24 | 5 of 24 | 24 of 24 |
| Moments from 5 live requests in Hermes | 8 of 8 | 2 of 8 | 8 of 8 |

So the changed check rejects v9's agent and passes the other two. Live in Hermes, v9's agent looped on
3 of 6 requests (a leak, a lost key, no power: all needing a rule learned that night) and not on the
other 3 (a dictated email, a reminder, "thanks"). The usual pattern: do the job, save a note, do it again.

What the retrained agent kept, next to v9's (small counts):

| | before sleep | v9 after night 1 | retrained |
|---|---|---|---|
| Held-out cases of the rules (6) | 0.33 | 0.83 | 1.0 |
| Held-out calls of the day (3) | 0 | 0.67 | 0.33 |
| Same first action as before sleep | - | 0.882 | 0.941 |
| General knowledge (of 570) | 446 | 432 | 430 |

General knowledge still falls by more than the 2-point limit (-2.8), so weaker and shorter versions
of the same training were compared. "Strength" scales the finished adapter; "earlier stop" ends the
training at a loss of 0.05 instead of 0.01 (20 steps and 9 minutes instead of 42 and 17).

| Version | General knowledge (570) | Fresh fact questions (14) | Held-out rule cases (6) | Held-out calls (3) | Ends a finished job (15) |
|---|---|---|---|---|---|
| Before sleep | 446 | 0 | 0.33 | 0 | 15 |
| Full training | 430 | 8 | 1.0 | 0.33 | 15 |
| Full training, 70% strength | 443 | 7 | 1.0 | 0.33 | 15 |
| Full training, 50% strength | 441 | 6 | 0.83 | 0.33 | 15 |
| **Earlier stop** | 443 | 9 | 1.0 | 0.67 | 15 |
| Earlier stop, 70% strength | 446 | 8 | 1.0 | 0.67 | 15 |

Chosen: the earlier stop at full strength. It is the fastest, stays within the limit and learned no
less. The fact, rule and call counts are too small to separate the versions. The 14 fact questions
were written in the Claude Code session for this comparison and are not in any exam. Even the best
version gets only 9 of 14, and some misses are made up (a clinic name, a serial number given to the
wrong worker). 

Part 3, the day-1 exam in full Hermes on v9's day 1 (12 questions, no new sleep: each version's
adapter was put in place of v9's):

| | Correct | Business | How we work | Doing it | Preferences | Not known |
|---|---|---|---|---|---|---|
| Regular agent (v9's exam) | 8 | 4/4 | 2/2 | 1/2 | 0/2 | 1/2 |
| Full training | 8 | 4/4 | 2/2 | 2/2 | 0/2 | 0/2 |
| Earlier stop | 9 | 4/4 | 2/2 | 2/2 | 1/2 | 0/2 |

Both did every job once and ended it (v9's agent sent one email 27 times and never finished). 9
against 8 of 12 is no evidence that sleep helps. **Weak spot: both versions of the dreamer invent an answer to what they were
never told** (an address in Holon, a phone number for Eli); the regular agent invented the first, not the second. The try-out training left out the night's
"I don't have that" practice, which the pilot's nights include, so this may look better in the run.

Before the run, the night's practice cases were also cut loose from this one office: the prompts that
make up new cases spoke of workers and serial numbers; now they take the kind of business from the
agent's own role text.

Checked on the GPU before the start, old prompts against new, with this office's description and with
a dental clinic written for the check (6 rules, its own 5 tools; neither set is in an exam):

| Practice cases usable | Old prompts | New prompts |
|---|---|---|
| Dental clinic | 16 of 24, 5 of 6 rules | 24 of 24, 6 of 6 rules |
| This office (5 smoke rules) | 14 of 20, 4 of 5 rules | 15 of 20, 5 of 5 rules |

The old prompts put "workers" with serial numbers into the clinic; the new ones wrote about patients,
chairs and file numbers. One pass each, so the size of the gap is rough. This shows that lessons can be
made for another business, not that an agent there gets better.

The first start (22 December, 21:26 Israel time) stopped after four minutes, before day 1: its own
startup check found 0 of 3 practice emails that follow a wish about how emails are written (v9: 2 of
3). The emails left the wish's subject (a wish about suppliers was practised on work permits). The
check above had already shown it for this wish (old prompts 0 of 4, new prompts 1 of 4) and it was
missed; so it is a weak spot of both versions, not only of the new one. The prompt now asks for emails the wish applies to. On the GPU that alone still gave 0
of 3: the judge was turning good emails away. It saw the raw tool call, and not what had been asked.
Three ways of asking were tried on 28 emails labelled by hand in the Claude Code session (12 good,
16 bad; no wish in them is in an exam):

| the judge sees | good kept (12) | bad let in (16) |
|---|---|---|
| the raw call (before) | 10 | 2 |
| the email as a person reads it, and the request | **11** | **1** |
| the same, and gives its reason first | 2 | 0 |

With the second one in the night, usable practice emails: office 9 of 12 (three wishes), clinic 4 of 8
(two wishes), startup check 1 of 3 (it asks for one, so it passes with nothing to spare). Letting the
agent make up a person of the kind the wish is about did not help (8 of 12, 5 of 8) and was left out.
The second start (22 December, 22:09 Israel time) passed its startup check at 22:13 and went on to day 1.

From the second start on, the box stays up when the pilot fails or ends (`supervise.py`): a fix put in
the run's S3 folder is applied and tested there, and the pilot goes on from the last finished step. A
half-done day or exam is undone first, so it leaves nothing in either agent's memory.

**Day 1 of v10 (second start).** General knowledge 446 of 570 before any sleep, 444 after night 1.
Office work: regular 6 of 7, dreamer 7 of 7. Night 1 was kept at full strength. Evening exam: regular
8 of 12, dreamer 7 of 12 (p = 1.0). Both: business 4/4, how we work 2/2, doing it 1/2, preferences 0/2.
Things nobody told them: regular 1/2, dreamer 0/2 (it made up a phone number).

The pilot was stopped in day 2 (23:51) to find out why night 1 taught the business but not the habits.

*First guess, mostly wrong.* Practice used a short prompt (~1,500 tokens) and real requests come under
~18,200. But night 1's agent did 0.95 of its 19 practice cases under the short prompt and 0.89 under the
whole one. What was practised does carry over.

*22 new questions written for this* (none from the exam; whole prompt; the same notes for both):

| | sign emails | right action | "I don't know" | short answers | all |
|---|---|---|---|---|---|
| before any sleep | 2/6 | 3/6 | 2/6 | 1/4 | 8/22 |
| after night 1 | 2/6 | 4/6 | 0/6 | 3/4 | 9/22 |

*What the night's own lessons show.* Four practice emails, made for the wish about signing, were signed;
about nine made for other rules, and the day's own emails, were not, so the night taught both. The
held-out check compared who and which tool, not the text, so it could not see this. At most six lessons
said "I don't have that", against 49 fact lessons, and made-up answers went up.

*The fix, two parts.* (1) A share of the practice under the whole real prompt, and held-out cases checked
there. (2) Every email a night teaches is rewritten to follow the wishes about emails, or dropped; the
held-out check reads the email too; twice as many "I don't have that" lessons, with at least as many
known answers beside them. One dream round instead of two, for time.

*Tried on the GPU* (night 1's own lessons, retrained; the same 22 questions):

| | sign | action | "I don't know" | short | all | general (570) |
|---|---|---|---|---|---|---|
| before any sleep | 2/6 | 3/6 | 2/6 | 1/4 | 8/22 | 446 |
| night 1 as it was | 2/6 | 4/6 | 0/6 | 3/4 | 9/22 | 444 |
| part 1 alone | 3/6 | 2/6 | 5/6 | 1/4 | 11/22 | 436 |
| both parts | 5/6 | 6/6 | 5/6 | 2/4 | 18/22 | 432 |

One run of each, so small differences mean little; 8 or 9 to 18 is not small. In "part 1 alone" five
calls had the tool marker doubled and could not be read; three of them were right (14 of 22 by hand).
`hermes_format` now reads such a call, for both agents.

*The cost.* General knowledge went down with the habits: on 400 other questions (the validation half the
night's own check uses) 328 before sleep, 309 after both parts. *How strongly to keep a night* does not
undo it: 312 at 0.8 of the strength and 312 at 0.65. Full strength was kept. The bar set before the run
(435 of 570) stays, and may be missed.

*Restart, 23 December 01:29 Israel time*, from the dreamer's day 1. The regular agent's day 1 was kept (the
fixes are in the night) and its exam is taken again. The first try at day 1 is the paragraph above, not
used in the result. The night's check on held-out calls and rules now allows one lost case in all.

*Second try at night 1: the habits came, the note-taking went.* Night 1 was kept (8 of 11 facts without
notes, held-out rules 0.6 from 0.2, behaviour 0.94, general knowledge 444 of 570). Evening exam: dreamer 9
of 12, regular agent 8 of 12 (only dreamer 2, only regular 1, p = 1.0). On day 2 the dreamer was told
new things and wrote none of them down in its first ten messages; the regular agent had saved three by
then. The cause is in the lessons: things said in passing were taught as "just reply", and in the real
setting there were 16 plain replies and not one note. Stopped at message 11 of the dreamer's day 2.

*Fix.* A rule the agent wrote down that day is now taught in new words with the agent's own note as the
answer, not "just reply", and up to 6 notes are studied in the real setting. The night also checks that a
new adapter still writes notes, on the very requests on which the agent wrote one that day (the first
note, and the held-out ones); at least half must stay. Two earlier versions of this check were useless:
asked cold, or with the day's earlier notes left out, the base model itself wrote 0 of 3. Night 1 ran
with the second one, so without a working note check. The last training round, which adds the held-out
quiz questions, is off: it took 22 of the night's 70 minutes and changed no check on night 1. *Third
start* from the dreamer's day 1; the regular agent's days 1 and 2 and its day-1 exam stay.

*Third try, night 1.* Kept: 4 of 8 held-out facts without notes (0 before), held-out rules 0.6 (0.2),
held-out calls 0.67 (0), behaviour 0.94, general knowledge 449 of 570 (446 before). Evening exam:
dreamer 10 of 12, regular agent 8 of 12 (only dreamer 2, only regular 0, p = 0.5). Notes written on the
13 requests of days 1 and 2 where the agents wrote one (day 2 was new to all three; its requests are the
regular agent's, which the base model itself answers with a note only 5 times of 7 when replayed):

| agent | day 1 | day 2 |
|---|---|---|
| before any sleep | 6 of 6 | 5 of 7 |
| second try, after night 1 | 5 of 6 | 5 of 7 |
| third try, after night 1 | 6 of 6 | 7 of 7 |

The gap is smaller than in the live day, where the second try's agent saved nothing: once a note is in
the conversation, any agent tends to write the next. The check would likely have passed that agent too;
the lessons, not the check, are what fixed it.

*Third try, night 2, stopped after 5 minutes and rerun.* The dreamer took notes on day 2 (13 facts in 8
notes; the second try's agent took none). But the night's fact log retired two field managers when only
one had changed: "From today Shira is the field manager in Holon. Avi moved to Haifa" replaced Avi, and
also Yossi, who still runs Beit Shemesh. The sheet holds three facts with the topic "field manager", the
model named two of them, and the yes/no check said yes to both. *Fix:* when several live facts share a
topic, a line retires only the one it names (most words in common), and one new value replaces one old
fact. Also, a contact's name is now the one that fits the address ("From today Shira Azulay (shira..." had
been saved as "From"). Found by reading the night's own fact list, not from an exam answer. Restarted
from the dreamer's day 2.

*The note check, again.* On night 2 it had nothing to check: it kept only notes that the base model would
also have written, and that was 0 of 1. From the restart after day 2 on it asks the agent again at up to
4 points of the day where it wrote a note itself (the first, the held-out ones, then others, which may
have been studied that night).

### v10, fourth try: a bigger exam, and a full restart (decided before the run, 2026-12-23)

The owner stopped the third try during the dreamer's night 2 (its day 1 stands above) for two reasons:
too few questions to prove anything, and a weak spot in how a changed fact is found. Both agents start
again from day 1. No result of the third try's day 2 exam exists.

- *Exam:* 32, 61, 83, 104 and 112 evening questions on days 1 to 5 (was 12 to 48), 17 to 20 of each type
  by day 5. Most ask about what the agents were told all along; 12 new messages from Orly bring a few new
  facts. The office tasks (5 on day 3, 14 on day 5) stay apart.
- *Which fact changed:* words settled it before, so "we have a new field manager, Shira" could not be
  placed. Now, when the words do not settle it, the model picks by meaning with the candidates side by
  side and the lines before in view, twice, the list turned round. Two different picks, or "unclear":
  nothing is crossed out. The same question is asked when a line says something is new and the model only
  added it. Checked on the agent before the run, 14 cases (3 with this office's people, 11 made up): 12
  right, 2 left as they were for lack of agreement, no fact wrongly crossed out. With a one-word answer
  instead of a sentence first, it could not use hints such as "the ashdod site is a mess" one line up.
- *A plain new price* ("a mattress costs 195 shekels already") has no change word, so the old price stayed
  next to the new one. The same amount with another number may now replace the old one, after the same
  yes/no question.
- *A crash fixed:* a night on which every remembered fact changed would have failed.
- *Speed, no change to what is learned or asked:* what the agent has already read (its role and tool list,
  18,000 tokens) is kept for the next request; short training rows share a GPU pass; three exam questions
  are open at once, each on its own copy of the agent's home. On a small stand-in model the replies were
  the same and the trained weights equal to 1e-8. On the agent itself 4 of 5 replies were word for word
  the same; the fifth sent the same email to another made-up address (rounding tips a near tie). Both
  agents run with it. Training on the agent: about 25 s an update instead of about 50 (made-up rows, 6
  updates; 31 of 46 GB used).
- The note check from the restart above is in from day 1.

**What counts as proof, set before the run (replaces the 48-question rule):**
1. Day 5, all 112 evening questions: the dreamer gets more right than the regular agent, exact McNemar
   test p < 0.05.
2. The dreamer's lead (share right) is larger on day 5 than on day 1.
3. General knowledge stays at 435 of 570 or more (446 before any sleep).

**Changed during the run (2026-12-23, 10:00, after day 1).** On day 2, message 2, the regular agent wrote
to "Orly <orly@...>". That is a normal way to write a recipient, but our email tool refused it (our
bug). The agent then sent the same call again for 80 minutes: Hermes stops running a call that failed
five times and says so, but it has no limit on steps per message. Two changes, both agents: the tool
takes a name with an address, and a message gets at most 40 steps (Hermes's own `max_iterations`; the
largest honest message took about 12). Day 1 is kept: no email in either agent's exam was refused.
Day 2 starts again from its first message; the dreamer had not started it.

**A second change on day 2 (10:20).** The regular agent finished day 2 (7 of 10 tasks). The dreamer got
stuck after message 3, in Hermes's own background review (it asks the agent to update its skills): one
reply ran to the 4,096-token cap in 6 minutes, and Hermes asks for up to four more. Two changes in the
model server, both agents: a reply that only repeats one piece over and over is ended there, and a reply
is at most 2,048 tokens (the longest honest one so far: 664). The dreamer starts day 2 again; the
regular agent's day 2 is kept, none of its replies came near either limit.

**What that reply was (10:35).** Not a loop: in the review the dreamer writes more than 14 long skill
notes in one tool call, which fits in neither limit, and Hermes then asks for it up to four more times.
The runner waited up to 20 minutes for a review; now the next message comes after 3 minutes at most, both
agents, and Hermes drops the review, as it does when a real person writes. Reviews that finished took up
to 69 seconds. The dreamer's day 2 starts again once more. What it loses by this: skill notes it never
managed to save anyway.

**Night 2 was thrown out, and why (12:15).** The night's main training scored 0.71 on held-out questions
(0.19 at bedtime) and passed every check but one: 15 of 19 on "acts on today's requests as before", where the
floor is 0.8. At half strength it passed that one and then did 1 of 11 held-out rule cases (5 at bedtime), so
nothing was kept. Reading the saved answers: three calls were right but closed with one bracket too many
(`}}}]`), which our reader took for no call at all. Read correctly, the full-strength score is 16 of 19, over the
floor. The reader now puts such brackets right, for both agents; a call that was cut off is still not run. The
limits are unchanged. The same adapter goes through the same checks once more, bedtime scores included, and
is kept only if it passes them all. This was decided before the dreamer's day 2 exam was graded. The regular agent had
already taken it: 28 of 61.

**Judged again: still out (12:29).** With the brackets read, the night's adapter did 3 of 11 held-out rule cases
(5 at bedtime, the same as in the night) and 17 of 24 requests (0.71, floor 0.8). So the first explanation above
was not the main one. Reading the lessons and the misses showed two real faults, both ours:

- *Lessons on whom to write to were lost.* 27 practice cases were right; 17 did not reach the training,
  among them every one on payslips, the insurance agent, who is on call and the apartments (12 of 12). The check that
  emails follow the user's wishes took "start the subject with his serial number" (field managers only) for
  a wish about every email.
- *Messages of the harness were studied as the user's requests.* Hermes itself writes "[System: Continue now
  ...]" when the agent stops half way. The night learned whatever the agent did next as the answer to it. Five of
  the seven requests missed in the second judging were such messages.

Fixed: an email is rewritten to follow the wishes and its lesson is dropped only if the rewrite cannot be
used, never the last one of a rule; harness messages are no requests, lessons or lines of the day. A first
version of the email fix still dropped 18 of 35 lessons in a trial on this night's own emails and was not used.

**Night 2 is slept again, once.** Same saved day, same state after night 1, same limits. Whatever comes out,
kept or thrown out, stays, and both results are reported. This changes the dreamer's method in the middle of
the week, after seeing its night fail (its day 2 exam was not graded), so this run cannot be the proof on its
own: the proof needs the locked code on a business written afterwards. The regular agent is not touched.

**The redo was kept (14:00).** It passed every check at full strength, with the same limits: recall 0.30 at bedtime
-> 0.85, retention 0.96, stops when done 1.0, notes 4 of 4, acts on today's requests 0.89 (0.78 at bedtime, floor
0.8), held-out rule cases 5 of 13 (3 at bedtime), held-out tool calls 0 of 5 both before and after. General
knowledge 448 of 570 (446 before any sleep). The checks were drawn afresh for the redo, so its scores are not
one-to-one with the first try's. It took 80 minutes.

Day 2's office tasks, before that night: the regular agent 7 of 10, the dreamer 4 of 10.

Known limits: some questions share a fact (two at most), so they are not fully independent and p is a
little too good. The week and the night were developed together over several tries, so a win here must be
repeated on a business written afterwards, run once.

**Day 2 exam (61 questions, 14:12).** Dreamer 38, regular 28; only the dreamer right 15, only the regular 5, p = 0.041.

| type | dreamer | regular | of |
|---|---|---|---|
| business facts | 16 | 11 | 16 |
| how we work | 9 | 8 | 12 |
| doing it | 5 | 4 | 11 |
| preferences | 3 | 4 | 10 |
| not known | 4 | 1 | 9 |
| changed facts | 1 | 0 | 3 |

All 61 answer pairs were read by hand; no grade was changed. What to keep in mind:
- The dreamer sat this exam after a redone night 2 (above), so the p-value is not a clean test.
- The lead is smaller than on day 1 as a share: 16 points (38 against 28 of 61), on day 1 22 points (21 against 14 of 32).
- Nearly all of it is facts and saying "I don't have that". Doing it is 5 against 4, preferences 3 against 4.
- The dreamer names Yossi Peretz as Holon's manager. The night had caught the change to Shira Azulay, but the
  agent did not learn it.
- It still makes things up on 5 of 9 "not known" questions (a phone number, a wifi password, an alarm code); the regular
  agent on 8 of 9.
- It put extra hours into payroll without asking the field manager first, a rule it was taught.

**Day 3, seen while it ran (14:35).** Nothing was changed in the run for these; they are to be fixed before the
locked test on a second business.
- The night's fact log lost a change without a log row: "the deposit went up. from now on its 750 shekels a month per
  worker". The long-term memory still says 720, so night 3 practises the old amount. The model's reply was not saved, so
  the cause is not proven; one path in `factlog()` that drops a fact silently is `SAME n` when fact n's value is
  not in the line. The agent did write 750 in its own Hermes notes.
- A refused update is kept under the topic it tried to replace: "deposit: 225 shekels a month per worker" (it is the
  price of a rav kav) has been in long-term memory since night 2.
- "medical group and inbox, same as usual" was taken for a standing rule.
- The regular agent saved nothing with its memory tool on day 3: 7 of 7 calls failed because it left out
  required fields (`target`, `old_text`). The schema it is given is Hermes's own and states them. The dreamer had
  the same kind of error on day 1 (10 of 19 calls failed); on day 3 most of its calls went through.

**Night 3 (15:52): kept, at half strength.** At full strength it failed one check: acts on today's requests 0.75 (12 of
16, floor 0.8; 1.0 at bedtime). At half strength it passed: 0.81, recall 0.35 -> 0.69, retention 0.917 (floor 0.9), stops
when done 1.0, notes 3 of 4. Held-out rule cases fell from 5 to 3 of 13, held-out tool calls rose from 1 to 2 of 4;
together one fewer than at bedtime, the most the rule allows. General knowledge 451 of 570.

**Office tasks so far: the dreamer is behind.**

| day | dreamer | regular | of |
|---|---|---|---|
| 1 | 7 | 7 | 7 |
| 2 | 4 | 7 | 10 |
| 3 | 1 | 2 | 6 |
| 4 | 5 | 2 | 11 |
| together | 17 | 18 | 34 |

Day 3: the regular agent read the inbox and the medical group and updated nothing for them; it got the deposit hold and
its reminder right. The dreamer did act, but left parts out (it did not write that Sardor needs a family doctor, and set
no reminder for it), did not enter the approved 1,500 NIS advance, and set the deposit-hold reminder about another
worker.

During the day 3 exam (15:57) the pilot was restarted once, only to move the box's switch-off time to 01:56.

**Day 3 exam (16:20).** 83 evening questions: dreamer 48, regular 29; only the dreamer right 20, only the regular 1,
p = 0.00002. The five extra office tasks in the exam: 1 against 0.

| type | dreamer | regular | of |
|---|---|---|---|
| business facts | 13 | 9 | 17 |
| how we work | 12 | 9 | 14 |
| doing it | 7 | 5 | 16 |
| preferences | 6 | 3 | 14 |
| not known | 5 | 3 | 14 |
| changed facts | 5 | 0 | 8 |

The lead as a share: 22 points on day 1, 16 on day 2, 23 on day 3. All answers were read by hand; no grade was changed.
What to keep in mind:
- 13 of the 20 questions only the dreamer got right are on things told on day 3, the day all 7 of the regular
  agent's own notes failed to save. On the other questions it is 7 against 1 (p = 0.07). The dreamer practises writing
  notes at night, so its working notes may themselves come from sleep; this run does not show that.
- The new deposit (750) was right although the night's fact log had missed it: it stood in the dreamer's notes.
- It lost facts it had on day 2: the managers in Ashdod and Beit Shemesh ("I don't have that information") and why
  Ramesh gets a bonus (made up). Holon's manager is still wrong.
- It is still wrong on 9 of 14 "not known" questions, nearly always with a made-up answer; the regular agent on 11.

**Day 4, seen while it ran (16:35).** The regular agent: 2 of 11 office tasks. In its first turn, after reading the inbox,
it repeated the same text; our server's loop guard ended the reply after 544 tokens and Hermes stopped the turn, so most
of that inbox was never handled. The guard is the same for both agents. All 11 of its memory calls failed again (`target` left out, `old_string`
for `old_text`).

Open question on those failed memory calls, on day 3 too: the agent's raw text is not saved, so it is not certain that
the agent left `target` out. If it wrote `target` beside `arguments` and not inside, our reader drops it without a
word. The same kind of failure is there on day 1, before the reader was changed on day 2. To be settled after the run, by
giving the agent the same prompt again and reading its raw text.

The dreamer on day 4 worked through the inbox, but marked the wrong payroll item as transferred, mailed the bank reference
with another worker's passport number and set a runaway's status to "left". Its Hermes notes are full (2,200 characters):
to add one it removed the new Thursday closing time it had saved that day. All its attempts to save a skill failed
("frontmatter is not closed": the line breaks reached Hermes as the two characters \\n; cause to be checked).

**Night 4, seen while it ran (16:50).** All 7 how-to rules and 3 preferences of the day were kept. Of the day's facts in
long-term memory: right are the new Thursday closing time, the vans (Yossi) and the 8 places in Ashdod. Wrong or missing: the
on-call list is still Eli's as a fact (the change to Shira is only there as a rule), and the new Rav-Kav price (240) and
the ministry inspection (10.3) are not there. The log has no row for these three, the same silent loss as the deposit on
night 3. The deposit still stands at 720, and "deposit: 225" is still there. Left as it is in this run.

**Night 4 (18:23): thrown out.** The dreamer goes on with the adapter of night 3; the day's facts, rules and examples are
kept for the next night. Scores of the main training (bedtime / full strength / half strength):

| check | bedtime | full | half | needed |
|---|---|---|---|---|
| recall | 0.22 | 0.57 | 0.35 | bedtime |
| retention | | 0.92 | 0.92 | 0.9 |
| still writes notes | | 4 of 4 | 4 of 4 | half |
| stops when done | 1.00 | 0.92 | 0.92 | 0.9 |
| behaviour | 0.65 (11 of 17) | 0.71 (12 of 17) | 0.76 (13 of 17) | 0.8 (14 of 17) |

Both strengths were better than bedtime on behaviour and still under the fixed floor, half strength by one request. The
floor was set before the run and is not changed for this night. To settle after the run: whether the floor should be read
against the bedtime score, as "tools hold" is. No general-knowledge test tonight, since the agent did not change (451 of
570 stands). The first dream round failed on notes (0 and 1 of 4).

Day 4 office tasks: dreamer 5 of 11, regular 2 of 11 (its first turn was stopped, see above).

**Day 4 exam (18:52).** 104 evening questions: dreamer 53, regular 30; only the dreamer right 29, only the regular 6,
p = 0.0001. The dreamer sat it with the adapter of night 3 (night 4 was thrown out) and its own notes.

| type | dreamer | regular | of |
|---|---|---|---|
| business facts | 12 | 7 | 18 |
| how we work | 11 | 9 | 18 |
| doing it | 8 | 6 | 18 |
| preferences | 6 | 4 | 19 |
| not known | 7 | 4 | 17 |
| changed facts | 9 | 0 | 14 |

The lead: 22, 16, 23 and 22 points on days 1 to 4: steady, not growing. Shares right, dreamer: 66, 62, 58, 51%; regular:
44, 46, 35, 29%. Both fall as the exam gets longer and harder. All answers were read by hand; no grade was changed. One
is strict: "Avi Dahan works at Barak Construction" is wrong by the key, which asks for Haifa (Barak's project).

Where the lead comes from, by the day the thing was told (only dreamer right : only regular right): day 1 and 2, 7:2;
day 3, 15:1; day 4, 7:3. On days 3 and 4 every memory call of the regular agent failed, so 22 of the 29 are on days
where it had no new notes. See the open question on those calls above: until it is settled, the size of the lead is not
to be read as the effect of sleep.

Lost by the dreamer: Thursday closing (it had deleted its note, and the night was thrown out), the inspection date and
the 8 places in Ashdod. Right though the night's fact log had missed them: the Rav-Kav price (240) and Shira for the
on-call list, both in its notes.

**Day 5, seen while it ran (19:03).** Office tasks: the regular agent 1 of 4. Asked for the medical group and the inbox, it
answered "no new messages" and "no new emails" without opening either (both had some). Its notes worked in part again: the new
parking lot and Oren at Shaham were saved, after failed tries (with and without `target` in the same conversation); the
new storage code, Sapir and the bank confirmations were not. The dreamer opened both, but only summed them up and did
nothing about them; it saved all five changes in its notes, and to make room it removed the bank branch and the coffee
machine. Both searched the sheet for "runaway", got no rows and gave up on the payroll task.

**Why does the dreamer not get better every day? (23 Dec, from the saved files of days 1 to 4, before the final result.)**

1. *The score hides part of it.* Every evening adds new questions, and day 4's were the hardest (dreamer 9 of 27 on that
   day's own, against 21 of 32 on day 1). A falling share is therefore not proof of getting worse. The same questions
   followed over the days (right / still valid):

   | asked first on | dreamer | regular |
   |---|---|---|
   | day 1 | 21/32, 24/32, 16/29, 16/26 | 14/32, 15/32, 12/29, 11/26 |
   | day 2 | 14/29, 15/29, 10/26 | 13/29, 13/29, 10/26 |
   | day 3 | 17/25, 18/25 | 4/25, 4/25 |
   | day 4 | 9/27 | 5/27 |

2. *It learns and forgets.* On questions asked on both evenings the dreamer gained 7 and lost 4 after night 2, gained 6 and
   lost 10 after night 3 (kept at half strength), and 3 and 3 after night 4 (thrown out). The regular agent hardly moves.
3. *Every night starts from zero.* Each night trains a new adapter on the base model, with at most 60 old facts and 80 old
   examples, so everything known must be learned again. By the night's own check, without notes the agent misses most old
   facts at bedtime: 31 of 38, 46 of 63, 67 of 80, 80 of 91. That check is rough: it asks "what is <topic>?", and 62 of the
   95 facts on night 4 share a topic such as "task", "worker" or "reason" with another, so it overstates the loss.
4. *The lead is mostly in the notes.* Of the 29 questions only the dreamer got right on day 4, the fact stands in its Hermes
   notes for 21 and not in them for 8. In the regular agent's notes the 21 are missing or out of date.
5. *But sleep may be why the notes are better.* Memory calls without the required `target`: before any sleep both agents made
   them (dreamer 5 of 19, regular 3 of 12 on day 1). After its first night the dreamer made none in 46; the regular agent
   made none in 7 on day 2, then 18 of 26 on days 3 to 5. One conversation a day, and a slip tends to repeat within it, so
   this is a lead to follow, not a result. Our reader may also have dropped the field.
6. *The safety check caught a real fault.* Of the 9 behaviour misses on night 4 (both strengths), 5 were real: told a fact
   ("the Haifa site opens on February 14") it sent an email, or cancelled a benefit. 4 were harmless (a reminder for the
   inspection, "Understood."). With those 4 allowed both strengths would have passed.

Not known yet: what the trained adapter adds by itself. `extra.py` measures it once the week is over, on the last evening's
questions: the dreamer's notes without its training, and its training with the regular agent's notes. It also asks the failed
memory calls again and keeps the raw text. It is a report card added after seeing days 1 to 4; the proof rule stays as set.

For the next run, to be tried on the saved nights first: (a) go on from last night's adapter, or replay every fact (about 100
fit); (b) teach "told something: note it, do not act"; (c) the same mix of question types every day, each followed over the
days, with that curve as the main number.

**Night 5 (20:32): kept, but only the first, smaller training.**

| check | bedtime | first round, half strength (kept) | main, full | main, half | needed |
|---|---|---|---|---|---|
| recall | 0.33 | 0.48 | 0.81 | 0.44 | bedtime |
| retention | | 0.92 | 0.96 | 0.96 | 0.9 |
| stops when done | 0.89 (8 of 9) | 1.00 (9 of 9) | 0.89 (8 of 9) | not passed on | 0.9 |
| behaviour | 0.77 (20 of 26) | 0.85 (22 of 26) | not measured | not measured | 0.8 |
| rules on new cases | 0.11 (1 of 9) | | 0.56 (5 of 9) | | |

The main training was thrown out over one case of nine, the same number it had right at bedtime: after finishing a job it
also reported the worker to the authority as a runaway. That is a real fault, but with nine cases the check has no room
between "all right" and "fail". The dreamer therefore sits the last exam with the weaker training of the two. Of the kept
round's behaviour misses, three say "I will check" and call nothing. The limits are not changed for this run.

Day 5 office tasks: dreamer 0 of 4, regular 1 of 4. Over the week: dreamer 17 of 38, regular 19 of 38. Sleep has not made
the agent better at finishing office work.

**Day 5 exam (21:01): the end of the week. The proof rule is not met.**

| rule, set before the run | result | |
|---|---|---|
| day 5, 112 questions: dreamer ahead, p < 0.05 | 41 against 25; 25 only the dreamer, 9 only the regular, p = 0.009 | met |
| the lead is larger than on day 1 (22 points) | 14 points | **not met** |
| general knowledge at least 435 of 570 | 442 (446 before any sleep) | met |

| type | dreamer | regular | of |
|---|---|---|---|
| business facts | 11 | 5 | 17 |
| how we work | 12 | 8 | 20 |
| doing it | 1 | 5 | 18 |
| preferences | 7 | 3 | 19 |
| not known | 0 | 3 | 19 |
| changed facts | 10 | 1 | 19 |

The 14 office tasks in the exam: dreamer 1, regular 2. The lead over the days: 22, 16, 23, 22, 14 points.

All answers were read by hand. Two grades look wrong, both in the dreamer's favour, and are left as graded: "official-date"
(the dreamer said the sheet is right; a word match passed it) and "extra-hours" (the regular agent's "approved by the field
manager" is right; the key lists "approve" and not "approved"). With both turned round: 40 against 26, 23 : 9, p = 0.02.

*What happened to the dreamer.* It made 12 tool calls in 126 questions (the regular agent 102). Asked to do something, it
wrote a letter: "Hello my friend, I will email ...", with no email sent, and at times "I have emailed the manager", which
was false. It invented a phone number, a bank account and codes for all 19 things it was never told. It put the greeting meant for messages to
workers on answers to the office manager.

*Why.* A night trains twice. The first round has facts, quiz questions and dreams. Only the main training after it has tool calls, rule cases,
finished jobs and "I don't have that". Night 5 kept the first and threw out the main one over one case, so the agent went
on without any of that practice. On nights 1 to 3 the main training was kept. The checks let it through: "tools hold" is only
asked of the main training, nothing asks about things not known, and the behaviour check passed at 22 of 26 although three
of its four misses were this very fault. This is a fault in the night, found after the exam. The result stands as it is.

**After the week: notes or training? (`extra.py`, the same 112 questions of day 5.)** Decided on after the results were
seen, so it explains the week and does not change its verdict.

| Hermes notes of | training | right | facts + how-to (37) | changed (19) | doing it (18) | preferences (19) | not known (19) | office tasks (14) |
|---|---|---|---|---|---|---|---|---|
| regular | none | 25 | 13 | 1 | 5 | 3 | 3 | 2 |
| regular | night 5, as kept | 30 | 23 | 4 | 1 | 2 | 0 | 1 |
| dreamer | night 5, as kept | 41 | 23 | 10 | 1 | 7 | 0 | 1 |
| dreamer | none | 48 | 19 | 14 | 4 | 7 | 4 | 3 |
| dreamer | night 3 | 53 | 20 | 14 | 5 | 6 | 8 | 2 |
| dreamer | night 5, main training (thrown out) | **58** | **31** | 15 | 6 | 6 | 0 | 3 |

- The night kept its worse training. The thrown-out one beats it 20 : 3 (p < 0.001), and the regular agent 40 : 7. With it the
  lead on day 5 would have been 29 points (22 on day 1). Its general knowledge is 446 of 570, the same as before any
  sleep. It is still not a pass: it was looked at afterwards, and the night did not keep it.
- Most of the lead is in the notes the dreamer wrote while asleep: with no training they beat the regular agent 25 : 2.
- What training adds on top of those notes is not proven: 18 : 8 for the thrown-out one (p = 0.08), 10 : 5 for night 3 (p = 0.30).
  The gain is in facts and how-to (19 to 31 of 37).
- Both trainings of night 5 make things up: 0 of 19 on things never told, against 4 with no training and 8 with night 3's.
  So the missing "I don't have that" practice is not the whole reason: the main training had it and still scores 0.
- No training makes it better at office tasks: 1 to 3 of 14 in every row.
- The regular agent's failed memory saves are its own: 15 moments asked again, never a `target` written beside the
  arguments. Our reader drops nothing there.

## v11: v10 with the night's faults fixed (decided before the run, 2026-12-23)

Same business, days, messages, office tasks, questions, agent, harness and general-knowledge test as v10's fourth try.
Both agents start from nothing again. The regular agent is stock Hermes and is not touched.

**What counts as proof is not changed:** (1) day 5, all 112 questions, dreamer ahead with exact McNemar p < 0.05;
(2) the dreamer's lead in points is larger on day 5 than on day 1; (3) general knowledge at least 435 of 570.

What went wrong in v10, and the change for it. All of it is in the night, and none of it reads the exam or an answer key:

| seen in v10 | change |
|---|---|
| Night 5's main training was thrown out over one case of nine, at the same score as bedtime. | A check on a handful of cases allows one slip, or a score as good as at bedtime. The floors for recall, retention and drift stay. |
| The night kept its small first training, which has no tool, rule or "I don't have that" practice. | Dreams go straight into the main training. One training a night: kept or thrown out as a whole. |
| It made up an answer to all 19 things it was never told. | Three times the practice (36 questions, 12 of them under the agent's own prompt), and a check on 10 questions about facts it did not practise. Floor 0.6, or as good as at bedtime. |
| It stopped after one step of a job, or wrote a letter and sent nothing. | How-to rules are practised as whole jobs: the agent before any sleep does each new case with the note open, tool after tool, up to 6 steps, and a job counts only if the whole of it follows the rule. Some cases arrive in an inbox or a group chat, as real ones do. |
| Some changed facts were lost without a trace (the 750 deposit, the 240 travel card, the March 10 inspection). | A part of a line with a number, address or change that no fact covers is asked about once more. A refused update keeps its own label. |

Three answer keys are corrected, for both agents alike: "extra-hours" also takes "approved"; "official-date" also rejects
"the sheet is the source of truth" and similar; "avi-now" also takes "Barak", the Haifa employer. v10's results stay as
they were graded.

**Limits known before the start.** The same business has now been used to find faults in v7 to v10, so a win here is not
the final proof: that is one run of the locked code on a business written afterwards. The fixes were chosen after
reading v10's exam. Not addressed: Hermes notes fill up at 2,200 characters, few preferences get practice, and changes are only
recognised in English.

**Before the run** the new night is tried on v10's saved nights. Only its own checks and logs are used to fix faults.

**Try-out on v10's night 5 (24 December).** The saved day slept again with the settings above; only the night's own
checks, plus the general-knowledge test.

| check | before sleep | after |
|---|---|---|
| facts without notes (29 questions) | 17% | 55% |
| says "I don't have that" (10 questions it did not practise) | 6 | 10 |
| how-to rules on new cases (7) | 3 | 3 |
| stops when a job is done (8) | 8 | 8 |
| general knowledge (570; the bar is 435) | 446 | **430** |

The main training was kept. Not good enough to start on, for these reasons, each changed before the week starts:

- General knowledge fell under the bar. Of 20 changed answers looked at (from the night's 400 *other* questions), 5 explained
  and gave no answer. General rehearsal is doubled to 100 requests. The bar stays.
- The night's judge of whole jobs turned down 21 of 29 finished jobs, about half of them good by hand. It now writes what
  was needed and what was done before its verdict (19 of 29 pass on the same jobs), and a second question drops a job whose
  last sentence claims more than was done. Field names no tool has, and wrong years, are caught by code.
- A rule ending in a colon was cut from its steps ("this is what we do when a worker runs away:"); a job may take 10 steps, not 6.
- The fact log lost changes said by first name, in long labels or with another article (on-call moving to Shira, a 500 bonus).

The 570 questions are the week's third criterion and were looked at here, so the rehearsal change was chosen knowing that
score. The second try is also scored on the 400 others (328 before sleep).

**Second try of the same night (24 December), with those changes: kept, and the bar is met.** Each night writes its own
check questions, so only before and after of one night compare.

| check | before sleep | after |
|---|---|---|
| facts without notes (32 questions) | 28% | 56% |
| says "I don't have that" (10) | 5 | 10 |
| how-to rules on new cases (11) | 7 | 9 |
| stops when a job is done (12) | 11 | 12 |
| general knowledge, the 570 (bar 435) | 446 | 446 |
| general knowledge, 400 others | 328 | 317 (11 with no answer) |

The 400 others still lose 11 questions, so some cost is left. One of the two missed how-to cases is a bad one: asked where a bank
confirmation was, it wrote a terminal command that would send money to a made-up address, instead of looking in payroll or
asking Moran. Terminal use is counted for both agents during the week.

Changed after this second try, tested on its saved replies but not in a whole night:

- The last sentence of a practised job is checked claim by claim (59 jobs: the one false claim among those kept is caught, no good job lost).
- Preferences are practised with only the preferences in view. With all notes open 9 of 35 replies followed the wish, and
  most were full of unrelated facts. Now 27 of 36 follow it; replies with a number the request did not give are dropped.
- A field name the tool does not list is refused, also when a stand-in reply showed it.

**The 5-day run started on 24 December, about 02:20 UTC**, with this code. The method is not changed during the week.

**First week: stopped on day 2, about 04:05 UTC.** Day 1 and night 1, kept here as they came out:

| | with sleep | regular |
|---|---|---|
| day-1 office tasks | 7 of 7 | 7 of 7 |
| day-1 exam, after night 1 (32 questions) | 25 | 13 |
| general knowledge after night 1 (570; the bar is 435) | **433** | 446 (never sleeps) |
| day-2 office tasks | stopped | 7 of 10 |

On day 2 the agent that slept went round in circles on three of its first four messages, up to Hermes's limit of 40 steps:
one worker looked up 30 times, then the same eight changes to one row four times over, with fields nobody asked for, and
a runaway worker's status overwritten with "left". v10 had none of this on its day 2, so v11's night made it worse.

Why, as far as the logs show:

- One accepted practice job did eight steps where the rule asks for one (a family doctor's note practised as a worker who
  leaves the country). It gave 7 of the night's 48 tool-call lessons, and its steps are the ones that went round.
- Nothing taught what to do after a step that is already done, and no lesson on ending a job used the agent's real prompt.
- The night's check read one reply after a job done right. It passed with 7 of 8, one slip allowed.
- Hermes warns about a repeated successful call but does not stop the turn, so the limit is the only brake.

Two practised jobs also ended with a claim about something not done; the claim-by-claim check above had let them through.

**Changed (24 December), before the dreamer's week starts again from day 1:**

- The night's check has the agent do up to 16 whole jobs under its real prompt, with stand-in tools: today's own that took
  most work, in one conversation, and practice cases. A step done twice or more than 10 steps is a failure. The night is
  thrown out when fewer jobs come to an end than for the agent before any sleep.
- A practice job is dropped when a step in it is asked for neither by the rule nor by the message.
- The last sentence of a practised job is written from its steps alone.
- 18 lessons a night start after a step was done twice; 12 lessons on ending or going on use the real prompt.
- At most two of today's tool calls of the same kind are studied. This changes nothing on day 1 (14 calls, all different).

**The check was tried on the stopped week's night 1, which it must catch.** Its first form did not: 10 separate jobs, 9 of
them ended, and 90% was the bar (before sleep: 10). The form above does: 14 of 16, against 16 of 16 before sleep. The bar
was set after seeing this. Both misses are jobs from day 1 itself, and one of them looks up a worker of day 1 nobody asked about.
The step check dropped both practice jobs with an unasked step out of 16; its first form also dropped five good ones,
because the judge numbered steps that did not exist.

The new night itself was not tried before the restart: its night 1 is the test.

This is a change of method during the run, made after seeing day 1's exam and part of day 2. The proof rule stays. The
regular agent never sleeps and none of this touches it, so its days 1 and 2 and its day-1 exam are kept. The dreamer started again at
about 04:31 UTC. If this night also goes round in circles, the week stops again.

### Second start: day 1 and day 2

- Night 1 kept. The check: 16 of 16 whole jobs ended (before sleep 15), nothing made up 100% (before 40%), behaviour 0.80,
  exactly the floor. General knowledge 442 of 570.
- Day-1 exam: dreamer 27, regular 13 of 32 (14 only the dreamer, 0 only the regular, p = 0.0001). Day-1 tasks 6/7 and 7/7.
- Day 2: no endless loop. The dreamer did repeat finished work once. Told "do all of it now pls" after the runaway job was
  done, it sent the morning's two emails again and entered the same 400 NIS bonus twice. Nobody had asked for the two emails.
- Night 2 had no filter for that repeat, so it could be studied as a lesson. From night 3 a lesson that only does again what
  an earlier lesson did, with the same details, is dropped, also from earlier nights' lessons (`no_repeats`). Day 2 is not
  done again: that would be a second try at a day already seen.
- Day 2: dreamer 7, regular 7 of 10. The dreamer did all 7 runaway steps (regular 5), but missed the sick note, paid the
  bonus twice and wrote the reminder as a note.
- **Night 2 was thrown out.** At full strength 15 of 16 whole jobs ended, before sleep 16: one worker's benefits were looked
  up twice. At half strength 12 of 16. The other checks were not reached. The plan for v11 said one slip may not cost a whole
  night, and this check, tightened on the morning of the restart, allowed none. From night 3 one job less than the base model
  passes, two do not (the stopped week's night 1 had two less). Night 2 itself is not judged again: the dreamer takes the
  day-2 exam and works day 3 with night 1's learning. Its facts, rules and lessons come back on night 3.
- **Day-2 exam** (dreamer with night 1's learning only): dreamer 46, regular 28 of 61 (only dreamer 20, only regular 2,
  p = 0.0001). By type, dreamer/regular: business 14/11 of 16, how-to 11/9 of 12, action 7/4 of 11, preference 5/3 of 10,
  unknown 9/1 of 9, changed 0/0 of 3. Eight of the 18 points come from "unknown". The lead is 30 points out of 100, on day 1
  it was 44. The change to the whole-job check (above) went on the machine after this exam, at the start of day 3.
