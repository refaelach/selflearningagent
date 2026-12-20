# Experiment 2 — final report (runs 2–6, 17–18 Dec 2026)

## Bottom line (run 6, 60 tasks, the latest run)
- **All three arms tied at 35/60:** Hermes alone, Hermes + dreamer, Hermes + sleep without dreams.
- Dreamer vs Hermes: 7 won, 7 lost (p = 1.0). **Run 5's 15 vs 10 did not hold up.**
- General skills held in every arm (12/12).
- **Hypothesis: not supported.** Sleep changes answers (14 of 60 differ) but the gains and
  losses cancel out.
- Main cause found: the sleep **teaches stale values** (see below). Fix it before another run.

## Run 6: dream fixes + 60 tasks (18 Dec, 21:00–23:45 UTC)
Changes since run 5: dream replies may not invent details; dream checks and the self-quiz see the
later updates of the day; small-talk lines are not dreamed on; 30 more hand-written tasks (60).

| | exam | latest | new-situation | preference | target | general |
|---|---|---|---|---|---|---|
| Hermes alone | 35/60 | 11/15 | 6/16 | 9/14 | 9/15 | 12/12 |
| Hermes + sleep, no dreams* | 35/60 | 10/15 | 8/16 | 9/14 | 8/15 | 12/12 |
| Hermes + dreamer | 35/60 | 9/15 | 8/16 | 8/14 | 10/15 | 12/12 |

\*Its only learning step was rejected by the gate, so it sat the exam as the plain model: a free
repeat of Hermes alone. Same model twice: 2 won, 2 lost. So run-to-run noise is small here, and the
dreamer's 14 changed answers are real changes, not noise. They just cancel out.

Paired: dreamer vs Hermes 7–7 (p = 1.0); dreamer vs no-dreams 7–7 (p = 1.0).

Why Hermes alone did better than in run 5: on the same first 30 tasks it scored 19/30 (run 5:
10/30). The day's memory summaries kept more facts this time (7 compressions vs 8). The dreamer
scored 22/30 on those 30 (run 5: 15/30). On the 30 new tasks: Hermes 16, dreamer 13.

The dreamer's night:
- NREM pass: recall 0.19 → 0.10, reverted.
- Dream round 0: 59 dreams → **41 real** (run 5: 31 of 60), 32 novel, 15 kept. Recall 0.33 → kept.
- Dream round 1: 34 real, 12 novel, 12 kept. Recall 0.29 → reverted.
- Distillation: recall 0.38, retention 0.96 → kept. Night ≈ 16 GPU minutes on the L40S.
- The small-talk filter dropped only 7 of 96 lines (16 are small talk). Weak.

**What went wrong: stale values are taught during sleep.**
- The dreamer lost "latest" tasks by giving the old value: sandbox card 4242 (twice), Ido as
  billing owner. Hermes alone got these right.
- The adapter's final training set (79 distilled examples) holds old values: budget $4,800, report
  on Thursday, test card 4242. The distillation teacher writes them even though it now sees the
  later updates; the 8B model often ignores "use the latest value". Distilled answers are never
  run through the real-check.
- A few stale dreams also passed the real-check ("fits the $4,800 budget").
- Other dreamer misses: "$12.50" copied from an example; "eu-central-1" instead of us-east-1;
  "SPRINGSALE2026X is valid" (codes are max 12 characters).

**Fix for the next run (not run yet):**
1. Before sleeping, merge the day into one "current facts" sheet: updates replace old values
   (humans also reconsolidate a memory when it is updated).
2. Quiz, dream and distill only from that sheet, never from raw early episodes.
3. Run every training example, distilled ones included, through the real-check against the sheet.

Checks that the run is sound: adapter-swap check passed; all 55 tests passed on the box; every
arm sat the same 60 tasks after the same shared day; exit code 134 after the scores were written
(the known harmless crash). Cost ≈ 2.75 h on g6e.xlarge ≈ $5.

