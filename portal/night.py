"""The night. A hosted model's weights can't be trained by us, so the employee learns in what it knows:
it goes over the day, writes down what changed, and is tested before anything is kept.

  1. review   the day's conversation and the notebook -> proposed changes, each with a quote
  2. check    code drops every change whose quote nobody said
  3. quiz     questions written from the day, without seeing the changes
  4. answers  the same questions, once with yesterday's handbook and once with the new one
  5. gate     kept only if the new handbook does at least as well (one slip on old things is allowed);
              one second try with the mistakes shown; otherwise yesterday's handbook stays
  6. morning  the employee says in the chat what it now knows, so a mistake can be corrected there

No answer key from outside: the quiz comes from the day itself."""
import random
from typing import Literal

from portal import knowledge as k
from portal.brain import BrainError, Shape

KIND = Literal["fact", "rule", "preference", "open"]


class Change(Shape):
    action: Literal["add", "replace", "remove"]
    target: str
    kind: KIND
    text: str
    quote: str


class Note(Shape):
    number: int
    where: Literal["in the handbook", "outdated", "keep"]


class Review(Shape):
    changes: list[Change]
    notes: list[Note]
    summary: str


class Question(Shape):
    about: Literal["today", "before", "unknown"]
    question: str
    answer: str


class Quiz(Shape):
    questions: list[Question]


class Answers(Shape):
    answers: list[str]


class Mark(Shape):
    number: int
    first_right: bool
    second_right: bool


class Marks(Shape):
    marks: list[Mark]


class Morning(Shape):
    message: str


REVIEW = """You are {name}, {job}. The working day is over. Go over it and update your handbook, so that \
tomorrow you work better.

Write down what will still matter in a week or later: facts about the business and its people, how things \
must be done, how people like things, and jobs that are still open. If something was said once for today only, \
leave it out. If you were corrected, write the rule that would have prevented the mistake.

- add: something new (target is "").
- replace: something in the handbook changed or can be said more exactly. target is its id. Write the whole \
new line.
- remove: something is no longer true, or an open job is done. target is its id; text is "".
- One short sentence per line, understandable by itself, with names instead of "she" or "they". Full numbers, \
dates and addresses, exactly as given. Never guess one.
- quote: the exact words a person (not you) said today, or the notebook line, that this comes from. Copied \
letter for letter, in the original language.
- When two things said today disagree, the later one counts.
- struck_out, when you get it: lines you had noted today and the person corrected or deleted afterwards. That \
is newer than the conversation. Never write them down again, in any wording.
- Never write down passwords, card numbers or anything about someone's health.
- notes: for every line of your notebook, by number: "in the handbook" if the handbook will now hold it, \
"outdated" if it is no longer true, otherwise "keep".
- summary: what you learned today, to the person you work for, one or two short sentences, no lists.
Few good lines are better than many. An ordinary day may have none. Write in the language of the conversation."""

QUIZ = """You write a short test for an office employee, to see whether they remember what they should. You \
get the handbook as it was this morning and today's conversation.

- about "today": up to 8 questions on things people told the employee today that will still matter in a week. \
If something changed, ask for it; the answer is the new version. If nothing like that was said, write none.
- about "before": up to 5 questions on handbook lines that today's conversation does not touch.
- about "unknown": 2 questions a colleague could plausibly ask, whose answer is in neither. The answer is \
"I don't know".
Never ask about a struck_out line: the person corrected or deleted it.
Ask the way a busy colleague would, without giving the answer away and without mentioning the handbook or \
today. answer: the shortest full answer."""

ANSWER = """You are {name}, {job}. Answer each question from your handbook only, in one short sentence, in the \
question's language, in the same order. If the handbook doesn't say, answer that you don't know."""

GRADE = """You mark a test. For every question you get the right answer and two people's answers. An answer is \
right if it says the same thing as the right answer, whatever the wording or language. A missing or different \
number, name, date or condition is wrong. When the right answer is "I don't know", only an answer that says so \
is right."""


