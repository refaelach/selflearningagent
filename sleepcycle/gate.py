"""The in-loop gate: keep tonight's adapter only if it helps and breaks nothing (SEAL r=1/0).

Both checks are oracle-free: no outside answer key enters the loop.

- recall: on the HELD-OUT self-quiz probes, how close the student's answers (no notes) are to
  the teacher's (with notes). Imitation reward, the paper's Learning-to-Imitate score.
- retention: on general prompts unrelated to the day, how close the slept model's answers are to
  the base model's. A drop means the night overwrote something it shouldn't have.
"""
from statistics import mean

from .nrem import MEMORY_SYSTEM
from .reward import imitation_reward

RETENTION_SYSTEM = "You are a helpful assistant. Answer briefly."

RETENTION_PROMPTS = (
    "Explain what a hash map is in two sentences.",
    "Write a Python function that reverses a string.",
    "What is the difference between TCP and UDP?",
    "Give three tips for writing a clear email.",
    "What does HTTP status code 404 mean?",
    "Summarize the water cycle in one sentence.",
    "What is a git rebase?",
    "Convert 5 kilometers to miles.",
)


def recall_score(gen, probes: list, max_new_tokens: int = 96) -> float:
    if not probes:
        return 0.0
    outs = gen.generate_many(MEMORY_SYSTEM, [p.question for p in probes],
                             max_new_tokens=max_new_tokens)
    return mean(imitation_reward(o, p.answer) for o, p in zip(outs, probes))


def reference_answers(base_gen, max_new_tokens: int = 160) -> list:
    return base_gen.generate_many(RETENTION_SYSTEM, list(RETENTION_PROMPTS),
                                  max_new_tokens=max_new_tokens)


def retention_score(gen, reference: list, max_new_tokens: int = 160) -> float:
    outs = gen.generate_many(RETENTION_SYSTEM, list(RETENTION_PROMPTS),
                             max_new_tokens=max_new_tokens)
    return mean(imitation_reward(o, r) for o, r in zip(outs, reference))


def accept(candidate_recall: float, best_recall: float, retention: float, floor: float) -> bool:
    return candidate_recall > best_recall and retention >= floor
