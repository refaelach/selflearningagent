"""Check the memory organizer on a saved day, before paying for a full run.

    python experiments/context_loss/organize_check.py --day <episode dir> --out <dir>

Runs the organizer (base model only) on the day's episodes and writes organized/*.md,
organized.jsonl and check.json. The answer key is a report card here, never an input: for every
"latest" task it counts whether the organized notes still hold a rejected (old) value and whether
they hold an accepted (current) value, before and after organizing.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from sleepcycle.day import load_day  # noqa: E402
from sleepcycle.organize import organize  # noqa: E402

KEY = os.path.join(os.path.dirname(__file__), "key.json")


def card(text: str, tasks: list) -> dict:
    low = text.lower()
    rows = {t["id"]: {"stale": [r for r in t.get("reject", []) if r.lower() in low],
                      "current": any(a.lower() in low for a in t.get("accept", []))} for t in tasks}
    return {"stale": sum(1 for r in rows.values() if r["stale"]),
            "current": sum(1 for r in rows.values() if r["current"]), "rows": rows}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    from sleepcycle.backends import HFGenerator
    from sleepcycle.config import DEFAULT
    episodes = load_day(a.day)
    t0 = time.time()
    new, replaced = organize(HFGenerator(cfg=DEFAULT), episodes, DEFAULT.sleep.micro_batch)
    secs = round(time.time() - t0)
    os.makedirs(os.path.join(a.out, "organized"), exist_ok=True)
    for e in new:
        with open(os.path.join(a.out, "organized", f"{e.id}.md"), "w", encoding="utf-8") as f:
            f.write(e.text + "\n")
    with open(os.path.join(a.out, "organized.jsonl"), "w", encoding="utf-8") as f:
        for r in replaced:
            f.write(json.dumps(r) + "\n")
    tasks = [t for t in json.load(open(KEY, encoding="utf-8")) if t["scenario"] == "latest"]
    before = card("\n".join(e.text for e in episodes), tasks)
    after = card("\n".join(e.text for e in new), tasks)
    lines = lambda eps: sum(len(e.text.splitlines()) for e in eps)  # noqa: E731
    res = {"seconds": secs, "replaced": len(replaced), "lines_before": lines(episodes),
           "lines_after": lines(new), "latest_tasks": len(tasks),
           "before": {k: v for k, v in before.items() if k != "rows"},
           "after": {k: v for k, v in after.items() if k != "rows"}, "rows_after": after["rows"]}
    with open(os.path.join(a.out, "check.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(json.dumps({k: v for k, v in res.items() if k != "rows_after"}), flush=True)
    for r in replaced:
        print(f"REPLACED  {r['old']!r}  ->  {r['new']!r}", flush=True)


if __name__ == "__main__":
    main()
