"""Imitation reward and dream selection (pure Python, no torch).

- `imitation_reward`: the paper's Learning-to-Imitate score, a blend of absolute (Levenshtein)
  and optional semantic similarity between the student's answer and the teacher's. Ported from
  zero-day-proof `rig/dreaming/consolidate.py`.
- `select_dreams`: the paper's dream selection (§3.4): keep Top-(k-b) by importance plus b
  random for diversity.
"""
import random
import re


def normalize(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a or not b:
        return len(a) or len(b)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def levenshtein_similarity(a: str, b: str) -> float:
    """1.0 identical, 0.0 maximally different (normalized by the longer string)."""
    if not a and not b:
        return 1.0
    return 1.0 - levenshtein(a, b) / max(len(a), len(b))


def imitation_reward(student: str, teacher: str, semantic_fn=None, gamma: float = 0.0) -> float:
    """gamma weights the semantic term; gamma=0 is Levenshtein-only on normalized text."""
    lev = levenshtein_similarity(normalize(student), normalize(teacher))
    if gamma <= 0 or semantic_fn is None:
        return lev
    return (1 - gamma) * lev + gamma * float(semantic_fn(student, teacher))


def select_dreams(dreams: list, scores: list, k: int, b: int, seed: int = 0, rng=None) -> list:
    """Top-(k-b) by score, plus b drawn at random from the rest. Order: chosen top first.
    Pass `rng` to share one random stream across rounds (orig: one Random(42) per night)."""
    if k <= 0 or not dreams:
        return []
    if len(dreams) <= k:
        return list(dreams)
    b = max(0, min(b, k))
    order = sorted(range(len(dreams)), key=lambda i: scores[i], reverse=True)
    top = order[: k - b]
    rest = order[k - b:]
    rnd = rng or random.Random(seed)
    extra = rnd.sample(rest, min(b, len(rest)))
    return [dreams[i] for i in top + extra]
