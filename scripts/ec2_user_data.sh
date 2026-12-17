#!/bin/bash
# EC2 user-data (Deep Learning AMI, one GPU): runs experiment 2 (Hermes vs Hermes + dreamer),
# syncs everything to S3 every 5 minutes, then the instance shuts down (= terminates).
# Hard cap: shutdown after MAX_MINUTES whatever happens.
# Placeholders filled at launch: __RUN_ID__, __BUCKET__, __COMMIT__.
# Code comes from GitHub with a temporary read-only deploy key kept in SSM Parameter Store
# (/selflearningagent/deploy_key); the box deletes the parameter right after cloning.
export HOME=/root
RUN=__RUN_ID__
BUCKET=__BUCKET__
MAX_MINUTES=360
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

KEY=/root/.ssh/deploy_key
mkdir -p /root/.ssh && chmod 700 /root/.ssh
aws ssm get-parameter --region us-east-1 --name /selflearningagent/deploy_key --with-decryption \
  --query Parameter.Value --output text > "$KEY" && chmod 600 "$KEY" || finish "no deploy key"
aws ssm delete-parameter --region us-east-1 --name /selflearningagent/deploy_key || true
set +x
GIT_SSH_COMMAND="ssh -i $KEY -o StrictHostKeyChecking=accept-new" \
  git clone -q git@github.com:refaelach/selflearningagent.git /opt/repo || finish "clone failed"
set -x
rm -f "$KEY"
cd /opt/repo && git checkout -q __COMMIT__ || finish "checkout failed"
git log --oneline -1
python -c 'import torch; print("torch==" + torch.__version__.split("+")[0])' > /tmp/constraints.txt
pip install -q -c /tmp/constraints.txt -e '.[engine,dev]' || finish "pip install failed"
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
python -u experiments/context_loss/run.py --out "$OUT/context_loss" 2>&1 | tee "$OUT/run.log"
finish "run exited ${PIPESTATUS[0]}"
