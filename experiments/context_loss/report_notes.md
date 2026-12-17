# Experiment 2 — notes for the final report

## Recommendations to include

### Scaling sleep over months (how humans do it)
Today each sleep trains a fresh adapter on all kept examples (replay pile), capped at 100 steps.
Cost per sleep stays flat for now; the pile grows slowly (kilobytes per night). Over months,
100 steps may no longer cover the whole pile. Copy what the brain does:

1. **Replay a sample, not everything** — train on all of today plus a small sample of older days.
2. **Weight the sample** — prefer old examples linked to today, or ones the agent starts to get wrong.
3. **Compress to gist** — periodically turn many specific old examples into a few general rules.
4. **Let things fade** — drop old facts never used that still pass the quiz.

Not needed for this test; needed for a real niche agent (office manager, finance) running for months.

## To measure from this run
- GPU minutes per sleep (dreaming + checks + training + gate).
