"""Tool practice: the night also learns the day's tool calls that worked. Pure, no torch.

Self-supervised, no answer key: a call "worked" when the tool did not return an error (the
agent sees that reply during the day). Calls that failed are dropped, and so are their replies,
so each example shows the clean path: the request, the calls before it that worked, and the
next call. The agent's own final words are not trained on (the night does not learn its claims).

What comes after the last call is practised too (finished, closings): the tool's reply is in, and
the lesson is the base model's own short closing reply. Pilot v9, night 1 had no such example:
every tool reply it studied was followed by one more call, and the agent then sent the same email
17 times in its exam, past Hermes's own notes that it was already sent.

Known limit: a call can run without error and still be wrong (the right tool on the wrong
worker). Practice repeats it. The held-out score below only asks "does the agent still make the
calls it made today", not "were they right".
"""
import json
import random
import re

from .hermes_format import call_text, parse_reply, to_prompt

MAX_CHARS = 14000          # ~3.5k tokens: longer examples are dropped (max_seq_len is 4096)


def _failed(content) -> bool:
    try:
        out = json.loads(content or "{}")
    except (TypeError, ValueError):
        return True
    return isinstance(out, dict) and "error" in out


_HARNESS = re.compile(r"\s*\[System(?: note)?:.*\]\s*", re.S)


def from_harness(m: dict) -> bool:
    """A "user" message the harness wrote itself ("[System: Continue now. ...]"). Nobody said it: it
    is no task and no line of the day. v10's night 2 studied 9 of them as requests, each with
    whatever the agent did next, and then answered "continue now" with a report to the authority."""
    return m.get("role") == "user" and isinstance(m.get("content"), str) \
        and bool(_HARNESS.fullmatch(m["content"]))


def tasks_of(history: list) -> list:
    """Split a day's OpenAI message list into tasks: each starts at a user message."""
    out, cur = [], None
    for m in history:
        if from_harness(m):
            continue                           # the same task goes on
        if m.get("role") == "user":
            cur = [m]
            out.append(cur)
        elif cur is not None:
            cur.append(m)
    return out


def examples(history: list, system: str, tools: list, max_chars: int = MAX_CHARS,
             style: str = "hermes") -> list:
    """{"messages", "completion", "kind": "tool"} examples, one per assistant message whose
    tool calls all worked. messages: the system prompt and the clean path so far, in the
    model's tool format (style), ready for the chat template."""
    out = []
    for task in tasks_of(history):
        replies = {m.get("tool_call_id"): m for m in task if m.get("role") == "tool"}
        clean = [task[0]]
        for m in task[1:]:
            if m.get("role") != "assistant" or not m.get("tool_calls"):
                continue
            res = [replies.get(c.get("id")) for c in m["tool_calls"]]
            if any(r is None or _failed(r.get("content")) for r in res):
                continue                       # this attempt failed: not trained, not shown
            prefix = to_prompt([{"role": "system", "content": system}] + clean, tools, style)
            ex = {"messages": prefix, "completion": call_text(_short_ids(m), style), "kind": "tool",
                  "system": "", "prompt": task[0].get("content") or "",
                  "replies": [r["content"] for r in res]}
            if sum(len(x["content"]) for x in prefix) + len(ex["completion"]) <= max_chars:
                out.append(ex)
            clean += [m] + res
    return out


def finished(history: list, system: str, tools: list, max_chars: int = MAX_CHARS,
             style: str = "hermes") -> list:
    """One "done" item per task of the day that used tools and ended in a plain reply: the clean
    path up to the last tool reply, and the calls made. No completion yet: closings() adds it."""
    out = []
    for task in tasks_of(history):
        last = task[-1]
        if last.get("role") != "assistant" or last.get("tool_calls") or not last.get("content"):
            continue
        replies = {m.get("tool_call_id"): m for m in task if m.get("role") == "tool"}
        clean, made = [task[0]], []
        for m in task[1:]:
            if m.get("role") != "assistant" or not m.get("tool_calls"):
                continue
            res = [replies.get(c.get("id")) for c in m["tool_calls"]]
            if any(r is None or _failed(r.get("content")) for r in res):
                continue
            clean += [m] + res
            made += calls_of(call_text(_short_ids(m), style))
        msgs = to_prompt([{"role": "system", "content": system}] + clean, tools, style)
        if made and sum(len(x["content"]) for x in msgs) <= max_chars:
            out.append({"messages": msgs, "made": made, "kind": "done", "system": "",
                        "prompt": task[0].get("content") or ""})
    return out


