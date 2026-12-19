"""ORGANIZE — a memory organizer pass that brings the day up to date before it is slept on.

A day's notes hold old values next to their updates ("Danny handles customer service" ...
"Danny quit, Shira handles it now"). Sleeping on both teaches the old value (run 6). Asking the
small model "did a later line change this line?" over the whole day flagged almost everything
(run 7: 22 of 37 flagged lines dropped, most still true).

So the organizer gives the model only narrow, local jobs and lets code keep the order, as memory
systems that work with small models do (Mem0's update step, Graphiti's invalidation, Memory-R1):
1. EXTRACT: each line's facts as "topic: value". The 3 lines before it are shown as context only,
   so "he", "it" or "that" can be named; facts come from the line itself.
2. FLAG: does the line change something said before? Judged on the line (plus the same 3 lines).
3. MATCH: each new fact against the few earlier facts that share its words: which one does it
   replace? Facts that add something or can both be true replace nothing.
4. CONFIRM: every proposed replacement is checked as a pair: can both be true at once? Only ONE
   retires the old fact (two separate checks must agree, against false "contradictions").
5. WIDEN: a line flagged as a change that replaced nothing is matched against every current fact,
   in small numbered chunks, so an update worded differently from the original is not missed.
   What still replaces nothing is logged as "unresolved change", never silently passed.
Code applies newest-wins (the order of the lines is the clock) and logs every old value. A line
none of whose facts was replaced stays word for word; a line with a replaced fact is rewritten as
its still-current facts. The base model does all the judging; no answer key is used.
"""
import re

from .day import Episode
from .nrem import TEACHER_SYSTEM, generate_batched
from .reward import normalize

CONTEXT_LINES = 3
CHUNK = 12

EXTRACT_PROMPT = """Earlier lines (context only):
{context}

<line>
{line}
</line>
List each fact <line> states, one per line, as
topic: value
The topic names WHAT the fact is about, never its value, so a later change to the same thing gets
the same topic. If <line> says "he", "it" or "that", use the earlier lines to name the thing. Keep
rules and instructions as facts. If <line> states no fact (small talk, a question, thanks), write
NONE.

Example line: Danny handles customer service. Every ticket goes to him.
customer service owner: Danny
who gets customer tickets: Danny

Example line: Update: Danny quit. Shira is in charge of customer service now.
customer service owner: Shira
who gets customer tickets: Shira

Example line: Thanks, that's all for now!
NONE"""

FLAG_PROMPT = """Earlier lines (context only):
{context}

<line>
{line}
</line>
Does <line> change something said before: a new value, a new owner or person, a moved date or
time, a cancellation, or a reversal? A line that only adds new information does not.
Answer CHANGE or NEW only."""

MATCH_PROMPT = """New fact, said later:
{new}

Earlier facts:
{candidates}

Does the new fact replace one earlier fact, because it is about the same thing and gives it a new
value? A fact that adds something, or that can be true at the same time, replaces nothing.

Examples:
"customer service owner: Shira" replaces "customer service owner: Danny".
"standup time: 11:45" replaces "standup: daily at 11:15".
"pet: a second dog, Max" replaces nothing next to "pet: a dog, Rex" (both are true).
"refund approver: Dana" replaces nothing next to "discount approver: Marco" (different things).

Answer with only the number of the earlier fact it replaces, or NONE."""

CONFIRM_PROMPT = """<earlier>
{old}
</earlier>
<later>
{new}
</later>
Could both of these be true at the same time? Answer BOTH or ONE only.

Examples:
"customer service owner: Danny" and "customer service owner: Shira" -> ONE
"pet: a dog, Rex" and "pet: a second dog, Max" -> BOTH
"refund approver: Dana" and "discount approver: Marco" -> BOTH"""

_SPEAKER = re.compile(r"^(\w+:\s*)")
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s*")
_STOP = set("a an the of to for in on at by is are be and or with from it its this that these "
            "those as our we us you your i me my he him his she her they them their now new no not "
            "any all every each who what which when where how than then there here".split())


def _split(line: str) -> tuple:
    m = _SPEAKER.match(line)
    return (m.group(1), line[m.end():]) if m else ("", line)


def parse_facts(text: str) -> list:
    """[(topic, value)] from the extractor's reply; NONE or junk gives []."""
    out = []
    for raw in (text or "").splitlines():
        l = _BULLET.sub("", raw).strip().strip('"')
        if not l or l.upper().startswith("NONE") or l.lower().startswith("example"):
            continue
        if ":" not in l:
            continue
        topic, value = (x.strip().strip('"') for x in l.split(":", 1))
        if topic and value and len(topic) <= 80 and normalize(topic) != normalize(value):
            out.append((topic.lower(), value))
    return out


def _words(text: str) -> set:
    return {w for w in normalize(text).split() if w not in _STOP and len(w) > 1}


def candidates(topic: str, value: str, slots: list, k: int = 5) -> list:
    """Indices of the current facts most likely about the same thing: shared topic words count
    double, shared value words once. Only these are shown to the model."""
    t, v = _words(topic), _words(value)
    scored = []
    for i, s in enumerate(slots):
        if s is None:
            continue
        st, sv = _words(s["topic"]), _words(s["value"])
        score = 2 * len(t & st) + len(t & sv) + len(v & st) + len(v & sv)
        if score > 0:
            scored.append((score, i))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [i for _, i in scored[:k]]


