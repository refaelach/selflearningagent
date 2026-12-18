"""REM — dreaming (paper §3.4). Follows zero-day-proof `rig/dreaming/loop.py::dream_seq`.

One round, mapped from the original (attack -> rule) to this use case (request -> reply):

1. DREAM: the comprehension model, with the session in context, imagines future requests from
   the user. Creativity as in the original: a random low-rank expert per micro-batch of 6
   (ExpertPool), forced concept-mixing seeds (request type x session line x twist, every line
   covered before any repeats), and two temperature bands (focused at t, wild at t + 0.4).
2. SELF-EDIT: the current task model, with the session in context, writes the reply it should
   give (the original's "write the rule for the attack").
3. REWARD, self-supervised (the original fired each dream in a sandbox; there is no attacker
   here, so no sandbox):
   - real  = the base model, reading the session, says the reply is fully supported by it;
   - novel = the current task model WITHOUT the session does not already give that reply, and
     the request is not already learned (the original's "current rules don't already block it").
     "Already gives it" = close in letters (the original's Levenshtein) or, with a judge, the
     base model says both answers give the same details (letters alone miss rewordings).
4. SELECT: Top-(k-b) by importance + b random, across the whole round. Importance is the loss
   of the self-edit under the current model: a cheap stand-in for the paper's gradient score.
"""
import random
from dataclasses import dataclass, replace

from .nrem import MEMORY_SYSTEM, TEACHER_SYSTEM, generate_batched
from .reward import imitation_reward, normalize, select_dreams

# The 'unrelated experts' to mix (orig TECHNIQUES / TWISTS, for a general assistant).
REQUEST_TYPES = [
    "a task that depends on this detail",
    "a question whose answer is this detail",
    "a decision where this detail changes what you should do",
    "a message you must write to someone, where this detail matters",
    "scheduling or planning something around this detail",
    "a request that uses an older value of this detail, so you must use the current one",
    "a new situation never discussed, where this detail still decides the right answer",
    "a check that a plan follows the user's rules and preferences",
]
TWISTS = [
    "weeks from now", "phrased vaguely, without naming the detail",
    "combined with a second, unrelated detail from the session",
    "under time pressure", "asked by a teammate on the user's behalf",
    "as a small part of a bigger request", "with a wrong assumption you must correct",
    "in one short line",
]

DREAM_PROMPT = """<notes>
{notes}
</notes>{memory}
Imagine your user sends you a new message weeks from now, after these notes are no longer in
front of you. Make it {kind}, about this line of the notes:
{line}
Twist: {twist}.
Write only the user's message, on one line, starting with "REQUEST:"."""

MEMORY_BLOCK = """
What you already knew before this session:
<memory>
{memory}
</memory>"""

RESPOND_PROMPT = """<notes>
{notes}
</notes>
Your user says:
{request}

Reply to your user as their agent, briefly. Use the exact details from the notes (if a detail
changed, use the latest value). If it is a task, say exactly what you will do: where, when,
which system, who."""

GROUND_PROMPT = """<notes>
{notes}
</notes>
<text>
{dream}
</text>
Is every specific claim in <text> supported by <notes>? Answer YES or NO only."""


SAME_PROMPT = """<reference>
{reference}
</reference>
<answer>
{answer}
</answer>
Does <answer> give the same specific details as <reference> (names, numbers, dates, places)?
Wording does not matter. Answer SAME or DIFFERENT only."""


@dataclass(frozen=True)
class Dream:
    episode_id: str
    request: str
    response: str = ""
    band: str = "focus"

    def example(self) -> dict:
        return {"system": MEMORY_SYSTEM, "prompt": self.request, "completion": self.response,
                "source": f"rem:{self.band}"}


def creative_seeds(lines: list, n: int, rng) -> list:
    """n (request type, line, twist) combinations; every line before any repeats (orig)."""
    lines = [l for l in lines if l.strip()] or ["(the session)"]
    chosen, bag = [], []
    while len(chosen) < max(0, n):
        if not bag:
            bag = lines[:]
            rng.shuffle(bag)
        chosen.append(bag.pop())
    return [(rng.choice(REQUEST_TYPES), line, rng.choice(TWISTS)) for line in chosen]


