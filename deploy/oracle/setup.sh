#!/usr/bin/env bash
# Set up NAEF on a fresh Ubuntu VM (Oracle Always Free in Johannesburg, Arm or x86).
#   sudo bash setup.sh /home/ubuntu/naef_complete.zip [--tunnel]
# DRY_RUN=1 prints what it would do and changes nothing.
set -euo pipefail
ZIP="${1:?usage: sudo bash setup.sh naef_complete.zip [--tunnel]}"; TUNNEL="${2:-}"
dry() { [ "${DRY_RUN:-}" = 1 ]; }
run() { if dry; then echo "+ $*"; else "$@"; fi }
put() { if dry; then echo "+ write $1"; cat >/dev/null; else cat >"$1"; fi }
dry || [ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
[ -f "$ZIP" ] || dry || { echo "File not found: $ZIP"; exit 1; }

run apt-get update -y
run apt-get install -y python3 python3-venv python3-pip unzip curl ufw
id naef >/dev/null 2>&1 || run useradd --system --create-home --shell /usr/sbin/nologin naef
run mkdir -p /opt/naef /tmp/naef_unpack
run unzip -q -o "$ZIP" -d /tmp/naef_unpack
run cp -a /tmp/naef_unpack/naef/. /opt/naef/
run chown -R naef:naef /opt/naef
run runuser -u naef -- bash -c 'cd /opt/naef && python3 -m venv .venv && . .venv/bin/activate && pip install --upgrade pip && pip install -e . && cp -n .env.example .env && naef init'

# first administrator with a random password, shown once
PW="$(head -c 18 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 16)"
if runuser -u naef -- /opt/naef/.venv/bin/naef --home /opt/naef/data adduser admin "$PW" administrator >/dev/null 2>&1 || dry; then ADMIN_MSG="Sign in as  admin  with password  $PW  (shown once; change it in Admin)."; else ADMIN_MSG="An admin user already exists; password unchanged."; fi

for u in naef-api.service naef-backup.service naef-backup.timer; do run cp "/opt/naef/deploy/systemd/$u" /etc/systemd/system/; done
run systemctl daemon-reload
run systemctl enable --now naef-api.service naef-backup.timer

# firewall: SSH only. The app listens on 127.0.0.1 and is reached through the tunnel.
run ufw allow OpenSSH
run ufw --force enable

if [ "$TUNNEL" = "--tunnel" ]; then
  ARCH="$(uname -m)"; case "$ARCH" in aarch64|arm64) CF=arm64;; *) CF=amd64;; esac
  run curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$CF" -o /usr/local/bin/cloudflared
  run chmod +x /usr/local/bin/cloudflared
  put /etc/systemd/system/cloudflared-quick.service <<'UNIT'
[Unit]
Description=Cloudflare quick tunnel to NAEF (temporary https URL)
After=network-online.target naef-api.service
[Service]
ExecStart=/usr/local/bin/cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000
Restart=on-failure
[Install]
WantedBy=multi-user.target
UNIT
  run systemctl daemon-reload
  run systemctl enable --now cloudflared-quick.service
fi

cat <<MSG

NAEF is installed and running as a service on 127.0.0.1:8000.
$ADMIN_MSG
Public URL (quick tunnel, changes on restart):
  sudo journalctl -u cloudflared-quick --no-pager | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1
Then open that URL, sign in, go to Field data and create phone links.
MSG
