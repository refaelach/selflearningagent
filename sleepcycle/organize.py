"""ORGANIZE — a memory organizer pass that brings the day up to date before it is slept on.

A day's notes hold old values next to their updates ("Danny handles customer service" ...
"Danny quit, Shira handles it now"). Sleeping on both teaches the old value (run 6). Asking the
small model "did a later line change this line?" over the whole day flagged almost everything
(run 7). Asking it "which earlier fact does this replace? number or NONE" got NONE even for the
obvious case, and "is this line a change?" got CHANGE for most lines (organizer check 2).

So the organizer gives the model only narrow, local jobs, asks for values instead of labels, and
lets code keep the order, as memory systems that work with small models do:
1. EXTRACT: each line's facts as "topic: value". The 3 lines before it are context only (to name
   "he", "it", "that"). A fact is kept only if its value is grounded in the line itself, so facts
   copied from the context, from the prompt's examples or made up are dropped.
2. SHORTLIST (code): the earlier facts that share words with the new fact (top 5; top 12, filled
   with the most recent facts, when the line has change words like "update", "now", "moves").
3. CURRENT: for each shortlisted pair the model reads both facts, in order, and writes the current
   value of the earlier fact's topic. Code reads the answer: the new value there and the old value
   gone means replaced; both there (a second dog) or the old one kept (a different thing) means
   both stay.
Code applies newest-wins (the order of the lines is the clock) and logs every old value. A line
with change words that replaced nothing is logged as "unresolved change". A line none of whose
facts was replaced stays word for word; a line with a replaced fact is rewritten as its
still-current facts. The base model does all the judging; no answer key is used.
"""
import re

from .day import Episode
from .nrem import TEACHER_SYSTEM, generate_batched
from .reward import normalize

CONTEXT_LINES = 3

EXTRACT_PROMPT = """You turn one line of a work chat into facts, one per line, as
topic: value
The topic names WHAT the fact is about, never its value, so a later change to the same thing gets
the same topic. Names, numbers, days, times, places, owners, rules and instructions are all facts.
A change or an update is a fact too: write the new value. Only small talk, questions and thanks
have no facts; for those write NONE.

Example line: Danny handles customer service. Every ticket goes to him.
customer service owner: Danny
who gets customer tickets: Danny

Example line: Thanks, that's all for now!
NONE

Example line: Update: Danny quit. Shira is in charge of customer service now.
customer service owner: Shira
who gets customer tickets: Shira

Example line: Standup moves to 10:30 from tomorrow.
standup time: 10:30

Earlier lines, only to tell what "he", "it" or "that" means (take no facts from them):
{context}

List each fact <line> states.
<line>
{line}
</line>"""

CURRENT_PROMPT = """Two notes from the same day, in the order they were said:
First: {old}
Later: {new}
Going by both notes, what is the {topic} now? If the later note changed it, write the new answer.
If both are still true (the later note adds something), write both. If the later note is about
something else, write the first answer. Write only the answer."""

CHANGE_WORDS = re.compile(r"\b(update|updated|now|moves?|moved|changed?|instead|no longer|from now on|"
                          r"switch(es|ed)?|slips?|back to|raised|drops?|goes up|goes down|"
                          r"cancel+ed|replac\w*|extended|tightens)\b|עדכון|במקום|עכשיו|מעכשיו|"
                          r"שונה|הוחלף|בוטל|עבר", re.I)
_JUNK_TOPICS = {"topic", "value", "update", "note", "fact", "facts", "line", "example", "context"}

_SPEAKER = re.compile(r"^(\w+:\s*)")
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s*")
_STOP = set("a an the of to for in on at by is are be and or with from it its this that these "
            "those as our we us you your i me my he him his she her they them their now new no not "
            "any all every each who what which when where how than then there here".split())


def _split(line: str) -> tuple:
    m = _SPEAKER.match(line)
    return (m.group(1), line[m.end():]) if m else ("", line)