def parse_request(text: str) -> str:
    text = (text or "").strip()
    for line in text.splitlines():
        if line.strip().upper().startswith("REQUEST:"):
            return line.split(":", 1)[1].strip().strip('"')
    first = next((l.strip() for l in text.splitlines() if l.strip()), "")
    return first.strip('"')


def dream(gen, episodes: list, cfg, round_idx: int, pool=None, prior_memory: str = "") -> list:
    """cfg.dreams_per_round requests: a focused band (n - n//3) at t and a wild band (n//3) at
    min(cap, t + boost); each micro-batch gets its own expert from the pool."""
    rng = random.Random(1000 + round_idx + 7919 * cfg.seed)
    n = max(1, cfg.dreams_per_round)
    eps = list(episodes)
    per_ep = {e.id: creative_seeds(e.text.splitlines(), n, rng) for e in eps}
    jobs = []
    for i in range(n):
        ep = eps[i % len(eps)]
        kind, line, twist = per_ep[ep.id][i // len(eps)]
        band = "wild" if i >= n - n // 3 else "focus"
        mem = MEMORY_BLOCK.format(memory=prior_memory) if prior_memory else ""
        jobs.append((ep.id, band, DREAM_PROMPT.format(notes=ep.text, memory=mem, kind=kind,
                                                       line=line, twist=twist)))
    t = cfg.dream_temperature
    temps = {"focus": t, "wild": min(cfg.wild_temperature_cap, t + cfg.wild_temperature_boost)}
    dreams, seen = [], set()
    for band in ("focus", "wild"):
        bj = [j for j in jobs if j[1] == band]
        for b in range(0, len(bj), max(1, cfg.micro_batch)):
            batch = bj[b:b + cfg.micro_batch]
            seed = None
            if cfg.expert_mode != "off" and pool is not None:
                seed = pool.sample(rng)[1]
            outs = gen.generate_many(TEACHER_SYSTEM, [j[2] for j in batch],
                                     max_new_tokens=cfg.dream_max_new_tokens,
                                     temperature=temps[band], expert_seed=seed)
            for (ep_id, bnd, _), out in zip(batch, outs):
                req = parse_request(out)
                k = normalize(req)
                if req and k not in seen:
                    seen.add(k)
                    dreams.append(Dream(ep_id, req, band=bnd))
    return dreams


def write_responses(gen, dreams: list, episodes: list, cfg) -> list:
    notes = {e.id: e.text for e in episodes}
    prompts = [RESPOND_PROMPT.format(notes=notes[d.episode_id], request=d.request)
               for d in dreams]
    outs = generate_batched(gen, TEACHER_SYSTEM, prompts, cfg.micro_batch,
                            max_new_tokens=cfg.response_max_new_tokens)
    return [replace(d, response=o.strip()) for d, o in zip(dreams, outs) if o and o.strip()]


def ground_filter(judge, dreams: list, episodes: list, micro: int = 6) -> list:
    """real: keep dreams whose reply the judge (with the notes) says is fully supported."""
    notes = {e.id: e.text for e in episodes}
    prompts = [GROUND_PROMPT.format(notes=notes[d.episode_id], dream=d.response)
               for d in dreams]
    verdicts = generate_batched(judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=4)
    return [d for d, v in zip(dreams, verdicts) if v.strip().upper().startswith("YES")]


def novel_filter(current, dreams: list, known: set, threshold: float, micro: int = 6,
                 judge=None) -> list:
    """novel: not already learned, and the current model without the notes doesn't already
    give the reply (close in letters, or, with `judge`, the same details by meaning)."""
    fresh = [d for d in dreams if normalize(d.request) not in known]
    answers = generate_batched(current, MEMORY_SYSTEM, [d.request for d in fresh], micro,
                               max_new_tokens=160)
    left = [(d, a) for d, a in zip(fresh, answers) if imitation_reward(a, d.response) < threshold]
    if judge is None or not left:
        return [d for d, _ in left]
    prompts = [SAME_PROMPT.format(reference=d.response, answer=a) for d, a in left]
    verdicts = generate_batched(judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=4)
    return [d for (d, _), v in zip(left, verdicts) if not v.strip().upper().startswith("SAME")]


def select(current, dreams: list, k: int, b: int, rng) -> list:
    """Top-(k-b) by loss under the current model + b random, across the whole round."""
    if not dreams:
        return []
    losses = current.loss_many([d.example() for d in dreams])
    return select_dreams(dreams, losses, k, b, rng=rng)
