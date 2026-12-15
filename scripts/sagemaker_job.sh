#!/usr/bin/env bash
# Entry point for the SageMaker training job (AWS PyTorch training container, one GPU).
# Clones the repo, installs pinned deps without touching the container's torch, runs the tests,
# then experiment 1. Everything under /opt/ml/checkpoints is synced to S3 while the job runs.
set -euxo pipefail
BRANCH="${BRANCH:-claude/zealous-planck-3cs7ja}"
ARMS="${ARMS:-sleepless,notes,naive-sft,sleep}"
OUT=/opt/ml/checkpoints/remember_yesterday
mkdir -p "$OUT"
nvidia-smi || true
df -h || true
# model cache on the biggest local disk that is NOT synced to S3
CACHE_ROOT=$(df --output=avail,target /tmp /opt/ml/input 2>/dev/null | tail -n +2 | sort -n | tail -1 | awk '{print $2}')
export HF_HOME="$CACHE_ROOT/hf"
cd /tmp && rm -rf repo
git clone --depth 1 -b "$BRANCH" https://github.com/refaelach/selflearningagent.git repo
cd repo && git log --oneline -1
python -c 'import torch; print("torch==" + torch.__version__.split("+")[0])' > /tmp/constraints.txt
pip install -q -c /tmp/constraints.txt -e '.[engine,dev]'
python -m pytest -q
EXPERIMENT="${EXPERIMENT:-context_loss}"
if [ "$EXPERIMENT" = context_loss ]; then
  OUT=/opt/ml/checkpoints/context_loss; mkdir -p "$OUT"
  python -u experiments/context_loss/run.py --out "$OUT" 2>&1 | tee "$OUT/run.log"
else
  python -u experiments/remember_yesterday/run.py --arms "$ARMS" --out "$OUT" 2>&1 | tee "$OUT/run.log"
fi