def reply_templates(exs: list) -> dict:
    """{tool: (arguments, reply)} from calls that worked, the newest last: what a good reply of
    each tool looks like."""
    out = {}
    for e in exs:
        calls = parse_reply(e["completion"]).get("tool_calls") or []
        for c, r in zip(calls, e.get("replies") or []):
            try:
                out[c["function"]["name"]] = (json.loads(c["function"]["arguments"]), json.loads(r))
            except ValueError:
                continue
    return out


def _swap(v, new: dict):
    if isinstance(v, dict):
        return {k: _swap(x, new) for k, x in v.items()}
    if isinstance(v, list):
        return [_swap(x, new) for x in v]
    return new.get(str(v), v) if isinstance(v, (str, int, float)) and not isinstance(v, bool) else v


def after(ex: dict, templates: dict, style: str = "hermes"):
    """A practice case (request -> call) one step later: the call is made and the tool said it
    worked. The reply is a real one of that tool with the case's own values in it. None when a
    tool was never seen working."""
    calls = parse_reply(ex["completion"]).get("tool_calls") or []
    tail = []
    for c in calls:
        seen = templates.get(c["function"]["name"])
        if seen is None:
            return None
        old, reply = seen
        args = json.loads(c["function"]["arguments"])
        new = {str(v): args[k] for k, v in old.items() if k in args}
        tail.append({"role": "tool", "tool_call_id": c["id"],
                     "content": json.dumps(_swap(reply, new), ensure_ascii=False)})
    if not calls:
        return None
    msg = {"role": "assistant", "content": None, "tool_calls": calls}
    step = to_prompt([{"role": "user", "content": ""}, msg] + tail, None, style)[1:]
    return {"messages": ex["messages"] + step, "made": calls_of(ex["completion"]), "kind": "done",
            "system": "", "prompt": ex.get("prompt", ""),
            **({"rule": ex["rule"]} if ex.get("rule") else {})}


def head(system: str, tools: list, style: str = "hermes") -> list:
    """What the agent really has in front of it before a conversation: its whole system prompt and
    every tool on offer."""
    return to_prompt([{"role": "system", "content": system}, {"role": "user", "content": ""}],
                     tools, style)[:-1]


def in_full(item: dict, top: list) -> dict:
    """The same done item under the agent's real prompt instead of the short one it is studied with.
    Pilot v9's agent stopped on all 7 held-out jobs under the short prompt, then sent one email 27
    times in Hermes."""
    return dict(item, messages=list(top) + [m for m in item["messages"]
                                            if m["role"] not in ("system", "tools")])


def in_setting(item: dict, system: str, tools: list, max_chars: int, seed: int = 0,
               style: str = "hermes") -> dict:
    """The same lesson in the setting the agent works in: its whole system prompt, the lesson's own
    tools, and as many of the agent's other tools (a different draw for each lesson) as fit in
    max_chars. Pilot v10, night 1: lessons were ~1,500 tokens, a real request ~18,000. The night's
    check passed on the short ones, and the agent did not do in Hermes what it had practised."""
    own = {n for m in item["messages"] if m["role"] in ("system", "tools")
           for n in re.findall(r'"name": "([\w.-]+)"', m["content"])}
    name = lambda t: (t.get("function") or t).get("name")  # noqa: E731
    keep = [t for t in tools if name(t) in own]
    rest = [t for t in tools if name(t) not in own]
    random.Random(seed).shuffle(rest)
    room = max_chars - len(system) - sum(len(json.dumps(t)) for t in keep) \
        - sum(len(m["content"]) for m in item["messages"] if m["role"] not in ("system", "tools"))
    for t in rest:
        if len(json.dumps(t)) <= room:
            keep.append(t)
            room -= len(json.dumps(t))
    order = {name(t): i for i, t in enumerate(tools)}
    return in_full(item, head(system, sorted(keep, key=lambda t: order[name(t)]), style))


