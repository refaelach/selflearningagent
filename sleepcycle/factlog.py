"""FACT LOG — keep each fact current the moment it is said, instead of judging the day overnight.

The overnight organizer (organize.py) offered the model word-overlap candidates and asked, pair by
pair, whether a later fact changed an earlier one. Facts that only shared a generic word ("owner",
"weekly") were retired (organizer check 6), and research finds word or embedding overlap close to
chance at telling "changed" from "restated".

Here each line is handled in order, as if it had just been said, in ONE call. The model sees the
whole current fact sheet, numbered, and answers per fact it hears:
    UPDATE n | topic: value   the line changes fact n (the same thing, a new value)
    ADD | topic: value        a new fact, or one more next to an existing fact (a second dog)
    SAME n                    the line only repeats fact n
    NONE                      no facts (small talk, questions, thanks)
Code applies the answers, newest wins: an UPDATE retires fact n (kept in the log as history) and
adds the new value. Code also guards the model: a value must be grounded in the line, an UPDATE
must name a live fact, and one line may retire at most MAX_UPDATES facts. No answer key is used.

Two more guards stop an UPDATE from retiring a fact that a later line only adds to (organizer
check 9: "Log retention on kestrel-02 is 7 days" retired "staging is kestrel-02"):
  - CUE: the line must signal a change ("update", "now", "moves", "left", "actually" ...). Without
    one (or a new number for the same amount) the value is kept as an ADD: a missed change leaves a stale value, which is less harmful
    than a deleted fact.
  - TOPIC: an UPDATE must keep fact n's topic (the prompt asks for it). Another topic means a
    wrong number: it goes to the live fact with that topic, or becomes an ADD.
  - WHICH ONE: when several live facts share a topic (a field manager per city), the line retires
    the one it names (most words in common). When the words do not settle it ("we have a new field
    manager, Shira"), the model picks by meaning, with the facts side by side and the lines just
    before in view, and is asked twice with the list turned round: only the same pick both times
    counts. If it cannot tell, all of them stay. One new value replaces one old fact. (Tool pilot,
    night 2: "Shira is the field manager in Holon, Avi moved" also retired the field manager of
    Beit Shemesh, confirmed with a "yes".) The same question is asked when the model only added the
    value although the line says something is new.
  - CONFIRM: one short yes/no question per UPDATE, "does this line say the old fact is no longer
    true?". A "no" keeps the old fact and adds the new value.

The output has the same shape as organize(): the day's episodes with every fact current (a line
stays word for word unless one of its facts was retired; then it is rewritten as its still-current
facts) and log rows, so the same report card scores both.
"""
import re

from .day import Episode
from .nrem import TEACHER_SYSTEM
from .organize import CHANGE_WORDS, CONTEXT_LINES, _BULLET, _JUNK_TOPICS, _STOP, _split, grounded, tokens
from .reward import normalize

MAX_UPDATES = 3

# A line must carry one of these before it may retire a fact (CHANGE_WORDS, plus a few more ways
# people say a change: "actually", "Avi left", "Gal takes over", "starting next month").
CUE_WORDS = re.compile(CHANGE_WORDS.pattern + r"|\b(actually|moving|starting|left|on leave|"
                       r"takes? over|for now|until|anymore|any more|after the|not \w+ anymore|"
                       r"new|quit|resigned|fired|gone|leaves|leaving|retired|stepped down)\b|"
                       r"החל מ|עוברים|עוברת|עובר|כבר לא", re.I)

CONFIRM_PROMPT = """Fact on the sheet: {old}
New line: {line}

Does the new line say that this fact is no longer true (it changed, ended, or someone or something
else replaced it)? For an instruction or preference, a new instruction to do it differently makes the
old one no longer true. A line that only adds another detail about the same server, person,
document or topic does NOT make the fact untrue.
Answer with one word: YES or NO."""

WHICH_PROMPT = """These facts are on the sheet, all about "{topic}":
{options}

Earlier lines:
{context}

New line: {line}

The new line gives: {new}
Does this take the place of one of the facts above, so that one of them is no longer true? Judge by
what the lines mean together, not by shared words: the earlier lines may tell which place or person
it is about, and a hint is enough ("up north" can only be the one in a northern city).
First write one short sentence: what the lines say about which one it is. Then a last line:
ANSWER: the number of the fact that is no longer true
ANSWER: NONE if all of them stay true and this is one more next to them
ANSWER: UNCLEAR if one of them changed but nothing in the lines tells which"""

