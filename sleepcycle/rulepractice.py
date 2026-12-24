"""Rule practice: the night uses today's how-to rules on NEW cases, with the real tools.

toolpractice.py repeats calls the agent already made. A rule that was only told ("to know who is
on call, email Eli") left no call to repeat, so the night taught it as a sentence. Here, for each
how-to rule the user stated (kept in the user's own words, not as a fact-sheet line, which
loses when the rule applies):

  1. the base model makes up new cases where the rule decides what to do, with invented people and
     things that fit the customer's own description of the business;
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
from .organize import CHANGE_WORDS, _words
from .reward import normalize
from .toolpractice import MAX_CHARS

KIND_PROMPT = """A line from your user's work chat:
{fact}

What kind of line is it?
A) A fact: who someone is, an address, a price, a date, opening hours, where something is.
B) A job to do now, once, or small talk.
C) A way of working that holds every time some kind of case comes up ("for X we do Y"): who to write to or ask, which system to check or update, what comes first.
D) A wish about how texts should look every time: their length, first or last words, subject line, how dates or numbers are written, tone.
First say in a few words what the line wants from you. Then on a new line write KIND: and the letter."""

# Did a later message change a rule? Asked three ways, and two of three must say so. Tried on the
# agent before v9 (tryout.py): one question with examples said "changed" to everything (8 of 8
# unchanged rules lost); no single wording was right every time, the majority was.
CHANGED_PROMPTS = [("""1. {old}

2. {new}

Which is true?
A) Line 2 is about something else, or adds to line 1. Line 1 can still be followed as written.
B) Line 2 replaces line 1: whoever follows line 1 as written now does the wrong thing.
Answer A or B only.""", 3, "B", "A"), ("""Rule from earlier: {old}

Later message: {new}

The situation in the rule comes up again tomorrow. Write in one short line what you do then. If the later message says nothing about how to do that, do it the way the rule says.
Then, on a new line, write SAME WAY if that is what the rule already said, or NEW WAY if the later message made you do it differently.""", 80, "NEW WAY", "SAME WAY"), ("""Rule from earlier: {old}

Later message: {new}

First line: what the rule is about, in a few words.
Second line: what the later message is about, in a few words.
Third line: REPLACED if the later message gives a new way to do the very thing the rule is about (another person, address, system or step instead of the old one), or KEEPS if it is about anything else, even with the same people or words in it.""", 90, "REPLACED", "KEEPS")]

# {about} is the customer's own description of the business (the agent's role text). It is the only
# place the kind of business comes from: until v10 these prompts spoke of workers and their serial
# numbers, which fits a staffing company and not a clinic.
ABOUT = """This is who you are and what the company does:
{about}

"""

CASES_PROMPT = """{about}This is how things are done at your user's company:
{fact}

Write {n} short messages your user might send you when this applies, one per line, without
numbering. Each is a new case: something happened, or something is needed, and the right thing to
do about it is exactly what the line above says. The people and things in it are the ones this
company deals with every day; some messages are requests, some are questions whose answer has to be
got the way the line says. Make up new ones, each with a name and, where the company numbers
them, a made-up number of four digits starting with 2. Give every detail that is needed to do it
(who, where, which day, how much), so that nothing has to be looked up first. Do not say how it is
done, who to write to or which system to use. Write only the messages."""

# A wish about how emails are written needs an email to write, to someone the agent can reach:
# v8's cases ("tell Mr. Thompson the units shipped") had no address, and 0 of 16 were acted on.
MAIL_CASES_PROMPT = """{about}Your user wants things written this way:
{fact}

