"""LONG-TERM MEMORY across nights, kept the way REPORT.md section 5 copies the brain.

The store is the fact log's sheet carried from night to night: one current value per fact, with
the day it was learned and the last day it was used. Each night:

  1. The store goes into the fact log first (factlog seed), so a line today can update a fact
     from an earlier day. Newest wins; the old value never reaches training.
  2. A fact is USED today when today's chat mentions its topic (or restates it).
  3. FADE: a fact unused for `fade_days` days is no longer replayed. It is not deleted from the
     store, and the agent's own notes still hold it; it just stops being trained.
  4. PICK: the night replays at most `cap` old facts, in this order: used today, then ones the
     agent at bedtime gets wrong without notes (its own self-quiz, no answer key), then the most
     recently used. The picked facts join the night as one more episode, so they are quizzed,
     dreamed on and distilled like today's lines; the old kept examples are not replayed.

No answer key is used anywhere here: "used" comes from today's chat, "missed" from the agent's
answer against its own fact sheet.
"""
import json
import os
from dataclasses import asdict, dataclass

from .day import Episode
from .nrem import TEACHER_SYSTEM, generate_batched
from .organize import grounded
from .reward import normalize

MEMORY_ID = "0-memory"          # sorts first: earlier days come before today in the fact log
ASK = "From memory, without looking anything up: what is the {topic}? Answer in a few words."


@dataclass
class Fact:
    topic: str
    value: str
    added: int
    used: int
    # The sentence it came from. The sheet's "topic: value" is often too short to mean anything
    # later: "problems in the apartments ... go to fix@..." became "problems email: fix@..."
    # (pilot v5b, night 1).
    said: str = ""

    def line(self) -> str:
        return f"note: {self.topic}: {self.value}"


def episode(facts: list, context: bool = False, rules: list = ()) -> Episode:
    """context: each fact with the sentence it came from (for the quiz, the dreams and the
    teacher; the fact log takes the bare lines). rules: how-to rules in the user's own words."""
    lines = [f.line() + (f"  [said: {f.said}]" if context and f.said else "") for f in facts]
    return Episode(MEMORY_ID, "\n".join(lines + [f"how we work: {r}" for r in rules]))


def forget_context(facts: list, old_values: list) -> None:
    """A sentence that holds a value replaced since is no longer shown next to its facts."""
    for f in facts:
        if f.said and any(grounded(v, f.said) for v in old_values):
            f.said = ""


def _mentions(fact, text_norm: str, words: set) -> bool:
    """Today's chat names the fact: at least half of its topic's words (stop words aside), or
    its value is in the text."""
    from .organize import _STOP
    t = [w for w in normalize(fact.topic).split() if w not in _STOP]
    if t and sum(w in words for w in t) * 2 >= len(t):
        return True
    v = normalize(fact.value)
    return bool(v) and f" {v} " in f" {text_norm} "


def update(facts: list, sheet: list, day: int, today_text: str) -> list:
    """The store after tonight's fact log. sheet: the fact log's live facts (factlog sheet=).
    Facts from the memory episode keep their history; the rest are new today."""
    old = {(normalize(f.topic), normalize(f.value)): f for f in facts}
    text = normalize(today_text)
    words = set(text.split())
    out, seen = [], set()
    for s in sheet:
        key = (normalize(s["topic"]), normalize(s["value"]))
        if key in seen:
            continue
        seen.add(key)
        prev = old.get(key)                # also when today restated an old fact
        if prev is not None:
            used = day if (s["episode"] != MEMORY_ID or _mentions(prev, text, words)) else prev.used
            out.append(Fact(prev.topic, prev.value, prev.added, used, prev.said))
        else:
            out.append(Fact(s["topic"], s["value"], day, day, s.get("said", "")))
    return out


def missed(gen, facts: list, micro: int = 6) -> set:
    """Indexes of facts the agent (no notes) gets wrong: its answer lacks the value."""
    if not facts:
        return set()
    outs = generate_batched(gen, TEACHER_SYSTEM, [ASK.format(topic=f.topic) for f in facts],
                            micro, max_new_tokens=40)
    return {i for i, (f, o) in enumerate(zip(facts, outs)) if not grounded(f.value, o or "")}


def pick(facts: list, day: int, fade_days: int, cap: int, miss: set = frozenset()) -> tuple:
    """(facts to replay tonight, facts faded). Only facts learned before today are candidates."""
    old = [(i, f) for i, f in enumerate(facts) if f.added < day]
    live = [(i, f) for i, f in old if day - f.used < fade_days]
    faded = [f for i, f in old if day - f.used >= fade_days]
    live.sort(key=lambda x: (x[1].used == day, x[0] in miss, x[1].used, -x[0]), reverse=True)
    return [f for _, f in live[:cap]], faded


def save(path: str, facts: list) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump([asdict(f) for f in facts], fh, indent=1, ensure_ascii=False)


def load(path: str) -> list:
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [Fact(**r) for r in json.load(fh)]
