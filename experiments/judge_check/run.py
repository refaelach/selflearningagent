"""Judge check: how often does the base-model judge agree with hand labels?

The sleep loop trusts the base model for four verdicts: same details (recall gate, novelty),
same question (gate leak check), still good (retention gate), grounded ("real" dream filter).
pairs.json holds hand-labelled cases for each, written in the Claude Code session. Report card
only: nothing here feeds the sleep loop.

  python experiments/judge_check/run.py --out runs/judge_check
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from sleepcycle import judge as J  # noqa: E402
from sleepcycle.nrem import TEACHER_SYSTEM, generate_batched  # noqa: E402
from sleepcycle.rem import GROUND_PROMPT  # noqa: E402


def load() -> dict:
    with open(os.path.join(HERE, "pairs.json"), encoding="utf-8") as f:
        return {k: v for k, v in json.load(f).items() if not k.startswith("_")}


def verdicts(gen, kind: str, items: list, micro: int = 6) -> list:
    if kind == "same_details":
        return J.same_details(gen, [x["reference"] for x in items], [x["answer"] for x in items],
                              micro)
    if kind == "same_question":
        return J.same_question(gen, [(x["a"], x["b"]) for x in items], micro)
    if kind == "still_good":
        return J.still_good(gen, [x["question"] for x in items], [x["reference"] for x in items],
                            [x["answer"] for x in items], micro)
    if kind == "grounded":
        prompts = [GROUND_PROMPT.format(notes=x["notes"], dream=x["text"]) for x in items]
        outs = generate_batched(gen, TEACHER_SYSTEM, prompts, micro, max_new_tokens=4)
        return [o.strip().upper().startswith("YES") for o in outs]
    raise ValueError(kind)


def score(items: list, said: list) -> dict:
    """Agreement, plus the two error kinds: passed what should fail, failed what should pass."""
    wrong_pass = [x for x, v in zip(items, said) if v and not x["label"]]
    wrong_fail = [x for x, v in zip(items, said) if not v and x["label"]]
    ok = len(items) - len(wrong_pass) - len(wrong_fail)
    return {"agree": f"{ok}/{len(items)}", "wrong_pass": wrong_pass, "wrong_fail": wrong_fail}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    from sleepcycle.backends import HFGenerator
    from sleepcycle.config import DEFAULT
    gen = HFGenerator(cfg=DEFAULT)
    res = {k: score(items, verdicts(gen, k, items)) for k, items in load().items()}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    for k, r in res.items():
        print(f"{k:<14} agree {r['agree']:>6}  wrong pass {len(r['wrong_pass'])}  "
              f"wrong fail {len(r['wrong_fail'])}")


if __name__ == "__main__":
    main()
