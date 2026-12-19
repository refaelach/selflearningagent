"""RECONSOLIDATE — bring the day up to date before it is slept on.

A day's notes hold old values next to their updates ("late fee is 1.5%" ... "Update: the late fee
drops to 1%"). Run 6 showed the small model keeps teaching the old value even when told "use the
latest", so the night never sees it: every line that a later line changed is rewritten with the
current value (or dropped if the rewrite still reads as out of date). Humans do the same when a
memory is recalled and updated (reconsolidation). The base model does all the judging; no answer
key is used.
"""
import re

from .day import Episode
from .nrem import TEACHER_SYSTEM, generate_batched
from .reward import normalize

CHANGED_PROMPT = """<line>
{line}
</line>
<later>
{later}
</later>
Does any line in <later> change a detail stated in <line> (a new value, owner, date, place, or a
reversal)? Answer CHANGED or SAME only."""

REWRITE_PROMPT = """<line>
{line}
</line>
<later>
{later}
</later>
Rewrite <line> so every detail in it is current: where a line in <later> changed a detail, use the
new value. Change nothing else. Write only the rewritten line."""

_SPEAKER = re.compile(r"^(\w+:\s*)")


def _split(line: str) -> tuple:
    m = _SPEAKER.match(line)
    return (m.group(1), line[m.end():]) if m else ("", line)


def _first_line(text: str) -> str:
    for l in (text or "").splitlines():
        l = l.strip().strip('"')
        if l:
            return _split(l)[1].strip()
    return ""


def _changed(judge, pairs: list, micro: int) -> list:
    prompts = [CHANGED_PROMPT.format(line=l, later=later) for l, later in pairs]
    outs = generate_batched(judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=4)
    return [o.strip().upper().startswith("CHANGED") for o in outs]


def reconsolidate(judge, episodes: list, micro: int = 6) -> tuple:
    """(episodes with every line current, log rows). Episode ids and line order are kept, so the
    quiz, gate and dreams still work per episode."""
    flat = [(i, j, l) for i, e in enumerate(episodes)
            for j, l in enumerate(e.text.splitlines())]
    body = [_split(l)[1] for _, _, l in flat]
    pairs, idx = [], []
    for k, (_, _, l) in enumerate(flat):
        later = "\n".join(b for b in body[k + 1:] if b.strip())
        if l.strip() and later:
            pairs.append((body[k], later))
            idx.append(k)
    changed = _changed(judge, pairs, micro)
    todo = [(k, p) for k, p, c in zip(idx, pairs, changed) if c]
    rewrites = generate_batched(judge, TEACHER_SYSTEM,
                                [REWRITE_PROMPT.format(line=l, later=later) for _, (l, later) in todo],
                                micro, max_new_tokens=160)
    new_lines = {k: l for k, (_, _, l) in enumerate(flat)}
    log, recheck = [], []
    for (k, (line, later)), out in zip(todo, rewrites):
        new = _first_line(out)
        if not new or normalize(new) == normalize(line):
            log.append({"episode": episodes[flat[k][0]].id, "line": flat[k][2],
                        "result": "kept (nothing to change)"})
        else:
            recheck.append((k, new, later))
    still = _changed(judge, [(new, later) for _, new, later in recheck], micro)
    for (k, new, _), stale in zip(recheck, still):
        speaker = _split(flat[k][2])[0]
        if stale:
            new_lines[k] = None
            log.append({"episode": episodes[flat[k][0]].id, "line": flat[k][2],
                        "result": "dropped (still out of date)"})
        else:
            new_lines[k] = speaker + new
            log.append({"episode": episodes[flat[k][0]].id, "line": flat[k][2],
                        "result": "rewritten", "new": speaker + new})
    out_eps = []
    for i, e in enumerate(episodes):
        lines = [new_lines[k] for k, (ei, _, _) in enumerate(flat) if ei == i]
        out_eps.append(Episode(e.id, "\n".join(l for l in lines if l is not None)))
    return out_eps, log
