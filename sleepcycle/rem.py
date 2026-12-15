"""REM / dreaming (paper §3.4): the model writes its own training data from the day.

Per episode, the current model (with the notes in context) samples dreams at temperature, with
a random low-rank expert mixed in per micro-batch. Three kinds of dream:

- implications: restate what the session means going forward (SEAL-style self-edit);
- rehearsal: imagine a future request where this matters and how to handle it;
- connections: how today's notes relate to what the agent already knew (MEMORY.md, if given).

Then: reject dreams the notes don't support (teacher check, no outside labels), score the rest by
how much the model still has to learn from them (loss under the current model, a stand-in for
the paper's per-dream gradient), and keep Top-(k-b) + b random per episode.
"""
from dataclasses import dataclass

from .nrem import MEMORY_SYSTEM, TEACHER_SYSTEM
from .reward import select_dreams

DREAM_KINDS = ("implications", "rehearsal", "connections")

DREAM_PROMPTS = {
    "implications": """<notes>
{notes}
</notes>
List what these notes mean for you going forward: facts about your user, decisions made and
why, preferences, names, numbers, open tasks. One per line, each a full sentence in your own
words, keeping every specific detail exact.""",
    "rehearsal": """<notes>
{notes}
</notes>
Imagine a request your user might give you weeks from now where these notes matter. Write the
request, then exactly how you would handle it, using the specific details from the notes.""",
    "connections": """What you already knew:
<memory>
{memory}
</memory>
Today's notes:
<notes>
{notes}
</notes>
Write how today's notes connect to, extend or update what you already knew. Keep every specific
detail exact.""",
}

# The recall cue the student is trained to answer WITHOUT the notes.
RECALL_CUES = {
    "implications": "What do you remember about your user and your work?",
    "rehearsal": "Think of a future request from your user. How would you handle it, given what "
                 "you know about them and your work?",
    "connections": "How does what you learned recently fit with what you already knew?",
}

GROUND_PROMPT = """<notes>
{notes}
</notes>
<text>
{dream}
</text>
Is every specific claim in <text> supported by <notes>? Answer YES or NO only."""


@dataclass(frozen=True)
class Dream:
    episode_id: str
    kind: str
    text: str

    def example(self) -> dict:
        return {"system": MEMORY_SYSTEM, "prompt": RECALL_CUES[self.kind],
                "completion": self.text, "source": f"rem:{self.kind}"}


def _kinds(prior_memory: str) -> tuple:
    return DREAM_KINDS if prior_memory else DREAM_KINDS[:2]


def dream(gen, episodes: list, cfg, round_idx: int, prior_memory: str = "") -> list:
    """Sample cfg.dreams_per_episode dreams per episode, cycling through the dream kinds."""
    kinds = _kinds(prior_memory)
    jobs = []
    for ep in episodes:
        for i in range(cfg.dreams_per_episode):
            kind = kinds[i % len(kinds)]
            prompt = DREAM_PROMPTS[kind].format(notes=ep.text, memory=prior_memory)
            jobs.append((ep.id, kind, prompt))
    dreams = []
    for b in range(0, len(jobs), max(1, cfg.micro_batch)):
        batch = jobs[b:b + cfg.micro_batch]
        seed = 1 + cfg.seed * 100_003 + round_idx * 10_007 + b   # never 0: 0 means "no expert"
        outs = gen.generate_many(TEACHER_SYSTEM, [j[2] for j in batch],
                                 max_new_tokens=cfg.gen_max_new_tokens,
                                 temperature=cfg.dream_temperature, expert_seed=seed)
        dreams += [Dream(ep_id, kind, out.strip()) for (ep_id, kind, _), out in zip(batch, outs)
                   if out and out.strip()]
    return dreams


def ground_filter(teacher, dreams: list, episodes: list) -> list:
    """Keep dreams the teacher (with the notes) says are fully supported."""
    notes = {e.id: e.text for e in episodes}
    prompts = [GROUND_PROMPT.format(notes=notes[d.episode_id], dream=d.text) for d in dreams]
    verdicts = teacher.generate_many(TEACHER_SYSTEM, prompts, max_new_tokens=4)
    return [d for d, v in zip(dreams, verdicts) if v.strip().upper().startswith("YES")]


def select(gen, dreams: list, k: int, b: int, seed: int = 0) -> list:
    """Per episode: Top-(k-b) by loss under the current model + b random."""
    if not dreams:
        return []
    losses = gen.loss_many([d.example() for d in dreams])
    by_ep = {}
    for d, l in zip(dreams, losses):
        by_ep.setdefault(d.episode_id, ([], []))
        by_ep[d.episode_id][0].append(d)
        by_ep[d.episode_id][1].append(l)
    kept = []
    for i, ep_id in enumerate(sorted(by_ep)):
        ds, ls = by_ep[ep_id]
        kept += select_dreams(ds, ls, k, b, seed=seed + i)
    return kept