def notes(text: str, tool: str) -> bool:
    """True if this reply writes something down with the agent's own notes tool."""
    return bool(tool) and any(name == tool for name, _ in calls_of(text))


def noted(gen, items: list, tool: str, max_new_tokens: int = 200) -> list:
    """The items on which this agent writes a note. Items: things it is told in passing."""
    return [x for x in items
            if notes(gen.complete(x["messages"], max_new_tokens=max_new_tokens)[0], tool)]


def note_moments(history: list, system: str, tools: list, tool: str, held: list,
                 style: str = "hermes", n: int = 4) -> list:
    """Up to n points of the day where the agent answered a message by writing a note, each as the
    very request it got: the whole system prompt, every tool, the conversation so far. The day's
    first one (nothing yet to copy from), then those whose message is in `held` (not studied
    tonight), then others spread over the day.
    Pilot v10: asked cold, or with the day's earlier notes left out, the base model wrote none of 3
    down; in the day itself it wrote them all. On day 2, keeping only what the base model would also
    have written down left no check at all: what counts is that the agent still does what it did."""
    talk = [m for m in history if m.get("role") != "system"]
    at = []
    for i, m in enumerate(talk[:-1]):
        calls = (talk[i + 1].get("tool_calls") or []) if talk[i + 1].get("role") == "assistant" else []
        if m.get("role") == "user" and any(c["function"]["name"] == tool for c in calls):
            at.append(i)
    want = at[:1] + [i for i in at[1:] if talk[i].get("content") in held]
    rest = [i for i in at if i not in want]
    k = min(max(0, n - len(want)), len(rest))
    want = (want + [rest[(j * len(rest)) // k] for j in range(k)])[:n]
    return [{"prompt": talk[i].get("content") or "", "messages": to_prompt(
        [{"role": "system", "content": system}] + talk[:i + 1], tools, style)} for i in sorted(want)]


def note_practice(told: list, today: list, tool: str) -> tuple:
    """(told, lessons). told: rules said in passing in new words, each with a plain reply; x["fact"]
    is the line the user really said. Where the agent wrote that line down today, a lesson to just
    reply would teach it to stop taking notes: it is taught with the agent's own note instead."""
    flat = lambda t: " ".join(str(t).lower().split())  # noqa: E731
    by = [(flat(e["prompt"]), e) for e in today if notes(e["completion"], tool)]
    plain, lessons = [], []
    for x in told:
        fact = flat(x.get("fact") or "")
        hit = next((e for q, e in by if fact and (fact in q or q in fact)), None)
        if hit is None:
            plain.append(x)
            continue
        messages = [m for m in hit["messages"] if m["role"] in ("system", "tools")] \
            + [m for m in x["messages"] if m["role"] not in ("system", "tools")]
        lessons.append(dict(x, messages=messages, kind="tool", completion=hit["completion"]))
    return plain, lessons


def closings(gen, items: list, max_new_tokens: int = 120) -> list:
    """Each done item with the base model's own closing reply as its completion. Items where the
    base model still has something to do (it calls a tool), or runs on, are dropped."""
    out = []
    for x in items:
        text, _, n = gen.complete(x["messages"], max_new_tokens=max_new_tokens)
        msg = parse_reply(text)
        words = (msg.get("content") or "").strip()
        if words and not msg.get("tool_calls") and n < max_new_tokens:
            out.append(dict(x, completion=words))
    return out


def stop_score(gen, items: list, max_new_tokens: int = 200, samples: list = None) -> float:
    """Share of finished jobs the agent ends with a plain reply. The base model ends each of them
    that way (closings), so any further call is a job that does not stop."""
    if not items:
        return 1.0
    ok = 0
    for x in items:
        text = gen.complete(x["messages"], max_new_tokens=max_new_tokens)[0]
        calls = calls_of(text)
        again = [c for c in calls if any(_same([c], [m]) for m in x["made"])]
        if samples is not None:
            samples.append({"request": x["prompt"][:300], "ends": not calls, "again": bool(again),
                            "check": "stops", "reply": text[:400]})
        ok += not calls
    return ok / len(items)


def varied(exs: list, per: int, tool: str = "") -> list:
    """At most `per` lessons for the same kind of step (same tools, same fields), spread over the day; the
    notes tool's are all kept. Pilot v11, night 1 studied every row the agent had changed that day, by
    heart: on day 2 it looked up and changed day 1's workers whatever it was asked."""
    kinds = {}
    for i, e in enumerate(exs):
        if not notes(e["completion"], tool):
            kinds.setdefault(tuple((n, tuple(json.loads(a)) if a.startswith("{") else ())
                                   for n, a in calls_of(e["completion"])), []).append(i)
    drop = set()
    for at in kinds.values():
        if len(at) > per:
            drop |= set(at) - {at[(j * len(at)) // per] for j in range(per)}
    return [e for i, e in enumerate(exs) if i not in drop]


def once(exs: list, before: list = ()) -> list:
    """Without the lessons that only do again what an earlier lesson did: every step with the same details.
    Steps without details (open the inbox) may come back. Pilot v11, day 2: told "do all of it now", the
    agent sent the morning's two emails and entered the same bonus again; that is no lesson."""
    def steps(e):
        return {tuple(c) for c in e.get("made") or calls_of(e["completion"]) if c[1] != "{}"}
    seen, out = set().union(*map(steps, before)), []
    for e in exs:
        did = steps(e)
        if not did or did - seen:
            out.append(e)
        seen |= did
    return out


def twice(item: dict):
    """The same lesson after its last step was done a second time and answered the same: what is right
    next stays right (the next step, or the closing words). None when no step came before it. Pilot v11,
    day 2: the agent looked one worker up 30 times; no lesson had ever shown it a step already done."""
    msgs = item["messages"]
    if not msgs or msgs[-1]["role"] != "tool":
        return None
    last = max((i for i, m in enumerate(msgs) if m["role"] == "assistant"), default=None)
    return None if last is None else dict(item, messages=msgs + msgs[last:], kind="chat")


def _short_ids(m: dict) -> dict:
    """The message with 9-character call ids (Mistral's length), numbered by position."""
    return dict(m, tool_calls=[dict(c, id=f"call{i:05d}") for i, c in enumerate(m["tool_calls"])])


def split(exs: list, frac: float, seed: int = 0) -> tuple:
    """(train, held out). At least one held out once there are 3 or more."""
    if len(exs) < 3 or frac <= 0:
        return list(exs), []
    idx = list(range(len(exs)))
    random.Random(seed).shuffle(idx)
    k = max(1, int(round(len(exs) * frac)))
    held = set(idx[:k])
    return [e for i, e in enumerate(exs) if i not in held], [e for i, e in enumerate(exs)
                                                             if i in held]


def calls_of(text: str) -> list:
    msg = parse_reply(text)
    out = []
    for c in msg.get("tool_calls") or []:
        f = c["function"]
        try:
            args = json.loads(f.get("arguments") or "{}")
        except ValueError:
            args = {}
        out.append((f["name"], _norm(args)))
    return out


def _norm(args) -> str:
    if isinstance(args, dict):
        return json.dumps({k: _norm_v(v) for k, v in sorted(args.items())}, sort_keys=True)
    return json.dumps(args)


def _norm_v(v):
    if isinstance(v, str):
        s = " ".join(v.strip().lower().split())
        try:
            f = float(s)
            return int(f) if f.is_integer() else f
        except ValueError:
            return s
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def score(gen, held: list, max_new_tokens: int = 256, also=None, samples: list = None) -> float:
    """Share of held-out steps where the agent now makes the same calls (names, and arguments
    up to case and spacing; free-text arguments such as an email body are not compared).
    also(item, reply) -> bool: one more thing a right step must pass.
    samples: if a list is given, every case with the agent's reply is appended to it."""
    if not held:
        return 1.0
    ok = 0
    for ex in held:
        text, _, _ = gen.complete(ex["messages"], max_new_tokens=max_new_tokens)
        good = bool(_same(calls_of(text), calls_of(ex["completion"]))
                    and (also is None or also(ex, text)))
        ok += good
        if samples is not None:
            samples.append({"rule": ex.get("rule"), "prompt": ex.get("prompt"), "expected": ex["completion"],
                            "reply": text, "ok": good})
    return ok / len(held)


FREE_TEXT = ("body", "subject", "text", "note")


def _same(a: list, b: list) -> bool:
    if len(a) != len(b) or not b:
        return False
    for (na, aa), (nb, ab) in zip(a, b):
        if na != nb:
            return False
        da, db = json.loads(aa), json.loads(ab)
        for k in set(da) | set(db):
            if k in FREE_TEXT:
                continue
            if da.get(k) != db.get(k):
                return False
    return True


# ---------- behaviour retention (gate) ----------
# Self-supervised, no answer key: the base model's next action on today's requests is the
# reference, and a kept adapter must still choose the same kind of action (a plain reply, or a
# call to the same tool). A call to a tool the prompt does not offer never agrees. The tool pilot's
# night-1 adapter passed recall and general-answer retention, then on day 2 answered small talk
# with a made-up "traffic_report" tool and handed the office work to background helpers (0/10).
# The agent's own first action on that message during the day counts too ("did"). Pilot v7, night 1:
# alone under the short prompt, the base model opened the inbox for "boker tov" and sent an email
# when it was only told where apartment problems go; an adapter that did neither lost points for it.


def probes(history: list, system: str, tools: list, max_chars: int = MAX_CHARS,
           style: str = "hermes") -> list:
    """One probe per user message of the day: the role prompt with the given tools, and that
    message alone. {"messages", "tools", "specs", "about", "did"}; tools are the names the prompt
    offers, specs their schemas, about the role prompt (what the customer says the business is), did what the agent itself did first on that message that day."""
    names = sorted({(t.get("function") or t).get("name") for t in tools or []} - {None})
    out = []
    for task in tasks_of(history):
        m = task[0]
        if not isinstance(m.get("content"), str):
            continue
        did = [(c.get("function") or {}).get("name") for x in task[1:]
               for c in x.get("tool_calls") or []]
        did = [n for n in did if n in names]       # a memory note is not an office action
        msgs = to_prompt([{"role": "system", "content": system}, m], tools, style)
        if sum(len(x["content"]) for x in msgs) <= max_chars:
            out.append({"messages": msgs, "tools": names, "specs": list(tools or []),
                        "about": system,
                        "did": ("call", did[0]) if did else ("reply", "")})
    return out


def action(text: str, offered: list) -> tuple:
    """("reply", "") for a plain answer, ("call", first tool name) for a tool call, and
    ("unknown", name) for a call to a tool the prompt does not offer."""
    calls = calls_of(text)
    if not calls:
        return ("reply", "")
    name = calls[0][0]
    return ("call", name) if name in offered else ("unknown", name)


def agrees(a: tuple, ref: tuple, did: tuple = None) -> bool:
    """One action against the base model's and, when known, the agent's own that day."""
    return a[0] != "unknown" and (a == ref or bool(did) and a == tuple(did))


def behavior_reference(gen, probe_list: list, max_new_tokens: int = 200) -> list:
    return [action(gen.complete(p["messages"], max_new_tokens=max_new_tokens)[0], p["tools"])
            for p in probe_list]


def behavior_score(gen, probe_list: list, reference: list, max_new_tokens: int = 200,
                   samples: list = None) -> float:
    """Share of probes where the model acts as the base model does, or as the agent itself did that
    day. A made-up tool never counts. With samples (a list), one row per probe is appended:
    request, base action, what the agent did, action, reply."""
    if not probe_list:
        return 1.0
    ok = 0
    for p, ref in zip(probe_list, reference):
        text = gen.complete(p["messages"], max_new_tokens=max_new_tokens)[0]
        a = action(text, p["tools"])
        if samples is not None:
            samples.append({"request": str(p["messages"][-1].get("content"))[:300],
                            "base_action": list(ref), "did": list(p.get("did") or ()),
                            "action": list(a), "reply": text[:400]})
        ok += agrees(a, ref, p.get("did"))
    return ok / len(probe_list)


def passes(score: float, n: int, floor: float, bedtime: float = None) -> bool:
    """A small check, fairly read: the floor, or one slip where the floor allows none (never all of
    them), or as good as the agent was at bedtime."""
    hits = round(score * n)
    return (score >= floor or 0 < hits and n - hits <= max(1, int(n * (1 - floor) + 1e-9))
            or bedtime is not None and score >= bedtime)
