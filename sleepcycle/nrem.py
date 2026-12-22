"""DEEP SLEEP (NREM): comprehension, the paper's knowledge seeding. Follows zero-day-proof
`rig/dreaming/comprehend.py`.

Before dreaming, the BASE model reads the session (it is in its context) and writes grounded
question -> answer pairs about it, walking the session `comprehend_batch` lines at a time so
every part is covered (the original walks every endpoint in batches of 12, at temperature 0.4).
These pairs train a SEPARATE comprehension adapter, used only to generate dreams: REM then
dreams from a model that already knows the session.

A share of the pairs is held out and never trained on: that is the in-loop gate (gate.py).
`findings_to_replay` turns a cycle's confirmed dreams into comprehension replay for the
re-sleep (orig findings_to_replay).
"""
import random
import re
from dataclasses import dataclass, replace

from .reward import normalize

# What the student is asked later, without the notes.
# No "be short": run 9's adapter, trained on one-line answers under "Be short and specific",
# made the agent terse in every reply and lost 12 exam tasks it had passed with notes only.
MEMORY_SYSTEM = ("You are a personal AI agent. Answer from what you remember about your user "
                 "and your shared work.")

# The model with the notes open (comprehension, self-edits, grounding).
TEACHER_SYSTEM = "You read your own session notes carefully and quote details exactly."

PROBE_PROMPT = """Here are your notes from one of your sessions:
<notes>
{notes}
</notes>

Focus on these lines of the notes:
<focus>
{focus}
</focus>

For every specific detail in the focus lines (names, decisions, preferences, numbers, dates,
places, reasons, changes to earlier details, and how things are done: who to ask or write to for
what, which system to use, what has to come first), write a short question someone could ask you LATER,
without these notes in front of you, and answer it from the notes only. If a detail was changed
later in the notes, answer with the latest value. Use exactly this format, nothing else:
Q: <question>
A: <answer>"""

_QA = re.compile(r"^\s*Q\s*[:.]\s*(.+?)\s*\n\s*A\s*[:.]\s*(.+?)\s*$", re.M)


@dataclass(frozen=True)
class Probe:
    episode_id: str
    question: str
    answer: str

    def example(self) -> dict:
        return {"system": MEMORY_SYSTEM, "prompt": self.question, "completion": self.answer,
                "source": "nrem"}


def parse_qa(text: str) -> list:
    """(question, answer) pairs from 'Q: ... / A: ...' text; blanks and duplicates dropped."""
    seen, out = set(), []
    for q, a in _QA.findall(text or ""):
        q, a = q.strip(), a.strip()
        if q and a and q.lower() not in seen:
            seen.add(q.lower())
            out.append((q, a))
    return out


def line_batches(text: str, size: int) -> list:
    lines = [l for l in (text or "").splitlines() if l.strip()]
    size = max(1, size)
    return [lines[i:i + size] for i in range(0, len(lines), size)]


def generate_batched(gen, system, prompts, micro, **kw) -> list:
    """generate_many in micro-batches, so a long session never becomes one giant batch."""
    out = []
    for i in range(0, len(prompts), max(1, micro)):
        out += gen.generate_many(system, prompts[i:i + micro], **kw)
    return out


def comprehend(gen, episodes: list, cfg) -> list:
    """Probes covering every line of every episode (one call per batch of lines)."""
    from .rem import with_later        # late import: rem imports this module
    notes = with_later(episodes)
    jobs = [(ep, PROBE_PROMPT.format(notes=notes[ep.id], focus="\n".join(batch)))
            for ep in episodes for batch in line_batches(ep.text, cfg.comprehend_batch)]
    outs = generate_batched(gen, TEACHER_SYSTEM, [p for _, p in jobs], cfg.micro_batch,
                            max_new_tokens=cfg.max_new_tokens,
                            temperature=cfg.comprehend_temperature)
    probes, seen = [], set()
    for (ep, _), text in zip(jobs, outs):
        for q, a in parse_qa(text):
            key = (ep.id, normalize(q))
            if key not in seen:
                seen.add(key)
                probes.append(Probe(ep.id, q, a))
    return probes


def split_probes(probes: list, holdout_frac: float, seed: int = 0, min_hold: int = 0,
                 max_frac: float = 0.4) -> tuple:
    """(train, holdout), split per episode so every episode is represented in the gate. With
    min_hold, more are held out (one per episode in turn) until min_hold or max_frac of all."""
    rnd = random.Random(seed)
    by_ep = {}
    for p in probes:
        by_ep.setdefault(p.episode_id, []).append(p)
    rest, hold = {}, []
    for ep_id in sorted(by_ep):
        ps = list(by_ep[ep_id])
        rnd.shuffle(ps)
        k = int(round(len(ps) * holdout_frac)) if len(ps) > 1 else 0
        hold += ps[:k]
        rest[ep_id] = ps[k:]
    cap = int(len(probes) * max_frac)
    while len(hold) < min(min_hold, cap):
        moved = False
        for ep_id in sorted(rest):
            if len(rest[ep_id]) > 1 and len(hold) < min(min_hold, cap):
                hold.append(rest[ep_id].pop(0))
                moved = True
        if not moved:
            break
    train = [p for ep_id in sorted(rest) for p in rest[ep_id]]
    return train, hold


REWORD_PROMPT = """<question>
{question}
</question>
<answer>
{answer}
</answer>
Ask for the same information in different words, as a coworker would in a chat. The answer must stay
exactly the same, and must not appear in the question. Reply with the new question only."""


def reword_holdout(gen, hold: list, taken: set, micro: int = 6) -> tuple:
    """(originals to teach, gate questions). Each held-out question gets a second wording from the
    base model; the original joins training and the new wording gates. A rewording that repeats a
    training question, gives the answer away or asks something else (by the base model's own
    judgement) is not used: that question stays held out as it is, untaught."""
    from . import judge as J           # late import: judge imports this module
    outs = generate_batched(gen, TEACHER_SYSTEM, [REWORD_PROMPT.format(question=p.question,
                            answer=p.answer) for p in hold], micro, max_new_tokens=80)
    new = [(o.strip().splitlines() or [""])[0].strip().strip('"') for o in outs]
    used = set(taken) | {normalize(p.question) for p in hold}
    ok = []
    for p, q in zip(hold, new):
        k = normalize(q)
        gives_away = normalize(p.answer) in k and normalize(p.answer) not in normalize(p.question)
        ok.append(bool(k) and k not in used and not gives_away)
        used.add(k)
    same = iter(J.same_question(gen, [(p.question, q) for p, q, o in zip(hold, new, ok) if o], micro))
    ok = [o and next(same) for o in ok]
    teach = [p for p, o in zip(hold, ok) if o]
    return teach, [replace(p, question=q) if o else p for p, q, o in zip(hold, new, ok)]


def comprehension_examples(probes: list) -> list:
    return [dict(p.example(), source="nrem") for p in probes]


def findings_to_replay(dreams: list) -> list:
    """A cycle's confirmed (grounded + novel) dreams -> comprehension replay for the re-sleep,
    de-duplicated by request (orig findings_to_replay)."""
    out, seen = [], set()
    for d in dreams:
        k = normalize(d.request)
        if k and k not in seen:
            seen.add(k)
            out.append({"system": MEMORY_SYSTEM, "prompt": d.request, "completion": d.response,
                        "source": "replay"})
    return out