LOG_PROMPT = """You keep the fact sheet of a work chat up to date. Each fact on the sheet has a number.

Current fact sheet:
{sheet}

Earlier lines, only to tell what "he", "it" or "that" means:
{context}

New line:
<line>
{line}
</line>

For each fact the new line states, write one line in one of these forms:
UPDATE n | topic: value   the new line changes fact n: the very same thing now has a new value
ADD | topic: value        a fact that is not on the sheet, or one more next to a fact that stays
                          true (a second supplier, another approver)
SAME n                    the new line only repeats fact n
If the new line states no facts (small talk, questions, thanks), write NONE.

Rules:
- UPDATE only when the new line is about the very same thing as fact n. Sharing a word such as
  "owner", "weekly" or "manager" is not enough: the weekly report and the weekly cleaning are
  different things, and so are two different people's roles.
- When you UPDATE, keep fact n's topic and write the new value.
- If the line gives only the change ("raised by 300", "cancelled"), write it as said.
- Copy names, numbers and dates exactly as the new line says them.

Example sheet:
1. forklift trainer: Omer
2. loading dock hours: 7:00 to 15:00
3. pallet supplier: Kadosh
4. monthly fuel allowance: 900 shekels
Example line: Omer left us, Yael runs forklift training from now on.
UPDATE 1 | forklift trainer: Yael
Example line: We also buy pallets from Hamagen now, Kadosh stays.
ADD | pallet supplier: Hamagen
Example line: The fuel allowance goes up by 150 shekels.
UPDATE 4 | monthly fuel allowance: up by 150 shekels
Example line: The dock opens at 7:00, as always.
SAME 2
Example line: The night shift manager is Boaz.
ADD | night shift manager: Boaz
Example line: Great, thanks!
NONE

Now the new line above. Write only the lines in these forms."""

# The part of a line the first answer left out is asked about once more. Pilot v10 lost "the deposit
# went up. from now on its 750 shekels", "now its 240 shekels" and "the inspection is on march 10" that
# way, with no trace: the old amount was then practised every night.
MISSED_PROMPT = """

(You answered this once already: {reply}
That left out what this part of the line says: "{part}"
If it gives something on the sheet another value, write the UPDATE; if it states something the sheet
does not have, write the ADD; only if it states no fact at all, write NONE.)"""

# An UPDATE that was refused leaves its value under the topic it tried to replace ("deposit: 225
# shekels", the price of a bus card): ask what the value is about.
TOPIC_PROMPT = """New line: {line}

On a list, what is "{value}" in this line? Write its label, two to five words, by what the line says it
is. If "{topic}" is the right label, write that. Write only the label."""

_OP = re.compile(r"^(UPDATE|ADD|SAME)\b\s*(\d+)?\s*(?:\|\s*(.*))?$", re.I)


def _yes(reply: str) -> bool:
    words = re.findall(r"[a-z]+", reply.lower())
    return bool(words) and words[0] == "yes"


def named_facts(slots: list, i: int, line: str, skip=()) -> list:
    """The live facts with slot i's topic that the line may be about, one slot per value: [i] when
    the topic has one value, else those that share most words with the line. One left: the words
    settle it. Several: they do not. skip: slots this line already replaces."""
    topic = slots[i]["topic"]
    same, seen = [], set()
    for j, sl in enumerate(slots):
        if sl is None or j in skip or not same_topic(sl["topic"], topic):
            continue
        if normalize(sl["value"]) not in seen:
            seen.add(normalize(sl["value"]))
            same.append(j)
    if len(same) < 2:
        return same
    words = tokens(line) - _STOP
    score = {j: len((tokens(slots[j]["value"]) - _STOP) & words) for j in same}
    return [j for j in same if score[j] == max(score.values())]


