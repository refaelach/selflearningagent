"""Upward distillation after the dream rounds (paper §3.3 knowledge seeding). Follows
zero-day-proof `rig/dreaming/consolidate.py::ImitationDistiller` and its box wiring
(`cvebench/run_cve.py`: teacher = the dreamed model).

Teacher = the dreamed model WITH the session in its context (the short-term self). It answers the
consolidation prompts (this night's comprehension questions and learned dream requests); a FRESH
student adapter is trained to give those answers WITHOUT the session, together with the replay
from earlier naps, so what the model knew with its notes open is written into the weights.
"""
import re

from .nrem import MEMORY_SYSTEM, TEACHER_SYSTEM, generate_batched
from .reward import normalize

# The teacher answers as the agent normally would, with the notes open: the student learns the
# facts in the agent's own voice, not a one-line quiz voice (run 9: a terse adapter lost the
# preference and new-situation tasks the plain agent passed).
DISTILL_PROMPT = """<notes>
{notes}
</notes>
Your user says:
{request}

Reply to your user as their agent, the way you normally would, with the detail the request
needs. Use the exact details from the notes (if a detail changed, use the latest value). If it
is a task, say what you will do using only details the notes give. If the notes say how your user
wants replies or messages written, write it that way. Never invent a time, place,
file, name, number or result the notes don't state. Speak as if you simply remember these
details: never mention notes, sessions or where the information came from."""

# Run 10: 53 of 100 teacher answers opened with "According to the session notes, ...". The student
# has no notes at answer time, so that voice teaches it to go looking for a source in its context.
_CITE_LEAD = re.compile(
    r"^\s*(according to|based on|from|as (?:stated|noted|mentioned) in)\s+(?:the\s+)?"
    r"(?:information\s+(?:provided\s+|given\s+)?(?:in\s+)?(?:the\s+)?)?"
    r"(?:[\w-]+\s+){0,2}?notes?(?:\s+(?:provided|given))?\s*,\s*", re.I)
_CITE_ANY = re.compile(r"\b(?:session notes|the notes|my notes|your notes|notes (?:provided|given|say|state))\b",
                       re.I)


def unsourced(text: str):
    """The answer without a leading "According to the notes," clause; None if it still cites notes."""
    raw = text.strip()
    t = _CITE_LEAD.sub("", raw, count=1)
    if not t or _CITE_ANY.search(t):
        return None
    return t if t == raw else t[0].upper() + t[1:]


def distill_examples(teacher, items: list, notes: dict, micro: int = 6,
                     max_new_tokens: int = 384) -> list:
    """items: [(episode_id, prompt)] -> [{"system","prompt","completion"}] from the teacher."""
    seen, uniq = set(), []
    for ep_id, prompt in items:
        k = normalize(prompt)
        if k and k not in seen:
            seen.add(k)
            uniq.append((ep_id, prompt))
    prompts = [DISTILL_PROMPT.format(notes=notes[e], request=p) for e, p in uniq]
    outs = generate_batched(teacher, TEACHER_SYSTEM, prompts, micro,
                            max_new_tokens=max_new_tokens)
    rows = []
    for (e, p), o in zip(uniq, outs):
        c = unsourced(o or "")
        if c:
            rows.append({"system": MEMORY_SYSTEM, "prompt": p, "completion": c, "source": "distill",
                         "episode": e})
    return rows


# A fact that changed today gets practice in use, not one "what is it now?" line (runs 12 and 13:
# each new value was trained once, as a direct question; in tasks the agent fell back on the old
# line still in its context: "split 80,000 invoices into 50,000-row files", "standup at 11:15").
CHANGE_PROMPT = """A detail of your user's work changed today.
Before: {old}
Now: {new}

Write {n} short requests your user might give you, one per line, without numbering:
- {k} task(s) that can only be done right with the new detail;
- 1 question asking whether the old detail still holds.
Write only the requests."""


def _value(fact: str) -> str:
    from .factlog import split_fact        # "payroll: ravi: bonus: 500 NIS" -> 500 NIS
    return split_fact(fact)[1] or fact.strip()


def _label(fact: str) -> str:
    from .factlog import split_fact
    return (split_fact(fact)[0] or fact.split(":", 1)[0].strip()).replace(": ", ", ")


