"""Dream-only noise test: does the weight noise make dreams stranger, and do they survive?

Dreams one round at several noise strengths (expert_scale) on a saved day, with the night's own
dream adapter, then runs the night's filters (real, novel). No training. Every level uses the
same seeds (same request type, line, twist, sampling seed and expert seed), so only the noise
strength changes. Level 0 runs twice: if its two runs differ, sampling isn't repeatable and the
"same as no noise" share is not meaningful.

  python experiments/dream_noise/run.py --day episode/ --dream-adapter comprehension0 --out out

Writes out/dreams.jsonl (every dream, its level and fate) and out/results.json (counts).
"""
import argparse
import dataclasses
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from sleepcycle import rem  # noqa: E402
from sleepcycle.experts import ExpertPool  # noqa: E402
from sleepcycle.reward import normalize  # noqa: E402

LEVELS = [("none", 0.0), ("none-again", 0.0), ("0.2%", 0.002), ("1%", 0.01), ("3%", 0.03)]


def level_config(base, scale: float, dreams: int):
    return dataclasses.replace(base, sleep=dataclasses.replace(
        base.sleep, expert_scale=scale, expert_mode="noise" if scale > 0 else "off",
        dreams_per_round=dreams))


class Seeded:
    """Seeds sampling before each batch, so every level draws the same random numbers."""

    def __init__(self, gen, seed: int):
        self.gen, self.seed, self.calls = gen, seed, 0

    def generate_many(self, *a, **k):
        import torch
        torch.manual_seed(self.seed + self.calls)
        self.calls += 1
        return self.gen.generate_many(*a, **k)


def summarize(rows: list) -> dict:
    """Per level: dreams, real, novel (= would reach selection), and how many requests are
    word for word the same as with no noise."""
    plain = {normalize(r["request"]) for r in rows if r["level"] == "none"}
    out = {}
    for name, _ in LEVELS:
        mine = [r for r in rows if r["level"] == name]
        if not mine:
            continue
        out[name] = {"dreams": len(mine),
                     "real": sum(r["fate"] != "not real" for r in mine),
                     "novel": sum(r["fate"] == "passed" for r in mine),
                     "same_as_no_noise": sum(normalize(r["request"]) in plain for r in mine)}
    return out


def fates(dreams, real, novel) -> list:
    r, n = {normalize(d.request) for d in real}, {normalize(d.request) for d in novel}
    return ["passed" if normalize(d.request) in n else
            "not novel" if normalize(d.request) in r else "not real" for d in dreams]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--day", required=True)
    ap.add_argument("--dream-adapter", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dreams", type=int, default=30)
    a = ap.parse_args(argv)
    from sleepcycle.backends import HFGenerator, log, preflight
    from sleepcycle.config import DEFAULT
    from sleepcycle.day import load_day
    preflight(DEFAULT)
    os.makedirs(a.out, exist_ok=True)
    episodes = load_day(a.day)
    by_level = {}
    for name, scale in LEVELS:                 # all dreaming first: one model load
        cfg = level_config(DEFAULT, scale, a.dreams)
        gen = Seeded(HFGenerator(cfg=cfg, adapter_path=a.dream_adapter), seed=1234)
        pool = ExpertPool(p_random=cfg.sleep.expert_p_random)   # empty: always a fresh expert
        by_level[name] = rem.dream(gen, episodes, cfg.sleep, 0, pool)
        log(f"level {name}: {len(by_level[name])} dreams")
    s = DEFAULT.sleep
    base = HFGenerator(cfg=DEFAULT)            # the night's task model and judge at round 0
    rows = []
    for name, _ in LEVELS:
        edits = rem.write_responses(base, by_level[name], episodes, s)
        real = rem.ground_filter(base, edits, episodes, s.micro_batch)
        novel = rem.novel_filter(base, real, set(), base, s.micro_batch)
        for d, fate in zip(edits, fates(edits, real, novel)):
            rows.append(dict(d.log_row(fate), level=name))
        with open(os.path.join(a.out, "dreams.jsonl"), "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        res = summarize(rows)
        json.dump(res, open(os.path.join(a.out, "results.json"), "w"), indent=1)
        log(f"level {name}: {res[name]}")
    print("level        dreams  real  novel  same-as-no-noise")
    for name, r in summarize(rows).items():
        print(f"{name:<12} {r['dreams']:>6} {r['real']:>5} {r['novel']:>6} "
              f"{r['same_as_no_noise']:>8}")


if __name__ == "__main__":
    main()