## Run 5 bottom line (kept for the record)
- **Hermes + dreamer 15/30. Hermes alone 10/30. Hermes + sleep without dreams 11/30.**
- The dreamer won 6 tasks Hermes missed and lost 1 (p = 0.125). Right direction, **not significant**.
- Sleep without dreams barely moved (2 won, 1 lost, p = 1.0). So the gain points to the **dreams**,
  not just to training on the day.
- General skills held in every arm (12/12): sleep did not make the model dumber.
- **Hypothesis: supported in direction, not yet proven.** Run 6 (60 tasks) then tested it: a tie.

## Run 5: all reviewer fixes, three arms, one shared day (18 Dec, 11:30–15:45 UTC)
Setup: Hermes lives one 96-turn day once (8 compressions). All three arms sit the same 30-task
exam from that same day. Only the night differs.

| | exam | latest | new-situation | preference | target | general |
|---|---|---|---|---|---|---|
| Hermes alone | 10/30 | 3/7 | 2/8 | 3/7 | 2/8 | 12/12 |
| Hermes + sleep, no dreams | 11/30 | 2/7 | 2/8 | 3/7 | 4/8 | 12/12 |
| **Hermes + dreamer** | **15/30** | 3/7 | **4/8** | **4/7** | **4/8** | 12/12 |

Paired (same tasks): dreamer vs Hermes 6–1 (p = 0.125); no-dreams vs Hermes 2–1 (p = 1.0);
dreamer vs no-dreams 6–2 (p = 0.29).

The dreamer's night (gate = its own held-out quiz, judged by meaning):
- NREM pass (train on the day only): recall 0.23 → 0.14, **reverted** by the gate.
- Dream round 0: 60 dreams → 31 real, 20 novel, 15 kept. Recall 0.27, retention 0.96 → kept.
- Dream round 1: 60 dreams → 30 real, 7 novel, 7 kept. Recall 0.32, retention 1.0 → kept.
- Distillation: recall 0.32, retention 1.0 → kept. Night ≈ 50 GPU minutes.
- 22 dreams kept in all: 17 "focus", 5 "wild". Example: "What's the threshold for a SEV1 payment
  failure?" → "payments fail for more than 5 minutes."

The no-dreams night: recall 0.14 → 0.27 (NREM kept) → 0.36 (distillation kept). Each arm writes its
own quiz, so recall numbers can't be compared across arms; the shared exam is the fair comparison.

Checks that the run is sound:
- The dreamer's exam was answered by its trained adapter (server log), Hermes' by the base model.
- No answer was cut off (no "length" finishes). No tool errors.
- Adapter switch check before the run: base answers identical before and after a swap.
- Exit code 134 after the scores were written (the known thread-teardown crash; harmless).
- Cost ≈ 4.3 h on g6.xlarge (L4) ≈ $3.5.

Weak spots (honest):
- 30 tasks: a 5-task gap is not significant. Run-to-run noise is about ±2 tasks (run 3).
- The gate quiz is small (22 questions), so one keep/revert can be chance.
- Most dreams are dropped (22 of 120 kept); 30% of rejects are "not real" (made-up details).
- The dreamer's answers are shorter (median ~70 tokens vs ~100). Not worse here, but watch it.
- Hermes' compression was often "blocked (ineffective)": its summaries run 500–1450 tokens.
- One day, one seed. Not run: a second day, 60+ tasks, notes-off arm.

## Before run 5: soundness check (18 Dec, ~10:00 UTC)
- Judge vs 46 hand labels (written in this session): **46/46**.
- Recall probe (64 hand-written fact questions, no chat, no notes) on run 4's day:
  base 6/64, slept 33/64. The facts do reach the weights. Weakness: for updated facts it
  recalled the old value (6/9) more than the new one (3/9).
- Mini end-to-end (8 turns, 3 tasks): all arms 0/3, general 12/12; plumbing verified.

## Next step (after run 6)
- Done: the 60-task run (run 6) — a tie, 35/60 for every arm.
- Next: the "current facts" sheet fix (run 6 section), then rerun the same 60 tasks. ~3 h on
  g6e ≈ $5. Hold the niche prototype until the dreamer beats Hermes alone on the 60 tasks.

