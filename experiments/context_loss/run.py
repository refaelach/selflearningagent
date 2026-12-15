"""Experiment 2: two agents, same tasks, same small context window. One has the dreamer.

The session (session.json): 18 turns that teach facts and preferences (including later updates
and a look-alike second project), then 16 routine tasks that fill the window until the teaching
turns fall out of it. Then both agents get the probe tasks (key.json): mostly everyday tasks
that only go right if the agent still knows what it was told, plus a few direct questions.

    plain    drops old turns when the window is full (what happens today)
    dreamer  naps on the turns about to be dropped, consolidating them into its LoRA adapter

Both see the same recent window at probe time. The run checks that no teaching turn is still
in either window, so the dreamer can't win by having the notes in view.

    python experiments/context_loss/run.py --out runs/context_loss
"""
import argparse
import dataclasses
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from sleepcycle import quiz                                   # noqa: E402
from sleepcycle.agent import AGENT_SYSTEM, SessionAgent      # noqa: E402

GENERAL_SYSTEM = "You are a helpful assistant. Answer briefly."
GENERAL_KEY = os.path.join(ROOT, "experiments", "remember_yesterday", "retention_key.json")


def load_session():
    with open(os.path.join(HERE, "session.json"), encoding="utf-8") as f:
        return json.load(f)


def run_agent(dreamer: bool, trainer, cfg, out: str, window: int, keep_frac: float) -> dict:
    s = load_session()
    agent = SessionAgent(trainer, cfg, window, dreamer, os.path.join(out, "dreamer" if dreamer
                                                                     else "plain"),
                         keep_frac=keep_frac)
    for i, msg in enumerate(s["teach"] + s["filler"]):
        agent.step(msg)
        print(f"[{agent.name}] turn {i + 1}: window {len(agent.turns)} turns, "
              f"dropped {agent.dropped}, naps {len(agent.naps)}", flush=True)
    still_visible = [t for t in s["teach"] if any(u == t for u, _ in agent.turns)]
    gen = agent.gen()
    return {"agent": agent.name, "window_chars": window, "naps": agent.naps,
            "turns_dropped": agent.dropped, "teach_turns_still_in_window": len(still_visible),
            "probes": quiz.grade(gen, quiz.load_key(os.path.join(HERE, "key.json")),
                                 AGENT_SYSTEM, context=agent.context()),
            "general": quiz.grade(gen, quiz.load_key(GENERAL_KEY), GENERAL_SYSTEM,
                                  max_new_tokens=96)}


def summary(results: list) -> str:
    scen = sorted({k for r in results for k in r["probes"]["by_scenario"]})
    lines = ["agent     probes  " + "  ".join(f"{s:>13}" for s in scen) + "  general  naps"]
    for r in results:
        p = r["probes"]
        lines.append(f"{r['agent']:<9} {p['correct']:>2}/{p['total']:<4} "
                     + "  ".join(f"{p['by_scenario'].get(s, '-'):>13}" for s in scen)
                     + f"  {r['general']['correct']:>2}/{r['general']['total']:<5}"
                     + f"  {sum(n['slept'] for n in r['naps'])}/{len(r['naps'])}")
    by = {r["agent"]: r for r in results}
    if "plain" in by and "dreamer" in by:
        t = quiz.paired(by["dreamer"]["probes"]["rows"], by["plain"]["probes"]["rows"])
        lines.append(f"only dreamer passed {t['only_a']}, only plain passed {t['only_b']}, "
                     f"McNemar exact p = {t['p_value']:.4f}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/context_loss")
    ap.add_argument("--window", type=int, default=8000, help="context window, in characters")
    ap.add_argument("--keep-frac", type=float, default=0.25,
                    help="after overflow, drop old turns until the window is this full")
    ap.add_argument("--nap-rounds", type=int, default=2, help="ReST-EM rounds per nap (cap)")
    ap.add_argument("--agents", default="plain,dreamer")
    a = ap.parse_args(argv)
    agents = [x.strip() for x in a.agents.split(",") if x.strip()]
    if not agents or set(agents) - {"plain", "dreamer"}:
        raise SystemExit("--agents takes plain and/or dreamer")
    from sleepcycle.backends import HFTrainer, preflight
    from sleepcycle.config import DEFAULT
    cfg = dataclasses.replace(DEFAULT, sleep=dataclasses.replace(DEFAULT.sleep,
                                                                 rounds=a.nap_rounds))
    preflight(cfg)
    os.makedirs(a.out, exist_ok=True)
    trainer, results = HFTrainer(cfg), []
    for name in agents:
        results.append(run_agent(name == "dreamer", trainer, cfg, a.out, a.window, a.keep_frac))
        with open(os.path.join(a.out, "results.json"), "w") as f:
            json.dump(results, f, indent=2)
    by = {r["agent"]: r for r in results}
    if len(by) == 2:
        with open(os.path.join(a.out, "paired.json"), "w") as f:
            json.dump(quiz.paired(by["dreamer"]["probes"]["rows"], by["plain"]["probes"]["rows"]),
                      f, indent=2)
    print("\n" + summary(results))


if __name__ == "__main__":
    main()
