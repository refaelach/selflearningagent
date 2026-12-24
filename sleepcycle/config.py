"""All settings in one place, with where each number comes from.

The engine follows the zero-day-proof dreamer (`rig/dreaming/loop.py::dream_seq`,
`rig/model/config.py`) and the sleep paper (arXiv 2606.03979). Values marked "orig" are copied
from zero-day-proof's config defaults; "paper" means the paper's Table 5 / §3.4.

Model: Hermes 3 8B (Nous Research), a fine-tune of Llama-3.1-8B, by default; AGENTS lists the
other approved agent models. The run checks the
architecture on the box before it trains (backends.preflight) and stops if it is not
LlamaForCausalLM, so a wrong guess can't waste GPU time.

Standing rule: no Chinese models in any role (DeepSeek, Qwen, Kimi/Moonshot, GLM/Zhipu,
MiniMax). Adding a model needs owner approval.
"""
from dataclasses import dataclass, field

# The hosted model the MVP's employees run on (portal/), as its plain Claude id. Approved by the owner
# on 24 Dec 2026, until Amazon opens Sonnet 5.6 (approved the same day) for the account; "" = the portal
# says that none is chosen and starts nobody.
EMPLOYEE_MODEL = "claude-sonnet-4-6"
# What a test company can be put on instead, to compare (owner's request, 24 Dec 2026). Everyone else
# stays on EMPLOYEE_MODEL.
EMPLOYEE_TEST_MODELS = ("claude-sonnet-4-6", "claude-sonnet-5-6", "openai.gpt-oss-120b-1:0", "openai.gpt-oss-20b-1:0")