## Earlier runs

Runs 2–4 in short: run 2's 16/30 was confounded (the dreamer kept the full chat); run 4, the first
clean test, was 11/30 vs 11/30 (p = 1.0). Run 5 above has all the fixes since.

### Run 2 (confounded)

### Run 2 scores

| | exam | latest | new-situation | preference | target | general |
|---|---|---|---|---|---|---|
| Hermes alone (run 1) | 11/30 | 5/7 | 2/8 | 2/7 | 2/8 | 12/12 |
| Hermes + dreamer (run 2) | **16/30** | 5/7 | 3/8 | **5/7** | 3/8 | 12/12 |

- General skills held (12/12): sleeping did not break the model.
- Biggest gain: **preferences** (2 → 5 of 7), e.g. "post feedback in Figma comments",
  "dates as 15 Mar 2026", invoice ids "BF-2026-00042".
- Dreamer still failed some it had in view: a temporary approver (said Ido, not Lior),
  an updated late fee (said the old 1.5%, not 1%).

## What went wrong
- Hermes waits 5 min for a compression. A nap takes 10–25 min on one GPU. Every compression timed
  out, and the turn was sent uncompressed (context reached ~55k of 65k tokens).
- So we can't tell how much of +5 came from the sleep and how much from the full context.
- Side effects: the same messages were napped twice (half the naps were wasted), and the run took
  6.5 hours instead of ~2.
- **Fix committed** (05a33f2): Hermes now waits up to an hour. No effect on a compression that
  finishes in time, so the run-1 baseline stays valid.
- The process exited with code 134 after printing the scores (a thread teardown crash). Results
  were already written.

## The sleep engine (first time working on a GPU)
- 20 naps; the gate kept 7 and reverted 13.
- Self-quiz recall: the first two naps gave the big gains (+0.08, +0.11); later naps +0.01 or less.
  Recall plateaued at 0.4–0.5 as the chat grew.
- Cost: 10–25 GPU minutes per nap, growing with the amount to learn.
  Whole run ≈ 6.5 h on one L40S (g6e.xlarge) ≈ $12.
- Earlier failed attempts tonight (no results): run 2045 (tokenizer cache bug) and run 2140
  (GPU library clash), both fixed. Run 1's dreamer arm also never trained (likely the same clash).

## Recommendations

### 1. Check whether the facts reach the weights (next step, cheap)
- Run 4: recall on the self-quiz rose, but exam answers didn't move. Ask the slept model the exam
  facts directly, with no chat and no notes. ~15 min of GPU, no Hermes.
- If it can't recall them: the training is too weak (paper settings: lr 5e-6, 100 steps). Try more
  steps or a higher learning rate, gated as now.
- If it can: the facts are in the weights but the agent doesn't use them in a task. That is a
  prompting/harness problem, not a sleep problem.

### 2. Sleep once per session, not at every compression
- One big sleep learned most; repeated small naps added little. Humans also consolidate at night,
  not every few minutes.
- For a product: the agent works all day and sleeps once at night (or when idle). That removes the
  wait from the user's chat entirely.

### 3. Make the test bigger before claiming a win
- 30 tasks can't show a 5-point gap is real (p = 0.18). Aim for 60–90 tasks, or run 3 seeds.

### 4. Prototype the niche where it showed signal (only after a clean win)
- In run 2 (confounded) the dreamer helped most on **house rules and preferences**: who approves what, where to post,
  formats, ids. That is exactly an office manager's or finance assistant's day.
- Suggested first niche: **finance ops assistant** (approvals, limits, invoice formats, vendor
  rules). Clear right/wrong answers make it easy to grade.

