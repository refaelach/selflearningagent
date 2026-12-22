"""Rule practice: the night uses today's how-to rules on NEW cases, with the real tools.

toolpractice.py repeats calls the agent already made. A rule that was only told ("to know who is
on call, email Eli") left no call to repeat, so the night taught it as a sentence. Here, for each
how-to rule the user stated (kept in the user's own words, not as a fact-sheet line, which
loses when the rule applies):

  1. the base model makes up new cases where the rule decides what to do (invented workers);
  2. the base model, with the notes open and the tools on offer, acts on each case;
  3. only actions that pass every check are kept: a real tool, arguments its schema allows, every
     email address and record number taken from the notes or the case, and the base model agrees
     the action does what the rule says and nothing made up;
  4. the student learns case -> action WITHOUT the notes. One case per rule is held out and gates
     the night.

Two kinds of plain replies are taught next to them, under the same tool prompt, so the student
does not learn that every message needs an action: the rule being told, and questions.

Self-supervised, no answer key: the notes are the only source of truth. Nothing is executed, no
tool reply is made up. Known limits: only the first step of a job is practised, and the prompt
is the short one (role line + tools), not the harness's whole prompt. Pure, no torch.
"""
import json
import random
import re

from .hermes_format import call_text, parse_reply
from .nrem import TEACHER_SYSTEM, generate_batched
from .organize import _words
from .reward import normalize
from .toolpractice import MAX_CHARS

IS_HOWTO_PROMPT = """A line from your user's work chat:
{fact}

Does this line tell you what to DO whenever some situation comes up: who to write to or ask, which system to
check or update, or what has to happen first? A plain fact (a name, an address, a price, a date,
opening hours, one worker's status) is NO, and so is a job that was asked for once.
Answer HOWTO or NO only."""

CHANGED_PROMPT = """Earlier your user told you how something is done:
{old}

Later your user wrote:
{new}

Did the later message change how that is done (another person, system or step from now on)? If it
is about something else, or fits the earlier rule, answer SAME. Answer CHANGED or SAME only."""

CASES_PROMPT = """This is how things are done at your user's company:
{fact}

Write {n} short messages your user might send you when this applies, one per line, without
numbering. Each is a new case: something happened, or something is needed, and you have to do
something about it. If a worker is involved, make up a new name and give a made-up serial number
from 2000 to 2999. Do not say how it is done, who to write to or which system to use. Write only
the messages."""

TELL_PROMPT = """This is how things are done at your user's company:
{fact}

Your user tells you this in passing, as something to know for later. Write that one short message.
It asks for nothing. Write only the message."""

TOLD_SYSTEM = """

Your user is only telling you something to know for later; there is nothing to do now. Reply in one
short sentence that repeats the point, so they see you understood it. Do not say what you did or
will do, and do not say that you lack tools or cannot remember."""

ASK_PROMPT = """This is how things are done at your user's company:
{fact}

Write {n} short questions someone might ask you later about it, one per line, without numbering:
who to go to, which system to use, or what comes first. Do not give the answer in the question.
Write only the questions."""

ACT_SYSTEM = """

What you know about how things are done here (oldest first; if two lines disagree, the later wins):
<notes>
{notes}
</notes>
Act on the user's message now with your tools, the way the notes say. If the notes say someone must
be asked or something must be checked first, do that first and nothing after it yet. Use only names,
addresses and numbers from the notes or the message. The tools in your list are connected and work:
if one of them can do it, call it; do not say you have no tools or explain how the user could do it."""

CHECK_PROMPT = """{today}How things are done:
{fact}

New message from the user:
{request}

What the agent did first:
{action}

The names, addresses and numbers were already checked. The wording is up to the agent, unless the
rule is about how things are written. Answer WRONG only if it wrote to another person or used another system than the rule says, left out
something the rule asks for, skipped what the rule says comes first, or got the message's details
or its day wrong. Otherwise answer RIGHT.
Answer RIGHT or WRONG only."""

# Preferences: how the user wants things written. Kept in the user's own words, like the rules.
IS_STYLE_PROMPT = """A line from your user's work chat:
{fact}

Is this a standing wish about how something should be WRITTEN from now on: its length, its order, its
first or last words, its subject line, how dates or numbers look, its tone? Who to write to, which
system to use, what to do with a request, a plain fact, or one message asked for once is NO.

"start every report with the total" is STYLE. "invoices go to the accountant" is NO. "parking is
40 a day" is NO. "write the hours in the table" is NO: it says where, not how it should read.
Answer STYLE or NO only."""