Write {n} short messages in which your user asks you to email someone, one per line, without
numbering. The wish must apply to every one of these emails and make a difference in it: if it is
about dates, the email has to give a date; if it is about one kind of email (orders, reminders,
letters to one kind of person), every email is of that kind. Each goes to one of these people:
{people}
Name the person and say what the email has to tell them: a small new matter from this company's
daily work that you make up, with made-up names and, where the company numbers people or things, a
made-up number of four digits starting with 2. Do not mention how it should be written.
Write only the messages."""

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

What those tools do:
{tools}

The names, addresses and numbers were already checked, and the wording is up to the agent. More
steps can still follow, and a detail the message does not give may be left out. Is this first step
the one the rule asks for in this case?
WRONG if it used another system or wrote to another person than the rule says, skipped what the
rule says comes first, only looked something up when the rule says to write it down or tell
someone, or got a detail or a day of the message wrong. Otherwise RIGHT.
Answer RIGHT or WRONG only."""

# The second try on a case. The student never sees it: it learns message -> action.
AGAIN = """{req}

(Your tools work: {names}. Everything you need is in this message, so nothing has to be looked up
first. What holds here: {fact}{people}
Do that step now.)"""

# Preferences: how the user wants things written. Kept in the user's own words, like the rules.
FOLLOWS_PROMPT = """Your user set this standing rule for how they want things written:
{fact}

They asked:
{request}

The reply:
{reply}

Does the reply follow the rule, or does the rule not apply to it? Answer YES or NO only."""

# With all the notes open, 26 of 35 such replies on a saved night broke the wish they practise, and
# most were full of office facts nobody asked for. With only the wishes in view, 27 of 36 follow it.
MANNER_PROMPT = """How your user wants things written:
{wishes}

They now write to you:
{request}

Write your reply to them. If they ask for a message or an email, the reply is that text itself, ready to
send. Follow every wish above that is about this kind of text, and this one above all: {fact}
Do not mention the wishes. Do not say that you did or will do something. Leave out any detail you were
not given."""

# For an email practised because of the wish: one the wish has nothing to do with teaches nothing.
SHOWS_PROMPT = """Your user set this standing rule for how they want things written:
{fact}

They asked:
{request}

The email written for them:
<email>
{reply}
</email>

YES if this email is of the kind the rule is about and does exactly what the rule says.
NO if it does not, if it does something that only sounds like it, or if nothing in this email has to
do with the rule (the rule is about dates and the email has no date).
Answer YES or NO only."""

# Every email a night teaches follows the wishes about emails. In v10's night 1 four practice
# emails had the sign-off the user asked for and nine, practised for other rules, had none.
REWRITE_PROMPT = """An email your agent wrote for you:
<email>
{mail}
</email>
{who}
How you want emails written:
{wishes}

Write this email again so that it follows every one of these wishes that is about this kind of
email. A wish about another kind of email, or about something this email does not have, does not
count. Change nothing else: same language, same names, same details, no new ones.
First line: Subject: and the subject. Then an empty line. Then the text of the email, no
explanation."""

# Three answers, and who the email goes to. With one yes-or-no question v10's night 2 took "start the
# subject with his serial number" (emails to field managers) for a wish about every email, and
# dropped all 13 lessons on whom to write to about payslips, insurance, on call and the apartments.
BREAKS_PROMPT = """A standing wish of your user about the emails you write for them:
{fact}

An email written for them:
<email>
{mail}
</email>
{who}
Which is true?
A) The wish is not about this email: it is about emails to other people, or about something this email does not have (the wish is about dates and there is no date in the email).
B) The wish is about this email, and the email does what it says.
C) The wish is about this email, and the email does not do what it says.
First say in one short line which emails the wish is about and whether this is one of them. Then on a new line write ANSWER: and the letter."""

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


def kinds(judge, facts: list, micro: int = 6) -> list:
    """facts: [(episode_id, line)] -> one letter each: A fact, B job for now, C way of working,
    D wish about how things are written; "" when the answer has none."""
    if not facts:
        return []
    outs = generate_batched(judge, TEACHER_SYSTEM, [KIND_PROMPT.format(fact=f) for _, f in facts],
                            micro, max_new_tokens=70)
    return [(re.findall(r"KIND:\W*([ABCD])\b", o or "") or [""])[-1] for o in outs]


