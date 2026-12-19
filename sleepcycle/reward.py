"""Dream selection and text normalization (pure Python, no torch).

No letter-based scoring here on purpose: the paper's Levenshtein imitation score was removed
(owner decision, 2026-12-18). Answers are compared by meaning in judge.py.

- `normalize`: lowercase/strip punctuation, only for exact de-duplication of identical texts.
- `select_dreams`: the paper's dream selection (§3.4): keep Top-(k-b) by importance plus b
  random for diversity.
"""
import random
import re


def normalize(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[^a-z0-9\u05d0-\u05ea\s]", " ", text)   # Hebrew letters are kept
    return re.sub(r"\s+", " ", text).strip()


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
