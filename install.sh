#!/usr/bin/env bash
# Switchboard installer: for your user only, no sudo needed.
#   ./install.sh            install (or update) and start the background helper
#   ./install.sh --no-helper   install without the background helper (no alerts/auto-summaries)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/share/switchboard/app"
BIN="$HOME/.local/bin"
HELPER=1
[ "${1:-}" = "--no-helper" ] && HELPER=0

echo "Checking what Switchboard needs…"
missing=()
python3 -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk' 2>/dev/null || missing+=(python3-gi gir1.2-gtk-3.0)
python3 -c 'import gi; gi.require_version("WebKit2","4.1"); from gi.repository import WebKit2' 2>/dev/null || missing+=(gir1.2-webkit2-4.1)
python3 -c 'import markdown' 2>/dev/null || missing+=(python3-markdown)
python3 -c 'import gi; gi.require_foreign("cairo")' 2>/dev/null || missing+=(python3-gi-cairo)
command -v tmux >/dev/null || missing+=(tmux)
command -v wmctrl >/dev/null || missing+=(wmctrl)
command -v xprop >/dev/null || missing+=(x11-utils)
command -v notify-send >/dev/null || missing+=(libnotify-bin)
if [ ${#missing[@]} -gt 0 ]; then
  echo
  echo "Please install these first (Debian / Ubuntu / Linux Mint names):"
  echo "  sudo apt install ${missing[*]}"
  echo "Then run ./install.sh again."
  exit 1
fi
command -v claude >/dev/null || echo "Note: Claude Code ('claude') isn't on your PATH; Switchboard needs it to open sessions."

mkdir -p "$APP" "$BIN" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"
rm -rf "$APP/switchboard" "$APP/bin" "$APP/data"
cp -r "$HERE/switchboard" "$HERE/bin" "$HERE/data" "$APP/"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
ln -sf "$APP/bin/switchboard" "$BIN/switchboard"
cp "$HERE/data/switchboard.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/switchboard.svg"
# Picture versions too, for docks and panels that prefer them over SVG
python3 - "$HERE/data/switchboard.svg" "$HOME/.local/share/icons/hicolor" <<'PY' || true
import sys, os, gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf
for n in (16, 24, 32, 48, 64, 128, 256):
    d = os.path.join(sys.argv[2], f"{n}x{n}", "apps")
    os.makedirs(d, exist_ok=True)
    GdkPixbuf.Pixbuf.new_from_file_at_size(sys.argv[1], n, n).savev(
        os.path.join(d, "switchboard.png"), "png", [], [])
PY
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
cat > "$HOME/.local/share/applications/switchboard.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Switchboard
Comment=All your Claude Code sessions: open, read, search, summarise, alerts
Exec="$BIN/switchboard"
Icon=switchboard
Terminal=false
Categories=Development;
Keywords=claude;session;resume;remote;agent;ai;
StartupWMClass=switchboard
DESK

if [ $HELPER = 1 ]; then
  mkdir -p "$HOME/.config/autostart"
  cat > "$HOME/.config/autostart/switchboard-helper.desktop" <<AUTO
[Desktop Entry]
Type=Application
Name=Switchboard helper
Comment=Alerts when a Claude Code session needs you; keeps summaries and search fresh
Exec="$BIN/switchboard" --watch
Icon=switchboard
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
AUTO
  "$BIN/switchboard" --stop-watch >/dev/null 2>&1 || true
  (setsid "$BIN/switchboard" --watch </dev/null >/dev/null 2>&1 &)
  echo "Background helper started (it also starts at every login)."
fi

# A running phone page keeps the old code: restart it (it exits by itself when switched off).
"$BIN/switchboard" --stop-phone-page >/dev/null 2>&1 || true
sleep 1
(setsid "$BIN/switchboard" --phone-page </dev/null >/dev/null 2>&1 &)

case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to your PATH to run 'switchboard' from a terminal.";; esac
echo
echo "Installed. Open Switchboard from your menu, or run: switchboard"
echo "Settings (local model, terminal, to-do file, groups): ~/.config/switchboard/config.json"
