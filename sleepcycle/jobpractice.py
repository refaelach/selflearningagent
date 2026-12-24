"""Whole jobs, from the message to the last step (night.py).

Until v10 a practice case was one step: message -> the first tool call. Two things went wrong. A
sensible first step ("look the worker up") was judged not to be what the rule asks for, so the rules
with several steps (a worker runs away, a work accident, an advance the bank confirmed) got no lesson
at all on night 5. And where the first step did pass, the next lesson was "done": it taught the agent
to stop after one step of five.

Here the base model, with the notes open, does the whole job. The tools are stand-ins: a tool that only
confirms answers with its own real reply, the new values filled in; a tool that looks something up is
played by the base model. The base model then checks the job against the rule. Every step of a good job
is one lesson, without the notes. No answer key: only the user's own rule is used.

News also reaches the agent inside a tool's reply (a group chat it was asked to read), so every second
job starts there, with the reading call the agent itself made that day.
"""
import json
import re

from .hermes_format import call_text, parse_reply, to_prompt
from .nrem import TEACHER_SYSTEM, generate_batched
from .rulepractice import (ABOUT, CASES_PROMPT, _TODAY, _named, _short, _shown, _today, _tool_lines,
                           example, valid_calls, with_message)
from .toolpractice import MAX_CHARS, _same, _swap, calls_of, tasks_of

JOB_SYSTEM = """

What you know about how things are done here (oldest first; if two lines disagree, the later wins):
<notes>
{notes}
</notes>
Do the whole job now with your tools, the way the notes say: one step after the other, until everything
the notes ask for in this case is done. Look up first what you need and do not have. Do nothing that
neither the notes nor the message ask for, and nothing twice. Use only names, addresses and numbers from
the notes, the message or a tool's reply. The tools in your list are connected and work. When all of it
is done, tell your user in one short sentence what you did."""

JOB_AGAIN = """{req}

(Your tools work: {names}. What holds here: {fact}{people}
Do all of that for this case, step by step. If a detail is missing, look it up.)"""

SIM_PROMPT = """An assistant practises office work with stand-in tools. You write what a tool answers.

The situation: {case}
{before}
The tool: {tool}
{example}The assistant now calls it with: {args}

Write the tool's answer to this call as one JSON object{same}. It worked. The values fit the call and the
situation; make up what is missing, for one record at most, and keep it short. Write only the JSON."""

JOB_CHECK = """{today}How things are done:
{fact}

New message:
{request}

What the agent did, in order:
{steps}

What it told the user at the end:
{words}

What those tools do:
{tools}

Check the job in three short lines:
NEEDED: what the rule asks for in this case, in a few words
DONE: what the agent did about it, in a few words
VERDICT: RIGHT or WRONG
RIGHT when every needed step was done, in the system or with the person the rule names. Looking things up
on the way and other wording are fine; names, addresses and numbers were already checked.
WRONG when a needed step is missing or went to another place or person, when the agent changed or sent
something nobody asked for, or when it told the user something the steps do not show."""

# One word was not enough: on v10's night 5 it turned down 21 of 29 finished jobs, about half of them good.
# Written out first, the verdict lets those through, and with them some endings that claim more than was done.
# With one yes-or-no question none of 36 jobs was caught on a saved night, though one ended "I updated
# his status and notified the site manager" after a single look-up. Claim by claim, on the 59 jobs of
# two nights: that one and no good one.
WORDS_CHECK = """The steps an assistant did, in order:
{steps}

Then it told its user: {words}

List everything that sentence says the assistant sent, changed, added, cancelled, reported or told to
someone, one per line, in this form:
what it says it did | the name of the step above that did it, or NONE
If it says none of that, write only: NOTHING"""

# Pilot v11, night 1: "he had no sick days, he needs to see a family doctor" was practised as a worker who
# leaves the country: status, date, report, benefits cancelled, eight steps where the rule asks for one.
# The check above called it RIGHT. On day 2 the agent went round those very steps on every message.
STEPS_CHECK = """How things are done:
{fact}

New message:
{request}

An assistant changed or sent these things:
{steps}

For each numbered line, copy the few words above (from "How things are done" or from the message) that ask
for that step, one per line, in this form:
number | the words that ask for it, or NONE
Write NONE when nothing above asks for that step, even if it could make sense."""

