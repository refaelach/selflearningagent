# Self-learning agent

An agent that learns while it sleeps. During the day it works and keeps notes (short-term
memory). Each night a sleep cycle writes the day into the model's weights as a LoRA adapter,
so tomorrow it knows what it learned without the notes open.

Built on the sleep/dreaming engine from `refaelach/zero-day-proof` and the paper
*Language Models Need Sleep* (arXiv 2606.03979).

**Plan:** Hermes Agent (harness) + Hermes 3 8B (a Llama-3.1-8B fine-tune, so the zero-day-proof
LoRA setup carries over) + this sleep cycle. Bigger model (Hermes 4 70B) and MoE (Nemotron 3 Nano)
come after the first result.

## One night

```
WAKE   load the day's sessions                          sleepcycle/day.py
NREM   self-quiz: the model WITH its notes writes        sleepcycle/nrem.py
       questions + answers; the model WITHOUT notes
       is trained to give them (upward distillation)
REM    dreams: implications, future rehearsals and       sleepcycle/rem.py
       links to older memory, sampled with a random
       low-rank expert; unsupported dreams dropped;
       keep Top-(k-b) by importance + b random
GATE   keep the adapter only if held-out recall goes     sleepcycle/gate.py
       up AND general answers don't drift (no oracle)
```

`python -m sleepcycle.night --day <day folder> --out runs/night1`

## Experiment 1: does it remember yesterday without notes?

Five short Day 1 sessions with 20 facts (`experiments/remember_yesterday/day1/`), a hand-written
answer key, and 12 general questions to catch forgetting. Four arms: no notes, notes in the
prompt (upper bound), plain fine-tune on the transcripts (no dreaming), and one night of sleep.

On a GPU box (one A6000 is enough): `bash scripts/box_run.sh`

## Experiment 2: Hermes vs Hermes + dreamer

Two copies of stock Hermes Agent on the same local model, same notes, same compression
(`experiments/context_loss/`). One difference: in the dreamer copy, right before Hermes compresses
old messages, a plugin (`integrations/hermes/dreamer/`) naps on them, training them into the
model's LoRA. 80 messages teach one project (Bluefin, a billing dashboard, ~6,100 characters,
well over Hermes' ~3,500-character notes cap), 16 busywork tasks push them out, then both take
the same 30-task exam. Paired McNemar exact test on pass/fail.

The model is served by `sleepcycle/server.py` (OpenAI-compatible, Hermes 3 tool calls, `/nap`).
Hermes runs from its own install (`setup-hermes.sh`), pinned in `scripts/sagemaker_job.sh`.

`HERMES_PYTHON=... HERMES_PYTHONPATH=... python experiments/context_loss/run.py --out runs/context_loss`

Smoke-tested here with real Hermes and a fake model: both copies compress twice, only the
dreamer naps.

**Run 1 (EC2, one 48 GB GPU, 2026-12-17):**
- Hermes alone: **11/30** (latest 5/7, new-situation 2/8, preference 2/7, target 2/8),
  general 12/12. Its notes filled up (2,178 of 2,200 characters) and kept stale facts
  (old launch date, old owner, old budget).
- Hermes + dreamer: **no valid result.** All 12 naps crashed inside LoRA training, so no adapter
  was ever made, and the error text was lost. The run was stopped before the dreamer exam.
  Naps now log full tracebacks.

**Run 2 (EC2, one 48 GB GPU, 2026-12-17/18; dreamer arm only, vs run 1's Hermes alone):**
- Hermes + dreamer: **16/30** (latest 5/7, new-situation 3/8, preference 5/7, target 3/8),
  general 12/12. 20 naps, 7 kept. McNemar: dreamer-only 7, Hermes-only 2, **p = 0.18**.
- **Confounded:** every compression timed out while the nap ran, so this arm kept the full chat
  in context. Fixed since (Hermes now waits up to an hour for a compression).

**Run 3 (night sleep, whole day as one episode):** the sleep made no adapter (0 dreams passed the
"real" check), so the exam ran on the plain model: 13/30. Used as a noise check (±2 tasks).

**Run 4 (night sleep, day cut into 20-turn episodes; clean, 3 compressions like run 1):**
- Sleep worked: self-quiz recall 0.356 → 0.437, all rounds kept.
- Hermes + dreamer: **11/30** (latest 3/7, new-situation 2/8, preference 3/7, target 3/8),
  general 12/12. McNemar: 2 vs 2, **p = 1.0. No difference.**
- Full write-up: `experiments/context_loss/REPORT.md`.
