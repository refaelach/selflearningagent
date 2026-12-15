"""WAKE: load the day's short-term memory as a list of episodes.

An episode is one session (or one notes file) as plain text. Supported inputs in a day folder:

- `*.md` / `*.txt`: one file = one episode (daily notes, a pasted transcript).
- `*.jsonl` with `{"role": ..., "content": ...}` per line: one file = one chat session.
- `*.jsonl` with `{"conversations": [{"from": ..., "value": ...}, ...]}` per line (ShareGPT
  style, the common trajectory-export shape): one line = one episode.

Reading the Hermes Agent session store directly is the next step; until then, export the day's
sessions into one of these shapes.
"""
import json
import os
from dataclasses import dataclass

_ROLE_NAMES = {"human": "user", "gpt": "assistant", "system": "system", "tool": "tool",
               "function_call": "assistant", "observation": "tool"}


@dataclass(frozen=True)
class Episode:
    id: str
    text: str


def _render(messages) -> str:
    lines = []
    for m in messages:
        role = m.get("role") or _ROLE_NAMES.get(m.get("from", ""), m.get("from", "?"))
        content = m.get("content", m.get("value", ""))
        if isinstance(content, list):  # content parts
            content = " ".join(p.get("text", "") for p in content if isinstance(p, dict))
        content = (content or "").strip()
        if content and role != "system":
            lines.append(f"{role}: {content}")
    return "\n".join(lines)


def _load_jsonl(path: str, stem: str) -> list:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    if rows and all("conversations" in r for r in rows):
        return [Episode(f"{stem}#{i}", _render(r["conversations"])) for i, r in enumerate(rows)]
    return [Episode(stem, _render(rows))]


def load_day(day_dir: str) -> list:
    """All episodes in a day folder, in file-name order. Empty episodes are dropped."""
    episodes = []
    for name in sorted(os.listdir(day_dir)):
        path = os.path.join(day_dir, name)
        stem, ext = os.path.splitext(name)
        if not os.path.isfile(path):
            continue
        if ext in (".md", ".txt"):
            with open(path, encoding="utf-8") as f:
                episodes.append(Episode(stem, f.read().strip()))
        elif ext == ".jsonl":
            episodes.extend(_load_jsonl(path, stem))
    return [e for e in episodes if e.text]