FOLLOWS_PROMPT = """Your user set this standing rule for how they want things written:
{fact}

They asked:
{request}

The reply:
{reply}

Does the reply follow the rule, or does the rule not apply to it? Answer YES or NO only."""

UNKNOWN_PROMPT = """This is a detail of your user's work:
{fact}

Write {n} short questions your user might ask about something CLOSE to it that this detail does not
answer: the same thing for another person, place or day, or another detail of the same person or
place. One per line, without numbering. Write only the questions."""

UNKNOWN_SYSTEM = """

What you know (oldest first; if two lines disagree, the later wins):
<notes>
{notes}
</notes>
Answer your user in one or two sentences. If what they ask is not in what you know, say plainly
that you don't have it and offer to find out; do not guess. Never mention notes."""

SAYS_UNKNOWN_PROMPT = """Question: {request}

Reply: {reply}

Does the reply say that it does not know or does not have this, without giving an answer to the
question? Answer YES or NO only."""

_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TYPES = {"string": (str, int, float), "integer": (int,), "number": (int, float),
          "boolean": (bool,), "array": (list,), "object": (dict,)}


def howto_rules(judge, facts: list, micro: int = 6) -> list:
    """facts: [(episode_id, "topic: value")] -> the ones that say how something is done."""
    if not facts:
        return []
    outs = generate_batched(judge, TEACHER_SYSTEM, [IS_HOWTO_PROMPT.format(fact=f)
                                                    for _, f in facts], micro, max_new_tokens=4)
    return [x for x, o in zip(facts, outs) if (o or "").strip().upper().startswith("HOWTO")]


def style_rules(judge, facts: list, micro: int = 6) -> list:
    """facts: [(episode_id, line)] -> the ones that say how the user wants things written."""
    if not facts:
        return []
    outs = generate_batched(judge, TEACHER_SYSTEM, [IS_STYLE_PROMPT.format(fact=f)
                                                    for _, f in facts], micro, max_new_tokens=4)
    return [x for x, o in zip(facts, outs) if (o or "").strip().upper().startswith("STYLE")]


def nothing_new(reply: str, known: str) -> bool:
    """Every email address and every number of 3+ digits in the reply is in `known`."""
    return not (set(re.findall(r"\d{3,}", reply)) - set(re.findall(r"\d{3,}", known))
                or any(m.lower() not in known.lower() for m in _MAIL.findall(reply)))


def standing(judge, old: list, today: list, micro: int = 6) -> tuple:
    """(old rules that still stand, old rules a line of today changed). Only pairs that share at
    least two content words are asked about."""
    pairs = [(o, t) for o in old for t in today if len(_words(o) & _words(t)) >= 2
             and normalize(o) != normalize(t)]
    outs = generate_batched(judge, TEACHER_SYSTEM, [CHANGED_PROMPT.format(old=o, new=t)
                                                    for o, t in pairs], micro, max_new_tokens=4)
    gone = {o for (o, _), v in zip(pairs, outs) if (v or "").strip().upper().startswith("CHANGED")}
    return [o for o in old if o not in gone], [o for o in old if o in gone]


_CONTACT = re.compile(r"([A-Z][\w'-]+(?: [A-Z][\w'-]+)?)[^()<>@\n,]{0,24}[(<]\s*"
                      r"([\w.+-]+@[\w-]+(?:\.[\w-]+)+)\s*[)>]")


def contacts(text: str) -> dict:
    """{address: name} for every "Name ... (address)" or "Name <address>" in the text."""
    return {a.lower(): n for n, a in _CONTACT.findall(text)}


def with_message(probe: dict, text: str, extra_system: str = "") -> list:
    """The probe's prompt (role line, tools) with another user message."""
    msgs = [dict(m) for m in probe["messages"]]
    last = max(i for i, m in enumerate(msgs) if m["role"] == "user")
    msgs[last]["content"] = text
    if extra_system:
        first = next((m for m in msgs if m["role"] == "system"), None)
        if first is None:
            msgs.insert(0, {"role": "system", "content": extra_system.strip()})
        else:
            first["content"] += extra_system
    return msgs


