"""A tiny stand-in for the GPU backend, so the sleep loop's logic is tested without torch.

FakeGenerator follows the prompt shapes in nrem/rem/gate/consolidate:
- comprehension prompts: turns each 'key = value' line in the focus lines into a Q/A pair;
- dream prompts: asks about the 'key = value' fact in the seeded line;
- reply prompts (notes + request): answers from the notes;
- grounding prompts: YES unless the text contains 'INVENTED';
- organizer prompts: a line's facts are its 'key = value' pairs; asked for the current value of
  an earlier fact, it answers the newer value when the keys match (or an alias in ALIASES), both
  values when the newer one is 'a second' one, else the earlier value;
- fact-log prompts: each 'key = value' fact in the new line becomes UPDATE n when the sheet holds
  a live fact with the same key (or alias) and a new value, SAME n when the value is the same, ADD
  otherwise (and always for 'a second' one);
- change prompts: one "For the invoice" task on the changed fact and one "still the old value?" question;
- fact-line prompts: YES if the line is a 'key = value' fact (small talk is NO);
- same-meaning prompts: SAME if the answer holds the reference's value (after "is");
- same-question prompts: SAME if both questions are equal after normalizing;
- rewording prompts: "Tell me: " + the question;
- still-good prompts: BAD if the answer is 'garbled', else GOOD;
- plain questions: answers from what its adapter was trained on, else "I don't know";
- retention prompts: a fixed answer, changed if the adapter is marked as damaging.
"""
import re

from sleepcycle import gate
from sleepcycle.reward import normalize

_FACT = re.compile(r"^\s*(?:user:\s*)?([\w ]+?)\s*=\s*(.+?)\s*$", re.M)


ALIASES = {"billing lead": "owner"}   # the same thing in other words


def _same(topic):
    t = topic.strip().lower()
    t = re.sub(r"^update\s+", "", t)
    return ALIASES.get(t, t)


_NOTE = re.compile(r"note: ([a-z][a-z ]*?): (.+?)(?:  \[said: .*)?$", re.M)


def facts_in(text):
    """'key = value' facts, and long-term memory lines 'note: topic: value'."""
    return _FACT.findall(text) + [(k, v.strip()) for k, v in _NOTE.findall(text)]


