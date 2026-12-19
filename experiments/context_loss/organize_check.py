"""Check the memory organizer on a saved day, before paying for a full run.

    python experiments/context_loss/organize_check.py --day <episode dir> --out <dir>

Runs the organizer (the base model, or the larger organizers named with --organizers) on the day's episodes and on the hand-written cases in
organize_cases.json (one case per way a fact could slip through) and the three full workdays in
organize_days.json, and writes organized/*.md,
organized.jsonl, cases.jsonl, days.jsonl, trace.jsonl and check.json. The answer key is a report card here, never an input: for every
"latest" task it counts whether the organized notes still hold a rejected (old) value and whether
they hold an accepted (current) value, before and after organizing.
"""
import argparse
import json
import re
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from sleepcycle.day import load_day  # noqa: E402
from sleepcycle.factlog import factlog  # noqa: E402
from sleepcycle.organize import organize  # noqa: E402

METHODS = {"organizer": organize, "factlog": factlog}

KEY = os.path.join(os.path.dirname(__file__), "key.json")
CASES = os.path.join(os.path.dirname(__file__), "organize_cases.json")
DAYS = os.path.join(os.path.dirname(__file__), "organize_days.json")
KEEP = os.path.join(os.path.dirname(__file__), "run7_keep.json")


def kept(text: str, keep: list) -> dict:
    """Facts of run 7's day that must survive organizing: each is a regex that must match one
    line of the output. Report card only; nothing here goes back to the organizer."""
    lines = text.splitlines()
    missing = [k["fact"] for k in keep if not any(re.search(k["re"], l, re.I) for l in lines)]
    return {"kept": len(keep) - len(missing), "of": len(keep), "missing": missing}


def day_episodes(day: dict) -> list:
    from sleepcycle.day import Episode
    return [Episode(f"{day['id']}-{h}", "\n".join(f"user: {l}" for l in lines))
            for h, lines in sorted(day["hours"].items())]


def score_day(day: dict, out_text: str) -> dict:
    """Per change: the current value is there and no old value is left outside that change's
    updating line. Plus every value that should stay is still there."""
    lines = out_text.splitlines()
    low = out_text.lower()
    rows = []
    for c in day["changes"]:
        rest = "\n".join(l for l in lines if l != f"user: {c['by']}").lower()
        stale = [v for v in c["stale"] if v.lower() in rest]
        missing = [v for v in c["current"] if v.lower() not in low]
        rows.append({"what": c["what"], "pass": not stale and not missing, "stale": stale,
                     "missing": missing})
    lost = [v for v in day["keep"] if v.lower() not in low]
    return {"id": day["id"], "changes_ok": sum(r["pass"] for r in rows),
            "changes": len(rows), "lost": lost, "rows": rows}


def run_days(gen, micro: int, think: int = 0, method=organize) -> list:
    out = []
    for d in json.load(open(DAYS, encoding="utf-8")):
        eps = day_episodes(d)
        trace = []
        new, log = method(gen, eps, micro, trace=trace, think=think)
        text = "\n".join(e.text for e in new)
        out.append(dict(score_day(d, text), out=text, log=log, trace=trace))
    return out


def score_case(case: dict, out_text: str) -> dict:
    """A case passes when no old value is left outside the updating line(s) and every value that
    should stay is still there."""
    by = {f"user: {case['lines'][i]}" for i in case["by"]}
    rest = "\n".join(l for l in out_text.splitlines() if l not in by).lower()
    stale = [v for v in case["stale"] if v.lower() in rest]
    lost = [v for v in case["keep"] if v.lower() not in out_text.lower()]
    return {"id": case["id"], "crack": case["crack"], "pass": not stale and not lost,
            "stale": stale, "lost": lost, "out": out_text}


def run_cases(gen, micro: int, think: int = 0, method=organize) -> list:
    from sleepcycle.day import Episode
    rows = []
    for c in json.load(open(CASES, encoding="utf-8")):
        ep = Episode(c["id"], "\n".join(f"user: {l}" for l in c["lines"]))
        trace = []
        new, log = method(gen, [ep], micro, trace=trace, think=think)
        rows.append(dict(score_case(c, new[0].text), log=log, trace=trace))
    return rows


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
    ap.add_argument("--organizers", default="base",
                    help="comma list of names in config.ORGANIZERS; each gets its own folder")
    ap.add_argument("--methods", default="organizer",
                    help="comma list of organizer (overnight pairs) and factlog (one call per line, "
                         "whole sheet); each organizer model runs every method, loaded once")
    a = ap.parse_args(argv)
    names = a.organizers.split(",")
    if len(names) == 1:
        return run_one(names[0], a.day, a.out, a.methods.split(","))
    # Each organizer in its own process: a CUDA crash in one must not break the next.
    import subprocess
    from sleepcycle.config import ORGANIZERS
    summary = {}
    for name in names:
        subprocess.run([sys.executable, "-u", os.path.abspath(__file__), "--day", a.day,
                        "--out", a.out, "--organizers", name, "--methods", a.methods])
        path = os.path.join(a.out, name, "methods.json")
        summary[name] = (json.load(open(path, encoding="utf-8")) if os.path.exists(path)
                         else {"error": "process died; see run.log"})
        failed = "error" in summary[name] or any(
            isinstance(r, dict) and "error" in r for r in summary[name].values())
        fb = ORGANIZERS[name].fallback
        if failed and fb and fb not in names:
            names.append(fb)
        with open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
    print("SUMMARY " + json.dumps(summary), flush=True)