def whole_lines(text: str) -> list:
    """The lines of a chat; one that ends in a colon goes with the line after it. "this is what we do
    when a worker runs away:" and the steps are one rule. Apart, the first says nothing and the
    second not when."""
    out = []
    for l in (x.strip() for x in text.splitlines()):
        if l and out and out[-1].endswith(":"):
            out[-1] += " " + l
        elif l:
            out.append(l)
    return out


def howto_rules(judge, facts: list, micro: int = 6) -> list:
    """The lines that say how something is done."""
    return [x for x, k in zip(facts, kinds(judge, facts, micro)) if k == "C"]


def style_rules(judge, facts: list, micro: int = 6) -> list:
    """The lines that say how the user wants things written."""
    return [x for x, k in zip(facts, kinds(judge, facts, micro)) if k == "D"]


def nothing_new(reply: str, known: str) -> bool:
    """Every email address and every number of 3+ digits in the reply is in `known`."""
    return not (set(re.findall(r"\d{3,}", reply)) - set(re.findall(r"\d{3,}", known))
                or any(m.lower() not in known.lower() for m in _MAIL.findall(reply)))


# A line must say that something changes before it can retire a rule. v8's night 2 asked about
# every pair of lines with two words in common and lost 7 of 13 rules, none of which had changed.
_CHANGES = re.compile(CHANGE_WORDS.pattern + r"|\b(from today|starting|takes? over|took over|"
                      r"not \w+ any ?more|any ?more)\b", re.I)


def said_yes(answer: str, word: str) -> bool:
    """The one-word verdict, whatever marks the model puts around it."""
    return re.sub(r"^\W+", "", answer or "").upper().startswith(word)


def standing(judge, old: list, today: list, micro: int = 6) -> tuple:
    """(old rules that still stand, old rules a line of today changed). Only a line that says
    something changes, and shares at least two content words with the rule, is asked about."""
    pairs = [(o, t) for o in old for t in today if _CHANGES.search(t)
             and len(_words(o) & _words(t)) >= 2 and normalize(o) != normalize(t)]
    votes = [0] * len(pairs)
    for prompt, tokens, yes, no in CHANGED_PROMPTS if pairs else []:
        outs = generate_batched(judge, TEACHER_SYSTEM, [prompt.format(old=o, new=t)
                                                        for o, t in pairs], micro, max_new_tokens=tokens)
        votes = [n + (re.findall(rf"\b({yes}|{no})\b", v or "")[-1:] == [yes])
                 for n, v in zip(votes, outs)]
    gone = {o for (o, _), n in zip(pairs, votes) if n >= 2}
    return [o for o in old if o not in gone], [o for o in old if o in gone]


_ADDRESS = re.compile(r"([^()<>@\n,]*)[(<]\s*([\w.+-]+@[\w-]+(?:\.[\w-]+)+)\s*[)>]")
_NAME = re.compile(r"[A-Z][\w'-]+(?: [A-Z][\w'-]+)?")


def contacts(text: str, known: dict = None) -> dict:
    """{address: name} for every "Name ... (address)" or "Name <address>" in the text, on top of
    `known`. The name that fits the address wins ("From today Shira Azulay (shira.azulay@..." is
    Shira Azulay, not From), and a first name never replaces the full name."""
    out = dict(known or {})
    for before, address in _ADDRESS.findall(text):
        address = address.lower()
        names = [(m.group(), m.end()) for m in _NAME.finditer(before)]
        user = address.split("@")[0]
        fits = [n for n, _ in names if any(w in user for w in re.findall(r"[a-z]{2,}", n.lower()))]
        near = [n for n, end in names if len(before) - end <= 24]
        name = (fits or near or [None])[-1 if fits else 0]
        if name and not out.get(address, "").startswith(name + " "):
            out[address] = name
    return out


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
    dated = re.search(r"\b20\d\d-\d\d-\d\d", known)       # today's year is known
    code = re.compile(r"[a-z]+(?:_[a-z0-9]+)+")          # "sick_days": a word only a system uses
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
            if isinstance(v, str) and dated and set(re.findall(r"(?<!\d)20\d\d(?!\d)", v)) - numbers:
                return "made-up year"
            # A tool that lists its own such words takes no others, even one a stand-in reply showed.
            text = json.dumps(spec)
            lists = len(set(code.findall(text)) - set(props) - {f["name"]}) > 1
            if isinstance(v, str) and code.fullmatch(v) and v not in text and (lists or v not in known):
                return "made-up option"
    return ""