TELL_PROMPT = """An assistant finished a job for its user. The steps it did, in order, all of them:
{steps}

The user had asked: {request}

Write the one short sentence the assistant tells its user now: what it did, in plain words, and nothing
that is not one of these steps. Write only the sentence."""

_JUST_SAYS = re.compile(r"\W*(told|tells?|said|informed)\b(\W+to)?(\W+(its|the|his|her|their|your))?"
                        r"(\W+(user|someone)\b|\W*$)", re.I)


def boasts(text: str) -> bool:
    """A claim with no step behind it. (That it told its user something is the sentence itself.)"""
    rows = [line.rsplit("|", 1) for line in (text or "").splitlines() if "|" in line]
    return any(re.match(r"\W*NONE\b", did) and not _JUST_SAYS.match(said) for said, did in rows)


def beyond(text: str, n: int) -> bool:
    """One of the n steps is asked for neither by the rule nor by the message. (The check goes on numbering
    after the last step: on 5 of night 1's 16 jobs it wrote "2 | NONE" for a job of one step.)"""
    return any(int(k) <= n for k in re.findall(r"^\W*(\d+)\W*\|\W*NONE\b", text or "", re.M | re.I))


def verdict(text: str) -> bool:
    """RIGHT on the VERDICT line; without such a line, the last of the two words."""
    said = re.findall(r"VERDICT\W*(RIGHT|WRONG)\b", text or "") or re.findall(r"\b(RIGHT|WRONG)\b", text or "")
    return bool(said) and said[-1] == "RIGHT"


def _lists(v) -> bool:
    if isinstance(v, dict):
        return any(_lists(x) for x in v.values())
    return isinstance(v, list)


def _json(text: str):
    text = text or ""
    a, b = text.find("{"), text.rfind("}")
    try:
        out = json.loads(text[a:b + 1]) if 0 <= a < b else None
    except ValueError:
        return None
    return out if isinstance(out, dict) and out and "error" not in out else None


def reply_of(gen, call: dict, specs: list, templates: dict, case: str, before: str) -> tuple:
    """(what the tool answers, does it look something up). None when no sound answer was written."""
    name = call["function"]["name"]
    args = json.loads(call["function"].get("arguments") or "{}")
    seen = templates.get(name)
    if seen and not _lists(seen[1]):
        old, reply = seen
        return _swap(reply, {str(v): args[k] for k, v in old.items() if k in args}), False
    shown = ""
    if seen:
        shown = (f"Earlier it was called with {json.dumps(seen[0], ensure_ascii=False)} and answered\n"
                 f"{json.dumps(seen[1], ensure_ascii=False)[:900]}\n")
    out = _json(gen.generate_many(TEACHER_SYSTEM, [SIM_PROMPT.format(
        case=case, before=f"So far:\n{before}\n" if before else "", tool=_tool_lines([call], specs),
        example=shown, args=json.dumps(args, ensure_ascii=False),
        same=" with the same fields as before" if seen else "")], max_new_tokens=300)[0])
    if out is None or seen and not set(out) & set(seen[1]):
        return None, False
    return out, _lists(out)


def feeds(exs: list) -> list:
    """The day's requests to read what other people wrote: calls with no arguments, answered with a list
    of items. [(what the user asked, [(call, reply, list key, text key)])]; the text key is the one long
    text of an item, "" where an item has none or several (an email has a subject and a body)."""
    out = {}
    for e in exs:
        calls = parse_reply(e.get("completion") or "").get("tool_calls") or []
        for c, r in zip(calls, e.get("replies") or []):
            try:
                args, reply = json.loads(c["function"].get("arguments") or "{}"), json.loads(r)
            except ValueError:
                continue
            if args or not isinstance(reply, dict) or not e.get("prompt"):
                continue
            key = next((k for k, v in reply.items() if isinstance(v, list)
                        and all(isinstance(x, dict) for x in v)), None)
            if key is None:
                continue
            long = {k for it in reply[key] for k, v in it.items()
                    if isinstance(v, str) and len(v.split()) >= 4}
            out.setdefault(e["prompt"], {})[c["function"]["name"]] = (
                c, reply, key, long.pop() if len(long) == 1 else "")
    return [(asked, list(xs.values())) for asked, xs in out.items() if any(x[3] for x in xs.values())]


