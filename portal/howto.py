"""Skills: the workflows an employee was taught, one small file each, in the open Agent Skills format
(agentskills.io: a folder with a SKILL.md, whose name and description say what it does and when to use it).

A new day or a new conversation starts without what was said before. The employee sees only the list of its
skills (name and description); when a job fits one, or it doesn't know how something is done here, it pulls that
skill in and follows it. At night:

  1. write    the day (and the two weeks before) -> at most two skills, each with quotes
  2. check    code drops one whose quotes nobody said
  3. jobs     two new jobs of the same sort, and what a right answer must have, without seeing the skill
  4. work     both jobs, once without the skill and once with it
  5. gate     marked blind. A workflow a person taught is kept unless the work with it is worse; one the
              employee worked out itself, from repeated requests, only if the work with it is better"""
import json
import random
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from portal import knowledge as k
from portal.brain import BrainError, Shape

MOST = 30


class HowTo(Shape):
    action: Literal["add", "replace"]
    target: str
    why: Literal["taught", "repeated"]
    name: str
    title: str
    when: str
    steps: list[str]
    example: str
    special_cases: list[str]
    quotes: list[str]


class HowTos(Shape):
    how_tos: list[HowTo]


class Job(Shape):
    request: str
    checks: list[str]


class Jobs(Shape):
    jobs: list[Job]


class Work(Shape):
    reply: str


class Check(Shape):
    number: int
    first: bool
    second: bool


class Checks(Shape):
    checks: list[Check]


WRITE = """You are {name}, {job}. The working day is over. Tomorrow you start without today's conversation: all \
you will see is a list of your skills, and you open one when a job calls for it. Turn every workflow you were \
taught today into a skill, so that next time the job is right the first time.

A workflow is how a sort of job that will come back is done here: what to check or ask, in what order, with whom, \
how the result must look. Write a skill only for one that came up in today's conversation, and only when
- "taught": a person explained how this sort of job is done, or corrected the way you did it; or
- "repeated": people asked for the same sort of job on at least two occasions, today and earlier.
Not for a single fact, rule or preference (that goes in the handbook), not for a job someone asked for once without \
saying how, not for anything private about a person, and not for anything that was only for today. A step that someone else has to do (send, pay, sign) \
stays in: say who does it and what you prepare for them.

- action: "add", with target "". "replace" when one of your skills has to change: target is its id, and you \
write the whole of it again.
- name: two to four English words for the job, lower case, with hyphens, such as weekly-order-summary.
- title: the job in a few words, the way people here call it.
- when: when to use it, one or two sentences: what someone asks for, with the words they would use for it.
- steps: three to ten short sentences, in order. Every wish the person had is in there. Nothing from the one \
occasion: no amounts, dates or customers of that day.
- example: one short example of a good result, with invented names and numbers that add up. "" when the job has no \
fixed form.
- special_cases: what to do when something is missing or out of the ordinary, only what people said. Often none.
- quotes: the exact words people (not you) said that this comes from, copied letter for letter, in the original \
language. For "repeated", from at least two different messages.
- struck_out, when you get it: skills the person deleted. Never write them again.
At most two skills. Most days have none. Write in the language of the conversation."""

JOBS = """You write a short work test for an office employee. You get a conversation and the name of one sort of \
job in it. Write two new jobs of exactly that sort, each for another occasion.

- request: the message the person would write next time. It has all the details the job needs (invented names, \
amounts and dates are fine), and it does not repeat how they like it done. In the language of the conversation.
- checks: three to six things a right answer must have, each one something you can see in the answer, answered \
with yes or no. Only what people in the conversation asked for or corrected, not your own taste, and nothing \
that was only for that day."""

WORK = """{soul}
{book}{how}
Today is {today}.
Answer the message as you would in the chat. reply: your whole answer."""

MARK = """You check two answers to the same message against a list. For every item on the list, say for the \
first and for the second answer whether it is true. Judge only what is written there. If an item is only partly \
true, it is not true."""