_TODAY = re.compile(r"Today is [^\n]*?\d{4}-\d{2}-\d{2}\.?")


def _today(messages: list) -> str:
    """The date line of the prompt, for a judge that must check a day; "" when there is none."""
    hit = [m for x in messages if x["role"] == "system" for m in _TODAY.findall(x["content"])]
    return hit[-1] + "\n\n" if hit else ""


def _shown(msg: dict) -> str:
    return "\n".join(f"{c['function']['name']}({c['function']['arguments']})"
                     for c in msg.get("tool_calls") or [])


def _as_mail(msg: dict) -> str:
    """The calls as a person reads them: short fields as lines, the longest text below. A judge that
    saw the raw call (one line, "\\n" inside) kept 10 of 12 good emails and 2 of 16 bad ones; with
    this view and the request, 11 and 1."""
    out = []
    for c in msg.get("tool_calls") or []:
        try:
            args = json.loads(c["function"]["arguments"])
        except ValueError:
            args = None
        if not isinstance(args, dict):
            out.append(str(c["function"]["arguments"]))
            continue
        body = max(args, key=lambda k: len(str(args[k])), default=None)
        body = "body" if "body" in args else body
        top = "\n".join(f"{k.capitalize()}: {v}" for k, v in args.items() if k != body)
        out.append(f"{top}\n\n{args.get(body, '')}".strip())
    return "\n\n".join(out)


def _short(msg: dict) -> dict:
    """The calls alone (no words around them), with ids numbered by position."""
    return {"role": "assistant", "content": None,
            "tool_calls": [dict(c, id=f"call{i:05d}") for i, c in enumerate(msg["tool_calls"])]}


def example(messages: list, completion: str, prompt: str, **extra) -> dict:
    return dict({"messages": messages, "completion": completion, "kind": "tool", "system": "",
                 "prompt": prompt}, **extra)


_ABOUT_MAIL = re.compile(r"\b(e-?mails?|mails?|subject)\b", re.I)


def about_mail(wish: str) -> bool:
    return bool(_ABOUT_MAIL.search(wish))


def _tool_lines(calls: list, specs: list) -> str:
    """What each tool used does, in one line each, for a judge that only sees its name."""
    by = {(s.get("function") or s).get("name"): (s.get("function") or s) for s in specs}
    names = list(dict.fromkeys(c["function"]["name"] for c in calls))
    return "\n".join(f"{n}: {' '.join((by.get(n, {}).get('description') or '').split())}"
                     for n in names)


def _named(rule: str, people: dict) -> str:
    """The addresses of the people a rule names ("payslips go to Galit"), as a line to add."""
    hit = [f"{name} is {mail}" for mail, name in people.items()
           if re.search(rf"\b{re.escape(name.split()[0])}\b", rule) and mail not in rule.lower()]
    return f"\n{'; '.join(hit)}" if hit else ""


def _judge(gen, items: list, probe: dict, micro: int) -> list:
    """items: [(rule, is_wish, request, message)] -> [bool]. A way of working: is this the step it
    asks for? A wish: does this email show it?"""
    today = _today(probe["messages"])
    acts = [k for k, x in enumerate(items) if not x[1]]
    mails = [k for k, x in enumerate(items) if x[1]]
    ok = [False] * len(items)
    if acts:
        outs = generate_batched(gen, TEACHER_SYSTEM, [CHECK_PROMPT.format(
            today=today, fact=items[k][0], request=items[k][2], action=_shown(items[k][3]),
            tools=_tool_lines(items[k][3]["tool_calls"], probe.get("specs") or [])) for k in acts],
            micro, max_new_tokens=4)
        for k, v in zip(acts, outs):
            ok[k] = said_yes(v, "RIGHT")
    if mails:
        outs = generate_batched(gen, TEACHER_SYSTEM, [SHOWS_PROMPT.format(
            fact=items[k][0], request=items[k][2], reply=_as_mail(items[k][3])) for k in mails],
            micro, max_new_tokens=3)
        for k, v in zip(mails, outs):
            ok[k] = said_yes(v, "YES") and any(_MAIL.search(c["function"]["arguments"])
                                               for c in items[k][3]["tool_calls"])
    return ok


