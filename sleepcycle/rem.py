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
     "Already gives it" = the base model judges both answers give the same details (judge.py;
     the original compared letters, which let every dream through).
4. SELECT: Top-(k-b) by importance + b random, across the whole round. Importance is the loss
   of the self-edit under the current model: a cheap stand-in for the paper's gradient score.
"""
import random
from dataclasses import dataclass, replace

from .nrem import MEMORY_SYSTEM, TEACHER_SYSTEM, generate_batched
from . import judge as J
from .experts import RANDOM_EXPERT
from .reward import normalize, select_dreams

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
changed, use the latest value). If it is a task, say what you will do using only details the
notes give. Never invent a time, place, file, name, number or result the notes don't state."""

GROUND_PROMPT = """<notes>
{notes}
</notes>
<text>
{dream}
</text>
Is every specific claim in <text> supported by <notes>, with the current value of any detail
that changed later? Answer YES or NO only."""

LATER_BLOCK = """

Later the same day (newer; where a line here changes a detail above, this is the current value):
{later}"""

FACT_PROMPT = """<line>
{line}
</line>
Does this line tell you something specific about this user, their work, their team or their
rules: a fact, decision, preference or change you would need to remember later? A generic
request or a general-knowledge question is NO. Answer YES or NO only."""


def with_later(episodes: list) -> dict:
    """episode id -> its notes plus every later episode's lines, so a check or reply written
    from an early episode sees the details that changed after it (the latest value wins)."""
    eps = list(episodes)
    out = {}
    for i, e in enumerate(eps):
        later = "\n".join(x.text for x in eps[i + 1:] if x.text.strip())
        out[e.id] = e.text + (LATER_BLOCK.format(later=later) if later else "")
    return out


def fact_lines(judge, episodes: list, micro: int = 6) -> dict:
    """episode id -> the lines worth dreaming about: the base model says each states something
    specific to remember (small talk and general-knowledge requests are dropped)."""
    jobs = [(e.id, l) for e in episodes for l in e.text.splitlines() if l.strip()]
    verdicts = generate_batched(judge, TEACHER_SYSTEM, [FACT_PROMPT.format(line=l) for _, l in jobs],
                                micro, max_new_tokens=4)
    out = {e.id: [] for e in episodes}
    for (ep_id, line), v in zip(jobs, verdicts):
        if v.strip().upper().startswith("YES"):
            out[ep_id].append(line)
    return out


@dataclass(frozen=True)
class Dream:
    episode_id: str
    request: str
    response: str = ""
    band: str = "focus"
    expert: str = "none"           # which weight-noise expert dreamed it (for the dream log)
    temperature: float = 0.0

    def log_row(self, fate: str) -> dict:
        """One line of the dream log: every dream, with why it was kept or dropped."""
        return {"episode": self.episode_id, "band": self.band, "expert": self.expert,
                "temperature": self.temperature, "request": self.request,
                "reply": self.response, "fate": fate}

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
            line = line.split(":", 1)[1].strip()
            while line.lstrip('"').upper().startswith("REQUEST:"):   # the 24B writes it twice
                line = line.split(":", 1)[1].strip()
            return line.strip('"')
    first = next((l.strip() for l in text.splitlines() if l.strip()), "")
    return first.strip('"')


def dream(gen, episodes: list, cfg, round_idx: int, pool=None, prior_memory: str = "",
          lines: dict = None) -> list:
    """cfg.dreams_per_round requests: a focused band (n - n//3) at t and a wild band (n//3) at
    min(cap, t + boost); each micro-batch gets its own expert from the pool. `lines` (episode
    id -> lines) limits the dream seeds to those lines; episodes with none are skipped."""
    rng = random.Random(1000 + round_idx + 7919 * cfg.seed)
    n = max(1, cfg.dreams_per_round)
    eps = list(episodes)
    if lines is not None and any(lines.get(e.id) for e in eps):
        eps = [e for e in eps if lines.get(e.id)]
    src = {e.id: (lines.get(e.id) if lines is not None and lines.get(e.id)
                  else e.text.splitlines()) for e in eps}
    per_ep = {e.id: creative_seeds(src[e.id], n, rng) for e in eps}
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
            seed, label = None, "none"
            if cfg.expert_mode != "off" and pool is not None:
                handle, seed = pool.sample(rng)
                label = f"{'random' if handle == RANDOM_EXPERT else 'learned'}:{seed}"
            outs = gen.generate_many(TEACHER_SYSTEM, [j[2] for j in batch],
                                     max_new_tokens=cfg.dream_max_new_tokens,
                                     temperature=temps[band], expert_seed=seed)
            for (ep_id, bnd, _), out in zip(batch, outs):
                req = parse_request(out)
                k = normalize(req)
                if req and k not in seen:
                    seen.add(k)
                    dreams.append(Dream(ep_id, req, band=bnd, expert=label,
                                        temperature=temps[band]))
    return dreams