def which_fact(judge, slots: list, options: list, line: str, new: str, context: str,
               think: int = 0, trace=None):
    """The slot in `options` that the line replaces, by meaning: its index, "none" (one more next
    to them) or "unclear". Asked twice, the list turned round, because a model that cannot tell
    tends to take the first or the last; two different answers are "unclear"."""
    prompts, orders = [], [list(options), list(options)[::-1]]
    for order in orders:
        prompts.append(WHICH_PROMPT.format(
            topic=slots[options[0]]["topic"], context=context, line=line, new=new,
            options="\n".join(f"{n}. {slots[j]['value']}" for n, j in enumerate(order, 1))))
    picks = []
    for p, order, r in zip(prompts, orders, judge.generate_many(TEACHER_SYSTEM, prompts,
                                                                max_new_tokens=90 + think)):
        if trace is not None:
            trace.append({"step": "which", "prompt": p, "reply": r})
        m = re.findall(r"answer\W*(?:fact\W*)?(\d+|none|unclear)\b", r.lower()) or re.findall(
            r"^\W*(\d+|none|unclear)\W*$", r.lower())
        got = m[-1] if m else "unclear"
        if got.isdigit():
            got = order[int(got) - 1] if 1 <= int(got) <= len(order) else "unclear"
        picks.append(got)
    return picks[0] if picks[0] == picks[1] else "unclear"


def new_amount(old: str, new: str) -> bool:
    """The same amount with another number ("180 shekels" -> "195 shekels"): the line needs no
    change word then ("a mattress costs 195 shekels already"). A bare number, a time or a name with a
    number in it ("kestrel-02") does not count. The yes/no question still follows."""
    number = re.compile(r"(?<![\w:-])\d[\d,.]*(?![\w:-])")
    a, b = number.findall(old), number.findall(new)
    unit = number.sub(" ", old).lower().split()
    return (len(a) == len(b) == 1 and a != b and bool(unit)
            and unit == number.sub(" ", new).lower().split())


def same_topic(a: str, b: str) -> bool:
    """The same label, an article aside ("the vat reports contact" ~ "vat reports contact")."""
    key = lambda t: [w for w in normalize(t).split() if w not in ("the", "a", "an")]  # noqa: E731
    return key(a) == key(b)


def split_fact(text: str) -> tuple:
    """(topic, value) of "topic: value"; a label can have parts ("payroll: Ravi Kumar: bonus: 500 NIS"
    is the bonus of one worker, not one more thing about payroll). ("", "") if it is no such line."""
    topic, sep, value = text.rpartition(": ")
    if not sep:
        topic, sep, value = text.partition(":")
    topic, value = topic.strip().strip('"'), value.strip().strip('"')
    return (topic, value) if sep and topic and value else ("", "")


def on_sheet(value: str, line: str, slots: list) -> bool:
    """The value, or the name it begins with, stands on the sheet and the line names it by part of it:
    "ask Shira from now on", where the sheet has "Shira Azulay (Holon, shira@...)"."""
    first = lambda v: re.split(r"[(<,]", v)[0]                                  # noqa: E731
    name = tokens(first(value)) - _STOP
    return bool(name & tokens(line)) and any(
        sl is not None and normalize(value) in (normalize(sl["value"]), normalize(first(sl["value"])))
        for sl in slots)