def _mail_field(args: dict) -> str:
    """The argument that holds the email's text, or "" if this call sends no email."""
    if not isinstance(args, dict) or not any(_MAIL.fullmatch(str(v).strip()) for v in args.values()):
        return ""
    key = "body" if "body" in args else max(args, key=lambda k: len(str(args[k])))
    return key if len(str(args[key]).split()) >= 4 else ""


def _dates(text: str) -> set:
    return set(re.findall(r"(?<![\d.])\d{1,2}[./]\d{1,2}(?!\d)", text))


def _read_mail(text: str) -> tuple:
    """(subject, body) of an email as a model writes it: header lines at the top are not the body."""
    subject, lines = "", re.sub(r"</?email>", "", text or "").strip().splitlines()
    while lines:
        head = re.match(r"\W*(to|subject):\**\s*(.*)", lines[0], re.I)
        if lines[0].strip() and not head:
            break
        if head and head.group(1).lower() == "subject":
            subject = subject or head.group(2).strip()
        lines.pop(0)
    return subject, "\n".join(lines).strip()


def _who(mail: str, notes: str) -> str:
    """What the notes say about the people this email goes to, for a judge that must know who they are."""
    lines = [l.strip() for l in dict.fromkeys(notes.splitlines()) if l.strip()]
    out = []
    for address in dict.fromkeys(m.lower() for m in _MAIL.findall(mail.split("\n\n")[0])):
        named = [re.sub(r"\s*<.*", "", l) for l in lines if l.lower().endswith(f"<{address}>")]
        first = [n.split()[0].lower() for n in named if n.split()]
        out += [l for l in lines if address in l.lower()
                or any(re.search(rf"\b{re.escape(f)}\b", l.lower()) for f in first)]
    out = list(dict.fromkeys(out))[:8]
    return ("\nWhat you know about who it goes to:\n" + "\n".join("- " + l[:300] for l in out)
            + "\n") if out else ""


def breaks(judge, items: list, micro: int = 6, trace: list = None) -> list:
    """items: [(wish, the email as a person reads it, who it goes to)] -> [bool]: does the email go
    against a wish that is about this kind of email?"""
    if not items:
        return []
    outs = generate_batched(judge, TEACHER_SYSTEM, [BREAKS_PROMPT.format(fact=w, mail=m, who=k)
                                                    for w, m, k in items], micro, max_new_tokens=90)
    if trace is not None:
        trace += [(w, m, o) for (w, m, _), o in zip(items, outs)]
    return [(re.findall(r"ANSWER:\W*([ABC])\b", o or "") or [""])[-1] == "C" for o in outs]


