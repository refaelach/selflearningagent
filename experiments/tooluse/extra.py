"""After the five days: where do the right answers come from, the notes or the training?

The last evening's exam once more, in the two mixes the pilot itself never runs:
  notes_only     the dreamer's home (its Hermes notes) on the agent as it was before any sleep
  training_only  the regular agent's home on the dreamer's trained adapter
Same questions, office and grading as the pilot's own exam. A report card: nothing here is learned
from, and the pilot's own result files are not touched.

Also: the moments where the regular agent's memory call failed for a missing `target`, asked again
with the raw text kept, to see if the agent left it out or our reader dropped it.
"""
import json
import os

MIXES = (("notes_only", "dreamer", "hermes"), ("training_only", "hermes", "dreamer"))


def dropped(text: str) -> list:
    """Fields the agent wrote beside `arguments` in a native call; the reader leaves them out."""
    from sleepcycle.hermes_format import _native_calls
    return [{"name": c.get("name"), "beside": sorted(set(c) - {"name", "arguments", "id", "type"}),
             "arguments": sorted(c["arguments"]) if isinstance(c.get("arguments"), dict) else None}
            for c in _native_calls(text or "")[0]]


def failed_saves(history: list) -> list:
    """Indexes of the assistant messages with a memory call that has no target."""
    out = []
    for i, m in enumerate(history):
        for c in m.get("tool_calls") or []:
            f = c.get("function") or {}
            if f.get("name") != "memory":
                continue
            try:
                args = json.loads(f.get("arguments") or "{}")
            except ValueError:
                continue
            if isinstance(args, dict) and "target" not in args:
                out.append(i)
                break
    return out


def reread(brain, sleeper, out: str, days_=(3, 4, 5), most: int = 15) -> list:
    """Today's system prompt stands in for that day's (it is not saved), so this is close to the
    real moment, not the same."""
    from sleepcycle.hermes_format import to_prompt
    brain.use(sleeper)
    system, tools = brain.full
    rows = []
    for day in days_:
        p = os.path.join(out, "hermes", f"day{day:02d}.json")
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            history = json.load(f)["history"]
        for i in failed_saves(history):
            if len(rows) >= most:
                break
            msgs = to_prompt([{"role": "system", "content": system}] + history[:i], tools,
                             getattr(brain.cfg, "tool_format", "hermes"))
            with brain.lock:
                text = brain.gen().complete(msgs, max_new_tokens=400)[0]
            rows.append({"day": day, "at": i, "text": text, "calls": dropped(text)})
    return rows


def run(out: str, day: int, brain, sleepers: dict, homes: dict, offices: dict, port: int,
        run_exam, grade_exam) -> dict:
    res = {}
    for name, home, trained in MIXES:
        ed = os.path.join(out, f"extra_{name}_day{day:02d}")
        if not os.path.exists(ed + ".json"):
            brain.use(sleepers[trained])
            brain.frozen = True
            run_exam(out, home, day, homes[home], offices[home], port, ed)
            with open(ed + ".json", "w", encoding="utf-8") as f:
                json.dump(grade_exam(day, ed), f, indent=2)
        with open(ed + ".json", encoding="utf-8") as f:
            res[name] = json.load(f)
        print(f"extra {name}: {res[name]['correct']}/{res[name]['total']} "
              f"{res[name]['by_process']}", flush=True)
    path = os.path.join(out, "extra_memory_calls.json")
    if not os.path.exists(path) and not brain.full[1]:   # a restart: no agent has written to us yet
        print("extra memory calls: not run, no system prompt seen since the start", flush=True)
    elif not os.path.exists(path):
        rows = reread(brain, sleepers["hermes"], out)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2)
        beside = sum(any("target" in c["beside"] for c in r["calls"]) for r in rows)
        print(f"extra memory calls: {len(rows)} asked again, target beside the arguments in "
              f"{beside}", flush=True)
    return res