def parse_facts(text: str) -> list:
    """[(topic, value)] from the extractor's reply; NONE or junk gives []. A reply that copied the
    format literally ("topic: late fee" then "value: 1.5%") is paired back up."""
    out, pending = [], None
    for raw in (text or "").splitlines():
        l = _BULLET.sub("", raw).strip().strip('"')
        if not l or l.upper().startswith("NONE") or ":" not in l:
            continue
        topic, value = (x.strip().strip('"') for x in l.split(":", 1))
        t = topic.lower()
        if t == "topic":
            pending = value
            continue
        if t == "value" and pending:
            topic, t, pending = pending, pending.lower(), None
        if (not value or t in _JUNK_TOPICS or len(topic) > 80 or t.startswith(("here are", "example"))
                or normalize(topic) == normalize(value)):
            continue
        out.append((t, value))
    return out


def tokens(text: str) -> set:
    """Lower-case words and numbers; numbers keep their dots, commas, colons and % (1.5%, 4,800,
    11:15), letters in any script, a plural s dropped."""
    out = set()
    for w in re.findall(r"\d+(?:[.,:]\d+)*%?|[^\W\d_]+", (text or "").lower()):
        if not w[0].isdigit() and len(w) > 3 and w.endswith("s"):
            w = w[:-1]                               # Fridays ~ Friday
        out.add(w)
    return out


def grounded(value: str, line: str) -> bool:
    """The value comes from the line: every number in it is in the line, and at least half of its
    other words are."""
    v = tokens(value) - _STOP
    if not v:
        return False
    lt = tokens(line)
    nums = {w for w in v if w[0].isdigit()}
    words = v - nums
    return nums <= lt and (not words or len(words & lt) * 2 >= len(words))


def replaced_by(answer: str, old: str, new: str) -> bool:
    """Read the CURRENT answer: the new value is in it and nothing only the old value had is."""
    a, o, n = tokens(answer) - _STOP, tokens(old) - _STOP, tokens(new) - _STOP
    only_old = o - n
    return bool(a & n) and bool(only_old) and not (a & only_old)


def _words(text: str) -> set:
    return {w for w in normalize(text).split() if w not in _STOP and len(w) > 1}


def candidates(topic: str, value: str, slots: list, k: int = 5, fill: bool = False) -> list:
    """Indices of the current facts most likely about the same thing: shared topic words count
    double, shared value words once. With fill, the rest of the k places go to the most recent
    facts, so an update worded differently from the original is still offered."""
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
    out = [i for _, i in scored[:k]]
    if fill:
        for i in range(len(slots) - 1, -1, -1):
            if len(out) >= k:
                break
            if slots[i] is not None and i not in out:
                out.append(i)
    return out


def _fact(s: dict) -> str:
    return f"{s['topic']}: {s['value']}"


def organize(judge, episodes: list, micro: int = 6, trace=None, think: int = 0) -> tuple:
    """(episodes with every fact current, log rows). Episode ids and line order are kept, so the
    quiz, gate and dreams still work per episode. Log rows: kind replaced / unresolved change.
    With a list as `trace`, every question and answer is appended to it. `think` adds room per
    answer for a reasoning model's thinking (the generator returns only what follows it)."""

    def ask(kind, prompts, n):
        replies = generate_batched(judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=n + think)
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
    facts = {k: [(t, v) for t, v in parse_facts(r) if grounded(v, body[k])]
             for k, r in zip(todo, replies)}

    slots, line_facts, log = [], {k: [] for k in range(len(flat))}, []
    for k in todo:                                   # oldest line first: newest value wins
        cue = bool(CHANGE_WORDS.search(body[k]))
        jobs = []
        for t, v in facts[k]:
            for i in candidates(t, v, slots, k=12 if cue else 5, fill=cue):
                jobs.append((i, t, v))
        answers = ask("current", [CURRENT_PROMPT.format(
            old=_fact(slots[i]), new=f"{t}: {v}", topic=slots[i]["topic"]) for i, t, v in jobs], 24)
        retired = 0
        for (i, t, v), ans in zip(jobs, answers):
            old = slots[i]
            if old is not None and replaced_by(ans, old["value"], v):
                log.append({"kind": "replaced", "episode": episodes[flat[old["line"]][0]].id,
                            "line": flat[old["line"]][1], "old": _fact(old), "new": f"{t}: {v}",
                            "by": flat[k][1]})
                slots[i] = None                      # retired, kept in the log
                retired += 1
        if cue and facts[k] and not retired:
            log.append({"kind": "unresolved change", "episode": episodes[flat[k][0]].id,
                        "line": flat[k][1], "facts": [f"{t}: {v}" for t, v in facts[k]]})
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
