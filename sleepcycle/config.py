"""All settings in one place, with where each number comes from.

The engine follows the zero-day-proof dreamer (`rig/dreaming/loop.py::dream_seq`,
`rig/model/config.py`) and the sleep paper (arXiv 2606.03979). Values marked "orig" are copied
from zero-day-proof's config defaults; "paper" means the paper's Table 5 / §3.4.

Model: Hermes 3 8B (Nous Research), a fine-tune of Llama-3.1-8B. The run checks the
architecture on the box before it trains (backends.preflight) and stops if it is not
LlamaForCausalLM, so a wrong guess can't waste GPU time.

Standing rule: no Chinese models in any role (DeepSeek, Qwen, Kimi/Moonshot, GLM/Zhipu,
MiniMax). Adding a model needs owner approval.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TrainConfig:
    # Paper Table 5 (Sleep column) = orig TrainConfig.
    lora_rank: int = 64
    lora_alpha: int = 128
    learning_rate: float = 5e-6
    train_steps: int = 100            # fixed optimizer steps (orig default; train_epochs=0)
    train_epochs: float = 0.0         # >0 overrides train_steps with a size-adaptive count (orig)
    effective_batch_size: int = 32
    train_micro_batch: int = 4
    grad_checkpoint: bool = True
    lora_targets: tuple = ("q_proj", "k_proj", "v_proj", "o_proj")
    max_seq_len: int = 4096           # orig truncation length


@dataclass(frozen=True)
class SleepConfig:
    # DEEP SLEEP (NREM) — comprehension: the base model reads the session and writes grounded
    # question -> answer pairs, `comprehend_batch` session lines per call (orig batch_size 12,
    # temperature 0.4). They train a SEPARATE comprehension adapter, used only to dream.
    comprehend: bool = True
    comprehend_batch: int = 12
    comprehend_temperature: float = 0.4
    # The in-loop gate needs probes the model never trains on (this repo's rule: no oracle).
    probe_holdout_frac: float = 0.25

    # REM — dreaming (orig DreamConfig): 60 dreams per round, keep Top-(k-b) + b random across
    # the whole round, temperature 1.0 with a hotter "wild" band, a random low-rank expert per
    # micro-batch of 6.
    rounds: int = 3                   # cap; a cycle stops at the first round that doesn't improve
    sleep_cycles: int = 1             # re-sleep cycles (orig default 1)
    dreams_per_round: int = 60
    keep_per_round: int = 15
    random_keep: int = 1
    dream_temperature: float = 1.0
    wild_temperature_boost: float = 0.4   # wild band = min(1.6, t + 0.4) (orig)
    wild_temperature_cap: float = 1.6
    micro_batch: int = 6
    expert_mode: str = "noise"        # "noise" = random low-rank weight expert; "off" = none
    expert_rank: int = 8
    expert_scale: float = 0.002       # orig tuned value (probe_expert sweep)
    expert_layer_frac: float = 0.25
    expert_p_random: float = 0.5      # ExpertPool: chance of a fresh random expert (orig)

    # Self-supervised stand-ins for the original's sandbox (no oracle, no outside labels):
    # "real"  = the model, reading the session, says the dream's answer is supported by it;
    # "novel" = the current model, without the session, does not already give that answer.
    novelty_threshold: float = 0.7    # imitation >= this means "already known" (not novel)
    # Also ask the base model whether the two answers give the same details (meaning, not
    # letters). Off = Levenshtein only, as in the original; it let every dream through.
    novelty_judge: bool = True

    # Gate (this repo's CLAUDE.md, replaces the original's attack-coverage reward): held-out
    # recall must improve AND general answers must stay close to the base model's.
    retention_floor: float = 0.6

    # Upward distillation after the rounds (orig consolidate_fn / ImitationDistiller).
    consolidate: bool = True

    # Generation lengths for this use case (a dream is one request; a self-edit is one reply).
    max_new_tokens: int = 1024        # comprehension (orig max_new_tokens)
    dream_max_new_tokens: int = 160
    response_max_new_tokens: int = 384
    seed: int = 0


@dataclass(frozen=True)
class ModelConfig:
    model_id: str = "NousResearch/Hermes-3-Llama-3.1-8B"
    expected_architecture: str = "LlamaForCausalLM"
    train: TrainConfig = field(default_factory=TrainConfig)
    sleep: SleepConfig = field(default_factory=SleepConfig)


DEFAULT = ModelConfig()
