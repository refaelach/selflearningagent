"""The night. A hosted model's weights can't be trained by us, so the employee learns in what it knows:
it goes over the day, writes down what changed, and is tested before anything is kept.

  1. review   the day's conversation and the notebook -> proposed changes, each with a quote
  2. check    code drops every change whose quote nobody said
  3. quiz     questions written from the day, without seeing the changes
  4. answers  the same questions, once with yesterday's handbook and once with the new one
  5. gate     kept only if the new handbook does at least as well (one slip on old things is allowed);
              one second try with the mistakes shown; otherwise yesterday's handbook stays
  6. morning  the employee says in the chat what it now knows, so a mistake can be corrected there

A line can be for the whole company: then every employee knows it from the next message on. Before all this the
employee writes down how whole jobs are done (howto.py).

No answer key from outside: the quiz comes from the day itself."""
import random
from typing import Literal

from portal import hire, howto, knowledge as k
from portal.brain import BrainError, Shape

KIND = Literal["fact", "rule", "preference", "open"]


class Change(Shape):
    action: Literal["add", "replace", "remove"]
    target: str
    kind: KIND
    text: str
    quote: str
    everyone: bool


class Note(Shape):
    number: int
    where: Literal["in the handbook", "outdated", "keep"]


class Review(Shape):
    changes: list[Change]
    notes: list[Note]
    summary: str


class New(Shape):
    kind: Literal["fact", "rule", "preference"]
    text: str
    quote: str


class Part(Shape):
    asks: str
    known_from: str
    quote: str


class Asked(Shape):
    id: str
    parts: list[Part]


class Notes(Shape):
    new: list[New]
    open_questions: list[Asked]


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
letter for letter, in the original language. When an open question or job is removed: the words that settle it, yours too, or \
the handbook line that does. When only a part of an open question is settled, replace it with the question that is left.
- everyone: true when any colleague at the company would need this line to do their work right: people and what \
they do, suppliers, hours, addresses, rules for the whole company. false when it is about your own job only, \
about how one person likes to work with you, or an open job. Always false for pay, health, complaints about \
someone and anything told in confidence. If you are not sure, false.
- What is obviously private you never write down, not even for yourself: it stays in the conversation it was said in. That is {private}.
- Lines whose id starts with c are known to everyone at the company. Change them the same way when they are no \
longer right.
- skills, when you get it: workflows written down separately. Don't repeat them in lines.
- When two things said today disagree, the later one counts.
- struck_out, when you get it: lines you had noted today and the person corrected or deleted afterwards. That \
is newer than the conversation. Never write them down again, in any wording.
- Never write down passwords, card numbers or anything about someone's health.
- notes: for every line of your notebook, by number: "in the handbook" if the handbook or a skill will now hold it, \
"outdated" if it is no longer true, or if it is something private that should not be there, otherwise "keep".
- summary: what you learned today, to the person you work for, one or two short sentences, no lists.
Few good lines are better than many. An ordinary day may have none. Write in the language of the conversation."""

NOTE = """You are {name}, {job}. You have just talked with someone at work. Write down what is new, so that you know it from now on.

- new: what will still matter in a week or later and is not in your handbook or notebook yet, in any wording: facts about the business and its \
people, how things must be done, how people like things, and which file, list or tool is used for what from now on. Leave out what was for today \
only, and what you did or said yourself unless it is now how things are done here. Leave out what is obviously private: {private}. When something contradicts a handbook line, leave it out: you go over that later.
- One short sentence per line, understandable by itself, with names instead of "she" or "they". Full numbers, dates and addresses, exactly as given. Never guess one.
- quote for new: the exact words a person (not you) wrote, copied letter for letter, in the original language.
- open_questions: every handbook line of kind "open", all of them, each time. id is the line's id. parts: the separate things it asks, one by one, usually one or \
two. For each part:
  - asks: that part alone, as a full question that is understandable by itself, in the line's own language and words, with nothing added.
  - known_from: the id of the handbook line, or the name of the file in files, that answers it by now, whenever you learned it. A list or file that is kept for \
something answers how or where that is written down. "" when none does.
  - quote: when this conversation answers it, by what someone said or by what was done together: the exact words, from either side. Otherwise "".
  Both are "" when the part is still open. Somewhat related is not an answer. What someone answered now goes into new as well, when it is not known yet.
