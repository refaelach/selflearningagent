"""Random low-rank expert selection for dreaming (paper §3.4). Ported from zero-day-proof
`rig/dreaming/experts.py`.

Each dream micro-batch mixes in an expert: a random low-rank perturbation of a random subset of
FFN weights (backends.apply_random_expert), removed after the batch. The pool keeps learned
adapters across naps ("growing experts"); a pooled expert gets a stable seed from its handle, so
the same expert fires the same way whenever it is drawn, while fresh random experts keep adding
novelty.
"""
import random
import zlib

RANDOM_EXPERT = "__random__"


def _stable_seed(handle) -> int:
    return (zlib.crc32(str(handle).encode()) % 2_000_000_000) + 1


class ExpertPool:
    def __init__(self, experts=None, p_random: float = 0.5):
        self.experts = list(experts or [])
        self.p_random = p_random

    def add(self, expert):
        if expert is not None and expert not in self.experts:
            self.experts.append(expert)

    def sample(self, rng=None):
        """(handle, seed); seed is never 0 (0 means "no expert")."""
        rng = rng or random.Random()
        if not self.experts or rng.random() < self.p_random:
            return (RANDOM_EXPERT, rng.randrange(1, 2_000_000_000))
        handle = rng.choice(self.experts)
        return (handle, _stable_seed(handle))