### 5. Scaling sleep over months (how humans do it)
Today each sleep trains a fresh adapter on everything kept so far, capped at 100 steps. Cost per
sleep is roughly flat now, but over months 100 steps won't cover the pile. Copy the brain:
1. **Replay a sample, not everything** — all of today plus a small sample of older days.
2. **Weight the sample** — prefer old items linked to today, or ones the agent starts to get wrong.
3. **Compress to gist** — turn many old specifics into a few general rules.
4. **Let things fade** — drop old facts that are never used.

## Run 3: one night sleep, whole day as one episode (18 Dec, 05:11–06:20 UTC)
- Hermes compressed 3 times, the same as the baseline: the confound is gone.
- **The sleep learned nothing:** 15 dreams, 0 passed the "real" check. The judge had to read the
  whole 96-turn day (68k characters) at once. No adapter was made.
- So the exam ran on the plain model: **13/30** (latest 5/7, new-situation 2/8, preference 4/7,
  target 2/8), general 12/12. vs run 1: 4 only here, 2 only there, p = 0.69.
- **Use: a noise check.** The same agent, twice: 11/30 and 13/30. Run-to-run noise is about ±2
  tasks, so a real win needs about 18/30 or more.
- Fix (41e1765): the night sleep cuts the day into 20-turn episodes; each dream is judged against
  its own episode only. Run 4 uses it.

## Run 4: one night sleep, day cut into 5 episodes (18 Dec, 06:28–07:28 UTC)
- Hermes compressed 3 times, the same as the baseline: clean.
- **The sleep worked:** round 1 had 4 of 15 dreams pass the "real" check, round 2 had 7 of 15. The
  gate kept both rounds and the final distillation (137 examples). Self-quiz recall 0.356 → 0.437.
  ~23 GPU minutes.
- **Exam: 11/30** (latest 3/7, new-situation 2/8, preference 3/7, target 3/8), general 12/12.
  vs Hermes alone: 2 only here, 2 only there, p = 1.0.
