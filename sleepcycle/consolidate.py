"""Upward distillation after the dream rounds (paper §3.3 knowledge seeding). Follows
zero-day-proof `rig/dreaming/consolidate.py::ImitationDistiller` and its box wiring
(`cvebench/run_cve.py`: teacher = the dreamed model).

Teacher = the dreamed model WITH the session in its context (the short-term self). It answers the
consolidation prompts (this night's comprehension questions and learned dream requests); a FRESH
student adapter is trained to give those answers WITHOUT the session, together with the replay
from earlier naps, so what the model knew with its notes open is written into the weights.
"""
import re

from .nrem import MEMORY_SYSTEM, TEACHER_SYSTEM, generate_batched
from .reward import normalize

# The teacher answers as the agent normally would, with the notes open: the student learns the
# facts in the agent's own voice, not a one-line quiz voice (run 9: a terse adapter lost the
# preference and new-situation tasks the plain agent passed).
DISTILL_PROMPT = """<notes>
{notes}
</notes>
Your user says:
{request}

Reply to your user as their agent, the way you normally would, with the detail the request
needs. Use the exact details from the notes (if a detail changed, use the latest value). If it
is a task, say what you will do using only details the notes give. Never invent a time, place,
file, name, number or result the notes don't state. Speak as if you simply remember these
details: never mention notes, sessions or where the information came from."""

# Run 10: 53 of 100 teacher answers opened with "According to the session notes, ...". The student
# has no notes at answer time, so that voice teaches it to go looking for a source in its context.
_CITE_LEAD = re.compile(
    r"^\s*(according to|based on|from|as (?:stated|noted|mentioned) in)\s+(?:the\s+)?"
    r"(?:information\s+(?:provided\s+|given\s+)?(?:in\s+)?(?:the\s+)?)?"
    r"(?:[\w-]+\s+){0,2}?notes?(?:\s+(?:provided|given))?\s*,\s*", re.I)
_CITE_ANY = re.compile(r"\b(?:session notes|the notes|my notes|your notes|notes (?:provided|given|say|state))\b",
                       re.I)


def unsourced(text: str):
    """The answer without a leading "According to the notes," clause; None if it still cites notes."""
    raw = text.strip()
    t = _CITE_LEAD.sub("", raw, count=1)
    if not t or _CITE_ANY.search(t):
        return None
    return t if t == raw else t[0].upper() + t[1:]


def distill_examples(teacher, items: list, notes: dict, micro: int = 6,
                     max_new_tokens: int = 384) -> list:
    """items: [(episode_id, prompt)] -> [{"system","prompt","completion"}] from the teacher."""
    seen, uniq = set(), []
    for ep_id, prompt in items:
        k = normalize(prompt)
        if k and k not in seen:
            seen.add(k)
            uniq.append((ep_id, prompt))
    prompts = [DISTILL_PROMPT.format(notes=notes[e], request=p) for e, p in uniq]
    outs = generate_batched(teacher, TEACHER_SYSTEM, prompts, micro,
                            max_new_tokens=max_new_tokens)
    rows = []
    for (e, p), o in zip(uniq, outs):
        c = unsourced(o or "")
        if c:
            rows.append({"system": MEMORY_SYSTEM, "prompt": p, "completion": c, "source": "distill",
                         "episode": e})
    return rows