def about(s: dict) -> str:
    """The description: all the employee sees of a skill before it opens it. What it does, and when to use it."""
    return " ".join(f"{s['title'].rstrip('.')}. {s['when']}".split())[:1024]


def text(s: dict) -> str:
    """The body of SKILL.md."""
    out = [f"# {s['title']}", "", "## Steps", *[f"{n}. {x}" for n, x in enumerate(s["steps"], 1)]]
    if s.get("example"):
        out += ["", "## Example of a good result", s["example"]]
    if s.get("special_cases"):
        out += ["", "## Special cases", *[f"- {x}" for x in s["special_cases"]]]
    return "\n".join(out)


MARKED = "portal-source:"       # in the files we wrote, so that only those are ever cleaned up


def file(s: dict) -> str:
    """SKILL.md. The name is the name of its folder, as the format asks."""
    return (f"---\nname: {s['id']}\ndescription: {json.dumps(about(s), ensure_ascii=False)}\nmetadata:\n"
            f"  {MARKED} {json.dumps(s['source'], ensure_ascii=False)}\n---\n\n{text(s)}\n")


def an_id(name: str, taken: set) -> str:
    """Up to 64 small letters, digits and single hyphens, and not in use."""
    base = "-".join(re.findall(r"[a-z0-9]+", name.lower()))[:50].strip("-") or "skill-" + secrets.token_hex(3)
    n = 1
    while (new := base if n == 1 else f"{base}-{n}") in taken:
        n += 1
    return new


def refuse(h: HowTo, skills: list, told: list, today: list, struck: list, scan) -> str:
    """Why this how-to is not even tried; "" when it is."""
    from_ = {n for q in h.quotes for n, t in enumerate(told) if k.said(q, [t])}
    whole = "\n".join([h.name, h.title, h.when, *h.steps, h.example, *h.special_cases])
    return ("nobody said this" if not from_        # one quote copied badly is no reason to drop the rest
            else "not from today" if not any(k.said(q, today) for q in h.quotes)
            else "asked for only once" if h.why == "repeated" and len(from_) < 2
            else "the skill it changes does not exist" if h.action == "replace" and h.target not in {s["id"] for s in skills}
            else "empty" if not h.title.strip() or not 2 <= len([x for x in h.steps if x.strip()]) <= 12
            else "too long" if len(whole) > 6000
            else "the person deleted this" if k.flat(h.title) in map(k.flat, struck)
            else "already there" if h.action == "add" and k.flat(h.title) in [k.flat(s["title"]) for s in skills]
            else "too many" if h.action == "add" and len(skills) >= MOST
            else "a password or card number" if k.secret(whole)
            else "not a plain description of the work" if scan([whole]) else "")


def side_by_side(fn, items: list) -> list:
    """The jobs don't depend on each other: done at once, the night is minutes shorter."""
    with ThreadPoolExecutor(max(len(items), 1)) as pool:
        return list(pool.map(fn, items))