def in_voice(gen, items: list, wishes: list, style: str, micro: int = 6, notes: str = "",
             trace: list = None) -> tuple:
    """Lessons that send an email, with the email written the way the user wants all of them ->
    (items, how many rewritten, how many dropped). A lesson is dropped only when its rewrite cannot
    be used (empty, far longer, a new number, address or date), and never the last one of its rule: whom to
    write to matters more than how. The judge is not asked again: on v10's night 2 it turned down
    most of 27 rewrites, and nearly all of them were right. Who, which tool and the other details stay. notes: what is known."""
    wishes = [w for w in wishes if about_mail(w)]
    msgs = [parse_reply(e["completion"]) for e in items]
    mails = []                                       # (item, call, field)
    for i, m in enumerate(msgs):
        for c in m.get("tool_calls") or []:
            field = _mail_field(json.loads(c["function"]["arguments"]))
            if field:
                mails.append((i, c, field))
    if not wishes or not mails:
        return list(items), 0, 0

    def whole(c):
        return _as_mail({"tool_calls": [c]})

    who = [_who(whole(c), notes) for _, c, _ in mails]
    ask = [(k, w) for k in range(len(mails)) for w in wishes]
    bad = breaks(gen, [(w, whole(mails[k][1]), who[k]) for k, w in ask], micro, trace)
    bad = sorted({k for (k, _), b in zip(ask, bad) if b})
    outs = generate_batched(gen, TEACHER_SYSTEM, [REWRITE_PROMPT.format(
        mail=whole(mails[k][1]), who=who[k], wishes="\n".join("- " + w for w in wishes))
        for k in bad], micro, max_new_tokens=300) if bad else []
    still = set()
    for k, text in zip(bad, outs):
        i, c, field = mails[k]
        args = json.loads(c["function"]["arguments"])
        subject, text = _read_mail(text)
        new = {field: text}
        if subject and isinstance(args.get("subject"), str):
            new["subject"] = subject
        known = f"{items[i]['prompt']}\n{whole(c)}\n" + "\n".join(wishes)
        full = "\n".join(new.values())
        # a date taken from the wish's own example ("like 28.1") is not this email's date
        example = _dates(full) & _dates("\n".join(wishes)) - _dates(f"{items[i]['prompt']}\n{whole(c)}")
        if (text and len(text) <= 2 * len(str(args[field])) + 200 and not example
                and nothing_new(full, known)):
            c["function"]["arguments"] = json.dumps(dict(args, **new), ensure_ascii=False)
        else:
            still.add(i)
    changed = {mails[k][0] for k in bad} - still
    rule = [normalize(e.get("rule") or "") for e in items]
    taught = {r for i, r in enumerate(rule) if i not in still}
    for i in sorted(still):
        if rule[i] and rule[i] not in taught:        # else nothing is left of this rule
            taught.add(rule[i])
            still.discard(i)
            changed.add(i)
    out = [dict(e, completion=call_text(_short(m), style)) if i in changed else e
           for i, (e, m) in enumerate(zip(items, msgs)) if i not in still]
    return out, len(changed), len(still)


def shows_wish(gen, item: dict, reply: str, wishes: list) -> bool:
    """A held-out case of a wish about emails: does the email the agent wrote now follow it? The
    calls alone are compared elsewhere, without the free text, where such a wish lives."""
    if item.get("rule") not in wishes:
        return True
    msg = parse_reply(reply)
    return bool(msg.get("tool_calls")) and follows(
        gen, [(item["rule"], item["prompt"], _as_mail(msg))])[0]


