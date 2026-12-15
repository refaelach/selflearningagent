"""One night of sleep: WAKE (load the day) -> NREM (self-quiz) -> REM (dream) -> gate.

    python -m sleepcycle.night --day path/to/day --out runs/night1 [--memory MEMORY.md]
                               [--init-adapter runs/night0/adapter] [--replay runs/night0/kept.jsonl]

ReST-EM loop: each round dreams on the current best model, trains a candidate adapter on
everything kept so far (yesterday's replay + tonight's self-quiz + kept dreams), and keeps it
only if held-out recall improves and retention stays above the floor. `rounds` is a cap; the
night stops at the first round that doesn't improve.

Outputs in --out: adapter/ (the night's best), kept.jsonl (replay for tomorrow), report.json.
"""
import argparse
import json
import os
import shutil
from dataclasses import asdict

from . import gate, nrem, rem
from .backends import log
from .config import DEFAULT, ModelConfig
from .day import load_day


def _write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _read_jsonl(path):
    if not path:
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def run_night(day_dir: str, out_dir: str, trainer, cfg: ModelConfig = DEFAULT,
              prior_memory: str = "", init_adapter=None, replay=None) -> dict:
    s = cfg.sleep
    os.makedirs(out_dir, exist_ok=True)
    episodes = load_day(day_dir)
    if not episodes:
        raise SystemExit(f"no episodes in {day_dir}")
    log(f"WAKE: {len(episodes)} episode(s) from {day_dir}")

    self_gen = trainer.generator_with(init_adapter)       # who the agent is at bedtime
    base_gen = trainer.generator_with(None)

    # NREM: self-quiz with the notes open; hold some probes out as the gate.
    probes = nrem.self_quiz(self_gen, episodes, s.probes_per_episode, s.gen_max_new_tokens)
    train_p, hold_p = nrem.split_probes(probes, s.probe_holdout_frac, s.seed)
    seeds = nrem.seed_examples(train_p)
    log(f"NREM: {len(probes)} probes ({len(train_p)} train / {len(hold_p)} held out)")

    reference = gate.reference_answers(base_gen)
    best_recall = gate.recall_score(self_gen, hold_p)
    report = {"model_id": cfg.model_id, "day": day_dir, "episodes": [e.id for e in episodes],
              "probes": len(probes), "holdout": len(hold_p),
              "recall_before": best_recall, "rounds": [], "config": asdict(cfg)}
    log(f"gate before sleep: recall {best_recall:.3f}")

    replay = list(replay or [])
    kept_dreams, best_adapter, best_examples = [], init_adapter, None
    for r in range(s.rounds):
        current = trainer.generator_with(best_adapter)    # dream on the best model so far
        dreams = rem.dream(current, episodes, s, r, prior_memory)
        grounded = rem.ground_filter(self_gen, dreams, episodes)
        chosen = rem.select(current, grounded, s.keep_per_episode, s.random_keep, s.seed + r)
        examples = replay + seeds + [d.example() for d in kept_dreams + chosen]
        cand = trainer.train_lora(examples, os.path.join(out_dir, f"round{r}"), init_adapter)
        cgen = trainer.generator_with(cand)
        recall = gate.recall_score(cgen, hold_p)
        retention = gate.retention_score(cgen, reference)
        ok = gate.accept(recall, best_recall, retention, s.retention_floor)
        report["rounds"].append({"round": r, "dreams": len(dreams), "grounded": len(grounded),
                                 "selected": len(chosen), "examples": len(examples),
                                 "recall": recall, "retention": retention, "kept": ok})
        log(f"REM round {r}: {len(dreams)} dreams, {len(grounded)} grounded, {len(chosen)} kept;"
            f" recall {recall:.3f} (best {best_recall:.3f}), retention {retention:.3f} -> "
            + ("KEEP" if ok else "REVERT, stop"))
        if not ok:
            break
        best_recall, best_adapter, best_examples = recall, cand, examples
        kept_dreams += chosen

    report["recall_after"] = best_recall
    report["slept"] = best_adapter != init_adapter
    if report["slept"]:
        final = os.path.join(out_dir, "adapter")
        if os.path.isdir(best_adapter):
            shutil.copytree(best_adapter, final, dirs_exist_ok=True)
            report["adapter"] = final
        else:                              # nothing on disk to copy: report what was trained
            report["adapter"] = best_adapter
        _write_jsonl(os.path.join(out_dir, "kept.jsonl"), best_examples)
    else:
        report["adapter"] = init_adapter
        _write_jsonl(os.path.join(out_dir, "kept.jsonl"), replay)
    with open(os.path.join(out_dir, "report.json"), "w") as f:
        json.dump(report, f, indent=2)
    log(f"night done: recall {report['recall_before']:.3f} -> {best_recall:.3f}, "
        f"adapter {report['adapter']}")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--day", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--memory", help="long-term memory file (e.g. MEMORY.md) for connection dreams")
    ap.add_argument("--init-adapter")
    ap.add_argument("--replay", help="kept.jsonl from the previous night")
    a = ap.parse_args(argv)
    from .backends import HFTrainer, preflight
    preflight(DEFAULT)
    memory = open(a.memory, encoding="utf-8").read() if a.memory else ""
    run_night(a.day, a.out, HFTrainer(DEFAULT), DEFAULT, memory, a.init_adapter,
              _read_jsonl(a.replay))


if __name__ == "__main__":
    main()