@dataclass(frozen=True)
class TrainConfig:
    # Rank/alpha/batch: paper Table 5 (Sleep column) = orig TrainConfig. Table 5 is the paper's
    # math (GRPO/SFT/Sleep) comparison; its 5e-6 on attention only did not put facts into the
    # weights here (recall probe: 6/64 base, 7/64 after a night). Sweep of 18 Dec on the same
    # night's examples: 1e-4 attention 18/64, 1e-4 attention+MLP 28/64, 2e-4 attention+MLP 32/64.
    # MLP targets are also closer to the paper, whose low-rank experts sit in the MLP (§3.2).
    lora_rank: int = 64
    lora_alpha: int = 128
    learning_rate: float = 2e-4
    train_steps: int = 100            # used only when train_epochs == 0 (orig default)
    # Size-adaptive (orig option): a fixed 100 steps x 32 on 10 examples is 320 epochs. 20 epochs
    # = the sweep's 100 steps on its 137 examples.
    train_epochs: float = 20.0
    # Cap on the size-adaptive count (0 = none). 120 = the recipe's 20 epochs at the ~190
    # examples a night holds once replay is capped (SleepConfig.replay_cap), so it binds only on
    # unusually large nights. 15-day run: 20-80 steps learned (nights 1-4) and so did 160-180
    # (night 14: 0.625 -> 0.94); MMLU fell on nights 9-11 (140-180 steps) but recovered on 12-13
    # with more, so steps alone do not explain the slide and a tighter cap could cost learning.
    max_train_steps: int = 120
    # Stop early once the mean loss of the last 3 steps is under this (0 = never): the examples are
    # known by heart, and more steps only push the model further from the base.
    stop_loss: float = 0.0
    # The trained adapter is used at this share of its strength (its alpha scaled after training).
    # Pilot v10 try-out: 1.0 -> 430 of 570 general questions, 0.7 -> 443 (446 before sleep), 7
    # instead of 8 of 14 fresh fact questions. Stopping earlier (stop_loss 0.05) did as well.
    strength: float = 1.0
    effective_batch_size: int = 32
    # 8 x 4 = the same 32 per update as 4 x 8, with fewer, fuller GPU passes (48 GB L40S; the
    # 15-day run spent ~31 of a night's ~41 minutes training).
    train_micro_batch: int = 8
    # Rows per micro-batch also obey a token budget: micro * longest row <= this. Eight 4k-token
    # tool examples need ~17 GB of logits alone (128k vocabulary); the tool pilot's night 2 ran
    # out of GPU memory there. Short fact rows keep the full micro-batch.
    train_token_budget: int = 8192
    grad_checkpoint: bool = True
    lora_targets: tuple = ("q_proj", "k_proj", "v_proj", "o_proj",
                           "gate_proj", "up_proj", "down_proj")
    # A regex instead (PEFT full-matches module names): limits the targets to part of the model,
    # e.g. a multimodal checkpoint's language model and not its vision tower. "" = the names above.
    lora_target_regex: str = ""
    # "completion": loss on the reply only (standard SFT). "full": the whole chat incl. the
    # system prompt and request (orig), which spends most of the loss on the shared system prompt.
    loss_on: str = "completion"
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
    # 15-day run: 11-13 held-out questions a night, so one answer moved recall by 8 points. Hold
    # out at least this many (taken from the training share), but never more than max_frac.
    probe_holdout_min: int = 20
    probe_holdout_max_frac: float = 0.4
    # An agent with tools: no lesson whose reply claims an action ("I've set the reminder"). It
    # teaches saying instead of doing. Only on nights that are given tool examples or behaviour
    # probes; the day's real tool calls teach the doing (toolpractice.py).
    drop_action_claims: bool = True
    # What is held out: False = the fact itself (its question never enters training, so on a short
    # day the gate asks mostly about facts the night did not teach; pilot v4, night 1: 18 taught,
    # 12 others asked, recall 0). True = the wording: every fact is taught and the gate asks the
    # held-out ones in other words written by the base model.
    holdout_reworded: bool = False
    # A candidate that TIES the best held-out recall is kept too (it has also learned tonight's
    # training questions, which the bedtime model never saw), unless the best is 0. Retention and
    # drift still have to pass. 15-day run, night 10: an 0.75 = 0.75 candidate was thrown away.
    accept_ties: bool = True
    # After the gate keeps the consolidation, train the same recipe once more on every quiz
    # question, held-out ones included (the held-out share is for judging, not for forgetting).
    train_on_holdout: bool = True
    change_practice: int = 3          # requests per fact the organizer replaced (0 = off)
    recall_practice: int = 2          # fresh task requests per old fact missed at bedtime (0 = off)
    recall_practice_facts: int = 20   # at most this many missed facts practised a night
    rule_practice: int = 2            # task requests per standing rule/preference (0 = off)
    rule_practice_facts: int = 10     # at most this many rules practised a night
    change_probes: bool = True        # gate questions on the replaced facts
    fade_days: int = 5                # long-term memory: an old fact unused this many days stops replaying
    memory_cap: int = 60              # long-term memory: at most this many old facts replayed a night
    replay_cap: int = 80              # at most this many old kept examples a night (0 = no cap),
                                      # spread over the replayed facts in priority order
    rehearse: int = 40                # self-rehearsal: base answers to N general requests in
                                      # every task adapter's training set (rehearse.py; 0 = off)
    # Tool practice (toolpractice.py): the day's tool calls that worked join the distillation
    # set; a share is held out and the kept adapter must make those calls at least as often as
    # the agent at bedtime. Only when the night is given tool examples (tool-use experiment).
    tool_holdout_frac: float = 0.2
    tool_replay_cap: int = 40         # old tool examples kept from night to night (newest first)
    # Rule practice (rulepractice.py): each how-to rule ("to know who is on call, email Eli") is
    # used on this many new made-up cases with the real tools; one per rule is held out and gates
    # the night. Only when the night is given behaviour probes (they carry the tools). 0 = off.
    howto_practice: int = 0
    # Whole jobs instead of one step (jobpractice.py): the base model does each how-to case to the end
    # with stand-in tools, on up to this many rules a night, at most this many steps. 0 = off.
    job_rules: int = 0
    job_steps: int = 10
    howto_rules: int = 16             # at most this many rules a night, today's first
    howto_replay_cap: int = 48        # old practice cases kept, spread over the rules that stand
    # Preferences ("answer me in under 30 words", "sign emails so") in the user's own words: each
    # gets rule_practice text tasks, answered with the notes open and kept only if the base model
    # agrees the answer follows the preference, and howto_practice cases for the ones about tool
    # calls (emails). At most this many a night, today's first. Only with howto_practice on.
    preference_rules: int = 10
    preference_practice: int = 6      # text tasks per preference a night
    # "Not told" practice: up to this many questions a night, close to a known fact but not
    # answered by the notes; the lesson is the base model's own "I don't know that". 0 = off.
    unknown_practice: int = 0
    # This many more are held out: a kept adapter must not make up an answer to them at least
    # unknown_floor of the time, under the agent's real prompt. unknown_real of the lessons are
    # studied in the real setting too (besides real_setting's third).
    unknown_hold: int = 0
    unknown_floor: float = 0.6
    unknown_real: int = 0
    # Finishing (toolpractice.closings): after a job's last tool reply the lesson is a short closing
    # reply, for up to this many of today's jobs and rule-practice cases a night (0 = off). A kept
    # adapter must end held-out finished jobs with a plain reply, under the agent's real prompt, at
    # least stop_floor of the time.
    done_practice: int = 24
    # At most this many of tonight's practice cases (a third questions nobody answered, a third
    # questions with known answers, the rest rules and preferences in turn) are studied under the agent's real system prompt with a draw of its
    # other tools, up to this many characters, and the held-out ones are checked under the whole
    # real prompt (toolpractice.in_setting). 0 = off: all under the short prompt.
    real_setting: int = 0
    real_setting_chars: int = 21000
    # The harness's own notes tool ("" = it has none). What the agent wrote down today is also taught
    # in new words, and the night checks that a kept adapter still writes things down: at least this
    # share of up to 4 notes it wrote that day, asked again at the very same points of the day. Up to
    # real_setting / 4 notes are studied in the real setting, on top. Pilot v10: after night 1 the
    # agent had stopped taking notes.
    notes_tool: str = "memory"
    notes_floor: float = 0.5
    stop_floor: float = 0.9
    # Behaviour retention (toolpractice.behavior_score): on today's requests the kept adapter must
    # act as the base model does (plain reply vs which tool) at least this often. Only when the
    # night is given behaviour probes. Gates every candidate, like general-answer retention.
    behavior_floor: float = 0.8
    # True = a small check (stops, behaviour, not known) is also passed with one slip, or by doing at
    # least as well as the agent did at bedtime. Pilot v10 threw out nights 4 and 5 without it: 12 of
    # 17 against a bar of 80% where the agent at bedtime had 11, and 8 of 9 against 90%.
    one_slip: bool = False
    # Whole jobs in the check (jobpractice.finish_score): a kept adapter does up to run_check jobs from
    # the message to the end, under the agent's real prompt with stand-in tools, and must bring them to
    # an end without doing a step twice as often as the base model does (one_slip: one job less is
    # allowed). Pilot v11, night 1 passed every other check and then looped (two jobs less). 0 = off.
    run_check: int = 0
    # Lessons in which the last step was already done twice (toolpractice.twice), a night; and how many
    # endings, these among them, are studied under the agent's real prompt.
    stuck_practice: int = 0
    end_real: int = 0
    # At most this many of today's tool calls of the same kind are studied (toolpractice.varied). 0 = all.
    same_step_cap: int = 0
    no_repeats: bool = False      # drop a lesson that only does again what an earlier one did (toolpractice.once)

    # REM — dreaming (orig DreamConfig): 60 dreams per round, keep Top-(k-b) + b random across
    # the whole round, temperature 1.0 with a hotter "wild" band, a random low-rank expert per
    # micro-batch of 6.
    # NREM consolidation (paper §3.1: NREM first, and it persists): the self-quiz pairs also
    # train a gated task-adapter candidate, and stay in every later round's training set.
    nrem_consolidate: bool = True
    # Skip the NREM-only candidate once the replay is this large (0 = never skip); the quiz pairs
    # still join every REM round and the distillation. Off: in the 15-day run it was dropped on
    # nights 1-2, 4 and 10-11, but kept on nights 3 and 12-14 (night 14: 0.625 -> 0.94), the
    # largest single gains of those nights. ~8-9 minutes a night is worth that.
    nrem_candidate_max_replay: int = 0
    # False = never try the quiz-only adapter. The quiz pairs are in every later try anyway, and in
    # the pilot this try took about 12 of a night's 60 minutes.
    nrem_candidate: bool = True
    # False = the dreams are not trained on their own first: they go straight into the night's main
    # training, and nothing smaller can be kept in its place. Pilot v10's night 5 kept only the small
    # dream round when the main training failed a check, and lost most of what the agent could do.
    rem_candidate: bool = True
    # False = the paper's "removing Dreaming" ablation: NREM consolidation (+ distillation) only.
    dream: bool = True
    organize: bool = True          # memory organizer: newest value wins before sleeping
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
    # "novel" = the current model, without the session, does not already give that answer
    #           (judged by meaning, judge.py; the original compared letters).

    # Gate (this repo's CLAUDE.md, replaces the original's attack-coverage reward): held-out
    # recall must improve AND general answers must stay close to the base model's.
    retention_floor: float = 0.9      # share of general answers still judged GOOD (judge.py)
    # Drift check (no answer key): the candidate's multiple-choice picks on N MMLU VALIDATION
    # questions must agree with the base model's picks at least this often. The report card is
    # the TEST split; the two never share a question. 0 = off. 15-day run on the test split:
    # agreement 0.84-0.89 on nights within noise, 0.81 on night 9's significant drop.
    drift_items: int = 400
    drift_floor: float = 0.83
    # A candidate that learned something but fails retention or drift is tried once more at this
    # share of its strength, through the same gate (0 = off).
    weaken_on_drift: float = 0.5

    # Upward distillation after the rounds (orig consolidate_fn / ImitationDistiller).
    consolidate: bool = True
    distill_always: bool = True    # distil even when no NREM/REM round was kept (gated)

    # Generation lengths for this use case (a dream is one request; a self-edit is one reply).
    max_new_tokens: int = 1024        # comprehension (orig max_new_tokens)
    dream_max_new_tokens: int = 160
    response_max_new_tokens: int = 384
    seed: int = 0


