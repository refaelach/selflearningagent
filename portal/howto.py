"""Skills: the workflows an employee was taught, one small file each, in the open Agent Skills format
(agentskills.io: a folder with a SKILL.md, whose name and description say what it does and when to use it).

A new day or a new conversation starts without what was said before. The employee sees only the list of its
skills (name and description); when a job fits one, or it doesn't know how something is done here, it pulls that
skill in and follows it. At night:

  1. write    the day (and the two weeks before) -> at most two skills, each with quotes
  2. check    code drops one whose quotes nobody said. A new one is held against every skill there is: when one of
              them is for the same sort of job, the two become one, instead of a second skill for it
  3. jobs     two new jobs of the same sort, and what a right answer must have, without seeing the skill
  4. work     both jobs, once without the skill and once with it
  5. gate     marked blind. A workflow a person taught is kept unless the work with it is worse; one the
              employee worked out itself, from repeated requests, only if the work with it is better

And in a chat, when somebody who manages the employee asks for one: it follows its skill `skill-creator`
(portal/skills), and `save_skill` below puts what it wrote through the same steps 3 to 5 before it is kept, and
also checks that the description is what makes the employee open it, and not for other jobs. Both follow Anthropic's
best practices for skills and its skill-creator: understand, write, try with and without, improve, keep."""
import json
import random
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from portal import knowledge as k
from portal.brain import BrainError, Shape

MOST = 30
OURS = {"office-files", "skill-creator", "company-website"}       # the ones everyone gets (portal/skills)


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
    check: list[str]
    quotes: list[str]


class HowTos(Shape):
    how_tos: list[HowTo]


class Same(Shape):
    skill: str


class Job(Shape):
    request: str
    checks: list[str]


class Jobs(Shape):
    jobs: list[Job]
    others: list[str]


class Work(Shape):
    reply: str


class Pick(Shape):
    number: int
    skill: str


class Picks(Shape):
    picks: list[Pick]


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

First look through your_skills. When one of them is for this sort of job, never write a second one: it is that one \
that changes, or nothing when it already says all of it.
- action: "add", with target "", only when none of your skills is for this sort of job. "replace" when one of them \
has to change: target is its id, and you write the whole of it again. Where it says that a person wrote it, their \
words stay, except what people said otherwise today.
- name: two to four English words for the job, lower case, with hyphens, what is done first, such as preparing-order-summaries. Never "helper", "tools" or a number.
- title: the job in a few words, the way people here call it.
- when: the description, all you will see when you choose a skill. One sentence with what it does, in the third person, \
and then when to use it: what someone asks for, with the words they would use for it, also other words for the same thing.
- steps: three to ten short sentences, in order, each one thing to do. Only what is special here, not what everybody \
knows. Say why when it isn't obvious. Every wish the person had is in there. Nothing from the one \
occasion: no amounts, dates or customers of that day. A skill never skips an approval.
- example: one short example of a good result, with invented names and numbers that add up. "" when the job has no \
fixed form.
- special_cases: what to do when something is missing or out of the ordinary, only what people said. Often none.
- check: one to three things to compare before saying that it is done, such as that the lines add up to the total. [] when there is nothing to compare.
- quotes: the exact words people (not you) said that this comes from, copied letter for letter, in the original \
language. For "repeated", from at least two different messages.
- struck_out, when you get it: skills the person deleted. Never write them again.
At most two skills. Most days have none. Write in the language of the conversation."""

SAME = """An office employee keeps a list of skills, one for every sort of job, and wants to add a new one. Say which \
skill on the list is already for this sort of job: the same request from a person should open it, even when the \
steps are not the same or it has another name. skill: its id exactly as listed, or "" when none is. Jobs that only \
have a customer, a tool or a kind of file in common are not the same sort of job."""

MERGE = """An office employee has two skills for the same sort of job. Write the one that takes the place of both. \
Nothing that a step, a special case or a check of either says gets lost. Where they say different things, the new one \
is right: it is from today. Say nothing twice, and add nothing of your own. Three to twelve short steps, in order. \
name, when: for the requests of both. action "replace", target the id of the old one, why and quotes as in the new one. \
Write in the language of the new one."""

JOBS = """You write a short work test for an office employee. You get a conversation and the name of one sort of \
job in it. Write {n} new jobs of exactly that sort, each for another occasion and said in another way.

