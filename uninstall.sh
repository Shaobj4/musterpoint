#!/usr/bin/env bash
# Remove Switchboard. Your Claude Code sessions are not touched.
#   ./uninstall.sh          remove the app, menu entry and helper; keep your Switchboard data
#   ./uninstall.sh --all    also delete Switchboard's own data (names, summaries, index, its Bin).
#                           Archived conversations are always kept.
set -euo pipefail
"$HOME/.local/bin/switchboard" --stop-watch >/dev/null 2>&1 || true
"$HOME/.local/bin/switchboard" --stop-phone-page --off >/dev/null 2>&1 || true
rm -rf "$HOME/.local/share/switchboard/app"
rm -f "$HOME/.local/bin/switchboard" "$HOME/.local/share/applications/switchboard.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/switchboard.svg" \
      "$HOME"/.local/share/icons/hicolor/*x*/apps/switchboard.png \
      "$HOME/.config/autostart/switchboard-helper.desktop" "$HOME/.config/autostart/switchboard-reopen.desktop" \
      "$HOME/.config/autostart/switchboard-phone.desktop"
if [ "${1:-}" = "--all" ]; then
  echo "Sessions in Switchboard's Bin will be deleted for good. Type yes to continue:"
  read -r ans
  if [ "$ans" = "yes" ]; then
    rm -rf "$HOME/.local/state/switchboard" "${XDG_CONFIG_HOME:-$HOME/.config}/switchboard" \
      "$HOME/.local/share/switchboard/bin" "$HOME/.local/share/switchboard/claims"
    # Archived conversations and handovers may be the only copies: never deleted here.
    for d in archive handovers; do
      if [ -n "$(ls -A "$HOME/.local/share/switchboard/$d" 2>/dev/null)" ]; then
        echo "Kept: $HOME/.local/share/switchboard/$d"
      fi
    done
  fi
fi
for d in bin archive; do
  [ -d "$HOME/.local/share/switchboard/$d" ] || continue
  n=$(find "$HOME/.local/share/switchboard/$d" -maxdepth 1 -mindepth 1 -type d | wc -l)
  [ "$n" = 0 ] || echo "Note: $n session(s) are still in $HOME/.local/share/switchboard/$d (reinstall to restore them)."
done
echo "Switchboard removed."