def changed_facts(replaced: list) -> list:
    """[(episode_id, old, new)] for each fact the organizer replaced (newest wins), once each."""
    seen, out = set(), []
    for r in replaced:
        if r.get("kind") != "replaced" or not r.get("old") or not r.get("new"):
            continue
        key = normalize(r["new"])
        if key not in seen:
            seen.add(key)
            out.append((r["episode"], r["old"], r["new"]))
    return out


def _requests(eps: list, outs: list, n: int, skip=("before:", "now:")) -> list:
    """One request per line of each answer, at most n per answer, de-duplicated."""
    items, seen = [], set()
    for ep, text in zip(eps, outs):
        got = 0
        for line in (text or "").splitlines():
            req = re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s*", "", line).strip().strip('"')
            if len(req) < 8 or req.lower().startswith(skip):
                continue
            if normalize(req) in seen:
                continue
            seen.add(normalize(req))
            items.append((ep, req))
            got += 1
            if got >= n:
                break
    return items


def change_requests(writer, changes: list, n: int = 3, micro: int = 6) -> list:
    """changes: [(episode_id, old, new)] -> [(episode_id, request)], at most n per change."""
    if n <= 0 or not changes:
        return []
    k = max(1, n - 1)
    prompts = [CHANGE_PROMPT.format(old=o, new=w, n=k + 1, k=k) for _, o, w in changes]
    outs = generate_batched(writer, TEACHER_SYSTEM, prompts, micro, max_new_tokens=200)
    return _requests([ep for ep, _, _ in changes], outs, n)


# 15-day run, nights 9-11: the agent at bedtime missed 23 of 46, 29 of 50, then 36 of 58 old facts
# without its notes. Each night the old facts came back only as plain "what is the X?" quiz lines
# and the same kept examples (training loss ~0.005: the sentences were memorized). A missed fact
# now also gets fresh tasks that need it, written each night.
RECALL_PROMPT = """Your user told you this detail on an earlier day:
{fact}

Write {n} short requests your user might give you, one per line, without numbering. Each must be
a task that can only be done right if you remember this detail. Do not state the detail in the
request. Write only the requests."""

# 15-day run, day-10 exam: preferences 1 of 5 with sleep vs 4 of 5 without. The slept agent wrote
# prose where bullets were asked for and "PR comments" where Figma was the rule: training taught
# facts as one-line answers, never the rule in use. A standing rule now gets tasks where it applies.
PREFERENCE_PROMPT = """Your user set this standing rule for how they want work done:
{fact}

Write {n} short requests your user might give you, one per line, without numbering. Each must be
a task where this rule applies. Do not mention the rule in the request. Write only the requests."""

IS_RULE_PROMPT = """A fact from your user's work chat:
{fact}

Is this a standing rule or preference about HOW your user wants work done (a format, a style, a
channel or tool to use, times to avoid, a habit to keep), rather than a plain fact (a name, a
number, a date, a place, a status)? Answer YES or NO only."""


def rules(judge, facts: list, micro: int = 6) -> list:
    """facts: [(episode_id, "topic: value")] -> the ones the judge calls a standing rule."""
    if not facts:
        return []
    outs = generate_batched(judge, TEACHER_SYSTEM, [IS_RULE_PROMPT.format(fact=f) for _, f in facts],
                            micro, max_new_tokens=3)
    return [x for x, v in zip(facts, outs) if (v or "").strip().upper().startswith("YES")]


def practice_requests(writer, facts: list, template: str, n: int = 2, micro: int = 6) -> list:
    """facts: [(episode_id, "topic: value")] -> [(episode_id, request)], at most n per fact, from
    RECALL_PROMPT or PREFERENCE_PROMPT. The teacher answers them later with the notes open."""
    if n <= 0 or not facts:
        return []
    prompts = [template.format(fact=f, n=n) for _, f in facts]
    outs = generate_batched(writer, TEACHER_SYSTEM, prompts, micro, max_new_tokens=200)
    return _requests([ep for ep, _ in facts], outs, n)


def change_probes(changes: list) -> list:
    """Gate questions on the changed facts: the organizer's newest value is the expected answer
    (the night's own notes, not an answer key)."""
    from .nrem import Probe
    return [Probe(ep, f"What is the {_label(new)} now?", _value(new))
            for ep, _, new in changes if ":" in new]

