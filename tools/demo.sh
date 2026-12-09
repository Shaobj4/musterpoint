#!/usr/bin/env bash
# Try Musterpoint with made-up sessions. Your own sessions, settings and computer are not touched.
#   tools/demo.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
D="$(mktemp -d)"
python3 "$HERE/tools/make-demo.py" "$D" >/dev/null
trap 'HOME="$D" python3 "$HERE/tools/make-demo.py" --stop; rm -rf "$D"' EXIT
env -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_STATE_HOME -u CODEX_HOME -u TMUX HOME="$D" \
  python3 "$HERE/bin/musterpoint"