def run_one(name: str, day: str, out_dir: str, methods=("organizer",), keep: bool = False):
    """Every method on one loaded model; each writes <out>/<name>/result.json (the first method,
    as before) or <out>/<name>-<method>/result.json, and <out>/<name>/result.json holds them all
    when there is more than one. <out>/<name>/methods.json always holds {method: result}.
    keep=True leaves the model loaded for the next job (runner.py)."""
    from sleepcycle.backends import HFGenerator, drop_from_cache, organizer_generator
    from sleepcycle.config import DEFAULT, ORGANIZERS
    org = ORGANIZERS[name]
    gen = organizer_generator(DEFAULT, org) if org.model_id else HFGenerator(cfg=DEFAULT)
    episodes = load_day(day)
    allres = {}
    for m in methods:
        out = os.path.join(out_dir, name if m == "organizer" else f"{name}-{m}")
        os.makedirs(out, exist_ok=True)
        print(f"===== ORGANIZER {name} ({org.model_id or DEFAULT.model_id}) METHOD {m}", flush=True)
        try:
            res = check_one(gen, org.micro_batch, org.think_tokens, episodes, out, METHODS[m])
        except Exception as e:
            import traceback
            traceback.print_exc()
            res = {"error": f"{type(e).__name__}: {str(e)[:300]}"}
        if getattr(gen, "usage", None):
            res["usage"] = dict(gen.usage)  # hosted model: calls and tokens, for the bill
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(res, f, indent=2)
        allres[m] = res
    if len(methods) > 1:
        os.makedirs(os.path.join(out_dir, name), exist_ok=True)
        with open(os.path.join(out_dir, name, "result.json"), "w", encoding="utf-8") as f:
            json.dump(allres, f, indent=2)
        print("METHODS " + json.dumps(allres), flush=True)
    os.makedirs(os.path.join(out_dir, name), exist_ok=True)
    with open(os.path.join(out_dir, name, "methods.json"), "w", encoding="utf-8") as f:
        json.dump(allres, f, indent=2)              # {method: result}, read by main and runner
    if org.model_id and not org.api and not keep:
        drop_from_cache(org.model_id)
    return allres if len(methods) > 1 else allres[methods[0]]


def check_one(gen, micro: int, think: int, episodes: list, out: str, method=organize) -> dict:
    t_all = time.time()
    os.makedirs(out, exist_ok=True)
    cases = run_cases(gen, micro, think, method)
    with open(os.path.join(out, "cases.jsonl"), "w", encoding="utf-8") as f:
        for r in cases:
            f.write(json.dumps(r) + "\n")
            print(f"CASE {'PASS' if r['pass'] else 'FAIL'}  {r['id']} ({r['crack']})"
                  f"{'  stale ' + str(r['stale']) if r['stale'] else ''}"
                  f"{'  lost ' + str(r['lost']) if r['lost'] else ''}", flush=True)
    days = run_days(gen, micro, think, method)
    with open(os.path.join(out, "days.jsonl"), "w", encoding="utf-8") as f:
        for r in days:
            f.write(json.dumps(r) + "\n")
            print(f"DAY {r['id']}: {r['changes_ok']}/{r['changes']} changes clean, "
                  f"lost {r['lost'] or 'nothing'}", flush=True)
            for row in r["rows"]:
                if not row["pass"]:
                    print(f"   FAIL {row['what']}: stale {row['stale']} missing {row['missing']}",
                          flush=True)
    t0 = time.time()
    trace = []
    new, replaced = method(gen, episodes, micro, trace=trace, think=think)
    with open(os.path.join(out, "trace.jsonl"), "w", encoding="utf-8") as f:
        for r in trace:
            f.write(json.dumps(r) + "\n")
    secs = round(time.time() - t0)
    os.makedirs(os.path.join(out, "organized"), exist_ok=True)
    for e in new:
        with open(os.path.join(out, "organized", f"{e.id}.md"), "w", encoding="utf-8") as f:
            f.write(e.text + "\n")
    with open(os.path.join(out, "organized.jsonl"), "w", encoding="utf-8") as f:
        for r in replaced:
            f.write(json.dumps(r) + "\n")
    tasks = [t for t in json.load(open(KEY, encoding="utf-8")) if t["scenario"] == "latest"]
    before = card("\n".join(e.text for e in episodes), tasks)
    after = card("\n".join(e.text for e in new), tasks)
    keep = json.load(open(KEEP, encoding="utf-8")) if os.path.exists(KEEP) else []
    kept_before = kept("\n".join(e.text for e in episodes), keep)
    kept_after = kept("\n".join(e.text for e in new), keep)
    lines = lambda eps: sum(len(e.text.splitlines()) for e in eps)  # noqa: E731
    kinds = {}
    for r in replaced:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    res = {"cases_passed": sum(r["pass"] for r in cases), "cases": len(cases),
           "days": {r["id"]: f"{r['changes_ok']}/{r['changes']} clean, lost {len(r['lost'])}"
                    for r in days},
           "seconds": secs, "total_seconds": round(time.time() - t_all), "organizer_log": kinds, "lines_before": lines(episodes),
           "lines_after": lines(new), "latest_tasks": len(tasks),
           "before": {k: v for k, v in before.items() if k != "rows"},
           "after": {k: v for k, v in after.items() if k != "rows"},
           "kept_before": kept_before, "kept_after": kept_after, "rows_after": after["rows"]}
    with open(os.path.join(out, "check.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(json.dumps({k: v for k, v in res.items() if k != "rows_after"}), flush=True)
    for r in replaced:
        if r["kind"] == "unresolved change":
            print(f"UNRESOLVED  {r['line']!r}", flush=True)
        else:
            print(f"{r['kind'].upper()}  {r.get('old')!r}  ->  {r.get('new', r.get('why'))!r}", flush=True)
    return {k: v for k, v in res.items() if k != "rows_after"}


if __name__ == "__main__":
    main()