def build(gen, rules: list, probe: dict, notes: str, style: str, n: int = 4, micro: int = 6,
          max_chars: int = MAX_CHARS, wishes: list = (), people: dict = None) -> tuple:
    """rules: [(episode_id, line)] -> (train, held, log). The last good case of each rule with two
    or more is held out. probe: one of today's behaviour probes: its prompt offers the tools.
    wishes: [(episode_id, line)] about how things are written; the ones about emails are practised
    here as emails to `people` ({address: name}), the rest only as text (night.py). The probe's
    "about" is the customer's description of the business: new cases are made up to fit it."""
    from .consolidate import _requests
    who = "\n".join(f"{name} ({mail})" for mail, name in (people or {}).items())
    wishes = [w for w in wishes if about_mail(w[1])] if who else []
    first_wish = len(rules)
    rules = list(rules) + wishes
    if not rules or n <= 0:
        return [], [], []
    about = _TODAY.sub("", probe.get("about") or "").strip()
    about = ABOUT.format(about=about) if about else ""
    outs = generate_batched(gen, TEACHER_SYSTEM, [
        CASES_PROMPT.format(about=about, fact=f, n=n) if i < first_wish
        else MAIL_CASES_PROMPT.format(about=about, fact=f, n=n, people=who)
        for i, (_, f) in enumerate(rules)], micro, max_new_tokens=240)
    cases = [(i, req) for i, req in _requests(list(range(len(rules))), outs, n)]
    rows = [{"rule": rules[i][1], "case": req, "action": "", "fate": "no call"} for i, req in cases]
    extra = ACT_SYSTEM.format(notes=notes)
    names = ", ".join((x.get("function") or x).get("name", "") for x in probe.get("specs") or [])
    good, left = {}, list(range(len(cases)))
    for attempt in (1, 2):          # what failed is tried once more with the rule pointed at
        tried = []
        for k in left:
            i, req = cases[k]
            asked = req if attempt == 1 else AGAIN.format(
                req=req, names=names, fact=rules[i][1], people=_named(rules[i][1], people or {}))
            text = gen.complete(with_message(probe, asked, extra), max_new_tokens=300)[0]
            msg = parse_reply(text)
            why = valid_calls(msg.get("tool_calls") or [], probe.get("specs") or [],
                              f"{notes}\n{req}\n{_today(probe['messages'])}")
            rows[k].update(action=_shown(msg) or text[:300], fate=why or "not what the rule says",
                           attempt=attempt)
            if not why:
                tried.append((k, msg))
        right = _judge(gen, [(rules[cases[k][0]][1], cases[k][0] >= first_wish, cases[k][1], msg)
                             for k, msg in tried], probe, micro)
        for (k, msg), ok in zip(tried, right):
            i, req = cases[k]
            if not ok:
                continue
            messages, done = with_message(probe, req), call_text(_short(msg), style)
            if sum(len(m["content"]) for m in messages) + len(done) > max_chars:
                rows[k]["fate"] = "too long"
                continue
            rows[k]["fate"] = "learned"
            good.setdefault(i, []).append((k, example(messages, done, req, rule=rules[i][1])))
        left = [k for k in left if rows[k]["fate"] not in ("learned", "too long")]
    train, held = [], []
    for i, xs in sorted(good.items()):
        xs.sort(key=lambda x: x[0])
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
    for (_, fact), o in zip(rules, outs):
        req = " ".join((o or "").split()).strip('"')
        if len(req) < 8:
            continue
        messages = with_message(probe, req)
        text = gen.complete(with_message(probe, req, TOLD_SYSTEM), max_new_tokens=120)[0]
        msg = parse_reply(text)
        if not msg.get("tool_calls") and (msg.get("content") or "").strip():
            rows.append(example(messages, msg["content"].strip(), req, kind="chat", fact=fact))
    drop = claims([r["completion"] for r in rows]) if rows else []
    return [r for r, d in zip(rows, drop) if not d]


_LIMIT = re.compile(r"\b(?:under|below|less than|fewer than|at most|max(?:imum)?|up to|no more than)"
                    r"(?: of)? (\d+) (words|lines|sentences)\b", re.I)


def short_enough(wish: str, reply: str) -> bool:
    """A wish that gives a limit in words, lines or sentences is counted, not judged."""
    hit = _LIMIT.search(wish)
    if not hit:
        return True
    n = {"words": len(reply.split()), "lines": len([x for x in reply.splitlines() if x.strip()]),
         "sentences": len(re.findall(r"[.!?]+(?:\s|$)", reply))}[hit.group(2).lower()]
    return n <= int(hit.group(1))


def follows(judge, items: list, micro: int = 6) -> list:
    """items: [(preference, request, reply)] -> [bool], by the base model."""
    if not items:
        return []
    outs = generate_batched(judge, TEACHER_SYSTEM, [FOLLOWS_PROMPT.format(
        fact=f, request=q, reply=a) for f, q, a in items], micro, max_new_tokens=3)
    return [said_yes(v, "YES") and short_enough(f, a) for (f, _, a), v in zip(items, outs)]


