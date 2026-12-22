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
    """Holds the dreamer's adapter, replay buffer and expert pool across naps; one nap = one
    run_night on some text. A failed nap is recorded (with its error) and changes nothing."""
    trainer: object
    cfg: object
    work_dir: str
    adapter: Optional[str] = None
    replay: list = field(default_factory=list)
    naps: list = field(default_factory=list)
    pool: Optional[object] = None
    memory: Optional[list] = None     # long-term facts across nights (None: single nights)
    day: int = 0                      # nights slept with long-term memory
    rules: Optional[dict] = None      # how-to rules and contacts across nights (rulepractice.py)

    def nap(self, text, n_turns: int = 0, tool_examples: list = None,
            behavior_probes: list = None) -> dict:
        """text: one episode, or a list of episodes (each judged and dreamed on its own).
        tool_examples: the day's tool calls that worked (toolpractice.py), or None."""
        i = len(self.naps)                    # every attempt gets its own folder and row
        parts = [text] if isinstance(text, str) else [t for t in text if t]
        text = "\n".join(parts)
        if self.pool is None:
            from .experts import ExpertPool
            self.pool = ExpertPool(p_random=self.cfg.sleep.expert_p_random)
        night = os.path.join(self.work_dir, f"nap{i}")
        day = os.path.join(night, "episode")
        os.makedirs(day, exist_ok=True)
        for j, part in enumerate(parts):
            name = f"turns-{i}.md" if len(parts) == 1 else f"turns-{i}-{j:02d}.md"
            with open(os.path.join(day, name), "w", encoding="utf-8") as f:
                f.write(part)
        row = {"nap": i, "turns": n_turns, "chars": len(text), "episodes": len(parts),
               "slept": False,
               "recall_before": None, "recall_after": None}
        try:
            rep = run_night(day, night, self.trainer, self.cfg, init_adapter=self.adapter,
                            replay=self.replay, expert_pool=self.pool, memory=self.memory,
                            day=self.day, tool_examples=tool_examples,
                            behavior_probes=behavior_probes, rules_known=self.rules)
        except Exception as e:                # never leave the agent half-updated
            import traceback
            traceback.print_exc()
            row["error"] = f"{type(e).__name__}: {e}"
            row["traceback"] = traceback.format_exc()[-2000:]
            self.naps.append(row)
            return row
        rules = os.path.join(night, "rules.json")
        if os.path.exists(rules):
            with open(rules, encoding="utf-8") as f:
                self.rules = json.load(f)
        if self.memory is not None:           # the store is kept whether or not the gate passed
            from .longterm import load
            self.memory = load(os.path.join(night, "longterm.json"))
            self.day += 1
            row["longterm"] = rep.get("longterm")
        if rep["slept"]:
            self.adapter = rep["adapter"]
        # Also after a rejected night: its tool calls and rule practice come back tomorrow.
        with open(os.path.join(night, "kept.jsonl"), encoding="utf-8") as f:
            self.replay = [json.loads(l) for l in f if l.strip()]
        row.update(slept=rep["slept"], recall_before=rep["recall_before"],
                   recall_after=rep["recall_after"])
        self.naps.append(row)
        return row
