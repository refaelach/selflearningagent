"""Broad general-knowledge check: a fixed sample of MMLU (human-written, 57 subjects).

Same questions for every model, greedy answers, paired McNemar against the base model.
Only the multiple-choice letter is graded. The `datasets` import is inside load_mmlu, so
tests need no network or torch.
"""
import random
import re

LETTERS = "ABCD"
SYSTEM = "Answer the multiple-choice question with the letter of the correct option only."
_LETTER = re.compile(r"(?<![A-Za-z])\(?([ABCD])\)?(?![A-Za-z])")


def sample(rows: list, n: int, seed: int = 0) -> list:
    """Spread n questions evenly over subjects (round robin), fixed by the seed."""
    by = {}
    for i, r in enumerate(rows):
        by.setdefault(r["subject"], []).append((i, r))
    rng = random.Random(seed)
    queues = []
    for subj in sorted(by):
        items = by[subj][:]
        rng.shuffle(items)
        queues.append(items)
    out = []
    while len(out) < n and any(queues):
        for q in queues:
            if q and len(out) < n:
                i, r = q.pop()
                out.append({"id": f"{r['subject']}-{i}", "subject": r["subject"],
                            "question": r["question"], "choices": list(r["choices"]),
                            "answer": int(r["answer"])})
    return out


def load_mmlu(n: int, seed: int = 0, split: str = "test") -> list:
    """split="test" is the report card; "validation" feeds the in-loop drift check."""
    from datasets import load_dataset
    return sample(list(load_dataset("cais/mmlu", "all", split=split)), n, seed)


def agreement(rows: list, base_rows: list) -> float:
    """Share of questions where both picked the same letter (no answer key used)."""
    base = {r["id"]: r["pick"] for r in base_rows}
    same = [r["pick"] == base[r["id"]] for r in rows if r["id"] in base]
    return sum(same) / len(same) if same else 1.0


def prompt(item: dict) -> str:
    opts = "\n".join(f"{L}. {c}" for L, c in zip(LETTERS, item["choices"]))
    return f"{item['question']}\n{opts}\nAnswer:"


def parse_letter(text: str):
    m = _LETTER.search((text or "").strip())
    return m.group(1) if m else None


def score(gen, items: list, max_new_tokens: int = 8, batch: int = 32) -> dict:
    """Batches of `batch` questions: all 570 at once ran the GPU out of memory."""
    prompts = [prompt(q) for q in items]
    outs = []
    for i in range(0, len(prompts), batch):
        outs += gen.generate_many(SYSTEM, prompts[i:i + batch], max_new_tokens=max_new_tokens)
    rows = []
    for q, o in zip(items, outs):
        pick = parse_letter(o)
        rows.append({"id": q["id"], "subject": q["subject"], "answer": o, "pick": pick,
                     "correct": pick == LETTERS[q["answer"]]})
    ok = sum(r["correct"] for r in rows)
    return {"correct": ok, "total": len(rows), "accuracy": ok / len(rows) if rows else 0.0,
            "unparsed": sum(r["pick"] is None for r in rows), "rows": rows}