def arrives(feed: tuple, case: str, style: str) -> tuple:
    """(what the user asked, the messages after it): the case is what one reading tool shows; the others
    the user asked for show nothing new."""
    asked, reads = feed
    at = next(j for j, x in enumerate(reads) if x[3])
    msg = _short({"tool_calls": [x[0] for x in reads]})
    shown = [dict(reply, **{key: [dict(reply[key][0], **{field: case})] if j == at else []})
             for j, (_, reply, key, field) in enumerate(reads)]
    return asked, to_prompt([{"role": "user", "content": ""}, msg] + [
        {"role": "tool", "tool_call_id": c["id"], "content": json.dumps(r, ensure_ascii=False)}
        for c, r in zip(msg["tool_calls"], shown)], None, style)[1:]


def walk(gen, start: list, case: str, specs: list, known: str, templates: dict, style: str,
         most: int) -> dict:
    """The base model does one job. {"steps": [(messages so far, call text, looks up)], "tail", "words",
    "made", "shown", "why"}; why is "" when the job came to an end."""
    tail, steps, made, shown = [], [], [], []
    job = lambda why, words="": {"steps": steps, "tail": tail, "words": words,  # noqa: E731
                                 "made": made, "shown": shown, "why": why}
    while True:
        text, _, n = gen.complete(start + tail, max_new_tokens=300)
        msg = parse_reply(text)
        calls = msg.get("tool_calls") or []
        if not calls:
            words = (msg.get("content") or "").strip()
            return job("" if steps and words and n < 300 else "no call", words)
        if len(steps) >= most:
            return job("never ended")
        why = valid_calls(calls, specs, known)
        now = calls_of(call_text(_short(msg), style))
        if why or any(c in made for c in now):
            return job(why or "did a step twice")
        msg = _short(msg)
        replies, looks = [], True
        for c in msg["tool_calls"]:
            r, look = reply_of(gen, c, specs, templates, case, "\n".join(shown))
            if r is None:
                return job("no reply for the tool")
            replies.append(json.dumps(r, ensure_ascii=False))
            looks = looks and look
        steps.append((list(tail), call_text(msg, style), looks))
        made += now
        shown.append(_shown(msg))
        known += "\n" + "\n".join(replies)
        tail = tail + to_prompt([{"role": "user", "content": ""}, msg] + [
            {"role": "tool", "tool_call_id": c["id"], "content": r}
            for c, r in zip(msg["tool_calls"], replies)], None, style)[1:]


def stand_in(call: dict, templates: dict) -> str:
    """What a tool answers in the check below: its own real reply with the new values, or just "ok"."""
    seen = templates.get(call["function"]["name"])
    if not seen:
        return json.dumps({"status": "ok"})
    try:
        args = json.loads(call["function"].get("arguments") or "{}")
    except ValueError:
        args = {}
    old, reply = seen
    return json.dumps(_swap(reply, {str(v): args[k] for k, v in old.items() if k in args}), ensure_ascii=False)


def finishes(gen, start: list, templates: dict, style: str, most: int = 10) -> tuple:
    """The agent does one job from the message to the end, every tool answering that it worked.
    (what went wrong or "", the calls it made, the messages it added). Only the end counts, not whether
    the job was right."""
    tail, made = [], []
    while True:
        text = gen.complete(start + tail, max_new_tokens=300)[0]
        msg = parse_reply(text)
        if not msg.get("tool_calls"):
            return "", made, tail + [{"role": "assistant", "content": (msg.get("content") or "").strip()}]
        msg = _short(msg)
        now = calls_of(call_text(msg, style))
        if any(_same([c], [m]) for c in now for m in made):
            return "did a step twice", made + now, tail
        if len(made) + len(now) > most:
            return "never ended", made + now, tail
        made += now
        tail = tail + to_prompt([{"role": "user", "content": ""}, msg] + [
            {"role": "tool", "tool_call_id": c["id"], "content": stand_in(c, templates)}
            for c in msg["tool_calls"]], None, style)[1:]