@dataclass(frozen=True)
class OrganizerConfig:
    """The memory organizer's model. Empty model_id = the agent's own base model. A separate,
    larger model only reads the day's notes and answers narrow questions; it is never trained
    and never sees the exam. Organizer checks (runs orgcheck 2-3) showed the 8B answering the
    OLD value on plain updates, hence the option."""
    model_id: str = ""
    load_4bit: bool = True        # a 24B model fits one 24-48 GB GPU in 4-bit
    load_8bit: bool = False       # 8-bit instead: closer to full precision, needs a 48 GB GPU
    think_tokens: int = 0         # extra room for a reasoning model's thinking, per answer;
                                  # > 0 also means a reply with no closed </think> is no answer
    micro_batch: int = 6
    fallback: str = ""            # another ORGANIZERS name to try if this one fails to load
    api: str = ""                 # "bedrock": a hosted model called over the network, no GPU
    effort: str = "low"           # hosted model's thinking effort; "" = model takes none
    method: str = "organizer"     # "organizer": overnight pairs (organize.py); "factlog": one
                                  # call per line against the whole fact sheet (factlog.py)


# Organizers approved by the owner (2026-12-19) for the organizer check. Neither is Chinese:
# Mistral Small is from Mistral AI (France); DictaLM 3.0 24B is Dicta's (Israel) Hebrew model
# built on Mistral Small 3.1.
ORGANIZERS = {
    "base": OrganizerConfig(),
    # 3.2 ships only a Mistral-format tokenizer; the converted one gave out-of-range token ids
    # and crashed the GPU (orgcheck5). Kept for reference; use 3.1.
    "mistral-small-24b": OrganizerConfig(model_id="mistralai/Mistral-Small-3.2-24B-Instruct-2506",
                                         micro_batch=16, fallback="mistral-small-3.1-24b"),
    "mistral-small-3.1-24b": OrganizerConfig(
        model_id="mistralai/Mistral-Small-3.1-24B-Instruct-2503", micro_batch=16),
    # The same model loaded in 8-bit (owner asked for an 8-bit test, 2026-12-19).
    "mistral-small-3.1-24b-8bit": OrganizerConfig(
        model_id="mistralai/Mistral-Small-3.1-24B-Instruct-2503", micro_batch=16, load_8bit=True),
    "dicta-24b": OrganizerConfig(model_id="dicta-il/DictaLM-3.0-24B-Thinking", think_tokens=768,
                                 micro_batch=16),
    # Hosted on Amazon Bedrock in our own AWS account (owner approved 2026-12-19). Thinks
    # server-side; the reply holds only the answer, so no think_tokens.
    "haiku": OrganizerConfig(model_id="anthropic.claude-haiku-5-5", api="bedrock", micro_batch=16),
    "haiku-4.5": OrganizerConfig(model_id="anthropic.claude-haiku-4-5-20251001-v1:0", api="bedrock",
                                 micro_batch=16, effort=""),
}


