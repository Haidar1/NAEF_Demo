#!/usr/bin/env bash
# Create a GitHub repository from this folder and push it.
#   bash scripts/publish_to_github.sh my-naef            # private (recommended until the dataset licence is settled)
#   bash scripts/publish_to_github.sh my-naef --public
# Needs git and the GitHub CLI (https://cli.github.com), signed in with `gh auth login`. DRY_RUN=1 previews. SKIP_TESTS=1 skips pytest.
set -euo pipefail
REPO="${1:?usage: bash scripts/publish_to_github.sh <repo-name> [--public]}"; VIS="--private"; [ "${2:-}" = "--public" ] && VIS="--public"
cd "$(dirname "$0")/.."
dry() { [ "${DRY_RUN:-}" = 1 ]; }
run() { if dry; then echo "+ $*"; else "$@"; fi }
dry || { command -v git >/dev/null || { echo "Install git first."; exit 1; }; command -v gh >/dev/null || { echo "Install the GitHub CLI (cli.github.com) and run: gh auth login"; exit 1; }; gh auth status >/dev/null || { echo "Run: gh auth login"; exit 1; }; }
[ -d .git ] || run git init -q -b main
run git add -A
if ! dry; then
  BAD="$(git ls-files --cached | grep -E '(^|/)\.env$|secret\.key|(^|/)data/naef\.db($|-)|data/backups/|data/field_samples\.csv' || true)"
  [ -z "$BAD" ] || { echo "Refusing to publish: these files must not be committed:"; echo "$BAD"; exit 1; }
  BIG="$(git ls-files --cached | while read -r f; do [ -f "$f" ] && [ "$(stat -c %s "$f")" -gt 90000000 ] && echo "$f"; done || true)"
  [ -z "$BIG" ] || { echo "Files over 90 MB (GitHub limit is 100 MB):"; echo "$BIG"; exit 1; }
fi
if [ "${SKIP_TESTS:-}" != 1 ] && ! dry && [ -x .venv/bin/pytest ]; then .venv/bin/pytest -q; fi
run git -c user.name="${GIT_AUTHOR_NAME:-$(git config user.name || echo naef)}" -c user.email="${GIT_AUTHOR_EMAIL:-$(git config user.email || echo naef@users.noreply.github.com)}" commit -q -m "Initial commit: NAEF"
run gh repo create "$REPO" $VIS --source=. --remote=origin --push
echo "Done. Open the repository on GitHub, then the Actions tab to see the tests run."
