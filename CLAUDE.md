# CLAUDE.md

Read `README.md` first. The owner has ADHD: short replies, one idea at a time.

## Hard rules
- **No Chinese models in any role** (DeepSeek, Qwen, Kimi/Moonshot, GLM/Zhipu, MiniMax).
  Model ids live in `sleepcycle/config.py`; a new model needs owner approval.
- **No oracle inside the sleep loop.** The gate is self-supervised (held-out self-quiz +
  retention vs the base model). Answer keys are report cards only.
- **Answer keys and test material are written in the Claude Code session**, never by the model
  being tested.
- **Honest results.** Report every arm, including the ones that lose. Not run = say not run.

## Working
- Tests: `bash scripts/test.sh` runs everything, the product too (no torch needed; keep green).
  `python -m pytest -q` alone skips most product tests when packages are missing.
- GPU code is in `sleepcycle/backends.py`; torch/transformers/peft are imported inside functions.
- Never put a model id or name in a commit message.