@dataclass(frozen=True)
class ModelConfig:
    model_id: str = "NousResearch/Hermes-3-Llama-3.1-8B"
    expected_architecture: str = "LlamaForCausalLM"
    # 4-bit (NF4) for serving and QLoRA training: a 24B model in bf16 (~48 GB) does not fit the
    # 48 GB L40S next to its activations.
    load_4bit: bool = False
    # How tool lists, calls and results are written for this model: "hermes" or "mistral"
    # (hermes_format.py). The wrong one costs tool use: see pilot v3.
    tool_format: str = "hermes"
    train: TrainConfig = field(default_factory=TrainConfig)
    sleep: SleepConfig = field(default_factory=SleepConfig)
    organizer: OrganizerConfig = field(default_factory=OrganizerConfig)


DEFAULT = ModelConfig()

_LM_ONLY = (r".*language_model.*\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj)")

# Agent models. Mistral Small 3.1 24B as the agent: owner approved 2026-12-21 (Mistral AI,
# France; already approved as the organizer). Its checkpoint carries a vision tower, so LoRA is
# kept to the language model.
AGENTS = {
    "hermes-3-8b": DEFAULT,
    "mistral-small-3.1-24b": ModelConfig(
        model_id="mistralai/Mistral-Small-3.1-24B-Instruct-2503",
        expected_architecture="Mistral3ForConditionalGeneration", load_4bit=True,
        tool_format="mistral",
        # Pilot v3 (2026-12-21): at lr 2e-4 all 8 candidates that reached the drift
        # check kept only 39-81% of the base model's answers (floor: 83%). Half the step size; the
        # gate itself is unchanged. Pilot v4, night 1: loss 0.003 at step 19 of 60, 0.0001 at the
        # end, and the final adapter acted like the base on 4 of 10 office requests (floor 8).
        # Pilot v10 try-out: stopping at loss 0.05 instead of 0.01 = 20 steps instead of 42 (9 min
        # instead of 17), general questions 443 instead of 430 of 570, facts 9 instead of 8 of 14.
        # max_seq_len: practice in the real setting is ~6,000 tokens (SleepConfig.real_setting).
        train=TrainConfig(lora_target_regex=_LM_ONLY, learning_rate=1e-4, stop_loss=0.05,
                          max_seq_len=8192)),
}
