#!/usr/bin/env bash
# Entry point for the SageMaker training job (AWS PyTorch training container, one GPU).
# Clones the repo, installs pinned deps without touching the container's torch, runs the tests,
# then the chosen experiment (default: context_loss, Hermes vs Hermes + dreamer). Everything under /opt/ml/checkpoints is synced to S3 while the job runs.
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
  # Hermes Agent, pinned to the commit the plugin was written against, installed its own way
  # (it builds no wheel; setup-hermes.sh fetches its pinned Python + deps into ~/.hermes)
  HERMES_COMMIT="${HERMES_COMMIT:-ae4b49798ccf21ca5bb35906522d5ec76d82c0cf}"
  rm -rf /tmp/hermes && mkdir /tmp/hermes && git -C /tmp/hermes init -q
  git -C /tmp/hermes fetch -q --depth 1 https://github.com/NousResearch/hermes-agent "$HERMES_COMMIT"
  git -C /tmp/hermes checkout -q FETCH_HEAD
  (cd /tmp/hermes && ./setup-hermes.sh --runtime-only)
  HERMES_PYTHONPATH=$(cd /tmp/hermes && bash -c 'source ./activate >/dev/null 2>&1; echo "$PYTHONPATH"')
  HERMES_PYTHON=$(cd /tmp/hermes && bash -c 'source ./activate >/dev/null 2>&1; command -v python')
  export HERMES_PYTHONPATH HERMES_PYTHON
  python -u experiments/context_loss/run.py --out "$OUT" 2>&1 | tee "$OUT/run.log"
else
  python -u experiments/remember_yesterday/run.py --arms "$ARMS" --out "$OUT" 2>&1 | tee "$OUT/run.log"
fi