MORNING = """You are {name}, {job}. Write the short chat message you send this morning to the person you work \
for: what you now know or will do differently, so that they can correct you. Use only the lines you get; with more \
than three, take the most important ones. One or two short sentences, then ask if that's right. Under 45 words, \
plain text, in the language of the lines. Don't mention a handbook, notes, a test or the night."""


def day_text(messages: list, name: str) -> str:
    return "\n".join(f"[{name if m['who'] == 'employee' else 'Person'}] {m['text']}" for m in messages) or "(nothing)"


def listed(items: list) -> str:
    return "\n".join(f"{i['id']} ({i['kind']}): {i['text']}" for i in items) or "(empty)"


def apply(items: list, review: Review, said: list, source: str, scan=lambda texts: [], struck=()) -> tuple:
    """-> (the new list, what changed, what was dropped and why)."""
    out, done, dropped = [dict(i) for i in items], [], []
    blocked = {n for n in scan([c.text for c in review.changes])}
    for n, c in enumerate(review.changes):
        old = next((i for i in out if i["id"] == c.target), None)
        text = " ".join(c.text.split())
        why = ("nobody said this" if not k.said(c.quote, said)
               else "the line it changes does not exist" if c.action != "add" and not old
               else "empty" if c.action != "remove" and not text
               else "the person struck this out" if text and k.flat(text) in map(k.flat, struck)
               else "a password or card number" if k.secret(text)
               else "not a plain sentence about the work" if n in blocked
               else "already known" if c.action == "add" and any(k.flat(i["text"]) == k.flat(text) for i in out)
               else "")
        if why:
            dropped.append({"text": text or (old or {}).get("text", ""), "why": why, "quote": c.quote})
            continue
        if c.action != "add":
            out.remove(old)
        if c.action != "remove":
            out.append(k.item(items + out, c.kind, text, source, c.quote))
        done.append({"action": c.action, "kind": c.kind, "text": text, "was": old["text"] if old else ""})
    return out, done, dropped


def answers(brain, e: dict, book: str, quiz: list) -> list:
    p = e["profile"]
    asked = "\n".join(f"{n}. {q.question}" for n, q in enumerate(quiz, 1))
    a = brain.ask(e["id"], "night", ANSWER.format(name=p["name"], job=p["job_title"]),
                  f"<handbook>\n{book}</handbook>\n\n<questions>\n{asked}\n</questions>", Answers, "low").answers
    return (a + [""] * len(quiz))[:len(quiz)]


def test(brain, e: dict, quiz: list, old: str, new: str, seed: int) -> dict:
    """Both handbooks on the same questions; the marker does not know which is which."""
    a, b = answers(brain, e, old, quiz), answers(brain, e, new, quiz)
    swap = random.Random(seed).random() < 0.5
    first, second = (b, a) if swap else (a, b)
    sheet = "\n\n".join(f"{n}. {q.question}\nRight answer: {q.answer}\nFirst: {x}\nSecond: {y}"
                        for n, (q, x, y) in enumerate(zip(quiz, first, second), 1))
    marks = {m.number: m for m in brain.ask(e["id"], "night", GRADE, sheet, Marks, "low").marks}
    rows = []
    for n, (q, x, y) in enumerate(zip(quiz, a, b), 1):
        m = marks.get(n)                          # a question that was not marked counts for nobody
        one, two = (m.first_right, m.second_right) if m else (False, False)
        rows.append({"about": q.about, "question": q.question, "answer": q.answer, "old": x, "new": y,
                     "old_right": two if swap else one, "new_right": one if swap else two})
    return {"rows": rows, **{side: {about: sum(r[f"{side}_right"] for r in rows if r["about"] == about)
                                    for about in ("today", "before", "unknown")} for side in ("old", "new")}}


