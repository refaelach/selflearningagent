"""Experiment 1: does the agent remember yesterday without its notes?

The paper's "Sleeping vs Sleepless" test, at agent scale. Day 1 = five short sessions with
20 facts a model can't guess (day1/). Each arm answers the same 20 questions; the human-written
answer key grades them (report card only, never inside the sleep loop). A 12-question general
quiz checks the night didn't break anything else.

Arms:
  sleepless   base model, no notes                      -> expect ~0/20 (floor)
  notes       base model, all notes in the prompt       -> upper bound (what text memory gives)
  naive-sft   LoRA on the raw transcripts, no dreaming  -> the paper's "no dreaming" ablation
  sleep       one night: NREM self-quiz + REM dreams    -> the claim

    python experiments/remember_yesterday/run.py --arms sleepless,notes,naive-sft,sleep \
        --out runs/remember_yesterday

Pass bar for "it works": sleep clearly beats sleepless and naive-sft on facts, and its general
score stays within one question of sleepless.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from sleepcycle import quiz                              # noqa: E402
from sleepcycle.day import load_day                      # noqa: E402
from sleepcycle.nrem import MEMORY_SYSTEM                # noqa: E402

DAY = os.path.join(HERE, "day1")
ARMS = ("sleepless", "notes", "naive-sft", "sleep")
GENERAL_SYSTEM = "You are a helpful assistant. Answer briefly."


def notes_context(episodes) -> str:
    return "Your notes from yesterday's sessions:\n\n" + "\n\n".join(
        f"[{e.id}]\n{e.text}" for e in episodes)


def naive_examples(episodes) -> list:
    """Train directly on the transcripts: no self-quiz, no dreams."""
    return [{"system": MEMORY_SYSTEM, "prompt": "What happened in your sessions yesterday?",
             "completion": e.text} for e in episodes]


def run_arm(arm, trainer, cfg, out_dir, facts, general) -> dict:
    episodes = load_day(DAY)
    context, adapter = "", None
    if arm == "notes":
        context = notes_context(episodes)
    elif arm == "naive-sft":
        adapter = trainer.train_lora(naive_examples(episodes), os.path.join(out_dir, "naive"))
    elif arm == "sleep":
        from sleepcycle.night import run_night
        rep = run_night(DAY, os.path.join(out_dir, "night1"), trainer, cfg)
        adapter = rep["adapter"]
    gen = trainer.generator_with(adapter)
    return {"arm": arm, "adapter": adapter,
            "facts": quiz.grade(gen, facts, MEMORY_SYSTEM, context),
            "general": quiz.grade(gen, general, GENERAL_SYSTEM)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--out", default="runs/remember_yesterday")
    a = ap.parse_args(argv)
    arms = [x.strip() for x in a.arms.split(",") if x.strip()]
    bad = set(arms) - set(ARMS)
    if bad:
        raise SystemExit(f"unknown arm(s): {sorted(bad)}")
    from sleepcycle.backends import HFTrainer, preflight
    from sleepcycle.config import DEFAULT
    preflight(DEFAULT)
    os.makedirs(a.out, exist_ok=True)
    facts = quiz.load_key(os.path.join(HERE, "answer_key.json"))
    general = quiz.load_key(os.path.join(HERE, "retention_key.json"))
    trainer = HFTrainer(DEFAULT)
    results = []
    for arm in arms:
        r = run_arm(arm, trainer, DEFAULT, a.out, facts, general)
        results.append(r)
        print(f"== {arm}: facts {r['facts']['correct']}/{r['facts']['total']}, "
              f"general {r['general']['correct']}/{r['general']['total']}", flush=True)
        with open(os.path.join(a.out, "results.json"), "w") as f:
            json.dump(results, f, indent=2)
    print("\narm         facts   general")
    for r in results:
        print(f"{r['arm']:<11} {r['facts']['correct']:>2}/{r['facts']['total']:<4} "
              f"{r['general']['correct']:>2}/{r['general']['total']}")


if __name__ == "__main__":
    main()