def left_out(line: str, values: list) -> list:
    """The sentences of a line that say something checkable (a number, an address, a change) and hold
    none of the values its facts have."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?;])\s+(?=\S)|\n", line) if p.strip()]
    said = [tokens(v) - _STOP for v in values]
    out = []
    for p in parts:
        has = re.search(r"\d|@", p) or CHANGE_WORDS.search(p)
        if has and not p.endswith("?") and len(p.split()) >= 4 \
                and not any(v & (tokens(p) - _STOP) for v in said):
            out.append(p)
    return out


def render_sheet(slots: list) -> str:
    live = [f"{i + 1}. {s['topic']}: {s['value']}" for i, s in enumerate(slots) if s is not None]
    return "\n".join(live) or "(empty)"


def parse_ops(text: str) -> list:
    """[(op, n or None, topic or None, value or None)] from the model's reply; n is 1-based as
    shown on the sheet. Lines that fit no form are dropped."""
    out = []
    for raw in (text or "").splitlines():
        l = _BULLET.sub("", raw).strip().strip("`").strip()
        m = _OP.match(l)
        if not m:
            continue
        op, n, rest = m.group(1).upper(), m.group(2), m.group(3)
        n = int(n) if n else None
        topic = value = None
        if rest and ":" in rest:
            topic, value = split_fact(rest)
            topic = topic.lower()
            if not value or topic in _JUNK_TOPICS or len(topic) > 120 or normalize(topic) == normalize(value):
                topic = value = None
        if op in ("UPDATE", "ADD") and topic is None:
            continue
        if op in ("UPDATE", "SAME") and n is None:
            continue
        out.append((op, n, topic, value))
    return out


def factlog(judge, episodes: list, micro: int = 1, trace=None, think: int = 0,
            seed: str = None, sheet: list = None) -> tuple:
    """(episodes with every fact current, log rows), the same contract as organize(). Lines are
    handled one at a time, oldest first, because each answer depends on the sheet the earlier
    lines left. Log rows: kind replaced / unresolved change / refused / no change cue /
    not confirmed / wrong number / another one / unclear which.

    seed: id of an episode of "note: topic: value" lines (long-term memory from earlier days).
    Its lines go straight onto the sheet with no model call, so today's lines can update them.
    sheet: if a list is given, the live facts at the end are appended to it
    ({"topic", "value", "episode", "said"}; said = the line the fact came from)."""
    flat = [(i, l) for i, e in enumerate(episodes) for l in e.text.splitlines()]
    body = [_split(l)[1].strip() for _, l in flat]

    def context(k):
        prev = [body[j] for j in range(max(0, k - CONTEXT_LINES), k) if body[j]]
        return "\n".join(prev) or "(none)"

    slots, line_facts, log = [], {k: [] for k in range(len(flat))}, []
    for k, b in enumerate(body):
        if not b:
            continue
        if seed is not None and episodes[flat[k][0]].id == seed:
            topic, value = split_fact(b)
            if topic and value:
                slots.append({"topic": topic, "value": value, "line": k, "weak": False})
                line_facts[k].append(len(slots) - 1)
            continue
        prompt = LOG_PROMPT.format(sheet=render_sheet(slots), context=context(k), line=b)
        reply = judge.generate_many(TEACHER_SYSTEM, [prompt], max_new_tokens=120 + think)[0]
        if trace is not None:
            trace.append({"step": "log", "prompt": prompt, "reply": reply})
        cue = bool(CUE_WORDS.search(b))
        holds = lambda op, v, text: grounded(v, text) or (                     # noqa: E731
            op == "UPDATE" and on_sheet(v, b, slots))
        said = [v for op, n, _, v in parse_ops(reply) if op != "SAME" and holds(op, v, b)]
        said += [slots[n - 1]["value"] for op, n, _, _ in parse_ops(reply)
                 if op == "SAME" and 0 < n <= len(slots) and slots[n - 1] is not None
                 and grounded(slots[n - 1]["value"], b)]
        for part in left_out(b, said)[:2]:
            ask = prompt + MISSED_PROMPT.format(part=part, reply=" / ".join(reply.split("\n")[:4]))
            more = judge.generate_many(TEACHER_SYSTEM, [ask], max_new_tokens=120 + think)[0]
            if trace is not None:
                trace.append({"step": "missed", "prompt": ask, "reply": more})
            new = [x for x in more.splitlines() if parse_ops(x) and x not in reply.splitlines()
                   and parse_ops(x)[0][0] != "SAME" and holds(parse_ops(x)[0][0], parse_ops(x)[0][3], part)]
            log.append({"kind": "asked again", "episode": episodes[flat[k][0]].id, "line": flat[k][1],
                        "part": part, "first": reply, "then": more})
            reply = "\n".join([reply] + new)
        ops = []                                        # (op, slot index, topic, value)
        weak = []        # ADD only because an UPDATE was refused: its topic is the model's guess
        for op, n, topic, value in parse_ops(reply):
            asked = op
            if op == "UPDATE" and 0 < n <= len(slots) and slots[n - 1] is not None \
                    and normalize(value) == normalize(slots[n - 1]["value"]) \
                    and same_topic(topic, slots[n - 1]["topic"]):
                op = "SAME"                             # "changed" to what it already says
            if op == "SAME":
                # A restatement is tied to fact n only if the line really holds n's value, so that
                # retiring n later also rewrites this line (else "still kestrel-02" survives).
                j = n - 1
                if (0 <= j < len(slots) and slots[j] is not None and j not in line_facts[k]
                        and grounded(slots[j]["value"], b)):
                    line_facts[k].append(j)
                continue
            if not holds(op, value, b):
                continue                                # copied / made up / from context
            i = n - 1 if n else None
            if op == "UPDATE" and (i is None or not 0 <= i < len(slots) or slots[i] is None
                                   or any(j == i for o, j, _, _ in ops if o == "UPDATE")):
                op = "ADD"                              # no live fact n: keep the value as new
            if op == "UPDATE" and not same_topic(topic, slots[i]["topic"]):
                # The prompt says to keep fact n's topic. A different topic means the number is
                # wrong (organizer check 10: "release sign-off" retired fact 72, "error color").
                taken = {j for o, j, _, _ in ops if o == "UPDATE"}
                same = [j for j, sl in enumerate(slots) if sl is not None and j != i
                        and j not in taken and same_topic(sl["topic"], topic)]
                log.append({"kind": "wrong number", "episode": episodes[flat[k][0]].id,
                            "line": flat[k][1], "old": f"{slots[i]['topic']}: {slots[i]['value']}",
                            "new": f"{topic}: {value}",
                            "to": f"{slots[same[-1]]['topic']}: {slots[same[-1]]['value']}" if same else None})
                if same:
                    i = same[-1]                        # the live fact with that topic
                else:
                    op = "ADD"
            taken = [x for o, x, _, _ in ops if o == "UPDATE"]
            twice = any((t, v) == (topic, value) for o, _, t, v in ops if o == "UPDATE")
            if op == "ADD" and asked == "ADD" and cue and not twice:
                # The model only added it, but the line says something is new and the sheet has
                # other values for that topic: is it one of those that changed?
                like = {normalize(sl["value"]): j for j, sl in enumerate(slots)
                        if sl is not None and j not in taken
                        and same_topic(sl["topic"], topic)}
                if like and normalize(value) not in like:
                    left = sorted(like.values())
                    got = which_fact(judge, slots, left, b, f"{topic}: {value}", context(k), think,
                                     trace)
                    if isinstance(got, int):
                        op, i = "UPDATE", got
                    elif got == "unclear":
                        log.append({"kind": "unclear which", "episode": episodes[flat[k][0]].id,
                                    "line": flat[k][1], "new": f"{topic}: {value}",
                                    "old": [slots[j]["value"] for j in left]})
            elif op == "UPDATE":
                left = [] if twice else named_facts(slots, i, b, taken)
                if len(left) > 1 and cue:
                    got = which_fact(judge, slots, left, b, f"{topic}: {value}", context(k), think,
                                     trace)
                    if got == "unclear":
                        log.append({"kind": "unclear which", "episode": episodes[flat[k][0]].id,
                                    "line": flat[k][1], "new": f"{topic}: {value}",
                                    "old": [slots[j]["value"] for j in left]})
                    left = [got] if isinstance(got, int) else []
                if left:
                    i = left[0]
                else:
                    log.append({"kind": "another one", "episode": episodes[flat[k][0]].id,
                                "line": flat[k][1], "new": f"{topic}: {value}",
                                "old": f"{slots[i]['topic']}: {slots[i]['value']}"})
                    op = "ADD"
            if op == "UPDATE" and not cue and not new_amount(slots[i]["value"], value):
                log.append({"kind": "no change cue", "episode": episodes[flat[k][0]].id,
                            "line": flat[k][1], "old": f"{slots[i]['topic']}: {slots[i]['value']}",
                            "new": f"{topic}: {value}"})
                op = "ADD"
            if op == "UPDATE" and sum(o == "UPDATE" for o, *_ in ops) >= MAX_UPDATES:
                log.append({"kind": "refused", "episode": episodes[flat[k][0]].id,
                            "line": flat[k][1], "why": f"more than {MAX_UPDATES} updates",
                            "old": f"{slots[i]['topic']}: {slots[i]['value']}"})
                op = "ADD"
            ops.append((op, i, topic, value))
            weak.append(asked == "UPDATE" and op == "ADD")
        asks = [j for j, (op, *_) in enumerate(ops) if op == "UPDATE"]
        if asks:
            prompts = [CONFIRM_PROMPT.format(old=f"{slots[ops[j][1]]['topic']}: {slots[ops[j][1]]['value']}",
                                             line=b) for j in asks]
            replies = judge.generate_many(TEACHER_SYSTEM, prompts, max_new_tokens=4 + think)
            for j, p, r in zip(asks, prompts, replies):
                if trace is not None:
                    trace.append({"step": "confirm", "prompt": p, "reply": r})
                if not _yes(r):
                    op, i, topic, value = ops[j]
                    log.append({"kind": "not confirmed", "episode": episodes[flat[k][0]].id,
                                "line": flat[k][1], "old": f"{slots[i]['topic']}: {slots[i]['value']}",
                                "new": f"{topic}: {value}"})
                    ops[j] = ("ADD", None, topic, value)
                    weak[j] = True
        updates, adds = 0, []
        # value -> the topic it could not replace (not when it is one more next to that fact)
        refused = {tuple(r["new"].rsplit(": ", 1)): normalize(r["old"].rsplit(": ", 1)[0])
                   for r in log if r.get("line") == flat[k][1]
                   and r["kind"] in ("not confirmed", "no change cue")}
        for (op, i, topic, value), w in zip(ops, weak):
            if op == "UPDATE" and slots[i] is not None:
                old = slots[i]
                # Retire live copies of the same fact too (the same value said twice was added twice).
                twins = [j for j, sl in enumerate(slots) if sl is not None and j != i
                         and normalize(sl["topic"]) == normalize(old["topic"])
                         and normalize(sl["value"]) == normalize(old["value"])]
                for j in [i] + twins:
                    o = slots[j]
                    log.append({"kind": "replaced", "episode": episodes[flat[o["line"]][0]].id,
                                "line": flat[o["line"]][1], "old": f"{o['topic']}: {o['value']}",
                                "new": f"{topic}: {value}", "by": flat[k][1]})
                    slots[j] = None                     # retired, kept in the log as history
                updates += 1
            if all((t, v) != (topic, value) for t, v, _ in adds):
                adds.append((topic, value, w))
        if CHANGE_WORDS.search(b) and adds and not updates:
            log.append({"kind": "unresolved change", "episode": episodes[flat[k][0]].id,
                        "line": flat[k][1], "facts": [f"{t}: {v}" for t, v, _ in adds]})
        # The value of a refused update that the line also states under its own topic is not kept twice.
        free = {normalize(v) for _, v, w in adds if not w}
        adds = [x for x in adds if not (x[2] and normalize(x[1]) in free)]
        for t, v, w in adds:
            if w and refused.get((t, v)) == normalize(t):
                name = judge.generate_many(TEACHER_SYSTEM, [TOPIC_PROMPT.format(
                    line=b, value=v, topic=t)], max_new_tokens=12)[0].strip().splitlines()
                name = _BULLET.sub("", name[0]).strip(" .\"'`*:").lower() if name else ""
                if name and ":" not in name and len(name.split()) <= 8 \
                        and name not in _JUNK_TOPICS and normalize(name) != normalize(v):
                    t = name
            slots.append({"topic": t, "value": v, "line": k, "weak": w})
            line_facts[k].append(len(slots) - 1)

    new_lines = {}
    for k, (_, l) in enumerate(flat):
        ids = line_facts[k]
        live = [slots[i] for i in ids if slots[i] is not None]
        if len(live) == len(ids):
            new_lines[k] = l                            # nothing retired: word for word
        else:
            # A rewritten line keeps only facts whose topic the model chose freely. A fact kept
            # because its UPDATE was refused carries the topic of the fact it tried to replace
            # (run 9: "standup is daily at 11:15" became "handoff time: 11:15").
            live = [sl for sl in live if not sl.get("weak")]
            speaker = _split(l)[0]
            new_lines[k] = "\n".join(f"{speaker}{s['topic']}: {s['value']}" for s in live) or None
    if sheet is not None:
        sheet.extend({"topic": sl["topic"], "value": sl["value"],
                      "episode": episodes[flat[sl["line"]][0]].id,
                      "said": flat[sl["line"]][1].strip()} for sl in slots if sl is not None)
    out_eps = []
    for i, e in enumerate(episodes):
        lines = [new_lines[k] for k, (ei, _) in enumerate(flat) if ei == i]
        out_eps.append(Episode(e.id, "\n".join(l for l in lines if l is not None)))
    return out_eps, log
