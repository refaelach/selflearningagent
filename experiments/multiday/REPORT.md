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