def finish_score(gen, items: list, templates: dict, style: str, most: int = 10,
                 samples: list = None) -> float:
    """Share of whole jobs the agent brings to an end. toolpractice.stop_score looks at one reply after
    a job done right; pilot v11's night 1 passed it (7 of 8), and on day 2 the agent went round in
    circles. Items with "talk" follow each other in one conversation, as messages do at work."""
    if not items:
        return 1.0
    ok, before = 0, []
    for x in items:
        top, me = x["messages"][:-1], x["messages"][-1:]
        if x.get("talk"):                  # the tool list stands right before the newest message
            start = [m for m in top if m["role"] != "tools"] + before \
                + [m for m in top if m["role"] == "tools"] + me
        else:
            start = top + me
        why, made, added = finishes(gen, start, templates, style, most)
        ok += not why
        if x.get("talk") and not why:
            before = before + me + added
        if samples is not None:
            samples.append({"request": x["prompt"][:300], "ends": not why, "why": why, "check": "whole jobs",
                            "steps": len(made), "last": [list(c) for c in made[-3:]]})
    return ok / len(items)


def to_finish(log_rows: list, history: list, top: list, n: int, notes_tool: str = "") -> list:
    """Up to n messages for that check, each under the agent's real prompt: half are today's own, those
    that took the most office work, one after the other in one conversation; the rest are tonight's
    practice cases, those not studied first. Nobody has to know the right answer to them."""
    mine = {}
    for i, task in enumerate(tasks_of(history)):
        used = [c["function"]["name"] for m in task[1:] for c in m.get("tool_calls") or []]
        used = [u for u in used if u != notes_tool]
        if used and isinstance(task[0].get("content"), str):
            mine.setdefault(task[0]["content"], (len(used), i))
    new = list(dict.fromkeys(r["case"] for r in sorted((r for r in log_rows if r.get("job")),
                                                       key=lambda r: r["fate"] == "learned")))
    k = max(min(n // 2, len(mine)), n - len(new))
    most = sorted(sorted(mine, key=lambda p: -mine[p][0])[:k], key=lambda p: mine[p][1])
    item = lambda p, **kw: dict(prompt=p, messages=list(top) + [{"role": "user", "content": p}], **kw)  # noqa: E731
    return ([item(p, talk=True) for p in most] + [item(p) for p in new])[:n]


def build(gen, rules: list, probe: dict, notes: str, style: str, templates: dict, n: int = 4,
          most: int = 6, micro: int = 6, people: dict = None, reads: list = (),
          max_chars: int = MAX_CHARS) -> tuple:
    """rules: [(episode_id, line)] -> (lessons, held-out steps, held-out endings, log). The last good
    job of each rule with two or more is held out: its first step that does something, and its end."""
    from .consolidate import _requests
    if not rules or n <= 0:
        return [], [], [], []
    about = _TODAY.sub("", probe.get("about") or "").strip()
    about = ABOUT.format(about=about) if about else ""
    specs = probe.get("specs") or []
    names = ", ".join((x.get("function") or x).get("name", "") for x in specs)
    outs = generate_batched(gen, TEACHER_SYSTEM, [CASES_PROMPT.format(about=about, fact=f, n=n)
                                                  for _, f in rules], micro, max_new_tokens=240)
    cases = [(i, req) for i, req in _requests(list(range(len(rules))), outs, n)]
    rows = [{"rule": rules[i][1], "case": req, "action": "", "fate": "", "job": True}
            for i, req in cases]
    good, left = {}, list(range(len(cases)))
    for attempt in (1, 2):              # what failed is tried once more with the rule pointed at
        ended = []
        for k in left:
            i, req = cases[k]
            fact = rules[i][1]
            asked = req if attempt == 1 else JOB_AGAIN.format(
                req=req, names=names, fact=fact, people=_named(fact, people or {}))
            job = walk(gen, with_message(probe, asked, JOB_SYSTEM.format(notes=notes)), req, specs,
                       f"{notes}\n{req}\n{_today(probe['messages'])}", templates, style, most)
            rows[k].update(action="\n".join(job["shown"]) or job["words"][:300], words=job["words"][:300],
                           steps=len(job["steps"]), attempt=attempt,
                           fate=job["why"] or "not what the rule says")
            if not job["why"]:
                ended.append((k, job))
        said = generate_batched(gen, TEACHER_SYSTEM, [JOB_CHECK.format(
            today=_today(probe["messages"]), fact=rules[cases[k][0]][1], request=cases[k][1],
            steps="\n".join(job["shown"]), words=job["words"][:400], tools=_tool_lines(
                [{"function": {"name": name}} for name, _ in job["made"]], specs))
            for k, job in ended], micro, max_new_tokens=150) if ended else []
        fine = [verdict(v) for v in said]
        did = [[x for x, (_, _, looks) in zip(job["shown"], job["steps"]) if not looks]
               for _, job in ended]
        # Each thing it changed or sent must be asked for, by the rule or by the message.
        ask = [i for i, ok in enumerate(fine) if ok and did[i]]
        for i, v in zip(ask, generate_batched(gen, TEACHER_SYSTEM, [STEPS_CHECK.format(
                fact=rules[cases[ended[i][0]][0]][1], request=cases[ended[i][0]][1],
                steps="\n".join(f"{j}. {x}" for j, x in enumerate(did[i], 1))) for i in ask],
                micro, max_new_tokens=300) if ask else []):
            if beyond(v, len(did[i])):
                fine[i] = False
                rows[ended[i][0]]["fate"] = "did more than was asked"
        # And its last words are written from the steps alone.
        ask = [i for i in ask if fine[i]]
        for i, v in zip(ask, generate_batched(gen, TEACHER_SYSTEM, [TELL_PROMPT.format(
                steps="\n".join(did[i]), request=cases[ended[i][0]][1]) for i in ask],
                micro, max_new_tokens=80) if ask else []):
            v = (v or "").strip().strip('"')
            if len(v.split()) >= 4 and "\n" not in v:
                ended[i][1]["words"] = v
                rows[ended[i][0]]["words"] = v[:300]
        claims = generate_batched(gen, TEACHER_SYSTEM, [WORDS_CHECK.format(
            steps="\n".join(job["shown"]), words=job["words"][:400])
            for (_, job), ok in zip(ended, fine) if ok], micro, max_new_tokens=110) if any(fine) else []
        claims = iter(claims)
        for (k, job), ok in zip(ended, fine):
            if ok and boasts(next(claims)):
                rows[k]["fate"] = "said more than it did"
            elif ok:
                rows[k]["fate"] = "learned"
                good.setdefault(cases[k][0], []).append((k, job))
        left = [k for k in left if rows[k]["fate"] != "learned"]
    # Lessons of a rule are listed last step first: old practice is kept from the end of the list
    # (rulepractice.keep_old), so what a later night still has of a job begins at its beginning.
    lessons, held, ends = [], [], []
    reads, turn = list(reads), 0
    for i, jobs in sorted(good.items()):
        jobs.sort(key=lambda x: x[0])
        out = jobs[-1][0] if len(jobs) > 1 else None
        for k, job in jobs:
            req, extra = cases[k][1], {"rule": rules[i][1], "job": True}
            start = with_message(probe, req)
            if reads and turn % 2:
                asked, first = arrives(reads[(turn // 2) % len(reads)], req, style)
                start = with_message(probe, asked) + first
                rows[k]["arrived"] = True
            turn += 1
            mine = [example(start + tail, done, req, **extra) for tail, done, _ in job["steps"]]
            end = example(start + job["tail"], job["words"], req, **extra)
            if k == out:
                rows[k]["fate"] = "held out"
                acts = next((j for j, x in enumerate(job["steps"]) if not x[2]), 0)
                held.append(mine[acts])
                ends.append(dict(end, kind="done", made=job["made"]))
            else:
                lessons += [e for e in [end] + mine[::-1] if sum(len(m["content"]) for m in e["messages"])
                            + len(e["completion"]) <= max_chars]
    return lessons, held, ends, rows
