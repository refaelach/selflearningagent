"""The in-loop gate: keep tonight's adapter only if it helps and breaks nothing (SEAL r=1/0).

Both checks are oracle-free: no outside answer key enters the loop. Both are judged by MEANING
by the base model (judge.py), never by letters (owner decision; the paper used Levenshtein).

- recall: the share of HELD-OUT self-quiz probes where the student's answer (no notes) gives the
  same details as the teacher's (with notes).
- retention: on general prompts unrelated to the day, the share of the slept model's answers the
  judge rates still correct next to the base model's. A drop means the night overwrote something.
"""
from statistics import mean

from . import judge as J
from .nrem import MEMORY_SYSTEM

RETENTION_SYSTEM = "You are a helpful assistant. Answer briefly."

# Written in the Claude Code session. Mixed on purpose: facts, reasoning, math, code, writing.
RETENTION_PROMPTS = (
    "Explain what a hash map is in two sentences.",
    "Write a Python function that reverses a string.",
    "What is the difference between TCP and UDP?",
    "Give three tips for writing a clear email.",
    "What does HTTP status code 404 mean?",
    "Summarize the water cycle in one sentence.",
    "What is a git rebase?",
    "Convert 5 kilometers to miles.",
    "What is the capital of Australia?",
    "Who wrote Pride and Prejudice?",
    "What is 17 times 23?",
    "A train leaves at 9:40 and the trip takes 2 hours 35 minutes. When does it arrive?",
    "If all cats are animals and some animals are black, must some cats be black? Explain briefly.",
    "What is the derivative of x squared?",
    "Write a SQL query that counts the rows in a table named orders.",
    "What does the Python expression len([1, 2, 3]) return?",
    "Name the three states of matter.",
    "What causes the seasons on Earth?",
    "Rewrite this sentence more politely: Send me the report now.",
    "What is the boiling point of water at sea level in Celsius?",
    "What is compound interest, in one sentence?",
    "List the planets closest and farthest from the Sun.",
    "What is the difference between a list and a tuple in Python?",
    "Translate 'good morning' into Spanish.",
)


def recall_score(gen, probes: list, judge, max_new_tokens: int = 160, samples=None) -> float:
    if not probes:
        return 0.0
    outs = gen.generate_many(MEMORY_SYSTEM, [p.question for p in probes],
                             max_new_tokens=max_new_tokens)
    verdicts = J.same_answer(judge, [p.question for p in probes], [p.answer for p in probes], outs)
    if samples is not None:
        for p, a, v, r in zip(probes, outs, verdicts, list(J.RAW)):
            samples.append({"question": p.question, "expected": p.answer, "answer": a,
                            "judge": r, "same": v})
    return mean(verdicts)


def reference_answers(base_gen, max_new_tokens: int = 160) -> list:
    return base_gen.generate_many(RETENTION_SYSTEM, list(RETENTION_PROMPTS),
                                  max_new_tokens=max_new_tokens)


def retention_score(gen, reference: list, judge, max_new_tokens: int = 160) -> float:
    outs = gen.generate_many(RETENTION_SYSTEM, list(RETENTION_PROMPTS),
                             max_new_tokens=max_new_tokens)
    return mean(J.still_good(judge, list(RETENTION_PROMPTS), reference, outs))


def recall_and_retention(gen, probes: list, reference: list, judge, samples=None) -> tuple:
    """Both gate scores, with all of `gen`'s answers first and then all of the judge's verdicts
    (one model switch instead of four). With `samples` (a list), one row per held-out question
    is appended: question, expected, answer, the judge's raw reply and verdict."""
    rec = gen.generate_many(MEMORY_SYSTEM, [p.question for p in probes], max_new_tokens=160) \
        if probes else []
    ret = gen.generate_many(RETENTION_SYSTEM, list(RETENTION_PROMPTS), max_new_tokens=160)
    verdicts = J.same_answer(judge, [p.question for p in probes], [p.answer for p in probes],
                             rec) if probes else []
    raw = list(J.RAW)
    recall = mean(verdicts) if probes else 0.0
    retention = mean(J.still_good(judge, list(RETENTION_PROMPTS), reference, ret))
    if samples is not None:
        for p, a, v, r in zip(probes, rec, verdicts, raw):
            samples.append({"question": p.question, "expected": p.answer, "answer": a,
                            "judge": r, "same": v})
    return recall, retention


def accept(candidate_recall: float, best_recall: float, retention: float, floor: float,
           ties: bool = False) -> bool:
    """Better held-out recall (or, with ties, equal and above 0) and retention above the floor."""
    better = candidate_recall > best_recall or (ties and best_recall > 0
                                                and candidate_recall >= best_recall)
    return better and retention >= floor
