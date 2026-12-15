"""A tiny stand-in for the GPU backend, so the sleep loop's logic is tested without torch.

FakeGenerator follows the prompt shapes in nrem/rem/gate:
- self-quiz prompts: turns each 'key = value' line in the notes into a Q/A pair;
- dream prompts: restates the notes' facts;
- grounding prompts: YES unless the dream contains 'INVENTED';
- plain questions: answers from what its adapter was trained on, else "I don't know";
- retention prompts: a fixed answer, changed if the adapter is marked as damaging.
"""
import re

from sleepcycle import gate, nrem, rem

_FACT = re.compile(r"^\s*(?:user:\s*)?([\w ]+?)\s*=\s*(.+?)\s*$", re.M)


def facts_in(text):
    return _FACT.findall(text)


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
            notes = p.split("<notes>")[1].split("</notes>")[0]
            return "\n".join(f"Q: What is the {k}?\nA: {v}" for k, v in facts_in(notes))
        if "Answer YES or NO" in p:
            return "NO" if "INVENTED" in p.split("<text>")[1] else "YES"
        if "<notes>" in p:
            notes = p.split("<notes>")[1].split("</notes>")[0]
            return ". ".join(f"The {k} is {v}" for k, v in facts_in(notes)) + self.dream_suffix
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

    def __init__(self, damage_from_round=None):
        self.adapters = {}
        self.calls = []
        self.damage_from_round = damage_from_round

    def train_lora(self, examples, out_dir, init_adapter=None):
        self.calls.append((out_dir, len(examples), init_adapter))
        memory = list(self.adapters.get(init_adapter, ([], False))[0])
        memory += [(e["prompt"], e["completion"]) for e in examples]
        rnd = len(self.calls) - 1
        damaged = self.damage_from_round is not None and rnd >= self.damage_from_round
        self.adapters[out_dir] = (memory, damaged)
        return out_dir

    def generator_with(self, adapter):
        if adapter is None:
            return FakeGenerator()
        memory, damaged = self.adapters[adapter]
        return FakeGenerator(memory, damaged)
