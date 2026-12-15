"""The report card: grade answers against a human-written key.

Used only to judge an experiment AFTER the fact, never inside the sleep loop. The key is written
by the developer (in a Claude Code session), never by the model being tested.

Key item fields (all optional except the prompt):
  prompt / question   what the agent is asked to do
  accept              any one must appear (case and punctuation ignored); [] = no requirement
  all                 every one must appear
  reject              wrong answers (e.g. an outdated value or the other project's server). The
                      FIRST of accept/reject to appear decides, so "kestrel-02, not kestrel-01"
                      passes and "March 3" before "March 17" fails.
  checks              bullets [min, max]   bullet lines in the answer
                      forbid [words]       none may appear
                      require_case [s]     each must appear with exact case (e.g. "SELECT")
                      times_not_before     every clock time mentioned is at or after this, and
                                           at least one is mentioned
"""
import json
import re

from .reward import normalize

_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+", re.M)
_TIME = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\b|\b(\d{1,2}):(\d{2})\b", re.I)


def load_key(path: str) -> list:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _find(norm_answer: str, phrase: str) -> int:
    p = normalize(phrase)
    if not p:
        return -1
    i = f" {norm_answer} ".find(f" {p} ")
    return i


def is_correct(answer: str, accept: list) -> bool:
    a = normalize(answer)
    return any(_find(a, x) >= 0 for x in accept)


def clock_times(text: str) -> list:
    """Minutes after midnight for each clock time in the text (9am, 9:15, 2:30 pm, 11 a.m.)."""
    out = []
    for h1, m1, ap, h2, m2 in _TIME.findall(text or ""):
        if h1:
            h, m = int(h1), int(m1 or 0)
            if ap.lower() == "p" and h < 12:
                h += 12
            if ap.lower() == "a" and h == 12:
                h = 0
        else:
            h, m = int(h2), int(m2)
        if h < 24 and m < 60:
            out.append(h * 60 + m)
    return out


def check(answer: str, item: dict) -> dict:
    """Per-rule verdicts for one answer; the item passes if all are True."""
    a = normalize(answer)
    v = {}
    accept, reject = item.get("accept") or [], item.get("reject") or []
    if accept or reject:
        hits = [(_find(a, x), True) for x in accept] + [(_find(a, x), False) for x in reject]
        hits = sorted(h for h in hits if h[0] >= 0)
        v["accept"] = bool(hits) and hits[0][1] if accept else not hits
    if item.get("all"):
        v["all"] = all(_find(a, x) >= 0 for x in item["all"])
    c = item.get("checks") or {}
    if "bullets" in c:
        lo, hi = c["bullets"]
        v["bullets"] = lo <= len(_BULLET.findall(answer or "")) <= hi
    if "forbid" in c:
        v["forbid"] = not any(_find(a, w) >= 0 for w in c["forbid"])
    if "require_case" in c:
        v["require_case"] = all(s in (answer or "") for s in c["require_case"])
    if "times_not_before" in c:
        hh, mm = c["times_not_before"].split(":")
        floor = int(hh) * 60 + int(mm)
        ts = clock_times(answer)
        v["times_not_before"] = bool(ts) and min(ts) >= floor
    return v


def passed(answer: str, item: dict) -> bool:
    return all(check(answer, item).values())


def grade(gen, key: list, system: str, context: str = "", context_fn=None,
          max_new_tokens: int = 256) -> dict:
    """Run every item (optionally with context prepended) and grade it."""
    def prompt(q):
        ctx = context_fn(q) if context_fn else context
        text = q.get("prompt") or q["question"]
        return f"{ctx}\n\n{text}" if ctx else text
    outs = gen.generate_many(system, [prompt(q) for q in key], max_new_tokens=max_new_tokens)
    rows = []
    for q, o in zip(key, outs):
        verdicts = check(o, q)
        rows.append({"id": q["id"], "scenario": q.get("scenario", ""), "answer": o,
                     "checks": verdicts, "correct": all(verdicts.values())})
    n_ok = sum(r["correct"] for r in rows)
    by = {}
    for r in rows:
        s = by.setdefault(r["scenario"] or "all", [0, 0])
        s[0] += r["correct"]
        s[1] += 1
    return {"correct": n_ok, "total": len(rows), "accuracy": n_ok / len(rows) if rows else 0.0,
            "by_scenario": {k: f"{a}/{b}" for k, (a, b) in sorted(by.items())}, "rows": rows}


def mcnemar(b: int, c: int) -> float:
    """Exact two-sided McNemar p-value. b, c = tasks only one agent passed."""
    from math import comb
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired(rows_a: list, rows_b: list) -> dict:
    """Paired comparison of two graded runs on the same key: b = only A passed, c = only B."""
    a = {r["id"]: r["correct"] for r in rows_a}
    b_ok = {r["id"]: r["correct"] for r in rows_b}
    ids = [i for i in a if i in b_ok]
    b = sum(a[i] and not b_ok[i] for i in ids)
    c = sum(b_ok[i] and not a[i] for i in ids)
    return {"n": len(ids), "only_a": b, "only_b": c, "p_value": mcnemar(b, c)}