def try_out(brain, e: dict, day: str, new: dict, old: dict | None, seed: int, today: str = "") -> dict:
    """The same jobs with what the employee has now and with the new how-to; the marker sees no names."""
    p = e["profile"]
    book = k.handbook(p, e["knowledge"], shared=e.get("shared", []))
    jobs = brain.ask(e["id"], "how-to", JOBS, f"<conversation>\n{day}\n</conversation>\n\n<job>\n{new['title']}. "
                     f"{new['when']}\n</job>" + k.write_in(day), Jobs, "medium").jobs[:2]

    def work(job: Job, s) -> str:
        how = f"\n<skill>\n{text(s)}\n</skill>\nFollow this skill step by step.\n" if s else ""
        return brain.ask(e["id"], "how-to", WORK.format(soul=k.soul(p), book=book, how=how, today=today), job.request, Work, "medium").reply

    def one(n: int, job: Job) -> dict:
        a, b = side_by_side(lambda s: work(job, s), [old, new])
        swap = random.Random(seed + n).random() < 0.5
        first, second = (b, a) if swap else (a, b)
        listed = "\n".join(f"{i}. {c}" for i, c in enumerate(job.checks, 1))
        got = {c.number: c for c in brain.ask(
            e["id"], "how-to", MARK, f"<message>\n{job.request}\n</message>\n\n<first>\n{first}\n</first>\n\n<second>\n"
            f"{second}\n</second>\n\n<list>\n{listed}\n</list>", Checks, "low").checks}
        marks = [(got[i].first, got[i].second) for i in range(1, len(job.checks) + 1) if i in got]
        without, with_ = [sum(m[side] for m in marks) for side in ((1, 0) if swap else (0, 1))]
        return {"request": job.request, "checks": job.checks, "out_of": len(marks), "without": without,
                "with": with_, "reply_without": a, "reply_with": b}

    rows = side_by_side(lambda x: one(*x), list(enumerate(jobs)))
    return {"jobs": rows, "without": sum(r["without"] for r in rows), "with": sum(r["with"] for r in rows),
            "out_of": sum(r["out_of"] for r in rows)}


def passes(t: dict, why: str) -> bool:
    if why == "taught":                   # a person said that this is how it is done
        return t["with"] >= max(t["without"], 1)
    return t["with"] > t["without"] and all(r["with"] >= r["without"] for r in t["jobs"])


def learn(brain, e: dict, day: str, today: list, earlier: list, date: str, scan=lambda texts: []) -> tuple:
    """today, earlier: what people said. day: today's whole conversation as text. -> (the new list of
    how-tos, a report). A failure here is no reason to lose the night: the list stays as it was."""
    p, skills, report = e["profile"], [dict(s) for s in e.get("skills", [])], []
    struck = p.get("struck_howtos", [])
    try:
        pages = ("<your_skills>\n" + ("\n\n".join(f"{s['id']}\nWhen: {s['when']}\n{text(s)}" for s in skills) or "(none)")
                 + "\n</your_skills>\n\n<earlier_requests>\n" + ("\n".join(f"- {t[:400]}" for t in earlier) or "(none)")
                 + f"\n</earlier_requests>\n\n<today>\n{day}\n</today>"
                 + ("\n\n<struck_out>\n" + "\n".join(f"- {t}" for t in struck) + "\n</struck_out>" if struck else "")
                 + k.write_in(" ".join(today)))
        got = brain.ask(e["id"], "how-to", WRITE.format(name=p["name"], job=f"{p['job_title']} at {p['company']}"),
                        pages, HowTos, "medium").how_tos[:2]
        for n, h in enumerate(got):
            why = refuse(h, skills, today + earlier, today, struck, scan)
            if why:
                report.append({"title": h.title, "status": "dropped", "why": why, "quotes": h.quotes})
                continue
            old = next((s for s in skills if s["id"] == h.target), None) if h.action == "replace" else None
            new = {"id": old["id"] if old else an_id(h.name, {"office-files", *(s["id"] for s in skills)}), "title": " ".join(h.title.split())[:80],
                   "when": " ".join(h.when.split())[:900], "steps": [" ".join(x.split()) for x in h.steps if x.strip()],
                   "example": h.example.strip(), "special_cases": [" ".join(x.split()) for x in h.special_cases if x.strip()],
                   "source": f"night {date}"}
            t = try_out(brain, e, day, new, old, len(day) + n, date)
            report.append({"title": new["title"], "why": h.why, "status": "kept" if passes(t, h.why) else "not kept", "steps": new["steps"], "test": t})
            if passes(t, h.why):
                skills = [new if s is old else s for s in skills] if old else skills + [new]
    except BrainError as x:
        report.append({"title": "", "status": "failed", "why": str(x)})
    return skills, report