- struck_out: the person corrected or deleted these. Never write them down again, in any wording.
- Never write down passwords, card numbers or anything about someone's health.
Few good lines are better than many. Often there is nothing new: then that list is empty. Write in the language of the conversation."""

QUIZ = """You write a short test for an office employee, to see whether they remember what they should. You \
get the handbook as it was this morning and today's conversation.

- about "today": up to 8 questions on things people told the employee today that will still matter in a week. \
If something changed, ask for it; the answer is the new version. If nothing like that was said, write none.
- about "before": up to 5 questions on handbook lines that today's conversation does not touch.
- about "unknown": 2 questions a colleague could plausibly ask, whose answer is in neither. The answer is \
"I don't know".
Never ask how a job is done when skills describes it: that is tested separately.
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
for: what you now know or will do differently. Use only the lines you get; with more \
than three, take the most important ones. One or two short sentences. Don't ask whether it is right and don't ask for a confirmation: \
they will tell you when something is off. Under 40 words, plain text, in the language of the lines. Don't mention a handbook, notes, a test or the night."""


def day_text(messages: list, name: str, boss: str = "Person") -> str:
    """One conversation after the other, each with its own people. boss: the person the employee works for, by name."""
    rooms = list(dict.fromkeys(m.get("room", "") for m in messages))
    if len(rooms) > 1:
        return "\n\n".join(f"[Conversation {n}, with {'a group' if r.startswith('group:') else 'one person'}. The others did not see it.]\n" + day_text([m for m in messages if m.get("room", "") == r], name, boss)
                           for n, r in enumerate(rooms, 1))
    return "\n".join(f"[{name if m['who'] == 'employee' else boss if not m.get('writer') else m['writer'] + ', another manager'}] {m['text']}" for m in messages) or "(nothing)"


def listed(items: list) -> str:
    return "\n".join(f"{i['id']} ({i['kind']}): {i['text']}" for i in items) or "(empty)"


def apply(items: list, review: Review, said: list, source: str, scan=lambda texts: [], struck=(), by: str = "", talk=()) -> tuple:
    """items: the employee's own lines and the company's. talk: what both sides said, which is enough to close something open. -> (the new list, what changed, what was dropped and why)."""
    out, done, dropped = [dict(i) for i in items], [], []
    blocked = {n for n in scan([c.text for c in review.changes])}
    for n, c in enumerate(review.changes):
        old = next((i for i in out if i["id"] == c.target), None) if c.action != "add" else None
        text = " ".join(c.text.split())
        hush = k.private(text) or any(k.private(t) for t in said if k.said(c.quote, [t]))
        everyone = c.kind != "open" and not hush and (c.everyone or bool(old and k.is_for_all(old)))
        same = next((i for i in out if c.action == "add" and k.flat(i["text"]) == k.flat(text)), None)
        if same and everyone and not k.is_for_all(same):
            old, same = same, None                # known to one, and now it is for all: it moves
        closes = old and old["kind"] == "open" and (c.action == "remove" or c.kind == "open")      # or what is left of it
        why = ("nobody said this" if not k.said(c.quote, [*said, *talk, *(i["text"] for i in items if i["kind"] != "open")] if closes else said)
               else "the line it changes does not exist" if c.action != "add" and not old
               else "empty" if c.action != "remove" and not text
               else "private: it stays in its conversation" if text and k.in_confidence(c.quote, said)
               else "the person struck this out" if text and k.flat(text) in map(k.flat, struck)
               else "a password or card number" if k.secret(text)
               else "not a plain sentence about the work" if n in blocked
               else "already known" if same
               else "")
        if why:
            dropped.append({"text": text or (old or {}).get("text", ""), "why": why, "quote": c.quote})
            continue
        if old and not (hush and c.action == "replace" and k.is_for_all(old)):    # what is private takes nothing
            out.remove(old)                                                       # from the others
        if c.action != "remove":
            out.append(k.for_all(c.kind, text, source, c.quote, by) if everyone
                       else k.item(items + out, c.kind, text, source, c.quote))
        done.append({"action": c.action, "kind": c.kind, "text": text, "was": old["text"] if old else "",
                     "everyone": everyone, "quote": c.quote})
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


