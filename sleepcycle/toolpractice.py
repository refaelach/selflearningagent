"""Tool practice: the night also learns the day's tool calls that worked. Pure, no torch.

Self-supervised, no answer key: a call "worked" when the tool did not return an error (the
agent sees that reply during the day). Calls that failed are dropped, and so are their replies,
so each example shows the clean path: the request, the calls before it that worked, and the
next call. The agent's final words are not trained on (the night does not learn its claims).

Known limit: a call can run without error and still be wrong (the right tool on the wrong
worker). Practice repeats it. The held-out score below only asks "does the agent still make the
calls it made today", not "were they right".
"""
import json
import random

from .hermes_format import call_text, to_prompt

MAX_CHARS = 14000          # ~3.5k tokens: longer examples are dropped (max_seq_len is 4096)


def _failed(content) -> bool:
    try:
        out = json.loads(content or "{}")
    except (TypeError, ValueError):
        return True
    return isinstance(out, dict) and "error" in out


def tasks_of(history: list) -> list:
    """Split a day's OpenAI message list into tasks: each starts at a user message."""
    out, cur = [], None
    for m in history:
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
                  "system": "", "prompt": task[0].get("content") or ""}
            if sum(len(x["content"]) for x in prefix) + len(ex["completion"]) <= max_chars:
                out.append(ex)
            clean += [m] + res
    return out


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
    from .hermes_format import parse_reply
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


def score(gen, held: list, max_new_tokens: int = 256) -> float:
    """Share of held-out steps where the agent now makes the same calls (names, and arguments
    up to case and spacing; free-text arguments such as an email body are not compared)."""
    if not held:
        return 1.0
    ok = 0
    for ex in held:
        text, _, _ = gen.complete(ex["messages"], max_new_tokens=max_new_tokens)
        ok += _same(calls_of(text), calls_of(ex["completion"]))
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
    message alone. {"messages", "tools", "specs", "did"}; tools are the names the prompt offers,
    specs their schemas, did what the agent itself did first on that message that day."""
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
