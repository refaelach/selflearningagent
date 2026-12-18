"""Train-harder sweep: retrain the night's kept examples with other settings, then probe.

Each arm trains a fresh LoRA on the same examples (a kept.jsonl from a night) with its own
learning rate and target layers, then answers the 64 recall questions (questions.json) and the
gate's general prompts. Retention = share of general answers the base model judges still correct
next to its own (the gate's measure, judge.py; the gate keeps a night only at >= 0.9).

  python experiments/recall_probe/sweep.py --examples kept.jsonl --out runs/sweep
"""
import argparse
import dataclasses
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)

import probe  # noqa: E402
from sleepcycle.nrem import MEMORY_SYSTEM  # noqa: E402

ATTN = ("q_proj", "k_proj", "v_proj", "o_proj")
MLP = ("gate_proj", "up_proj", "down_proj")
ARMS = {                                   # name: (learning rate, target layers)
    "lr1e-4_attn": (1e-4, ATTN),
    "lr1e-4_attn+mlp": (1e-4, ATTN + MLP),
    "lr2e-4_attn+mlp": (2e-4, ATTN + MLP),
}


def arm_config(base, lr: float, targets: tuple):
    """As run on 18 Dec: fixed 100 steps, loss on the full chat (the engine defaults then)."""
    return dataclasses.replace(base, train=dataclasses.replace(
        base.train, learning_rate=lr, lora_targets=tuple(targets), train_epochs=0.0,
        train_steps=100, loss_on="full"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--examples", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--arms", default=",".join(ARMS))
    a = ap.parse_args(argv)
    from sleepcycle import gate
    from sleepcycle.backends import HFGenerator, HFTrainer, preflight
    from sleepcycle.config import DEFAULT
    preflight(DEFAULT)
    rows = [json.loads(x) for x in open(a.examples, encoding="utf-8") if x.strip()]
    qs = json.load(open(os.path.join(HERE, "questions.json")))
    os.makedirs(a.out, exist_ok=True)
    base = HFGenerator(cfg=DEFAULT)
    reference = gate.reference_answers(base)
    results = {}
    for name in a.arms.split(","):
        lr, targets = ARMS[name]
        cfg = arm_config(DEFAULT, lr, targets)
        adapter = HFTrainer(cfg).train_lora(rows, os.path.join(a.out, "adapters", name))
        gen = HFGenerator(cfg=cfg, adapter_path=adapter)
        answers = []
        for i in range(0, len(qs), 16):
            answers += gen.generate_many(MEMORY_SYSTEM, [q["question"] for q in qs[i:i + 16]],
                                         max_new_tokens=96)
        scored = [{"id": q["id"], "kind": q["kind"], "answer": ans, "score": probe.score(q, ans)}
                  for q, ans in zip(qs, answers)]
        summary = probe.summarize(scored)
        summary["retention"] = round(gate.retention_score(gen, reference, base), 3)
        results[name] = {"lr": lr, "targets": list(targets), "summary": summary, "rows": scored}
        print(f"{name:18s} {json.dumps(summary)}", flush=True)
        with open(os.path.join(a.out, "results.json"), "w") as f:
            json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