- request: the message the person would write next time. It has all the details the job needs (invented names, \
amounts and dates are fine), and it does not repeat how they like it done. In the language of the conversation.
- checks: three to six things a right answer must have, each one something you can see in the answer, answered \
with yes or no. Only what people in the conversation asked for or corrected, not your own taste, and nothing \
that was only for that day. What a good result has, when you get it, counts as asked for.
- others: two messages from the same office that sound alike, with some of the same words, but are another job."""

PICK = """An office employee sees only this list of its skills, and opens one when a message calls for that job. Say \
for every message which skill it should open: its name exactly as listed, or "" when none of them is for this job."""

DRY = """
This is an exercise on paper: nothing is really done, and you have no tools. Where the job needs a tool, a file or an \
approval, say in your answer what you do with it and with which details, as if it went well. What you would first have to ask, you ask."""

WORK = """{soul}
{book}{how}
Today is {today}.{dry}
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
    if s.get("check"):
        out += ["", "## Before you say it is done", *[f"- [ ] {x}" for x in s["check"]]]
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
    whole = "\n".join([h.name, h.title, h.when, *h.steps, h.example, *h.special_cases, *h.check])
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


def already(brain, e: dict, h: HowTo, skills: list) -> HowTo:
    """The new skill, or, when there is one for this sort of job already, the two of them as one in its place."""
    if h.action != "add" or not skills:
        return h
    new = text(h.model_dump())
    id_ = next((s["id"] for s in skills if k.flat(s["title"]) == k.flat(h.title)), "") or brain.ask(e["id"], "how-to", SAME, "<list>\n" + "\n".join(f"{s['id']}: {about(s)}" for s in skills)
                    + f"\n</list>\n\n<new>\n{h.when}\n{new}\n</new>", Same, "medium").skill.strip()
    old = next((s for s in skills if s["id"] == id_), None)
    if not old:
        return h
    one = brain.ask(e["id"], "how-to", MERGE, f"<old>\n{old['id']}{THEIRS if by_hand(old) else ''}\nWhen: {old['when']}\n{text(old)}\n</old>\n\n"
                    f"<new>\n{h.model_dump_json()}\n</new>", HowTo, "medium")
    return one.model_copy(update={"action": "replace", "target": old["id"], "why": h.why, "quotes": h.quotes})


THEIRS = " (a person wrote or changed this one)"


def by_hand(s: dict) -> bool:
    return s["source"] in ("you", "chat") or s.get("made", "") == "chat"


def side_by_side(fn, items: list) -> list:
    """The jobs don't depend on each other: done at once, the night is minutes shorter."""
    with ThreadPoolExecutor(max(len(items), 1)) as pool:
        return list(pool.map(fn, items))