def _choice(text: str, n: int):
    """The number the model picked, or None for NONE, no number, or a number out of range."""
    t = (text or "").strip()
    m = re.search(r"\d+", t)
    none = re.search(r"\bnone\b|\bnothing\b|\bno\b", t, re.I)
    if not m or (none and none.start() < m.start()):
        return None
    i = int(m.group()) - 1
    return i if 0 <= i < n else None


def _first(text: str, yes: str, no: str) -> bool:
    """True when the word `yes` comes before the word `no` in the reply (unreadable -> False)."""
    t = (text or "").upper()
    a = re.search(rf"\b{yes}\b", t)
    b = re.search(rf"\b{no}\b", t)
    return bool(a) and (not b or a.start() < b.start())


def _fact(s: dict) -> str:
    return f"{s['topic']}: {s['value']}"


def _match_prompt(new: str, slots: list, ids: list) -> str:
    return MATCH_PROMPT.format(new=new, candidates="\n".join(
        f"{n + 1}. {_fact(slots[i])}" for n, i in enumerate(ids)))


def organize(judge, episodes: list, micro: int = 6, trace=None) -> tuple:
    """(episodes with every fact current, log rows). Episode ids and line order are kept, so the
    quiz, gate and dreams still work per episode. Log rows: kind replaced / kept (both true) /
    unresolved change. With a list as `trace`, every question and answer is appended to it."""

    def ask(kind, prompts, n):
        replies = generate_batched(judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=n)
        if trace is not None:
            trace.extend({"step": kind, "prompt": p, "reply": r} for p, r in zip(prompts, replies))
        return replies

    flat = [(i, l) for i, e in enumerate(episodes) for l in e.text.splitlines()]
    body = [_split(l)[1].strip() for _, l in flat]
    todo = [k for k, b in enumerate(body) if b]

    def context(k):
        prev = [body[j] for j in range(max(0, k - CONTEXT_LINES), k) if body[j]]
        return "\n".join(prev) or "(none)"

    replies = ask("extract", [EXTRACT_PROMPT.format(context=context(k), line=body[k])
                              for k in todo], 160)
    facts = {k: parse_facts(r) for k, r in zip(todo, replies)}
    flags = ask("flag", [FLAG_PROMPT.format(context=context(k), line=body[k])
                         for k in todo if facts[k]], 6)
    change = dict(zip([k for k in todo if facts[k]], [_first(f, "CHANGE", "NEW") for f in flags]))

    slots, line_facts, log = [], {k: [] for k in range(len(flat))}, []

    def row(kind, old, new, k):
        r = {"kind": kind, "episode": episodes[flat[old["line"]][0]].id,
             "line": flat[old["line"]][1], "old": _fact(old), "new": new, "by": flat[k][1]}
        log.append(r)

    def confirm(pairs, k):
        """pairs [(slot index, new fact)] -> retire those judged ONE; log both outcomes."""
        pairs = [(i, n) for i, n in pairs if slots[i] is not None
                 and normalize(slots[i]["value"]) != normalize(n.split(":", 1)[1])]
        verdicts = ask("confirm", [CONFIRM_PROMPT.format(old=_fact(slots[i]), new=n)
                                   for i, n in pairs], 6)
        retired = 0
        for (i, n), v in zip(pairs, verdicts):
            if slots[i] is None:
                continue
            if _first(v, "ONE", "BOTH"):           # unreadable -> keep both (safe side)
                row("replaced", slots[i], n, k)
                slots[i] = None
                retired += 1
            else:
                row("kept (both true)", slots[i], n, k)
        return retired

    for k in todo:                                   # oldest line first: newest value wins
        fs = [f"{t}: {v}" for t, v in facts[k]]
        cands = [candidates(t, v, slots) for t, v in facts[k]]
        asks = [j for j, c in enumerate(cands) if c]
        picks = ask("match", [_match_prompt(fs[j], slots, cands[j]) for j in asks], 8)
        proposed = []
        for j, p in zip(asks, picks):
            n = _choice(p, len(cands[j]))
            if n is not None:
                proposed.append((cands[j][n], fs[j]))
        retired = confirm(proposed, k)
        if change.get(k) and not retired:            # an update that found nothing: look wider
            live = [i for i, s in enumerate(slots) if s is not None]
            jobs = [(f, live[c:c + CHUNK]) for f in fs for c in range(0, len(live), CHUNK)]
            picks = ask("widen", [_match_prompt(f, slots, ids) for f, ids in jobs], 8)
            proposed = []
            for (f, ids), p in zip(jobs, picks):
                n = _choice(p, len(ids))
                if n is not None:
                    proposed.append((ids[n], f))
            if not confirm(proposed, k):
                log.append({"kind": "unresolved change", "episode": episodes[flat[k][0]].id,
                            "line": flat[k][1], "facts": fs})
        for t, v in facts[k]:
            slots.append({"topic": t, "value": v, "line": k})
            line_facts[k].append(len(slots) - 1)

    new_lines = {}
    for k, (_, l) in enumerate(flat):
        ids = line_facts[k]
        live = [slots[i] for i in ids if slots[i] is not None]
        if len(live) == len(ids):
            new_lines[k] = l                        # nothing replaced: word for word
        else:
            speaker = _split(l)[0]
            new_lines[k] = "\n".join(f"{speaker}{_fact(s)}" for s in live) or None
    out_eps = []
    for i, e in enumerate(episodes):
        lines = [new_lines[k] for k, (ei, _) in enumerate(flat) if ei == i]
        out_eps.append(Episode(e.id, "\n".join(l for l in lines if l is not None)))
    return out_eps, log
