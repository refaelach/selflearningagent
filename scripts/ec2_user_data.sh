#!/bin/bash
# EC2 user-data (Deep Learning AMI, one GPU): runs experiment 2 (Hermes vs Hermes + dreamer),
# syncs everything to S3 every 5 minutes, then the instance shuts down (= terminates).
# Hard cap: shutdown after MAX_MINUTES whatever happens.
# Placeholders filled at launch: __RUN_ID__, __BUCKET__, __COMMIT__, __RUN_ARGS__, __BASELINE__.
# Code comes from S3: `git archive __COMMIT__ | xz | base64`, split into code/part* under the
# run's prefix (no GitHub key on the box). __BASELINE__ (optional) is an S3 key under runs/
# holding an earlier results.json whose hermes arm is reused (--baseline).
export HOME=/root
RUN=__RUN_ID__
BUCKET=__BUCKET__
MAX_MINUTES=480
HERMES_COMMIT=ae4b49798ccf21ca5bb35906522d5ec76d82c0cf
OUT=/opt/run
DEST="s3://$BUCKET/runs/$RUN"
mkdir -p "$OUT"
exec > >(tee -a "$OUT/boot.log") 2>&1
set -x
shutdown -h +"$MAX_MINUTES"

( while true; do aws s3 sync "$OUT" "$DEST" --quiet --exclude "*/adapter/*"; sleep 300; done ) &

finish() {
  echo "$1" > "$OUT/STATUS"
  aws s3 sync "$OUT" "$DEST" --quiet --exclude "*/adapter/*"
  shutdown -h now
  exit 0
}

nvidia-smi
df -h /
for a in /opt/pytorch/bin/activate /opt/conda/bin/activate; do
  [ -f "$a" ] && source "$a" && break
done
python -c 'import torch; print(torch.__version__, torch.cuda.is_available())' || finish "no torch"

mkdir -p /opt/code /opt/repo
aws s3 cp "$DEST/code/" /opt/code/ --recursive --quiet || finish "code download failed"
cat /opt/code/part* | base64 -d | xz -d | tar -x -C /opt/repo || finish "code unpack failed"
if aws s3 ls "$DEST/fix.b64" >/dev/null 2>&1; then
  aws s3 cp "$DEST/fix.b64" - | base64 -d | xz -d | (cd /opt/repo && git apply) || finish "patch failed"
fi
cd /opt/repo && echo "code: __COMMIT__"
ARGS="__RUN_ARGS__"
if [ -n "__BASELINE__" ]; then
  aws s3 cp "s3://$BUCKET/runs/__BASELINE__" "$OUT/baseline.json" --quiet || finish "baseline download failed"
  ARGS="$ARGS --baseline $OUT/baseline.json"
fi
python -c 'import torch; print("torch==" + torch.__version__.split("+")[0])' > /tmp/constraints.txt
pip install -q -c /tmp/constraints.txt -e '.[engine,dev]' || finish "pip install failed"
# The DLAMI ships transformer_engine; peft imports it when present and its CUDA libs fail to load
# (libcudnn_graph.so.9), which crashed every LoRA step. We do not use it: remove it, then check.
pip uninstall -y -q transformer_engine transformer_engine_torch transformer_engine_cu12 transformer-engine 2>/dev/null || true
python -c 'import peft, transformers; from peft import LoraConfig; print("peft", peft.__version__)' || finish "peft import failed"
python -m pytest -q || finish "tests failed"

# Hermes Agent, pinned, installed its own way (setup-hermes.sh: pinned Python + deps in ~/.hermes)
mkdir -p /opt/hermes && git -C /opt/hermes init -q
git -C /opt/hermes fetch -q --depth 1 https://github.com/NousResearch/hermes-agent "$HERMES_COMMIT" \
  && git -C /opt/hermes checkout -q FETCH_HEAD || finish "hermes fetch failed"
(cd /opt/hermes && ./setup-hermes.sh --runtime-only) || finish "hermes setup failed"
HERMES_PYTHONPATH=$(cd /opt/hermes && bash -c 'source ./activate >/dev/null 2>&1; echo "$PYTHONPATH"')
HERMES_PYTHON=$(cd /opt/hermes && bash -c 'source ./activate >/dev/null 2>&1; command -v python')
export HERMES_PYTHONPATH HERMES_PYTHON

cd /opt/repo
python -u experiments/context_loss/run.py --out "$OUT/context_loss" $ARGS 2>&1 | tee "$OUT/run.log"
finish "run exited ${PIPESTATUS[0]}"
