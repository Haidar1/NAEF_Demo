#!/usr/bin/env bash
# One-command install:  bash scripts/install.sh   (Linux/macOS; Python 3.10+)
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
[ -f .env ] || cp .env.example .env
naef init
echo
echo "Installed. Next:"
echo "  naef demo                                   # full simulated pipeline, ~5 minutes"
echo "  naef adduser admin 'a-long-password' administrator && naef serve-api   # UI at http://127.0.0.1:8000"
