"""All settings in one place, with where each number comes from.

Model: Hermes 3 8B (Nous Research), a fine-tune of Llama-3.1-8B. Same architecture as the
zero-day-proof pipeline, so the LoRA targets and training code carry over unchanged. The run
checks this on the box before it trains (backends.preflight) and stops if the architecture is
not LlamaForCausalLM, so a wrong guess can't waste GPU time.

Standing rule: no Chinese models in any role (DeepSeek, Qwen, Kimi/Moonshot, GLM/Zhipu,
MiniMax). Adding a model needs owner approval.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TrainConfig:
    # LoRA shape: the sleep paper, Table 5 (r64 / alpha 128, effective batch 32).
    lora_rank: int = 64
    lora_alpha: int = 128
    lora_targets: tuple = ("q_proj", "k_proj", "v_proj", "o_proj")
    effective_batch_size: int = 32
    train_micro_batch: int = 4
    grad_checkpoint: bool = True
    # Learning rate: Table 5's 5e-6 is for the paper's REASONING runs (vs SFT/GRPO). The
    # paper's knowledge-incorporation runs follow SEAL's setup instead, which trains at a much
    # higher LoRA rate. Storing new facts in a LoRA at 5e-6 for ~100 steps moves the weights
    # very little, so we default higher and treat it as the first knob to tune on the box.
    learning_rate: float = 1e-4
    # Replay depth: replay every example this many times (steps adapt to dataset size).
    train_epochs: float = 8.0
    max_seq_len: int = 2048


@dataclass(frozen=True)
class SleepConfig:
    # NREM (deep sleep): self-quiz. The teacher (model WITH the day's notes in context) writes
    # probe questions about each episode and answers them; the student (no context) learns the
    # answers. A share of the probes is held out as the in-loop gate (never trained on).
    probes_per_episode: int = 8
    probe_holdout_frac: float = 0.25

    # REM (dreaming): per episode, sample dreams at temperature with a random low-rank expert
    # mixed in (paper §3.4), keep Top-(k-b) by importance + b random (paper: 60 sampled, 15 kept).
    dreams_per_episode: int = 6
    keep_per_episode: int = 3
    random_keep: int = 1
    dream_temperature: float = 1.0
    expert_rank: int = 8
    expert_scale: float = 0.005       # ||delta|| relative to each matrix's own norm
    expert_layer_frac: float = 0.25   # share of FFN matrices perturbed per micro-batch
    micro_batch: int = 6              # prompts per batched generate; fresh expert per batch

    # ReST-EM outer loop: `rounds` is a cap; stop at the first round that doesn't improve.
    rounds: int = 3
    # Forgetting guard: the slept model must still answer general prompts like the base model
    # did (mean imitation similarity >= this). Oracle-free: the base model is the reference.
    retention_floor: float = 0.6

    gen_max_new_tokens: int = 512
    seed: int = 0


@dataclass(frozen=True)
class ModelConfig:
    model_id: str = "NousResearch/Hermes-3-Llama-3.1-8B"
    expected_architecture: str = "LlamaForCausalLM"
    train: TrainConfig = field(default_factory=TrainConfig)
    sleep: SleepConfig = field(default_factory=SleepConfig)


DEFAULT = ModelConfig()
