#!/usr/bin/env bash
# Remove Musterpoint. Your Claude Code sessions are not touched.
#   ./uninstall.sh          remove the app, menu entry and helper; keep your Musterpoint data
#   ./uninstall.sh --all    also delete Musterpoint's own data (names, summaries, index, its Bin).
#                           Archived conversations are always kept.
set -euo pipefail
"$HOME/.local/bin/musterpoint" --stop-watch >/dev/null 2>&1 || true
"$HOME/.local/bin/musterpoint" --stop-phone-page --off >/dev/null 2>&1 || true
# Take Musterpoint's status line and permission hook out of Claude's settings first (others stay)
if [ -d "$HOME/.local/share/musterpoint/app/musterpoint" ]; then
  /usr/bin/env python3 - "$HOME/.local/share/musterpoint/app" <<'PY' || echo "Note: check ~/.claude/settings.json for Musterpoint entries."
import sys
sys.path.insert(0, sys.argv[1])
from musterpoint import limits
for p in (limits.set_statusline(False), limits.set_permission_hook(False)):
    if p:
        print("Note:", p)
PY
fi
rm -rf "$HOME/.local/share/musterpoint/app"
rm -f "$HOME/.local/bin/musterpoint-statusline" "$HOME/.local/bin/musterpoint-permission-hook"
rm -f "$HOME/.local/bin/musterpoint" "$HOME/.local/share/applications/musterpoint.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/musterpoint.svg" \
      "$HOME"/.local/share/icons/hicolor/*x*/apps/musterpoint.png \
      "$HOME/.config/autostart/musterpoint-helper.desktop" "$HOME/.config/autostart/musterpoint-reopen.desktop" \
      "$HOME/.config/autostart/musterpoint-phone.desktop"
if [ "${1:-}" = "--all" ]; then
  echo "Sessions in Musterpoint's Bin will be deleted for good. Type yes to continue:"
  read -r ans
  if [ "$ans" = "yes" ]; then
    rm -rf "$HOME/.local/state/musterpoint" "${XDG_CONFIG_HOME:-$HOME/.config}/musterpoint" \
      "$HOME/.local/share/musterpoint/bin" "$HOME/.local/share/musterpoint/claims"
    # Archived conversations and handovers may be the only copies: never deleted here.
    for d in archive handovers; do
      if [ -n "$(ls -A "$HOME/.local/share/musterpoint/$d" 2>/dev/null)" ]; then
        echo "Kept: $HOME/.local/share/musterpoint/$d"
      fi
    done
  fi
fi
for d in bin archive; do
  [ -d "$HOME/.local/share/musterpoint/$d" ] || continue
  n=$(find "$HOME/.local/share/musterpoint/$d" -maxdepth 1 -mindepth 1 -type d | wc -l)
  [ "$n" = 0 ] || echo "Note: $n session(s) are still in $HOME/.local/share/musterpoint/$d (reinstall to restore them)."
done
echo "Musterpoint removed."