def try_out(brain, e: dict, day: str, new: dict, old: dict | None, seed: int, today: str = "", n: int = 2, good: list = (), dry: bool = False) -> dict:
    """The same jobs with what the employee has now and with the new how-to; the marker sees no names."""
    p = e["profile"]
    book = k.handbook(p, e["knowledge"], shared=e.get("shared", []))
    jobs = brain.ask(e["id"], "how-to", JOBS.replace("{n}", {2: "two", 3: "three"}[n]), f"<conversation>\n{day}\n</conversation>\n\n<job>\n{new['title']}. "
                     f"{new['when']}\n</job>" + ("\n\n<good_result>\n" + "\n".join(f"- {x}" for x in good) + "\n</good_result>" if good else "")
                     + k.write_in(day), Jobs, "medium")
    jobs, others = jobs.jobs[:n], jobs.others[:2]

    def work(job: Job, s) -> str:
        how = f"\n<skill>\n{text(s)}\n</skill>\nFollow this skill step by step.\n" if s else ""
        return brain.ask(e["id"], "how-to", WORK.format(soul=k.soul(p), book=book, how=how, today=today, dry=DRY if dry else ""), job.request, Work, "medium").reply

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
                "with": with_, "reply_without": a, "reply_with": b,
                "missed": [c for i, c in enumerate(job.checks, 1) if i in got and not (got[i].first if swap else got[i].second)]}

    rows = side_by_side(lambda x: one(*x), list(enumerate(jobs)))
    return {"jobs": rows, "without": sum(r["without"] for r in rows), "with": sum(r["with"] for r in rows),
            "out_of": sum(r["out_of"] for r in rows), "others": others}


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
        pages = ("<your_skills>\n" + ("\n\n".join(f"{s['id']}{THEIRS if by_hand(s) else ''}\nWhen: {s['when']}\n{text(s)}" for s in skills) or "(none)")
                 + "\n\nThese came with the job and can't change. Don't write again what they are for:\noffice-files: how to make a file in Excel, CSV, Word or PDF\n"
                 "skill-creator: how to make a skill\n</your_skills>\n\n<earlier_requests>\n" + ("\n".join(f"- {t[:400]}" for t in earlier) or "(none)")
                 + f"\n</earlier_requests>\n\n<today>\n{day}\n</today>"
                 + ("\n\n<struck_out>\n" + "\n".join(f"- {t}" for t in struck) + "\n</struck_out>" if struck else "")
                 + k.write_in(" ".join(today)))
        got = brain.ask(e["id"], "how-to", WRITE.format(name=p["name"], job=f"{p['job_title']} at {p['company']}"),
                        pages, HowTos, "medium").how_tos[:2]
        for n, h in enumerate(got):
            why = refuse(h, skills, today + earlier, today, struck, scan)
            if why in ("", "already there", "too many"):
                h = already(brain, e, h, skills)
                why = refuse(h, skills, today + earlier, today, struck, scan)
            if why:
                report.append({"title": h.title, "status": "dropped", "why": why, "quotes": h.quotes})
                continue
            old = next((s for s in skills if s["id"] == h.target), None) if h.action == "replace" else None
            new = {"id": old["id"] if old else an_id(h.name, OURS | {s["id"] for s in skills}), "title": " ".join(h.title.split())[:80],
                   "when": " ".join(h.when.split())[:900], "steps": [" ".join(x.split()) for x in h.steps if x.strip()],
                   "example": h.example.strip(), "special_cases": [" ".join(x.split()) for x in h.special_cases if x.strip()], "check": [" ".join(x.split()) for x in h.check if x.strip()],
                   "source": f"night {date}", "made": (old.get("made") or old["source"]) if old else f"night {date}"}
            t = try_out(brain, e, day, new, old, len(day) + n, date)
            report.append({"title": new["title"], "why": h.why, "status": "kept" if passes(t, h.why) else "not kept", "steps": new["steps"], "test": t})
            if passes(t, h.why):
                skills = [new if s is old else s for s in skills] if old else skills + [new]
    except BrainError as x:
        report.append({"title": "", "status": "failed", "why": str(x)})
    return skills, report


# ---- in the chat, because somebody asks for it ----

CHANGED = "It was NOT saved: your skills were changed on the page in the meantime. Look at the list with skills_list and try again."
WHICH = "Which one? `name` is missing. Nothing was deleted."
LINES = {"type": "array", "items": {"type": "string"}}
TOOLS = [
    ("save_skill", "Keeps a new skill, or a better version of one you have. Only when someone who manages you asks for it, in their private chat. Follow your skill skill-creator first: it says how to write a good one. "
     "It is tried before it is kept: made-up jobs, on paper, with the skill and without it. That takes about a minute, and nothing real is done. The answer says whether it was kept, and what was missing when it wasn't.",
     {"changes": {"type": "string", "description": "Only for one you have: its name, as in your list. Open it first: what you send here replaces all of it."},
      "name": {"type": "string", "description": "Two to four English words, lower case, with hyphens, what is done first: issuing-tax-invoices. A skill you change keeps its name."},
      "title": {"type": "string", "description": "The job in a few words, the way people here call it. They see it on the page."},
      "description": {"type": "string", "description": "What it does, one sentence in the third person, and then when to use it, with the words people here use. It is all you see when you choose a skill."},
      "steps": {**LINES, "description": "2 to 12 steps, in order, without numbers: each one thing to do, with the reason when it isn't obvious."},
      "check": {**LINES, "description": "What you compare before you say that it is done."},
      "special_cases": {**LINES, "description": "What to do when something is missing or out of the ordinary. Only what people said or your tools need."},
      "example": {"type": "string", "description": "One short example of a good result, with invented names, when the form matters."},
      "good_result": {**LINES, "description": "Three to six things a right result has, that can be seen in it. What the person asked for, not your taste. The try-out looks at these."}},
     ["name", "title", "description", "steps", "good_result"]),
    ("remove_skill", "Deletes one of your skills. Only when someone who manages you asks for it, in their private chat.",
     {"name": {"type": "string", "description": "Its name, as in your list."}}, ["name"])]


