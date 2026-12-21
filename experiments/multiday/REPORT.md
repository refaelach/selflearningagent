# 15 workdays: does nightly sleep keep helping, and does it make the model dumber?

## Setup
- 15 workdays written in the Claude Code session (`world.py`): 35 facts, 13 of them change
  across days (one twice), 12 one-off details. Facts the work needs come back every 3 days in a
  request that does not restate them.
- Two agents live every day, each with its own Hermes notes that carry over:
  - **hermes**: notes only, base model, never sleeps;
  - **dreamer**: the same plus a sleep every night (fact log on Mistral 3.1 24B, long-term
    memory: newest value wins, used facts replayed, facts unused for 5 days fade).
- Exams at the end of days 5, 10 and 15 on everything said so far (44, 60, 68 tasks).
  One-off details are reported apart and do not count.
- Every night: 570 MMLU questions (57 subjects) and the 12 general questions on the dreamer;
  MMLU on the base model once.

## Decided before the run
1. **Better:** on the day-15 exam (one-offs excluded), the dreamer passes more tasks than hermes
   and McNemar exact p < 0.05.
2. **Not dumber:** on day 15, the dreamer's MMLU is not significantly below the base model
   (McNemar exact, p < 0.05 counts as dumber), and the 12 general questions stay at 11/12 or
   better.
3. Reported either way: days 5 and 10, each category, the one-off details, the MMLU curve over
   the 15 nights, and how many facts were replayed and faded each night.

## Run 1 results (20–21 Dec 2026)
Run 1 is the fourth launch; the first three stopped before finishing and are not counted.

**Exams** (dreamer vs hermes, tasks passed; McNemar exact on one-offs excluded):

| Day | Dreamer | Hermes | Only dreamer | Only hermes | p |
|---|---|---|---|---|---|
| 5 | 29/44 | 17/44 | 15 | 5 | 0.041 |
| 10 | 25/60 | 13/60 | 17 | 5 | 0.017 |
| 15 | 26/68 | 11/68 | 20 | 3 | 0.0005 |

Day 15 by category (dreamer vs hermes): changed facts 8 vs 3 of 19, new situations 6 vs 1 of 12,
facts to remember 11 vs 4 of 20, preferences 1 vs 1 of 5, one-offs 0 vs 2 of 12.

**Rule 1 (better): met.** Day 15, 20 vs 3, p = 0.0005.

**Rule 2 (not dumber): met, with a warning.** Day-15 MMLU 357/570 vs base 369 (21 gained,
33 lost, p = 0.13). The 12 general questions were 12/12 every night. But nights 9–11 fell to
350, 340 and 351; night 10 was significantly below base (p = 0.001). The 12 general questions
never moved, so they cannot detect this kind of drift.

**Nightly self-quiz** (held-out facts, bedtime → after sleep): improved on 13 of 15 nights;
night 5 kept nothing (gate refused), night 11 stayed at 0.385.

**Weak spots**
- Preferences: dreamer 1/5 on days 10 and 15 (hermes 4/5 on day 10). It drops formatting
  rules (bullets, Figma links).
- Long-term memory saturates: old facts the bedtime model could not recall without notes grew
  from 8 (night 2) to 53 (night 15). Replay alone does not keep them.
- One-offs fade by design (0/12 on day 15); reported only.

**Changes for run 2** (all with tests): training-step cap 120, replay cap 80, self-rehearsal on
40 general prompts, a 400-question MMLU-validation drift check that blocks a night's changes
below 0.83 agreement with base, practice on missed old facts and on standing rules/preferences,
ties accepted at the gate, 8 examples per GPU pass.
