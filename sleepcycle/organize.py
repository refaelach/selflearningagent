"""ORGANIZE — a memory organizer pass that brings the day up to date before it is slept on.

A day's notes hold old values next to their updates ("Danny handles customer service" ...
"Danny quit, Shira handles it now"). Sleeping on both teaches the old value (run 6). Asking the
small model "did a later line change this line?" over the whole day flagged almost everything
(run 7: 22 of 37 flagged lines dropped, most still true).

So the organizer gives the model only narrow jobs and lets code keep the order, as memory systems
that work with small models do (Mem0's update step, Graphiti's invalidation, Memory-R1):
1. EXTRACT: each line's facts as "topic: value" (no facts for small talk).
2. MATCH: each new fact against the few earlier facts that share its words: which one does it
   replace (same thing, new value)? Facts that add something or can both be true replace nothing.
3. Code applies newest-wins and keeps the old value in the log (never silently deleted).
A line none of whose facts was replaced stays word for word; a line with a replaced fact is
rewritten as its still-current facts. The base model does all the judging; no answer key is used.
"""
import re

from .day import Episode
from .nrem import TEACHER_SYSTEM, generate_batched
from .reward import normalize

EXTRACT_PROMPT = """<line>
{line}
</line>
List each fact this line states, one per line, as
topic: value
The topic names WHAT the fact is about, never its value, so a later change to the same thing gets
the same topic. Keep rules and instructions as facts. If the line states no fact (small talk, a
question, thanks), write NONE.

Example line: Danny handles customer service. Every ticket goes to him.
customer service owner: Danny
who gets customer tickets: Danny

Example line: Update: Danny quit. Shira is in charge of customer service now.
customer service owner: Shira
who gets customer tickets: Shira

Example line: Thanks, that's all for now!
NONE"""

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

Answer with the number of the earlier fact it replaces, or NONE."""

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
        if t & st or (t | v) & (st | sv):
            scored.append((score, i))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [i for sc, i in scored[:k] if sc > 0]


def _choice(text: str, n: int):
    m = re.search(r"\d+", text or "")
    if not m or (text or "").strip().upper().startswith("NONE"):
        return None
    i = int(m.group()) - 1
    return i if 0 <= i < n else None


def organize(judge, episodes: list, micro: int = 6) -> tuple:
    """(episodes with every fact current, log rows). Episode ids and line order are kept, so the
    quiz, gate and dreams still work per episode."""
    flat = [(i, l) for i, e in enumerate(episodes) for l in e.text.splitlines()]
    body = [_split(l)[1].strip() for _, l in flat]
    todo = [k for k, b in enumerate(body) if b]
    replies = generate_batched(judge, TEACHER_SYSTEM, [EXTRACT_PROMPT.format(line=body[k])
                                                       for k in todo], micro, max_new_tokens=160)
    facts = {k: parse_facts(r) for k, r in zip(todo, replies)}

    slots, line_facts, log = [], {k: [] for k in range(len(flat))}, []
    for k in todo:                                   # oldest line first: newest value wins
        fs = facts[k]
        cands = [candidates(t, v, slots) for t, v in fs]
        asks = [(j, c) for j, c in enumerate(cands) if c]
        prompts = [MATCH_PROMPT.format(new=f"{fs[j][0]}: {fs[j][1]}", candidates="\n".join(
            f"{n + 1}. {slots[i]['topic']}: {slots[i]['value']}" for n, i in enumerate(c)))
            for j, c in asks]
        picks = dict(zip([j for j, _ in asks], generate_batched(
            judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=6)))
        for j, (topic, value) in enumerate(fs):
            n = _choice(picks.get(j, ""), len(cands[j]))
            old = cands[j][n] if n is not None else None
            prev = slots[old] if old is not None else None
            if prev is not None and normalize(prev["value"]) != normalize(value):
                log.append({"episode": episodes[flat[prev["line"]][0]].id,
                            "line": flat[prev["line"]][1], "old": f"{prev['topic']}: {prev['value']}",
                            "new": f"{topic}: {value}", "by": flat[k][1]})
                slots[old] = None                    # retired, kept in the log
            slots.append({"topic": topic, "value": value, "line": k})
            line_facts[k].append(len(slots) - 1)

    new_lines = {}
    for k, (_, l) in enumerate(flat):
        ids = line_facts[k]
        live = [slots[i] for i in ids if slots[i] is not None]
        if len(live) == len(ids):
            new_lines[k] = l                        # nothing replaced: word for word
        else:
            speaker = _split(l)[0]
            new_lines[k] = "\n".join(f"{speaker}{s['topic']}: {s['value']}" for s in live) or None
    out_eps = []
    for i, e in enumerate(episodes):
        lines = [new_lines[k] for k, (ei, _) in enumerate(flat) if ei == i]
        out_eps.append(Episode(e.id, "\n".join(l for l in lines if l is not None)))
    return out_eps, log