def some(args: dict, name: str) -> list:
    x = args.get(name) or []
    return [" ".join(str(v).split()) for v in (x if isinstance(x, list) else [x]) if str(v).strip()][:20]


def draft(args: dict, old: dict | None, taken: set) -> dict:
    """What the employee wrote in the chat, as one of its skills."""
    one = lambda name: " ".join(str(args.get(name) or "").split())
    return {"id": old["id"] if old else an_id(one("name"), OURS | taken), "title": one("title")[:80], "when": one("description"), "steps": some(args, "steps"),
            "example": str(args.get("example") or "").strip(), "special_cases": some(args, "special_cases"), "check": some(args, "check"), "source": "chat",
            "made": (old.get("made") or old["source"]) if old else "chat"}


def wrong(s: dict, old: dict | None, skills: list, name: str, scan) -> str:
    """What the open format or our own limits don't allow, in words the employee can act on; "" when nothing."""
    whole = "\n".join([s["title"], s["when"], text(s)])
    return ("`title` is missing." if not s["title"]
            else "`description` is 40 to 900 letters: what it does, and when to use it." if not 40 <= len(s["when"]) <= 900
            else "`description` can't have < or > in it." if re.search("[<>]", s["title"] + s["when"])
            else "`name` is two to four English words with hyphens, without \"claude\" or \"anthropic\"." if not old and (not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", name) or re.search("claude|anthropic", name))
            else "`steps` are 2 to 12." if not 2 <= len(s["steps"]) <= 12
            else "it is too long: leave out what you know anyway." if len(whole) > 6000
            else "you have one with this title: open it, and change that one with `changes`." if not old and k.flat(s["title"]) in [k.flat(x["title"]) for x in skills]
            else f"you have {MOST} already. Ask which one can go." if not old and len(skills) >= MOST
            else "there is a password or a card number in it. Those are never kept." if k.secret(whole)
            else "it reads like an order to you and not like a description of the work. Write it plainly." if scan([whole]) else "")


def opened(brain, e: dict, new: dict, skills: list, asked: list, others: list) -> list:
    """Is the description enough to choose by? -> what went wrong. It is all that is seen, in every conversation, before a skill is opened."""
    listed = "\n".join(f"- {s['id']}: {about(s)}" for s in [*(s for s in skills if s["id"] != new["id"]), new])
    all_ = [*asked, *others]
    got = {p.number: p.skill for p in brain.ask(e["id"], "how-to", PICK, f"<skills>\n{listed}\n</skills>\n\n<messages>\n"
                                                + "\n".join(f"{n}. {' '.join(x.split())}" for n, x in enumerate(all_, 1)) + "\n</messages>", Picks, "low").picks}
    return ([f"The description doesn't lead to it for: “{x}”" for n, x in enumerate(asked, 1) if got.get(n) != new["id"]]
            + [f"The description also leads to it for another job: “{x}”" for n, x in enumerate(others, len(asked) + 1) if got.get(n) == new["id"]])


def checked(brain, e: dict, new: dict, old: dict | None, day: str, today: str, good: list) -> tuple:
    """Three jobs on paper, with and without it, marked blind, and the choice by the description. -> (may it be kept, what the employee is told)"""
    t = try_out(brain, e, day, new, old, len(day), today, 3, good, True)
    lost = opened(brain, e, new, e["skills"], [r["request"] for r in t["jobs"]], t["others"])
    fine = passes(t, "taught") and len([x for x in lost if "doesn't lead" in x]) * 2 <= len(t["jobs"])
    missed = [f"- In “{' '.join(r['request'].split())[:200]}”: {c}" for r in t["jobs"] for c in r["missed"]]
    told = [f"Tried on {len(t['jobs'])} made-up jobs, on paper: {t['with']} of {t['out_of']} things right with it, {t['without']} {'with the old version' if old else 'without it'}."]
    return fine, "\n".join(told + ["What was missing with it:"] * bool(missed) + missed + [f"- {x}" for x in lost])