- Read with the noise (±2): the sleep, as tuned, made no measurable difference.
- Note: the self-quiz "recall" and the retention numbers in runs 2–4 compared answers by letters
  (the paper's Levenshtein score). Since 18 Dec the gate, novelty and leakage checks judge by
  meaning instead (`sleepcycle/judge.py`), so later runs' numbers are not comparable.
- Cost ≈ 1 h on g6e.xlarge ≈ $2. Exit code 134 after the scores again (harmless).

## Memory organizer checks (19 Dec)

The organizer runs before sleep and keeps only the latest value of each fact. Checked on its own, with no training: 16 hand-written cases, 3 simulated workdays (24 changes), and run 7's real day (13 stale answers to remove). Answer keys were written in the Claude Code session.

| Organizer | Cases | Workday changes clean | Run 7 day: stale left (of 13) |
|---|---|---|---|
| Hermes 3 8B (orgcheck3) | 9/16 | 12/24 | 6 |
| Mistral Small 3.1 24B, old prompt (orgcheck4) | 11/16 | 15/24 | 8 |
| **Mistral Small 3.1 24B, new prompt (orgcheck6)** | **12/16** | **18/24** | **5** |
| DictaLM 3.0 24B Thinking (orgcheck6) | at most 9/16 (7 of the 13 rows read failed) | not run: stopped to free the GPU for run 8 | not run |
| Haiku 5.5 / 4.5 on Bedrock (orgcheck7) | not run | not run | not run |

- The Haiku arms are blocked by billing, not by the code. Anthropic models on Bedrock are sold through AWS Marketplace, which refused with INVALID_PAYMENT_INSTRUMENT: the account has credits but no payment card. The Haiku 5.5 offer is accepted (pending), and the code and the instance role are ready.
- Mistral 3.1 still loses 1 real fact on 2 of the 3 workdays.

## Run 8: one night, Mistral organizer, 60 tasks (19 Dec, about 13:05–14:58 UTC)

Same scripted day as run 7. Two arms: hermes (notes only) and dreamer (organizer, then full sleep). The selfquiz arm was not run.

| Agent | Total | Latest | New situation | Preference | Target | General |
|---|---|---|---|---|---|---|
| hermes | 23/60 | 5/15 | 4/16 | 8/14 | 6/15 | 12/12 |
| dreamer | 21/60 | 2/15 | 6/16 | 7/14 | 6/15 | 12/12 |

Only dreamer passed 6 tasks and only hermes passed 8 (McNemar exact p = 0.79): **no difference**.

- This is the first time the dreamer actually slept: the gate kept the adapter, and self-quiz recall went from 0.10 to 0.35. Retention held at 0.96.
- The dreamer is worse on "latest" (2 vs 5). It gives short, confident answers, and several of them are stale or invented ("launches in 5 days", "max_rows 5000"). Both arms gave the stale $4,800 cap and the stale 80,000 export limit.
- The hermes score is 33/60 in run 7 and 23/60 here, on the same user script, so a single run moves about 10 points. One run cannot show a gain of this size.

## Fact log vs old organizer (orgcheck9, 19 Dec, 17:45–18:15 UTC)

Same model for both: Mistral Small 3.1 24B, 4-bit. Same inputs: 24 cases (8 new), 3 scripted workdays, run 7's real day.

| Method | Cases | Day changes clean | Real facts lost (scored) | Run 7 day stale left (of 13) | Time |
|---|---|---|---|---|---|
| Old organizer | 18/24 | 18/24 | 2 (1 on 2 of 3 days) | 5 | 1,433 s |
| **Fact log** | **23/24** | **23/24** | **0** | **4** | **251 s** |

- The fact log fails one case: "raised by $1,200" (it does not do the sum).
- **But on run 7's real day the fact log wrongly retired 5 real facts that the scorer does not track.** By hand: staging server kestrel-02, database name bluefin_core, backups kept 35 days, dates stored in UTC and shown in the customer's time zone, refunds over $500 approved by Dana. Each was "updated" by a later line on a related topic (log retention on kestrel-02, the repo's trunk branch, invoice PDFs kept 7 years, the UI date format, refunds to the original card). 7 of its 16 updates on that day were wrong; all 9 real changes were right.
- The old organizer kept those facts (it lost only Dana's name), but it left more stale values and wrote duplicate lines.
- Why the bench missed it: the cases and scripted days have almost no "related new fact, nothing changed" lines, and run 7's key lists only the changed facts.
- 6 of the 7 wrong updates have no change word in the line ("update", "now", "moves" ...). The 7th ("Refunds go back to ...") matches "back to". This came from looking at this day, so any guard built on it needs new test lines.
- Pass criteria: fewer stale (4 < 5) passed; zero real facts lost **failed**.
- Data: `.../runs/orgcheck9-20261219-1750/check/`

## Fact log with change-cue and confirm guards (orgcheck10, 19 Dec, 18:27–19:20 UTC)

Same model (Mistral Small 3.1 24B, 4-bit), on a smaller GPU (L4; the L40S was sold out). New since orgcheck9: an update needs a change word in the line and a yes to "is the old fact no longer true?". 9 new cases where a related fact is added and nothing changes, and a list of 20 facts from run 7's day that must survive (written after orgcheck9; the first 5 are the ones it lost).

| Method | Cases | Day changes clean | Facts lost (scored) | Run 7 day: kept of 20 | Run 7 day: stale left of 13 |
|---|---|---|---|---|---|
| Old organizer | 27/33 | 17/24 | 1 | 18 | 5 |
| **Fact log + guards** | **31/33** | **23/24** | **0** | **20** | **4** |

- The change-word check blocked 8 wrong updates on run 7's day and none of the 10 real ones.
- The confirm question did not block anything useful. On run 7's day it said yes to all 10 updates, including one wrong one. In the cases it said no to a real change ("Actually, write short paragraphs, not bullets"), which made that case fail.
- One wrong update got through: "Update: Avi is on leave. Lior signs off releases" retired "red is only for errors". The model gave the wrong fact number. The keep list missed it because that line still holds "#1F6FEB". So 1 real fact was lost by hand count.
- The fact log still fails "raised by $1,200" (no arithmetic).
- The old organizer scored a little differently from orgcheck9 (17/24 vs 18/24 days) on the same inputs. The GPU changed, which changes some answers.
- Fixes after this run: a wrong fact number is caught by topic (an update must keep the old fact's topic), and the confirm question now covers instructions. Not run yet.
- Data: `.../runs/orgcheck10-20261219-1825/check/`

## Data
- Run 2: `s3://selflearningagent-runs-658016735443/runs/ctxloss-dreamer-20261217-2210/`
- Run 3: `.../runs/ctxloss-night-20261218-0502/`
- Run 4: `.../runs/ctxloss-night2-20261218-0608/`
- Soundness check: `.../runs/check5-20261218-1000/`
- Run 5: `.../runs/ctxloss-run5-20261218-1100/` (dreams: `context_loss/naps/run3/nap0/dreams.jsonl`)
- Run 6: `.../runs/ctxloss-run6-20261218-2100/` (training set: `context_loss/naps/run3/nap0/kept.jsonl`)
- Each has `context_loss/results.json`, `paired.json`, `naps/`, `run.log`.

## Fact log with the wrong-number guard (runner1, 4-bit, L40S)

Same day and 33 cases as organizer check 10. Code: fix20 (topic guard, confirm prompt covers
instructions). The 8-bit job was stopped unrun: 4-bit was clean, so run 9 uses 4-bit.

| | Cases | Workday changes clean | Facts lost | Run 7 day kept (of 20) | Run 7 day stale left (of 13) |
|---|---|---|---|---|---|
| Fact log, check 10 | 31/33 | 23/24 | 0 | 20 | 4 |
| Fact log + wrong-number guard | 31/33 | 22/24 | 0 | 20 | 6 |

- All 10 retirements on run 7's day were right. "Release sign-off: Avi" now goes to Lior
  (check 10 wrongly retired "error color: red" there).
- The style-change case now passes (the confirm prompt covers instructions).
- Still failing: "relative" (raised by $1,200) and a new one, "number-in-other-fact".
  Workday misses: IT tickets owner (Ronen left) and audit fieldwork date (March 2 left).
- Stale left went 4 -> 6: the cue gate blocked some real changes (e.g. handoff 11:00 -> 11:15).
- Not run: 8-bit.

## Run 9: fact log organizer, full night (hermes vs dreamer)

New day (same user script), Hermes 8B agent, fact log on Mistral 3.1 24B (4-bit), 60 dreams,
keep 15, fix21 code. One run.

| Agent | Total | Latest | New situation | Preference | Target | General |
|---|---|---|---|---|---|---|
| hermes | 35/60 | 12/15 | 4/16 | 11/14 | 8/15 | 12/12 |
| dreamer | 28/60 | 8/15 | 4/16 | 6/14 | 10/15 | 12/12 |

Only dreamer passed 5 tasks, only hermes passed 12 (McNemar exact p = 0.14). **The dreamer lost.**

- The fact log did its job: 10 updates on the day, all right, no real fact retired.
- The REM round was reverted (60 dreams, 27 real, 8 novel; recall 0.25 -> 0.15). The kept
  adapter came from the notes (recall 0.20 -> 0.35, retention 0.92), as in run 8.
- Why it lost, from the answers:
  1. **Terse voice.** The adapter was trained on one-line answers under "Be short and specific",
     with the dreamed adapter as the distillation teacher. The dreamer answered every task in
     one line and dropped the details the checks ask for (Figma comments, $1,234.56, #1F6FEB,
     a meeting time). 8 of its 12 losses.
  2. **A quarter of the facts never trained.** The 25% held-out quiz was never learned; it held
     the late fee (1%), the billing owner (Shira) and the release sign-off (Lior). With the
     adapter the agent read its context worse and gave 1.5% and Avi.
  3. **A fact log rewrite.** "Standup is daily at 11:15" was also logged as "handoff time: 11:15"
     (an UPDATE refused for want of a change word). When the standup moved, the line was
     rewritten into that wrong fact, and the adapter learned it.
- Fixes for run 10 (fix22): no "be short" in the memory prompt; the base model with the notes
  teaches the final adapter in its own voice; after the gate keeps the recipe it is trained
  once more on all quiz questions; a rewritten line drops facts with a guessed topic.

## Run 10: run 9's day, fixed night (hermes vs dreamer)

Run 9's saved day (`--day-from`), fix22 night, same exam. Hermes is a determinism check.

| Agent | Total | Latest | New situation | Preference | Target | General |
|---|---|---|---|---|---|---|
| hermes | 35/60 | 12/15 | 4/16 | 11/14 | 8/15 | 12/12 |
| dreamer | 39/60 | 12/15 | 8/16 | 9/14 | 10/15 | 12/12 |

Only dreamer passed 8 (l01, n06, t07, n17, n18, n19, t12, t18), only hermes passed 4 (t03, l12,
p13, p17). McNemar exact p = 0.39. **The dreamer is ahead, but not by a significant margin.**

- Hermes gave the same 60 answers word for word as in run 9: runs repeat exactly, so the
  +11 swing (28 -> 39) comes from the night fixes.
- Held-out recall: 1/22 before sleep, NREM 1/22 (skipped), REM round 0 4/22 (KEPT), round 1
  4/22 (reverted), distillation 4/22 (KEPT), then retrained on all 100 examples. First run where
  a dream round was kept.
- The answers are no longer terse. New-situation went 4 -> 8.
- Losses: the dreamer applied a learned rule to the wrong question (dispute -> Dana's refund
  rule; billing sign-off -> Avi's release sign-off; a meeting request -> "use Figma comments").
- 53 of the 100 training answers began "According to the session notes, ...". The student has
  no notes at answer time; this voice sends it looking for a source in its context. Fix23: the
  teacher is told not to mention notes; a leading citation is stripped in code and an answer
  that still cites notes is dropped.
- The run ended with exit 134 ("terminate called without an active exception") after all
  results were written. Teardown only.

## Run 11: run 10's night, answers that do not cite notes (dreamer only)

Run 9's saved day again, fix23 night. Hermes is not re-run: it gave identical answers in runs 9
and 10, so its 35/60 from run 10 is the pair.

| Agent | Total | Latest | New situation | Preference | Target | General |
|---|---|---|---|---|---|---|
| hermes (run 10) | 35/60 | 12/15 | 4/16 | 11/14 | 8/15 | 12/12 |
| dreamer | 40/60 | 11/15 | 8/16 | 11/14 | 10/15 | 12/12 |

Only dreamer passed 6 (n06, n09, t07, n15, n22, t12), only hermes passed 1 (l18). McNemar exact
p = 0.125. **Ahead again, still not significant: only 7 tasks differ.**

- The four run 10 losses are fixed (t03, l12, p13, p17): no more wrong-rule answers there.
- The night is not exactly repeatable (sampled quiz and dreams): 95 quiz questions vs 86, recall
  0.21 -> 0.375. Dreamer vs dreamer across runs 10 and 11: 7 tasks flipped one way, 6 the other.
  So part of any single-run difference is night-to-night noise.
- Passed by both dreamers and not by hermes: n06, t07, t12.
- Held-out recall: 5/24 before, NREM 7/24 (KEPT), REM round 0 9/24 (KEPT), round 1 7/24
  (reverted), distillation 9/24 (KEPT, retention 0.92).

## Run 12: a fresh day, run 11's recipe (hermes vs dreamer)

New day lived from the same user script, fix23 night unchanged, both arms.

| Agent | Total | Latest | New situation | Preference | Target | General |
|---|---|---|---|---|---|---|
| hermes | 40/60 | 11/15 | 8/16 | 11/14 | 10/15 | 12/12 |
| dreamer | 46/60 | 11/15 | 11/16 | 11/14 | 13/15 | 12/12 |

Only dreamer passed 9 (t07, l09, n13, n14, l16, n19, p14, t12, t14), only hermes passed 3 (l13,
l18, p13). McNemar exact p = 0.146. **Ahead a third time.**

- Hermes scored 40 on this day vs 35 on run 9's day: the day alone moves the score by 5.
  That is why every comparison is paired on the same day.
- Held-out recall 4/23 -> 8/23 (NREM skipped, REM round 0 KEPT, round 1 reverted,
  distillation KEPT, retention 0.96).
- Two of the three losses are stale values in the weights: weekly report "Thursday" (now
  Friday) and late fee "1.5%" (now 1%). The adapter still carries some old facts.
- Pooled with run 11 (same recipe, a different day): only dreamer 15, only hermes 4,
  McNemar exact p = 0.019. Caveat: run 11's fix was chosen after reading run 10's losses on
  that day.

### Decided before run 13

Run 13 = another fresh day, this recipe unchanged. The test that decides: McNemar exact on
runs 12 + 13 pooled (both untouched by tuning), dreamer vs hermes, p < 0.05.

## Run 13: a second fresh day, recipe unchanged (the deciding run)

| Agent | Total | Latest | New situation | Preference | Target | General |
|---|---|---|---|---|---|---|
| hermes | 41/60 | 12/15 | 7/16 | 11/14 | 11/15 | 12/12 |
| dreamer | 47/60 | 10/15 | 12/16 | 12/14 | 13/15 | 12/12 |

Only dreamer passed 9 (n09, t09, l09, n13, n15, n16, n19, p14, t12), only hermes passed 3 (l07,
l08, l11). McNemar exact p = 0.146 for this run alone.

**The test set before run 13: runs 12 + 13 pooled, only dreamer 18, only hermes 6, McNemar
exact p = 0.023. Passed (p < 0.05).** With run 11 (tuned on its day) added: 24 vs 7, p = 0.003.

- Held-out recall 3/21 -> 6/21 (NREM skipped, REM round 0 KEPT, round 1 reverted,
  distillation KEPT, retention 1.0).
- Losses are stale values again: CSV cap 50,000 (now 100,000), standup 11:15 (now 11:45).
  "Latest" is the one category where the dreamer is below hermes here (10 vs 12).
- Across runs 10-13 the second dream round was reverted every time: the dreams run out of
  new material on one day's facts.

### Where this leaves the hypothesis

On a cheap 8B agent, one night of sleep (fact log, quiz, dreams, distillation, all gated
without an answer key) beats the same agent without sleep on three different days: +5, +6, +6.
Biggest gains: new situations and target tasks. Open problem: old values still leak into the
weights and cost "latest" answers.

## Run 14: run 13's day, night with practice on changed facts (dreamer only)

Same saved day as run 13. Hermes is deterministic on a fixed day, so its 41/60 from run 13 is
reused. New in the night: 3 practice requests per changed fact, plus gate questions on changed
facts (fix24). **Not clean evidence:** this fix was designed from run 13's losses on this same day.

| Agent | Total | Latest | New situation | Preference | Target | General |
|---|---|---|---|---|---|---|
| hermes (run 13) | 41/60 | 12/15 | 7/16 | 11/14 | 11/15 | 12/12 |
| dreamer, run 13 | 47/60 | 10/15 | 12/16 | 12/14 | 13/15 | 12/12 |
| dreamer, run 14 | 50/60 | 13/15 | 13/16 | 12/14 | 12/15 | 12/12 |

- Targets set before the run: latest >= 12/15 (got 13), l07/l08/l11 fixed (all three), total >= 47 (got 50). All met.
- Against hermes: only dreamer 9, only hermes 0, McNemar exact p = 0.004 (same-day tuning, so not a clean test).
- Against run 13's dreamer: fixed l07, l08, l11, n14; broke t09.
- Night: 10 changed facts found; +10 gate questions; recall 4/31 -> 11/31 held out (NREM kept,
  REM round 0 reverted at retention 0.83, distillation kept at retention 0.96).
- The fresh test of this fix is day 1 of the 15-day run.
