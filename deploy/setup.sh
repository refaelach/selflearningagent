#!/bin/bash
# Sets up, or updates, the portal's server (Ubuntu 24.04, run as root from the checkout /opt/portal/app).
set -euo pipefail
umask 022
HERMES=ae4b49798ccf21ca5bb35906522d5ec76d82c0cf
cd /opt/portal
export UV_PYTHON_INSTALL_DIR=/opt/portal/python HOME=/root

id portal >/dev/null 2>&1 || useradd --system --home-dir /var/lib/portal --shell /usr/sbin/nologin portal
install -d -o portal -g portal -m 700 /var/lib/portal
if [ ! -f /swapfile ]; then fallocate -l 2G /swapfile; chmod 600 /swapfile; mkswap /swapfile; swapon /swapfile; echo "/swapfile none swap sw 0 0" >> /etc/fstab; fi

[ -x tools/bin/uv ] || { python3 -m venv tools; tools/bin/pip install -q uv==0.14.0; }
[ -d web ] || tools/bin/uv venv -q --python 3.13 web
tools/bin/uv pip install -q --python web/bin/python -r app/deploy/requirements.txt

[ -d hermes ] || git init -q hermes
if [ "$(git -C hermes rev-parse -q --verify HEAD || true)" != "$HERMES" ]; then
  git -C hermes fetch -q --depth 1 https://github.com/NousResearch/hermes-agent "$HERMES"
  git -C hermes checkout -q FETCH_HEAD
fi
[ -d hermes-env ] || tools/bin/uv venv -q --python 3.14 hermes-env
# From inside its folder: uv reads the version overrides Hermes needs from the pyproject.toml it stands in.
(cd hermes && ../tools/bin/uv pip install -q --python ../hermes-env/bin/python -e ".[anthropic,bedrock,mcp]" aiohttp==3.14.5)
# Compile once, here: the portal's user may not write there, so every employee would compile Hermes again at each start.
# Files that are no valid Python (test samples) make compileall complain; they are not used.
hermes-env/bin/python -m compileall -q -j 2 -x '/(tests|node_modules)/' hermes hermes-env/lib >/dev/null 2>&1 || true
web/bin/python -m compileall -q -j 2 web/lib >/dev/null 2>&1 || true
for p in hermes-env web; do $p/bin/python -c "import compileall, sysconfig, sys; sys.exit(not compileall.compile_dir(sysconfig.get_path('stdlib'), quiet=2, workers=2, maxlevels=3))" || true; done

# The employees' computers: locked containers without a network (portal/hire.py, `computer`). Whoever may talk to
# Docker is as strong as root here. Only the portal may use it: employees, and their commands, run inside containers that cannot reach it.
command -v docker >/dev/null || { apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io >/dev/null; }
usermod -aG docker portal
IMAGE=office-computer:$(sha256sum app/deploy/computer/Dockerfile | cut -c1-12)
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -q -t "$IMAGE" app/deploy/computer
BROWSER=office-browser:$(sha256sum app/deploy/browser/Dockerfile | cut -c1-12)
docker image inspect "$BROWSER" >/dev/null 2>&1 || docker build -q -t "$BROWSER" app/deploy/browser
printf 'PORTAL_COMPUTER=%s\nPORTAL_BROWSER=%s\nPORTAL_MOST_AWAKE=4\n' "$IMAGE" "$BROWSER" > /etc/portal-computer.env      # 4 at a time fit in this server's memory

# The secrets are made here and never leave the machine by themselves.
if [ ! -f /etc/portal.env ]; then
  install -m 600 /dev/null /etc/portal.env
  { echo "PORTAL_INVITE=$(openssl rand -hex 4)"; echo "PORTAL_STAFF_KEY=$(openssl rand -hex 32)"; } > /etc/portal.env
fi
# Locks the keys to people's Google accounts. A lost key means that everyone connects Google again.
grep -q ^PORTAL_KEY= /etc/portal.env || echo "PORTAL_KEY=$(openssl rand -hex 32)" >> /etc/portal.env
# Opens our own one-time page for the product's Google app: https://<the site>/#/google-app/<this word>. A new word = a new link.
grep -q ^PORTAL_GOOGLE_SETUP= /etc/portal.env || echo "PORTAL_GOOGLE_SETUP=$(openssl rand -hex 16)" >> /etc/portal.env
cat > /etc/systemd/system/portal.service <<UNIT
[Unit]
Description=The portal and its employees
After=network-online.target docker.service
Wants=network-online.target docker.service
[Service]
User=portal
WorkingDirectory=/opt/portal/app
EnvironmentFile=/etc/portal.env
EnvironmentFile=/etc/portal-computer.env
Environment=PORTAL_DATA=/var/lib/portal/data PORTAL_HOST=0.0.0.0 PORTAL_PORT=8000 AWS_REGION=us-east-1
Environment=HERMES_PYTHON=/opt/portal/hermes-env/bin/python PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ExecStart=/opt/portal/web/bin/python -m portal.app
Restart=always
RestartSec=3
TimeoutStopSec=45
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/var/lib/portal
[Install]
WantedBy=multi-user.target
UNIT

# Beside the portal (deploy/ops.py): a backup every night, and an email to us when something breaks. Where to, is in /etc/portal-ops.env (deploy/aws.yaml).
job() {                                                  # name, what, when, more lines
cat > "/etc/systemd/system/portal-$1.service" <<UNIT
[Unit]
Description=The portal: $1
After=network-online.target
[Service]
Type=oneshot
User=portal
EnvironmentFile=/etc/portal.env
EnvironmentFile=/etc/portal-ops.env
Environment=PORTAL_DATA=/var/lib/portal/data PORTAL_PORT=8000 AWS_REGION=us-east-1 PYTHONDONTWRITEBYTECODE=1
ExecStart=/opt/portal/web/bin/python /opt/portal/app/deploy/ops.py $1
$3
Nice=10
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/var/lib/portal
TimeoutStartSec=1800
UNIT
printf '[Unit]\nDescription=The portal: %s\n[Timer]\nOnCalendar=%s\nPersistent=true\n[Install]\nWantedBy=timers.target\n' "$1" "$2" > "/etc/systemd/system/portal-$1.timer"
}
if [ -f /etc/portal-ops.env ]; then
  job backup "*-*-* 04:30 Asia/Jerusalem" "ExecStartPost=+/opt/portal/web/bin/python /opt/portal/app/deploy/ops.py tidy"
  job watch "*:0/5" ""
fi
systemctl daemon-reload
systemctl enable -q portal
systemctl restart portal
[ ! -f /etc/portal-ops.env ] || systemctl enable -q --now portal-backup.timer portal-watch.timer
echo "portal: ready"
