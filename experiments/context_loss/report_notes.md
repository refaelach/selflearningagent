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

## Run 2210 problem (found 23:50 UTC, 17 Dec)
- The dreamer arm's Hermes never compressed. Hermes waits 300s for a compression; the nap inside
  it takes ~10 min, so every compression timed out and the turn was sent uncompressed.
- Effect: the dreamer arm keeps the full conversation in context (~25k tokens at turn 47, window 65k).
  The baseline (run 1) compressed 3 times. So a win here could come from the full context, not the
  sleep. The result of this run is confounded and must be reported that way.
- Side effects: naps repeat on the same messages (nap 1 and 2 on the same 40 turns), and the run is
  slow (~10 min per turn once over the threshold).
- Fix (committed): `compression.context_timeout_seconds: 3600` for both arms. It changes nothing for
  a compression that finishes in time, so the run-1 baseline stays comparable.
