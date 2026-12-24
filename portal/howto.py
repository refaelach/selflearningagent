"""How-tos: the ways an employee does a whole job here, written at night from what it was taught or did more
than once. Hermes calls these skills: one small file each, opened when the job comes up.

  1. write    the day (and the two weeks before) -> at most two how-tos, each with quotes
  2. check    code drops one whose quotes nobody said
  3. jobs     two new jobs of the same sort, and what a right answer must have, without seeing the how-to
  4. work     both jobs, once without the how-to and once with it
  5. gate     marked blind; kept only if the work with it is better, and no job is worse

An employee that already does the job right gets no how-to for it."""
import random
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
    title: str
    when: str
    steps: list[str]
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


WRITE = """You are {name}, {job}. The working day is over. Write down how a job is done here, so that the next \
time it comes up it is right the first time.

A how-to is for a job that will come back and ends in something you hand over: a message, a table, a summary, \
a plan, a check. Write one only for a job in today's conversation, and only when
- "taught": a person explained how they want this sort of job done, or corrected the way you did it; or
- "repeated": people asked for the same sort of job on at least two occasions, today and earlier.
Not for a single fact or rule, not for a job someone asked for once without saying how, not for anything that \
was only for today, and not for work you can't do yourself, such as sending or paying.

- action: "add", with target "". "replace" when one of your how-tos has to change: target is its id, and you \
write the whole of it again.
- title: the job in a few words. when: one short sentence, what someone asks for when this is the way to do it.
- steps: three to eight short sentences, in order: what to check or ask first, how the result must look, what \
must never be in it. Every wish the person had is in there. Nothing from the one occasion: no amounts, dates or \
customers of that day.
- quotes: the exact words people (not you) said that this comes from, copied letter for letter, in the original \
language. For "repeated", from at least two different messages.
- struck_out, when you get it: how-tos the person deleted. Never write them again.
At most two how-tos. Most days have none. Write in the language of the conversation."""

JOBS = """You write a short work test for an office employee. You get a conversation and the name of one sort of \
job in it. Write two new jobs of exactly that sort, each for another occasion.

- request: the message the person would write next time. It has all the details the job needs (invented names, \
amounts and dates are fine), and it does not repeat how they like it done. In the language of the conversation.
- checks: three to six things a right answer must have, each one something you can see in the answer, answered \
with yes or no. Only what people in the conversation asked for or corrected, not your own taste, and nothing \
that was only for that day."""

WORK = """{soul}
{book}{how}
Answer the message as you would in the chat. reply: your whole answer."""

MARK = """You check two answers to the same message against a list. For every item on the list, say for the \
first and for the second answer whether it is true. Judge only what is written there. If an item is only partly \
true, it is not true."""


def text(s: dict) -> str:
    return f"{s['title']}\nWhen: {s['when']}\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(s["steps"], 1))


def file(s: dict) -> str:
    """SKILL.md, the way Hermes reads it."""
    one = lambda x: '"' + " ".join(x.split()).replace("\\", " ").replace('"', "'") + '"'
    return (f"---\nname: {s['id']}\ndescription: {one(s['title'] + '. ' + s['when'])}\n---\n\n# {s['title']}\n\n"
            + "\n".join(f"{n}. {x}" for n, x in enumerate(s["steps"], 1)) + "\n")


def index(skills: list) -> list:
    """The part of the handbook that says which how-tos there are."""
    return ["", "## How you do some jobs",
            "The way these are done here is written down. Before you do one of them, open it with skill_view and "
            "follow it step by step. Don't mention it to anyone.",
            *[f"- {s['id']}: {s['title']}. {s['when']}" for s in skills]] if skills else []


def refuse(h: HowTo, skills: list, told: list, today: list, struck: list, scan) -> str:
    """Why this how-to is not even tried; "" when it is."""
    from_ = {n for q in h.quotes for n, t in enumerate(told) if k.said(q, [t])}
    whole = "\n".join([h.title, h.when, *h.steps])
    return ("nobody said this" if not from_        # one quote copied badly is no reason to drop the rest
            else "not from today" if not any(k.said(q, today) for q in h.quotes)
            else "asked for only once" if h.why == "repeated" and len(from_) < 2
            else "the how-to it changes does not exist" if h.action == "replace" and h.target not in {s["id"] for s in skills}
            else "empty" if not h.title.strip() or not 2 <= len([x for x in h.steps if x.strip()]) <= 12
            else "too long" if len(whole) > 3000
            else "the person deleted this" if k.flat(h.title) in map(k.flat, struck)
            else "already there" if h.action == "add" and k.flat(h.title) in [k.flat(s["title"]) for s in skills]
            else "too many" if h.action == "add" and len(skills) >= MOST
            else "a password or card number" if k.secret(whole)
            else "not a plain description of the work" if scan([whole]) else "")


def side_by_side(fn, items: list) -> list:
    """The jobs don't depend on each other: done at once, the night is minutes shorter."""
    with ThreadPoolExecutor(max(len(items), 1)) as pool:
        return list(pool.map(fn, items))


def try_out(brain, e: dict, day: str, new: dict, old: dict | None, seed: int) -> dict:
    """The same jobs with what the employee has now and with the new how-to; the marker sees no names."""
    p = e["profile"]
    book = k.handbook(p, e["knowledge"], shared=e.get("shared", []))
    jobs = brain.ask(e["id"], "how-to", JOBS, f"<conversation>\n{day}\n</conversation>\n\n<job>\n{new['title']}. "
                     f"{new['when']}\n</job>" + k.write_in(day), Jobs, "medium").jobs[:2]

    def work(job: Job, s) -> str:
        how = f"\n## How you do this job\n{text(s)}\n" if s else ""
        return brain.ask(e["id"], "how-to", WORK.format(soul=k.soul(p), book=book, how=how), job.request, Work, "medium").reply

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


def better(t: dict) -> bool:
    return t["with"] > t["without"] and all(r["with"] >= r["without"] for r in t["jobs"])


def learn(brain, e: dict, day: str, today: list, earlier: list, date: str, scan=lambda texts: []) -> tuple:
    """today, earlier: what people said. day: today's whole conversation as text. -> (the new list of
    how-tos, a report). A failure here is no reason to lose the night: the list stays as it was."""
    p, skills, report = e["profile"], [dict(s) for s in e.get("skills", [])], []
    struck = p.get("struck_howtos", [])
    try:
        pages = ("<your_how_tos>\n" + ("\n\n".join(f"{s['id']}: {text(s)}" for s in skills) or "(none)")
                 + "\n</your_how_tos>\n\n<earlier_requests>\n" + ("\n".join(f"- {t[:400]}" for t in earlier) or "(none)")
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
            new = {"id": old["id"] if old else "how-" + secrets.token_hex(3), "title": " ".join(h.title.split())[:80],
                   "when": " ".join(h.when.split())[:200], "steps": [" ".join(x.split()) for x in h.steps if x.strip()],
                   "source": f"night {date}"}
            t = try_out(brain, e, day, new, old, len(day) + n)
            report.append({"title": new["title"], "status": "kept" if better(t) else "not kept", "steps": new["steps"], "test": t})
            if better(t):
                skills = [new if s is old else s for s in skills] if old else skills + [new]
    except BrainError as x:
        report.append({"title": "", "status": "failed", "why": str(x)})
    return skills, report