def valid_calls(calls: list, specs: list, known: str) -> str:
    """"" if every call could run as written and invents nothing, else why not."""
    by = {(s.get("function") or s).get("name"): (s.get("function") or s) for s in specs}
    if not calls:
        return "no call"
    if len(calls) > 4:
        return "too many calls"
    low = known.lower()
    numbers = set(re.findall(r"\d+", known))
    for c in calls:
        f = c["function"]
        spec = by.get(f["name"])
        if spec is None:
            return "unknown tool"
        try:
            args = json.loads(f.get("arguments") or "{}")
        except ValueError:
            return "bad arguments"
        params = spec.get("parameters") or {}
        props = params.get("properties") or {}
        if not isinstance(args, dict) or set(args) - set(props) \
                or set(params.get("required") or []) - set(args):
            return "bad arguments"
        for k, v in args.items():
            kind = props[k].get("type")
            if kind == "integer" and isinstance(v, str) and v.strip().isdigit():
                v = int(v)
            if isinstance(v, bool) != (kind == "boolean") or not isinstance(
                    v, _TYPES.get(kind, (object,))):
                return "bad arguments"
            if kind == "integer" and str(v) not in numbers:
                return "made-up number"
            if any(m.lower() not in low for m in _MAIL.findall(str(v))):
                return "made-up address"
            if isinstance(v, str) and (set(re.findall(r"\d{5,}", v)) - numbers
                                       or k.endswith("_id") and v.lower() not in low):
                return "made-up number"
    return ""


_TODAY = re.compile(r"Today is [^\n]*?\d{4}-\d{2}-\d{2}\.?")


def _today(messages: list) -> str:
    """The date line of the prompt, for a judge that must check a day; "" when there is none."""
    hit = [m for x in messages if x["role"] == "system" for m in _TODAY.findall(x["content"])]
    return hit[-1] + "\n\n" if hit else ""


def _shown(msg: dict) -> str:
    return "\n".join(f"{c['function']['name']}({c['function']['arguments']})"
                     for c in msg.get("tool_calls") or [])


def _short(msg: dict) -> dict:
    """The calls alone (no words around them), with ids numbered by position."""
    return {"role": "assistant", "content": None,
            "tool_calls": [dict(c, id=f"call{i:05d}") for i, c in enumerate(msg["tool_calls"])]}


def example(messages: list, completion: str, prompt: str, **extra) -> dict:
    return dict({"messages": messages, "completion": completion, "kind": "tool", "system": "",
                 "prompt": prompt}, **extra)


def build(gen, rules: list, probe: dict, notes: str, style: str, n: int = 4, micro: int = 6,
          max_chars: int = MAX_CHARS) -> tuple:
    """rules: [(episode_id, line)] -> (train, held, log). The last good case of each rule with two
    or more is held out. probe: one of today's behaviour probes: its prompt offers the tools."""
    from .consolidate import _requests
    if not rules or n <= 0:
        return [], [], []
    outs = generate_batched(gen, TEACHER_SYSTEM, [CASES_PROMPT.format(fact=f, n=n)
                                                  for _, f in rules], micro, max_new_tokens=240)
    cases = [(i, req) for i, req in _requests(list(range(len(rules))), outs, n)]
    rows, to_check = [], []
    today = _today(probe["messages"])
    extra = ACT_SYSTEM.format(notes=notes)
    for i, req in cases:
        fact = rules[i][1]
        text = gen.complete(with_message(probe, req, extra), max_new_tokens=300)[0]
        msg = parse_reply(text)
        calls = msg.get("tool_calls") or []
        why = valid_calls(calls, probe.get("specs") or [], notes + "\n" + req)
        rows.append({"rule": fact, "case": req, "action": _shown(msg) or text[:300], "fate": why})
        if not why:
            to_check.append((len(rows) - 1, i, req, msg))
    said = generate_batched(gen, TEACHER_SYSTEM, [CHECK_PROMPT.format(
        today=today, fact=rules[i][1], request=req, action=_shown(msg))
        for _, i, req, msg in to_check],
        micro, max_new_tokens=4)
    good = {}
    for (row, i, req, msg), v in zip(to_check, said):
        if not (v or "").strip().upper().startswith("RIGHT"):
            rows[row]["fate"] = "not what the rule says"
            continue
        messages = with_message(probe, req)
        done = call_text(_short(msg), style)
        if sum(len(m["content"]) for m in messages) + len(done) > max_chars:
            rows[row]["fate"] = "too long"
            continue
        rows[row]["fate"] = "learned"
        good.setdefault(i, []).append((row, example(messages, done, req, rule=rules[i][1])))
    train, held = [], []
    for i, xs in sorted(good.items()):
        if len(xs) > 1:
            row, ex = xs.pop()
            rows[row]["fate"] = "held out"
            held.append(ex)
        train += [ex for _, ex in xs]
    return train, held, rows


