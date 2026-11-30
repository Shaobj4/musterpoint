#!/usr/bin/env bash
# Remove Switchboard. Your Claude Code sessions are not touched.
#   ./uninstall.sh          remove the app, menu entry and helper; keep your Switchboard data
#   ./uninstall.sh --all    also delete Switchboard's own data (names, summaries, index, its Bin)
set -euo pipefail
"$HOME/.local/bin/switchboard" --stop-watch >/dev/null 2>&1 || true
rm -rf "$HOME/.local/share/switchboard/app"
rm -f "$HOME/.local/bin/switchboard" "$HOME/.local/share/applications/switchboard.desktop" \
      "$HOME/.local/share/icons/hicolor/scalable/apps/switchboard.svg" \
      "$HOME"/.local/share/icons/hicolor/*x*/apps/switchboard.png \
      "$HOME/.config/autostart/switchboard-helper.desktop" "$HOME/.config/autostart/switchboard-reopen.desktop"
if [ "${1:-}" = "--all" ]; then
  echo "Sessions in Switchboard's Bin will be deleted for good. Type yes to continue:"
  read -r ans
  [ "$ans" = "yes" ] && rm -rf "$HOME/.local/state/switchboard" "$HOME/.local/share/switchboard" \
    "${XDG_CONFIG_HOME:-$HOME/.config}/switchboard"
fi
echo "Switchboard removed."
