"""Meaning checks, by the base model (owner decision, 2026-12-18: never compare by letters).

The paper scores answers by Levenshtein similarity. Letters miss rewordings ("Bluefin, that's
our codename" vs "The codename is Bluefin") and miss changed values ("$4,800" vs "$6,000" are
close in letters). Every place the sleep loop compares two texts now asks the base model instead.
Self-supervised: the judge sees the two texts, never an answer key.

- same_details: do two answers give the same specific details?  (recall gate, novelty)
- same_question: do two questions ask for the same information?  (keeps gate questions out of
  training)
- still_good: is an answer to a general question still correct and complete, next to the base
  model's answer?  (retention gate)
"""
from .nrem import TEACHER_SYSTEM, generate_batched

SAME_PROMPT = """<reference>
{reference}
</reference>
<answer>
{answer}
</answer>
Does <answer> give the same specific details as <reference> (names, numbers, dates, places)?
Wording does not matter. Answer SAME or DIFFERENT only."""

SAME_QUESTION_PROMPT = """<first>
{a}
</first>
<second>
{b}
</second>
Do <first> and <second> ask for the same information? Wording does not matter.
Answer SAME or DIFFERENT only."""

GOOD_PROMPT = """<question>
{question}
</question>
<reference>
{reference}
</reference>
<answer>
{answer}
</answer>
<reference> is a good answer to <question>. Is <answer> also a correct, complete and coherent
answer to <question>? Wording and length do not matter. Answer GOOD or BAD only."""


RAW = []  # the judge's last raw replies (debug samples; see gate.recall_and_retention)


ANSWER_PROMPT = """<question>
{question}
</question>
<reference>
{reference}
</reference>
<answer>
{answer}
</answer>
<reference> is the right answer to <question>. Does <answer> give that same answer (the same names,
numbers, dates, places)? Wording does not matter; extra details that do not contradict it are fine.
Answer SAME or DIFFERENT only."""

CLAIM_PROMPT = """<reply>
{reply}
</reply>
Does the writer of <reply> say that they themselves did, are doing or will do something in a system
(send an email, set a reminder, update a sheet)? Telling the reader what to do, who to write to or
what the rule is, is NO.

"I've added it to the calendar." is YES. "I'll let her know." is YES. "You should call the landlord."
is NO. "Invoices go to the accountant, with the date on them." is NO.
Answer YES or NO only."""


def _verdicts(judge, prompts: list, word: str, micro: int) -> list:
    outs = generate_batched(judge, TEACHER_SYSTEM, prompts, micro, max_new_tokens=4)
    RAW[:] = list(outs)
    return [o.strip().strip("*#`'\" .").upper().startswith(word) for o in outs]


def same_details(judge, references: list, answers: list, micro: int = 6) -> list:
    prompts = [SAME_PROMPT.format(reference=r, answer=a) for r, a in zip(references, answers)]
    return _verdicts(judge, prompts, "SAME", micro)


def same_answer(judge, questions: list, references: list, answers: list, micro: int = 6) -> list:
    """Like same_details, with the question shown. Pilot v4: asked "How many hours were ... short?",
    the bare reference "6" and "paid 6 hours short" were called DIFFERENT."""
    prompts = [ANSWER_PROMPT.format(question=q, reference=r, answer=a)
               for q, r, a in zip(questions, references, answers)]
    return _verdicts(judge, prompts, "SAME", micro)


def claims_action(judge, replies: list, micro: int = 6) -> list:
    """Does the reply claim an action ("I've set the reminder")? An agent with tools must act, not
    say so: such replies are no lesson for it."""
    return _verdicts(judge, [CLAIM_PROMPT.format(reply=r) for r in replies], "YES", micro)


def same_question(judge, pairs: list, micro: int = 6) -> list:
    prompts = [SAME_QUESTION_PROMPT.format(a=a, b=b) for a, b in pairs]
    return _verdicts(judge, prompts, "SAME", micro)


def still_good(judge, questions: list, references: list, answers: list, micro: int = 6) -> list:
    prompts = [GOOD_PROMPT.format(question=q, reference=r, answer=a)
               for q, r, a in zip(questions, references, answers)]
    return _verdicts(judge, prompts, "GOOD", micro)