def write_responses(gen, dreams: list, episodes: list, cfg) -> list:
    notes = with_later(episodes)
    prompts = [RESPOND_PROMPT.format(notes=notes[d.episode_id], request=d.request)
               for d in dreams]
    outs = generate_batched(gen, TEACHER_SYSTEM, prompts, cfg.micro_batch,
                            max_new_tokens=cfg.response_max_new_tokens)
    return [replace(d, response=o.strip()) for d, o in zip(dreams, outs) if o and o.strip()]


def ground_filter(judge, dreams: list, episodes: list, micro: int = 6) -> list:
    """real: keep dreams whose reply the judge (with the notes and everything said later that
    day) says is fully supported and current."""
    notes = with_later(episodes)
    prompts = [GROUND_PROMPT.format(notes=notes[d.episode_id], dream=d.response)
               for d in dreams]
    verdicts = generate_batched(judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=4)
    return [d for d, v in zip(dreams, verdicts) if v.strip().upper().startswith("YES")]


def supported(judge, items: list, episodes: list, micro: int = 6) -> list:
    """items: [(episode_id, text)] -> [bool]: is the text fully supported by its episode's
    (current) notes and everything said later that day? The same check as for dreams."""
    notes = with_later(episodes)
    prompts = [GROUND_PROMPT.format(notes=notes.get(e, ""), dream=t) for e, t in items]
    verdicts = generate_batched(judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=4)
    return [v.strip().upper().startswith("YES") for v in verdicts]


def novel_filter(current, dreams: list, known: set, judge, micro: int = 6) -> list:
    """novel: not already learned, and the current model without the notes doesn't already
    give the reply (the judge says its answer gives the same details)."""
    fresh = [d for d in dreams if normalize(d.request) not in known]
    answers = generate_batched(current, MEMORY_SYSTEM, [d.request for d in fresh], micro,
                               max_new_tokens=160)
    same = J.same_details(judge, [d.response for d in fresh], answers, micro)
    return [d for d, s in zip(fresh, same) if not s]


def drop_claims(judge, dreams: list, micro: int = 6) -> list:
    """Dreams whose reply does not claim an action the agent should have done with a tool."""
    claims = J.claims_action(judge, [d.response for d in dreams], micro)
    return [d for d, c in zip(dreams, claims) if not c]


def drop_gate_questions(judge, dreams: list, holdout: list, micro: int = 6) -> list:
    """Never train on a gate question, even reworded: drop a dream the judge says asks the same
    as a held-out probe from its episode."""
    held = {}
    for p in holdout:
        held.setdefault(p.episode_id, []).append(p.question)
    pairs = [(i, q) for i, d in enumerate(dreams) for q in held.get(d.episode_id, [])]
    same = J.same_question(judge, [(dreams[i].request, q) for i, q in pairs], micro)
    hit = {i for (i, _), s in zip(pairs, same) if s}
    return [d for i, d in enumerate(dreams) if i not in hit]


def dream_log(dreamt, dreams, edits, real, ungated, novel, chosen, told=None) -> list:
    """Every dream of a round with its fate, in pipeline order: gate question (word for word),
    no reply, not real (unsupported by the notes), gate question (same meaning), not novel
    (already known), not selected, selected. told: the real dreams left after drop_claims (when
    it ran); the rest are "says it acted"."""
    key = lambda d: normalize(d.request)  # noqa: E731  (requests are unique within a round)
    stages = [("gate question", {key(d) for d in dreams}), ("no reply", {key(d) for d in edits}),
              ("not real", {key(d) for d in real}),
              *([("says it acted", {key(d) for d in told})] if told is not None else []), ("gate question", {key(d) for d in ungated}),
              ("not novel", {key(d) for d in novel}), ("not selected", {key(d) for d in chosen})]
    final = {key(d): d for d in edits}
    rows = []
    for d in dreamt:
        d = final.get(key(d), d)
        fate = next((name for name, passed in stages if key(d) not in passed), "selected")
        rows.append(d.log_row(fate))
    return rows


def select(current, dreams: list, k: int, b: int, rng) -> list:
    """Top-(k-b) by loss under the current model + b random, across the whole round."""
    if not dreams:
        return []
    losses = current.loss_many([d.example() for d in dreams])
    return select_dreams(dreams, losses, k, b, rng=rng)