class FakeGenerator:
    def __init__(self, memory=None, damaged=False, dream_suffix=""):
        self.memory = list(memory or [])     # (prompt, completion) pairs learned in training
        self.damaged = damaged
        self.dream_suffix = dream_suffix
        self.expert_seeds = []

    def generate_many(self, system, prompts, max_new_tokens=0, temperature=0.0,
                      expert_seed=None):
        if expert_seed is not None:
            self.expert_seeds.append(expert_seed)
        return [self._one(system, p) for p in prompts]

    def _one(self, system, p):
        if p.startswith("Here are your notes"):
            focus = p.split("<focus>")[1].split("</focus>")[0]
            return "\n".join(f"Q: What is the {k}?\nA: {v}" for k, v in facts_in(focus))
        if "<first>" in p and "Answer SAME or DIFFERENT" in p:
            a = p.split("<first>\n")[1].split("\n</first>")[0]
            b = p.split("<second>\n")[1].split("\n</second>")[0]
            b = b.replace("Tell me: ", "")            # the fake rewording
            return "SAME" if normalize(a) == normalize(b) else "DIFFERENT"
        if "Answer GOOD or BAD" in p:
            return "BAD" if "garbled" in p.split("<answer>\n")[1] else "GOOD"
        if "Answer SAME or DIFFERENT" in p:
            ref = p.split("<reference>\n")[1].split("\n</reference>")[0]
            ans = p.split("<answer>\n")[1].split("\n</answer>")[0]
            value = ref.rsplit(" is ", 1)[-1].strip().lower()
            return "SAME" if value and value in ans.lower() else "DIFFERENT"
        if "Ask for the same information in different words" in p:
            q = p.split("<question>\n")[1].split("\n</question>")[0]
            return "Tell me: " + q
        if "List each fact <line> states" in p:
            line = p.split("<line>\n")[1].split("\n</line>")[0]
            return "\n".join(f"{k}: {v}" for k, v in facts_in(line)) or "NONE"
        if "You keep the fact sheet of a work chat up to date" in p:
            sheet = p.split("Current fact sheet:\n")[1].split("\n\nEarlier lines")[0]
            live = [re.match(r"^(\d+)\. ([^:]+): (.*)$", l) for l in sheet.splitlines()]
            live = [(int(m.group(1)), m.group(2), m.group(3)) for m in live if m]
            line = p.split("<line>\n")[1].split("\n</line>")[0]
            ops = []
            for k, v in facts_in(line):
                hit = [(n, t, ov) for n, t, ov in live if _same(t) == _same(k)]
                if not hit or "second" in v:
                    ops.append(f"ADD | {k}: {v}")
                elif normalize(hit[-1][2]) == normalize(v):
                    ops.append(f"SAME {hit[-1][0]}")
                else:
                    ops.append(f"UPDATE {hit[-1][0]} | {hit[-1][1]}: {v}")
            return "\n".join(ops) or "NONE"
        if "Does this take the place of one of the facts above" in p:
            return "NONE" if "second" in p.split("New line: ")[1] else "1"
        if "Does the new line say that this fact is no longer true" in p:
            return "NO" if "KEEP" in p.split("New line: ")[1] else "YES"
        if "Going by both notes, what is the" in p:
            ok_, ov = p.split("First: ")[1].split("\n")[0].split(": ", 1)
            nk, nv = p.split("Later: ")[1].split("\n")[0].split(": ", 1)
            if _same(ok_) != _same(nk):
                return ov
            return f"{ov} and {nv}" if "second" in nv else nv
        if "Is this a standing rule or preference" in p:
            fact = p.split("work chat:\n")[1].split("\n")[0].lower()
            return "YES" if re.search(r"format|style|never|always|before", fact) else "NO"
        if "told you this detail on an earlier day" in p or "set this standing rule" in p:
            topic = p.split(":\n")[1].split("\n")[0].split(":", 1)[0].strip()
            return f"1. For the report, what is the {topic}?\n- Please use the {topic} today."
        if "changed today." in p and "Write" in p:
            topic, old = p.split("Before: ")[1].split("\n")[0].split(": ", 1)
            return (f"1. For the invoice, what is the {topic}?\n- Is the {topic} still {old}?\n"
                    "Now: ignore this line")
        if "Does this line tell you something specific" in p:
            line = p.split("<line>\n")[1].split("\n</line>")[0]
            return "YES" if facts_in(line) else "NO"
        if "Answer STYLE or NO" in p:
            return "NO"
        if "Does the reply follow the rule" in p:
            return "NO" if "INVENTED" in p else "YES"
        if "Does the reply say that it does not know" in p:
            return "YES" if "don't" in p.split("Reply: ")[1].split("\n")[0] else "NO"
        if "Does the writer of <reply> say" in p:
            return "YES" if "I've set" in p else "NO"
        if "Answer YES or NO" in p:
            return "NO" if "INVENTED" in p.split("<text>")[1] else "YES"
        if "Imagine your user sends you" in p:
            line = p.split("about this line of the notes:\n")[1].split("\n")[0]
            facts = facts_in(line)
            return (f"REQUEST: Remind me, what is the {facts[0][0]}?" if facts
                    else "REQUEST: How is it going?")
        if "Your user says:" in p:
            notes = dict(facts_in(p.split("<notes>")[1].split("</notes>")[0]))
            req = p.split("Your user says:\n")[1].split("\n")[0]
            m = re.match(r"^What is the (.+)\?$", req)
            if m and m.group(1) in notes:
                return notes[m.group(1)]
            m = re.search(r"what is the (.+)\?", req, re.I)
            if m and m.group(1) in notes:
                return f"The {m.group(1)} is {notes[m.group(1)]}" + self.dream_suffix
            return "INVENTED small talk"
        if system == gate.RETENTION_SYSTEM:
            return "garbled" if self.damaged else f"a sound answer to: {p}"
        exact = [c for q, c in self.memory if q == p]
        if exact:
            return exact[-1]
        m = re.search(r"(?:^|\n)What is the (.+)\?$", p)          # recall a fact seen in a dream
        if m:
            for _, text in self.memory:
                hit = re.search(rf"The {re.escape(m.group(1))} is ([^.]+)", text)
                if hit:
                    return hit.group(1).strip()
        return "I don't know"

    def loss_many(self, examples):
        return [float(len(e["completion"])) for e in examples]

    def complete(self, messages, max_new_tokens=0, temperature=0.0):
        system = next((m["content"] for m in messages if m["role"] == "system"), "")
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        return self._one(system, last), sum(len(m["content"]) for m in messages) // 4, 5


class FakeTrainer:
    """train_lora 'learns' every prompt->completion pair; adapters are kept in memory."""

    def __init__(self, damage_from_round=None, spare=None):
        self.adapters = {}
        self.calls = []
        self.damage_from_round = damage_from_round
        self.spare = spare            # adapters whose out_dir contains this are never damaged

    def train_lora(self, examples, out_dir):
        """A fresh adapter that knows exactly `examples` (like the real one: no continuation)."""
        if not examples:
            return None
        self.calls.append((out_dir, len(examples), [e.get("source") for e in examples]))
        memory = [(e["prompt"], e["completion"]) for e in examples]
        rnd = len(self.calls) - 1
        damaged = self.damage_from_round is not None and rnd >= self.damage_from_round
        if self.spare and self.spare in out_dir:
            damaged = False
        self.adapters[out_dir] = (memory, damaged)
        return out_dir

    def generator_with(self, adapter):
        if adapter is None:
            return FakeGenerator()
        memory, damaged = self.adapters[adapter]
        return FakeGenerator(memory, damaged)