def morning(brain, e: dict, changes: list, how_tos: list = (), said: list = ()) -> str:
    """Written from what was really kept, not from what was proposed. "" when there is nothing to tell,
    or when the message fails: that is no reason to lose a good night."""
    p, new = e["profile"], [c for c in changes if c["action"] != "remove"]
    if not new and not how_tos:
        return ""
    lines = "\n".join([f"- {c['text']}" + (f" (before: {c['was']})" if c["was"] else "") for c in new]
                      + [f"- How I do this job from now on, {h['title']}: {' '.join(h['steps'])}" for h in how_tos])
    try:
        return brain.ask(e["id"], "night", MORNING.format(name=p["name"], job=f"{p['job_title']} at {p['company']}"),
                         lines + k.write_in(" ".join(said)), Morning, "low").message.strip()[:1000]
    except BrainError:
        return ""


def dream(brain, e: dict, messages: list, notebook: list, date: str, scan=lambda texts: [], earlier: list = ()) -> dict:
    """-> {status: quiet|kept|not kept, summary, changes, dropped, test, how_tos, knowledge, shared, skills, forget,
    morning}. Changes nothing by itself: the caller stores the new lists and removes the notebook lines in
    `forget`. earlier: what people asked for in the two weeks before today."""
    day = day_text(messages, e["profile"]["name"], hire.boss(e))
    today = [m["text"] for m in messages if m["who"] == "person"]
    skills, tried = howto.learn(brain, e, day, today, list(earlier), date, scan)
    learned = [t for t in tried if t["status"] == "kept"]
    out = lines(brain, {**e, "skills": skills}, day, today + notebook, notebook, date, scan)
    if learned and out["status"] != "kept":       # what to forget still counts when a how-to now holds it
        out.update(changes=[], forget=out["forget"] if out["status"] == "quiet" else [], status="kept")
    if out["status"] == "kept":
        # It goes to the person the employee works for: not a word of what others told it in a conversation of their own.
        theirs = [m["text"] for m in messages if m["who"] == "person" and (m.get("room", "") in ("", e.get("account")) or m["room"].startswith("group:"))]
        alone = len(theirs) == len(today)
        out["morning"] = morning(brain, e, out["changes"] if alone else [c for c in out["changes"] if k.said(c["quote"], theirs)], learned if alone else [], theirs)
    return {**out, "skills": skills, "how_tos": tried}


def lines(brain, e: dict, day: str, said: list, notebook: list, date: str, scan) -> dict:
    """The part of the night about single lines: the handbook, the employee's own and the company's."""
    p, mine, shared = e["profile"], e["knowledge"], e.get("shared", [])
    items = mine + shared
    split = lambda new: ([i for i in new if not k.is_for_all(i)], [i for i in new if k.is_for_all(i)])
    book_of = lambda new: k.handbook(p, split(new)[0], shared=split(new)[1])
    pages = (f"<handbook>\n{listed(items)}\n</handbook>\n\n<conversation>\n{day}\n</conversation>\n\n<notebook>\n"
             + ("\n".join(f"{n}. {t}" for n, t in enumerate(notebook, 1)) or "(empty)") + "\n</notebook>")
    known = "\n\n<skills>\n" + "\n\n".join(howto.text(s) for s in e["skills"]) + "\n</skills>" if e.get("skills") else ""
    pages += known
    struck = p.get("struck", [])
    out_of = "\n\n<struck_out>\n" + "\n".join(f"- {t}" for t in struck) + "\n</struck_out>" if struck else ""
    pages += out_of + k.write_in(" ".join(said))
    system = REVIEW.format(name=p["name"], job=f"{p['job_title']} at {p['company']}", private=k.OBVIOUS)
    review = brain.ask(e["id"], "night", system, pages, Review, "high")
    change = lambda r: apply(items, r, said, f"night {date}", scan, struck, e["id"], [day])
    new, done, dropped = change(review)

    def forget():
        gone = {n.number for n in review.notes if n.where != "keep"}
        lost = [d["quote"] for d in dropped if not d["why"].startswith("private")]      # a note whose change was dropped stays in the notebook
        unsaid = [set(k.flat(f"{d['text']} {d['quote']}").split()) for d in dropped if d["why"] == "nobody said this"]      # nor one that says the same in other words
        same = lambda t: any(2 * len(w & set(k.flat(t).split())) >= len(k.flat(t).split()) for w in unsaid)
        return [t for n, t in enumerate(notebook, 1) if n in gone and not any(k.said(q, [t]) for q in lost) and not same(t)]

    out = {"summary": review.summary, "changes": done, "dropped": dropped, "test": None, "tries": 1,
           "knowledge": mine, "shared": shared, "forget": [], "morning": ""}
    if not done:
        return {**out, "status": "quiet", "forget": forget()}
    quiz = brain.ask(e["id"], "night", QUIZ, f"<handbook>\n{listed(items)}\n</handbook>\n\n<conversation>\n{day}\n"
                     "</conversation>" + known + out_of, Quiz, "medium").questions[:15]
    seed = len(day) + len(items)
    result = test(brain, e, quiz, book_of(items), book_of(new), seed)
    if not keep(result):
        missed = "\n".join(f"- {r['question']} Right: {r['answer']}. With your changes you answered: {r['new']}"
                           for r in result["rows"] if not r["new_right"])
        review = brain.ask(e["id"], "night", system, f"{pages}\n\nYou proposed these changes:\n"
                           + "\n".join(f"- {c}" for c in done) + f"\n\nTested with them, you got these wrong:\n{missed}"
                           "\n\nWrite the full list of changes again, corrected.", Review, "high")
        new, done, dropped = change(review)
        out.update(summary=review.summary, changes=done, dropped=dropped, tries=2)
        if not done:
            return {**out, "status": "quiet", "test": result, "forget": forget()}
        result = test(brain, e, quiz, book_of(items), book_of(new), seed + 1)
    out["test"] = result
    if not keep(result):
        return {**out, "status": "not kept"}
    own, everyone = split(new)
    return {**out, "status": "kept", "knowledge": own, "shared": everyone, "forget": forget()}


