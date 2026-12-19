"""Upward distillation after the dream rounds (paper §3.3 knowledge seeding). Follows
zero-day-proof `rig/dreaming/consolidate.py::ImitationDistiller` and its box wiring
(`cvebench/run_cve.py`: teacher = the dreamed model).

Teacher = the dreamed model WITH the session in its context (the short-term self). It answers the
consolidation prompts (this night's comprehension questions and learned dream requests); a FRESH
student adapter is trained to give those answers WITHOUT the session, together with the replay
from earlier naps, so what the model knew with its notes open is written into the weights.
"""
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
file, name, number or result the notes don't state."""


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
    return [{"system": MEMORY_SYSTEM, "prompt": p, "completion": o.strip(), "source": "distill",
             "episode": e} for (e, p), o in zip(uniq, outs) if o and o.strip()]