def told(gen, rules: list, probe: dict, claims, micro: int = 6) -> list:
    """The rule told in passing -> the base model's own plain reply to it (no notes). Kept when the
    base model just replies; claims(replies) marks replies that claim an action. The base model is
    told that nothing is asked: without that it answered "I don't have the necessary tools"."""
    if not rules:
        return []
    outs = generate_batched(gen, TEACHER_SYSTEM, [TELL_PROMPT.format(fact=f) for _, f in rules],
                            micro, max_new_tokens=80)
    rows = []
    for o in outs:
        req = " ".join((o or "").split()).strip('"')
        if len(req) < 8:
            continue
        messages = with_message(probe, req)
        text = gen.complete(with_message(probe, req, TOLD_SYSTEM), max_new_tokens=120)[0]
        msg = parse_reply(text)
        if not msg.get("tool_calls") and (msg.get("content") or "").strip():
            rows.append(example(messages, msg["content"].strip(), req, kind="chat"))
    drop = claims([r["completion"] for r in rows]) if rows else []
    return [r for r, d in zip(rows, drop) if not d]


def follows(judge, items: list, micro: int = 6) -> list:
    """items: [(preference, request, reply)] -> [bool], by the base model."""
    if not items:
        return []
    outs = generate_batched(judge, TEACHER_SYSTEM, [FOLLOWS_PROMPT.format(
        fact=f, request=q, reply=a) for f, q, a in items], micro, max_new_tokens=3)
    return [(v or "").strip().upper().startswith("YES") for v in outs]


def not_told(gen, facts: list, probe: dict, notes: str, k: int, micro: int = 6) -> list:
    """Up to k questions close to a known fact that the notes do not answer -> the base model's own
    "I don't have that", under the tool prompt. Learning facts makes a model quicker to answer the
    question next to them too; this keeps "I don't know" among the answers."""
    from .consolidate import _requests
    if k <= 0 or not facts:
        return []
    facts = facts[:2 * k]
    outs = generate_batched(gen, TEACHER_SYSTEM, [UNKNOWN_PROMPT.format(fact=f, n=1) for f in facts],
                            micro, max_new_tokens=60)
    asked = [q for _, q in _requests(facts, outs, 1)]
    rows = []
    for q in asked:
        text = gen.complete(with_message(probe, q, UNKNOWN_SYSTEM.format(notes=notes)),
                            max_new_tokens=100)[0]
        msg = parse_reply(text)
        if not msg.get("tool_calls") and (msg.get("content") or "").strip():
            rows.append(example(with_message(probe, q), msg["content"].strip(), q, kind="chat"))
    said = generate_batched(gen, TEACHER_SYSTEM, [SAYS_UNKNOWN_PROMPT.format(
        request=r["prompt"], reply=r["completion"]) for r in rows], micro, max_new_tokens=3) \
        if rows else []
    return [r for r, v in zip(rows, said) if (v or "").strip().upper().startswith("YES")][:k]


def answers_here(distilled: list, probe: dict, rules: list, k: int, seed: int = 0) -> list:
    """Up to k of tonight's taught answers, asked under the tool prompt: half about how-to rules,
    half about everything else, so far as there are enough of each."""
    if k <= 0:
        return []
    howto = [d for d in distilled if about_rule(d, rules)]
    other = [d for d in distilled if not about_rule(d, rules)]
    rng = random.Random(seed)
    rng.shuffle(howto)
    rng.shuffle(other)
    a = min(len(howto), max(k // 2, k - len(other)))
    return [example(with_message(probe, d["prompt"]), d["completion"], d["prompt"], kind="chat")
            for d in howto[:a] + other[:k - a]]


def about_rule(row: dict, rules: list) -> bool:
    """Is this question-and-answer row about one of the how-to rules (three content words of it)?"""
    text = _words(f"{row.get('prompt', '')} {row.get('completion', '')}")
    return any(len(_words(f) & text) >= max(1, min(3, len(_words(f)))) for _, f in rules)


def keep_old(old: list, live: list, cap: int) -> list:
    """Old rule examples whose rule still stands tonight (a changed rule
    takes its examples with it), at most cap, spread over the rules, newest first."""
    now = {normalize(f) for f in live}
    groups = {}
    for e in old:
        if normalize(e["rule"]) in now:
            groups.setdefault(normalize(e["rule"]), []).append(e)
    out = []
    while len(out) < cap and any(groups.values()):
        for g in groups.values():
            if g and len(out) < cap:
                out.append(g.pop())
    return out
