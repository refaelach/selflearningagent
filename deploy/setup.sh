#!/bin/bash
# Sets up, or updates, the portal's server (Ubuntu 24.04, run as root from the checkout /opt/portal/app).
set -euo pipefail
HERMES=ae4b49798ccf21ca5bb35906522d5ec76d82c0cf
cd /opt/portal
export UV_PYTHON_INSTALL_DIR=/opt/portal/python HOME=/root

id portal >/dev/null 2>&1 || useradd --system --home-dir /var/lib/portal --shell /usr/sbin/nologin portal
install -d -o portal -g portal -m 700 /var/lib/portal
if [ ! -f /swapfile ]; then fallocate -l 2G /swapfile; chmod 600 /swapfile; mkswap /swapfile; swapon /swapfile; echo "/swapfile none swap sw 0 0" >> /etc/fstab; fi

[ -x tools/bin/uv ] || { python3 -m venv tools; tools/bin/pip install -q uv; }
[ -d web ] || tools/bin/uv venv -q --python 3.13 web
tools/bin/uv pip install -q --python web/bin/python -r app/deploy/requirements.txt

if [ ! -d hermes ]; then
  git init -q hermes
  git -C hermes fetch -q --depth 1 https://github.com/NousResearch/hermes-agent "$HERMES"
  git -C hermes checkout -q FETCH_HEAD
fi
[ -d hermes-env ] || tools/bin/uv venv -q --python 3.14 hermes-env
# From inside its folder: uv reads the version overrides Hermes needs from the pyproject.toml it stands in.
(cd hermes && ../tools/bin/uv pip install -q --python ../hermes-env/bin/python -e ".[anthropic,bedrock]" aiohttp==3.14.5)

# The two secrets are made here and never leave the machine by themselves.
if [ ! -f /etc/portal.env ]; then
  install -m 600 /dev/null /etc/portal.env
  { echo "PORTAL_INVITE=$(openssl rand -hex 4)"; echo "PORTAL_STAFF_KEY=$(openssl rand -hex 32)"; } > /etc/portal.env
fi
cat > /etc/systemd/system/portal.service <<UNIT
[Unit]
Description=The portal and its employees
After=network-online.target
Wants=network-online.target
[Service]
User=portal
WorkingDirectory=/opt/portal/app
EnvironmentFile=/etc/portal.env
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
systemctl daemon-reload
systemctl enable -q portal
systemctl restart portal
echo "portal: ready"
