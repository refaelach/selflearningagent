#!/usr/bin/env bash
# Run experiment 1 on a rented GPU box (one A6000 48GB is enough for an 8B in bf16 + LoRA).
# Usage, from the repo root on the box:  bash scripts/box_run.sh [arms]
set -euo pipefail
ARMS="${1:-sleepless,notes,naive-sft,sleep}"
pip install -q -e '.[engine,dev]'
python -m pytest -q
python - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download("NousResearch/Hermes-3-Llama-3.1-8B")
PY
mkdir -p runs
python -u experiments/remember_yesterday/run.py --arms "$ARMS" --out runs/remember_yesterday \
  2>&1 | tee runs/remember_yesterday.log
