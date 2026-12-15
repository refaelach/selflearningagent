"""A minimal agent with a limited context window, with or without the dreamer.

Both agents run the same loop:
- every user turn is answered with the recent turns (the window) shown as session history;
- when the history grows past `window_chars`, the oldest turns are dropped until it is back
  under `keep_frac` of the window (the same eviction for both agents).

The only difference: the dreamer naps right BEFORE turns are dropped. The turns about to fall
out of the window become one episode, and a sleep cycle (night.run_night) consolidates it into
the LoRA adapter. The agent then continues on the updated adapter. A nap whose adapter fails the
gate changes nothing.
"""
import json
import os
from dataclasses import dataclass, field
from typing import Optional

from .night import run_night

AGENT_SYSTEM = ("You are a personal AI agent working with one user on their projects. "
                "Do what they ask, concisely. You have no tools. When asked to do something, "
                "say exactly what you would do: where, when, which system.")


def render(turns: list) -> str:
    return "\n".join(f"user: {u}\nassistant: {a}" for u, a in turns)


def history_prompt(turns: list, message: str) -> str:
    if not turns:
        return message
    return f"Session so far:\n{render(turns)}\n\nNow the user says:\n{message}"


@dataclass
class SessionAgent:
    trainer: object
    cfg: object
    window_chars: int
    dreamer: bool
    work_dir: str
    keep_frac: float = 0.5
    max_new_tokens: int = 320
    turns: list = field(default_factory=list)
    adapter: Optional[str] = None
    replay: list = field(default_factory=list)
    naps: list = field(default_factory=list)
    dropped: int = 0
    sleeper: Optional[object] = None

    @property
    def name(self) -> str:
        return "dreamer" if self.dreamer else "plain"

    def gen(self):
        return self.trainer.generator_with(self.adapter)

    def context(self) -> str:
        return f"Session so far:\n{render(self.turns)}" if self.turns else ""

    def step(self, message: str) -> str:
        reply = self.gen().generate_many(AGENT_SYSTEM, [history_prompt(self.turns, message)],
                                         max_new_tokens=self.max_new_tokens)[0]
        self.turns.append((message, reply))
        self._fit()
        return reply

    def _fit(self):
        if len(render(self.turns)) <= self.window_chars:
            return
        evict = []
        while self.turns and len(render(self.turns)) > self.window_chars * self.keep_frac:
            evict.append(self.turns.pop(0))
        self.dropped += len(evict)
        if self.dreamer and evict:
            self._nap(evict)

    def _nap(self, turns: list):
        if self.sleeper is None:
            self.sleeper = Sleeper(self.trainer, self.cfg, self.work_dir)
        self.sleeper.nap(render(turns), n_turns=len(turns))
        self.adapter, self.replay, self.naps = (self.sleeper.adapter, self.sleeper.replay,
                                                self.sleeper.naps)


@dataclass
class Sleeper:
    """Holds the dreamer's adapter and replay buffer; one nap = one run_night on some text."""
    trainer: object
    cfg: object
    work_dir: str
    adapter: Optional[str] = None
    replay: list = field(default_factory=list)
    naps: list = field(default_factory=list)

    def nap(self, text: str, n_turns: int = 0) -> dict:
        i = len(self.naps)
        day = os.path.join(self.work_dir, f"nap{i}", "episode")
        os.makedirs(day, exist_ok=True)
        with open(os.path.join(day, f"turns-{i}.md"), "w", encoding="utf-8") as f:
            f.write(text)
        rep = run_night(day, os.path.join(self.work_dir, f"nap{i}"), self.trainer, self.cfg,
                        init_adapter=self.adapter, replay=self.replay)
        if rep["slept"]:
            self.adapter = rep["adapter"]
            with open(os.path.join(self.work_dir, f"nap{i}", "kept.jsonl"), encoding="utf-8") as f:
                self.replay = [json.loads(l) for l in f if l.strip()]
        row = {"nap": i, "turns": n_turns, "chars": len(text), "slept": rep["slept"],
               "recall_before": rep["recall_before"], "recall_after": rep["recall_after"]}
        self.naps.append(row)
        return row
