"""The report card: grade answers against a human-written answer key.

Used only to judge an experiment AFTER the fact, never inside the sleep loop. The key is written
by the developer (in a Claude Code session), never by the model being tested.

Key format (JSON list): {"id", "question", "accept": [accepted answers, any one counts]}.
An answer is correct if any accepted answer appears in it (case and punctuation ignored).
"""
import json

from .reward import normalize


def load_key(path: str) -> list:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def is_correct(answer: str, accept: list) -> bool:
    a = f" {normalize(answer)} "
    return any(f" {normalize(x)} " in a for x in accept if normalize(x))


def grade(gen, key: list, system: str, context: str = "", max_new_tokens: int = 96) -> dict:
    """Ask every question (optionally with `context` prepended), grade, return a summary."""
    prompts = [(f"{context}\n\n{q['question']}" if context else q["question"]) for q in key]
    outs = gen.generate_many(system, prompts, max_new_tokens=max_new_tokens)
    rows = [{"id": q["id"], "question": q["question"], "answer": o,
             "correct": is_correct(o, q["accept"])} for q, o in zip(key, outs)]
    n_ok = sum(r["correct"] for r in rows)
    return {"correct": n_ok, "total": len(rows), "accuracy": n_ok / len(rows) if rows else 0.0,
            "rows": rows}
