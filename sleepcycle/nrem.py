"""NREM / deep sleep: knowledge seeding (the paper's upward distillation, §3.3).

Teacher = the model WITH the day's episode in its context. It writes probe questions about the
episode and answers them from the notes (a self-quiz: no labels, no outside answer key).
Student = the same model WITHOUT the notes. It is trained to give the teacher's answers, so
what the model knew with its notes open is written into the adapter.

A share of the probes is held out and never trained on: that is the in-loop gate (gate.py).
"""
import random
import re
from dataclasses import dataclass

MEMORY_SYSTEM = ("You are a personal AI agent. Answer from what you remember about your user "
                 "and your shared work. Be short and specific.")

TEACHER_SYSTEM = "You read your own session notes carefully and quote details exactly."

PROBE_PROMPT = """Here are your notes from one of today's sessions:
<notes>
{notes}
</notes>

Write {n} short questions someone could ask you LATER, without these notes in front of you,
about specific details in them: names, decisions, preferences, numbers, dates, reasons.
Answer each from the notes only. Use exactly this format, nothing else:
Q: <question>
A: <answer>"""

_QA = re.compile(r"^\s*Q\s*[:.]\s*(.+?)\s*\n\s*A\s*[:.]\s*(.+?)\s*$", re.M)


@dataclass(frozen=True)
class Probe:
    episode_id: str
    question: str
    answer: str


def parse_qa(text: str) -> list:
    """(question, answer) pairs from 'Q: ... / A: ...' text; blanks and duplicates dropped."""
    seen, out = set(), []
    for q, a in _QA.findall(text or ""):
        q, a = q.strip(), a.strip()
        if q and a and q.lower() not in seen:
            seen.add(q.lower())
            out.append((q, a))
    return out


def self_quiz(teacher, episodes: list, n: int, max_new_tokens: int = 512) -> list:
    prompts = [PROBE_PROMPT.format(notes=e.text, n=n) for e in episodes]
    outs = teacher.generate_many(TEACHER_SYSTEM, prompts, max_new_tokens=max_new_tokens)
    probes = []
    for ep, text in zip(episodes, outs):
        probes += [Probe(ep.id, q, a) for q, a in parse_qa(text)[:n]]
    return probes


def split_probes(probes: list, holdout_frac: float, seed: int = 0) -> tuple:
    """(train, holdout), split per episode so every episode is represented in the gate."""
    rnd = random.Random(seed)
    by_ep = {}
    for p in probes:
        by_ep.setdefault(p.episode_id, []).append(p)
    train, hold = [], []
    for ep_id in sorted(by_ep):
        ps = list(by_ep[ep_id])
        rnd.shuffle(ps)
        k = int(round(len(ps) * holdout_frac)) if len(ps) > 1 else 0
        hold += ps[:k]
        train += ps[k:]
    return train, hold


def seed_examples(probes: list) -> list:
    return [{"system": MEMORY_SYSTEM, "prompt": p.question, "completion": p.answer,
             "source": "nrem"} for p in probes]