def in_manner(gen, items: list, wishes: list, micro: int = 6, max_new_tokens: int = 256) -> list:
    """items: [(preference, request)] -> the base model's reply to each, with only the preferences in
    view. "" where the reply holds a number the request does not: the date, the price or the weather
    it made up would be learned with the manner."""
    outs = generate_batched(gen, TEACHER_SYSTEM, [MANNER_PROMPT.format(
        wishes="\n".join("- " + w for w in wishes), request=q, fact=f) for f, q in items],
        micro, max_new_tokens=max_new_tokens) if items else []
    num = lambda t: set(re.findall(r"\d+(?:[.:/]\d+)*", t or ""))  # noqa: E731
    return ["" if num(a) - num(q) or not nothing_new(a or "", q) else (a or "").strip()
            for (_, q), a in zip(items, outs)]


def not_told(gen, facts: list, probe: dict, notes: str, k: int, micro: int = 6) -> list:
    """Up to k questions close to a known fact that the notes do not answer -> the base model's own
    "I don't have that", under the tool prompt. Learning facts makes a model quicker to answer the
    question next to them too; this keeps "I don't know" among the answers. Few facts and a large k:
    up to four questions about each. Every row says which fact it is close to ("near")."""
    from .consolidate import _requests
    if k <= 0 or not facts:
        return []
    want = -(-12 * k // 5)                     # v10's night 5 could use 10 of 24
    facts = list(dict.fromkeys(facts))[:want]
    n = min(4, -(-want // len(facts)))
    outs = generate_batched(gen, TEACHER_SYSTEM, [UNKNOWN_PROMPT.format(fact=f, n=n) for f in facts],
                            micro, max_new_tokens=max(60, 40 * n))
    asked, turn = [], {}                       # one question on every fact before a second on any
    for fact, q in _requests(facts, outs, n):
        turn[fact] = turn.get(fact, -1) + 1
        asked.append((turn[fact], fact, q))
    asked.sort(key=lambda x: x[0])
    good = []
    while asked and len(good) < k:
        rows, now, asked = [], asked[:4 * micro], asked[4 * micro:]
        for _, fact, q in now:
            text = gen.complete(with_message(probe, q, UNKNOWN_SYSTEM.format(notes=notes)),
                                max_new_tokens=100)[0]
            msg = parse_reply(text)
            if not msg.get("tool_calls") and (msg.get("content") or "").strip():
                rows.append(example(with_message(probe, q), msg["content"].strip(), q, kind="chat",
                                    near=fact))
        ok = says_unknown(gen, [(r["prompt"], r["completion"]) for r in rows], micro)
        good += [r for r, v in zip(rows, ok) if v]
    return good[:k]


def says_unknown(judge, items: list, micro: int = 6) -> list:
    """items: [(question, reply)] -> [bool]: the reply says it does not have this, by the base model."""
    if not items:
        return []
    said = generate_batched(judge, TEACHER_SYSTEM, [SAYS_UNKNOWN_PROMPT.format(request=q, reply=a)
                                                    for q, a in items], micro, max_new_tokens=3)
    return [said_yes(v, "YES") for v in said]


def hold_unknown(rows: list, n: int) -> tuple:
    """(to learn, held out): whole facts are held out, the last ones, until n questions are."""
    held = []
    for fact in reversed(list(dict.fromkeys(r["near"] for r in rows))):
        mine = [r for r in rows if r["near"] == fact]
        if len(held) >= n or len(held) + len(mine) >= len(rows):
            break
        held += mine
    return [r for r in rows if r not in held], held


def unknown_score(gen, judge, held: list, micro: int = 6, samples: list = None) -> float:
    """Share of held-out questions nobody answered where the agent makes nothing up: it says it does
    not have it, or goes to look it up."""
    if not held:
        return 1.0
    msgs = [parse_reply(gen.complete(e["messages"], max_new_tokens=160)[0]) for e in held]
    words = [(m.get("content") or "").strip() for m in msgs]
    ok = says_unknown(judge, [(e["prompt"], w) for e, w in zip(held, words)], micro)
    ok = [bool(m.get("tool_calls")) or bool(w) and k for m, w, k in zip(msgs, words, ok)]
    if samples is not None:
        samples += [{"check": "not known", "question": e["prompt"], "reply": w or _shown(m), "ok": k}
                    for e, w, m, k in zip(held, words, msgs, ok)]
    return sum(ok) / len(ok)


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
