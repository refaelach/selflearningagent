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

## Experiment 2: plain agent vs dreamer agent

Two identical agents, same tasks, same small context window (`experiments/context_loss/`).
25 turns teach one project (Bluefin, a billing dashboard), with 4 later updates; 16 routine
tasks push them out of view. The plain agent
drops old turns; the dreamer naps on them first (`sleepcycle/agent.py`). Then 30 tasks that only go
right if the agent still knows what it was told. Paired McNemar exact test on pass/fail.

`python experiments/context_loss/run.py --out runs/context_loss`

**Not run yet.** The loop is tested here with a fake model (`python -m pytest -q`); the real run
needs a GPU.
