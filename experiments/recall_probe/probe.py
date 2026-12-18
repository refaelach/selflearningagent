"""Recall probe: are the day's facts in the weights?

Asks each model the same 64 fact questions (questions.json, written in the Claude Code session),
with no chat history. Greedy answers, scored by fixed patterns. For the 9 facts that were
updated during the day it also records whether the answer gives the old value.

Arms: `--arm name=adapter_dir` (repeatable; `name=` alone = the base model). `--notes FILE` adds
one more arm: the base model with that notes file in its system prompt (what Hermes keeps).

  python experiments/recall_probe/probe.py --arm base= --arm slept=runs/.../consolidated \
      --notes MEMORY.md --out runs/recall_probe
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from sleepcycle.nrem import MEMORY_SYSTEM  # noqa: E402  (the system the dreamer trained with)


def normalize(text: str) -> str:
    t = text.lower().replace("\u2019", "'")
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)   # 4,800 -> 4800
    t = t.replace("$", "")
    return re.sub(r"\s+", " ", t)


def score(question: dict, answer: str) -> str:
    """fact: hit | miss.  update: new | old | both | miss."""
    a = normalize(answer)
    hit = all(re.search(p, a) for p in question["all"])
    if question["kind"] != "update":
        return "hit" if hit else "miss"
    old = any(re.search(p, a) for p in question["old"])
    return {(True, False): "new", (False, True): "old", (True, True): "both"}.get((hit, old), "miss")


def summarize(rows: list) -> dict:
    facts = [r for r in rows if r["kind"] == "fact"]
    upd = [r for r in rows if r["kind"] == "update"]
    count = lambda rs, v: sum(1 for r in rs if r["score"] == v)  # noqa: E731
    return {"facts": f"{count(facts, 'hit')}/{len(facts)}",
            "updates_new": f"{count(upd, 'new')}/{len(upd)}",
            "updates_old": f"{count(upd, 'old')}/{len(upd)}",
            "updates_both": f"{count(upd, 'both')}/{len(upd)}",
            "total": f"{count(facts, 'hit') + count(upd, 'new')}/{len(rows)}"}


def parse_arm(spec: str) -> tuple:
    name, _, path = spec.partition("=")
    return name, (path or None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arm", action="append", required=True)
    ap.add_argument("--notes")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-new-tokens", type=int, default=96)
    a = ap.parse_args(argv)
    from sleepcycle.backends import HFGenerator, preflight
    from sleepcycle.config import DEFAULT
    preflight(DEFAULT)
    qs = json.load(open(os.path.join(HERE, "questions.json")))
    arms = [(n, p, MEMORY_SYSTEM) for n, p in map(parse_arm, a.arm)]
    if a.notes:
        notes = open(a.notes, encoding="utf-8").read()
        arms.append(("base+notes", None, MEMORY_SYSTEM + "\n\nYour notes:\n" + notes))
    os.makedirs(a.out, exist_ok=True)
    results = {}
    for name, path, system in arms:
        gen = HFGenerator(cfg=DEFAULT, adapter_path=path)
        answers = []
        for i in range(0, len(qs), 16):
            answers += gen.generate_many(system, [q["question"] for q in qs[i:i + 16]],
                                         max_new_tokens=a.max_new_tokens)
        rows = [{"id": q["id"], "kind": q["kind"], "answer": ans, "score": score(q, ans)}
                for q, ans in zip(qs, answers)]
        results[name] = {"adapter": path, "summary": summarize(rows), "rows": rows}
        print(f"{name:12s} {json.dumps(results[name]['summary'])}", flush=True)
    with open(os.path.join(a.out, "results.json"), "w") as f:
        json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