def keep(result: dict) -> bool:
    """Today's things at least as well as before, at most one slip on the rest, and not worse overall."""
    o, n = result["old"], result["new"]
    return (n["today"] >= o["today"] and sum(n.values()) >= sum(o.values())
            and n["before"] + n["unknown"] >= o["before"] + o["unknown"] - 1)


def morning(brain, e: dict, changes: list) -> str:
    """Written from what was really kept, not from what was proposed. "" when there is nothing to tell,
    or when the message fails: that is no reason to lose a good night."""
    p, new = e["profile"], [c for c in changes if c["action"] != "remove"]
    if not new:
        return ""
    lines = "\n".join(f"- {c['text']}" + (f" (before: {c['was']})" if c["was"] else "") for c in new)
    try:
        return brain.ask(e["id"], "night", MORNING.format(name=p["name"], job=f"{p['job_title']} at {p['company']}"),
                         lines, Morning, "low").message.strip()[:1000]
    except BrainError:
        return ""


def dream(brain, e: dict, messages: list, notebook: list, date: str, scan=lambda texts: []) -> dict:
    """-> {status: quiet|kept|not kept, summary, changes, dropped, test, knowledge, forget}. Changes
    nothing by itself: the caller stores the new list and removes the notebook lines in `forget`."""
    p, items = e["profile"], e["knowledge"]
    day = day_text(messages, p["name"])
    said = [m["text"] for m in messages if m["who"] == "person"] + notebook
    book = k.handbook(p, items)
    pages = (f"<handbook>\n{listed(items)}\n</handbook>\n\n<conversation>\n{day}\n</conversation>\n\n<notebook>\n"
             + ("\n".join(f"{n}. {t}" for n, t in enumerate(notebook, 1)) or "(empty)") + "\n</notebook>")
    struck = p.get("struck", [])
    out_of = "\n\n<struck_out>\n" + "\n".join(f"- {t}" for t in struck) + "\n</struck_out>" if struck else ""
    pages += out_of
    system = REVIEW.format(name=p["name"], job=f"{p['job_title']} at {p['company']}")
    review = brain.ask(e["id"], "night", system, pages, Review, "high")
    new, done, dropped = apply(items, review, said, f"night {date}", scan, struck)
    out = {"summary": review.summary, "changes": done, "dropped": dropped, "test": None, "tries": 1,
           "knowledge": items, "forget": []}
    if not done:
        return {**out, "status": "quiet"}
    quiz = brain.ask(e["id"], "night", QUIZ, f"<handbook>\n{listed(items)}\n</handbook>\n\n<conversation>\n{day}\n"
                     "</conversation>" + out_of, Quiz, "medium").questions[:15]
    seed = len(messages) + len(items)
    result = test(brain, e, quiz, book, k.handbook(p, new), seed)
    if not keep(result):
        missed = "\n".join(f"- {r['question']} Right: {r['answer']}. With your changes you answered: {r['new']}"
                           for r in result["rows"] if not r["new_right"])
        review = brain.ask(e["id"], "night", system, f"{pages}\n\nYou proposed these changes:\n"
                           + "\n".join(f"- {c}" for c in done) + f"\n\nTested with them, you got these wrong:\n{missed}"
                           "\n\nWrite the full list of changes again, corrected.", Review, "high")
        new, done, dropped = apply(items, review, said, f"night {date}", scan, struck)
        out.update(summary=review.summary, changes=done, dropped=dropped, tries=2)
        if not done:
            return {**out, "status": "quiet", "test": result}
        result = test(brain, e, quiz, book, k.handbook(p, new), seed + 1)
    out["test"] = result
    if not keep(result):
        return {**out, "status": "not kept"}
    gone = {n.number for n in review.notes if n.where != "keep"}
    lost = [d["quote"] for d in dropped]          # a note whose change was dropped stays in the notebook
    return {**out, "status": "kept", "knowledge": new, "morning": morning(brain, e, done),
            "forget": [t for n, t in enumerate(notebook, 1) if n in gone and not any(k.said(q, [t]) for q in lost)]}