def note(brain, e: dict, messages: list, notebook: list, date: str, scan=lambda texts: []) -> list:
    """During the day, after a conversation: what is new goes into the employee's own lines at once, and open questions that
    got their answer are closed. -> its lines, changed or not. Changing what is already known, sharing it with
    colleagues and testing all of it is left to the night, which reads the same conversation again."""
    p, items = e["profile"], e["knowledge"]
    everything = items + e.get("shared", [])
    day, said = day_text(messages, p["name"], hire.boss(e)), [m["text"] for m in messages if m["who"] == "person"]
    struck, files = p.get("struck", []), [f["name"] for f in e.get("made", [])]
    review = brain.ask(e["id"], "note", NOTE.format(name=p["name"], job=f"{p['job_title']} at {p['company']}", private=k.OBVIOUS),
                       f"<handbook>\n{listed(everything)}\n</handbook>\n\n<notebook>\n" + ("\n".join(f"- {t}" for t in notebook) or "(empty)")
                       + "\n</notebook>\n\n<struck_out>\n" + ("\n".join(f"- {t}" for t in struck) or "(none)")
                       + "\n</struck_out>\n\n<files>\n" + ("\n".join(f"- {t}" for t in files) or "(none)")
                       + f"\n</files>\n\n<conversation>\n{day}\n</conversation>" + k.write_in(" ".join(said)), Notes, "medium")
    waiting = {i["id"]: i for i in items if i["kind"] == "open"}
    known_from = {i["id"] for i in everything if i["kind"] != "open"} | set(files)
    left = {}                                   # what is still asked of each open line that got an answer, whole or in part
    for q in review.open_questions:
        rest = [" ".join(p.asks.split()) for p in q.parts if p.known_from not in known_from and not k.said(p.quote, [m["text"] for m in messages])]
        if q.id in waiting and len(rest) < len(q.parts):
            left[q.id] = " ".join(rest)
    bad = scan(list(left.values()))
    # What is left of a question is a part of it: anything longer is another question, and then the line stays as it was.
    left = {n: waiting[n]["text"] if i in bad or k.secret(text) or len(text) > len(waiting[n]["text"]) + 30 else text
            for i, (n, text) in enumerate(left.items())}
    new = Review(changes=[Change(action="add", target="", kind=c.kind, text=c.text, quote=c.quote, everyone=False) for c in review.new], notes=[], summary="")
    known = {k.flat(t) for t in notebook}
    new.changes = [c for c in new.changes if k.flat(c.text) not in known]
    out, _, _ = apply(everything, new, said, f"night {date}", scan, struck, e["id"])
    return [{**i, "text": left.get(i["id"], i["text"])} for i in out if not k.is_for_all(i) and left.get(i["id"], "open")]
