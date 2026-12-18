# Experiment 2 — final report (run 2, 17–18 Dec 2026)

## Bottom line
- **Score: Hermes + dreamer 16/30, Hermes alone 11/30.**
- **Not significant** (McNemar exact p = 0.18; the dreamer won 7 tasks, Hermes won 2).
- **Confounded:** in the dreamer run, Hermes never compressed, so the dreamer had the full chat in view.
  Hermes alone (run 1) compressed 3 times.
- **Hypothesis: not proven yet.** The direction is right; the test was not clean.

## Scores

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

### 1. Re-run the dreamer arm with the fix (next step)
- Same settings, only the dreamer arm, vs the run-1 baseline. ~2 h, ~$4.
- Only a win there, with compression working, says the sleep itself helps.

### 2. Sleep once per session, not at every compression
- One big sleep learned most; repeated small naps added little. Humans also consolidate at night,
  not every few minutes.
- For a product: the agent works all day and sleeps once at night (or when idle). That removes the
  wait from the user's chat entirely.

### 3. Make the test bigger before claiming a win
- 30 tasks can't show a 5-point gap is real (p = 0.18). Aim for 60–90 tasks, or run 3 seeds.

### 4. Prototype the niche where it showed signal
- The dreamer helped most on **house rules and preferences**: who approves what, where to post,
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

## Data
`s3://selflearningagent-runs-658016735443/runs/ctxloss-dreamer-20261217-2210/`
(`context_loss/results.json`, `paired.json`, `naps/`, `run.log`).
