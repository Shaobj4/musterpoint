#!/usr/bin/env bash
# Switchboard installer: for your user only, no sudo needed.
#   ./install.sh               install (or update) and start the background helper
#   ./install.sh --no-helper   without the background helper (no alerts or automatic summaries)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/share/switchboard/app"
BIN="$HOME/.local/bin"
HELPER=1
case "${1:-}" in
  "") ;;
  --no-helper) HELPER=0 ;;
  -h|--help) sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) echo "Unknown option: $1 (try --help). Nothing was installed."; exit 1 ;;
esac
if [ "$(id -u)" = 0 ]; then
  echo "Please run this as yourself, without sudo: Switchboard is installed for one user."
  echo "Nothing was installed."
  exit 1
fi

echo "Checking what Switchboard needs…"
# The system's Python first: packages installed with apt, dnf or pacman go there, not into
# conda, pyenv or a virtual environment.
CHECK='
import sys
assert sys.version_info >= (3, 10), "Python 3.10 or newer is needed"
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2
gi.require_foreign("cairo")
import markdown
'
PY=""; WHY=""
for p in /usr/bin/python3 "$(command -v python3 || true)"; do
  [ -n "$p" ] && [ -x "$p" ] || continue
  if WHY="$("$p" -c "$CHECK" 2>&1)"; then PY="$p"; break; fi
done
missing=0
[ -n "$PY" ] || missing=1
tools="tmux notify-send"
[ "${XDG_SESSION_TYPE:-}" = wayland ] || tools="$tools wmctrl xprop"
lost=""
for t in $tools; do command -v "$t" >/dev/null || { missing=1; lost="$lost $t"; }; done
if [ $missing = 1 ]; then
  echo
  [ -n "$PY" ] || echo "Python can't load everything yet: $(echo "$WHY" | tail -1)"
  [ -z "$lost" ] || echo "Not found:$lost"
  id="$( . /etc/os-release 2>/dev/null && echo "${ID:-} ${ID_LIKE:-}" || true)"
  echo
  echo "Please install what is missing with this command, then run ./install.sh again:"
  case " $id " in
    *" fedora "*|*" rhel "*)
      echo "  sudo dnf install python3-gobject gtk3 webkit2gtk4.1 python3-markdown python3-cairo tmux wmctrl xprop libnotify" ;;
    *" arch "*)
      echo "  sudo pacman -S --needed python-gobject gtk3 webkit2gtk-4.1 python-markdown python-cairo tmux wmctrl xorg-xprop libnotify" ;;
    *" debian "*|*" ubuntu "*)
      echo "  sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1 python3-markdown tmux wmctrl x11-utils libnotify-bin" ;;
    *)
      echo "  (your system's names for) Python GObject bindings, GTK 3, WebKit2GTK 4.1, Python Markdown,"
      echo "  Python Cairo, tmux, wmctrl, xprop, notify-send" ;;
  esac
  echo "Nothing was installed."
  exit 1
fi

mkdir -p "$APP" "$BIN" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"
# Copy beside the old one first, so a failed copy can't leave half an app
NEW="$APP/.new"
rm -rf "$NEW" && mkdir -p "$NEW"
cp -r "$HERE/switchboard" "$HERE/bin" "$HERE/data" "$NEW/"
find "$NEW" -name __pycache__ -prune -exec rm -rf {} +
sed -i "1s|.*|#!$PY|" "$NEW/bin/switchboard"     # the Python that was just checked
for d in switchboard bin data; do rm -rf "${APP:?}/$d" && mv "$NEW/$d" "$APP/$d"; done
rm -rf "$NEW"
ln -sf "$APP/bin/switchboard" "$BIN/switchboard"
cp "$HERE/data/switchboard.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/switchboard.svg"
# Picture versions too, for docks and panels that prefer them over SVG
"$PY" - "$HERE/data/switchboard.svg" "$HOME/.local/share/icons/hicolor" <<'PY' || true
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

# Programs started from a menu often can't see your terminal's PATH: note where claude is.
CLAUDE="$(command -v claude || true)"
if [ -n "$CLAUDE" ]; then
  "$PY" - "$CLAUDE" "$APP" <<'PY' || true
import sys
sys.path.insert(0, sys.argv[2])
from switchboard import config
config.put("claude_bin", sys.argv[1])
PY
else
  echo "Note: Claude Code ('claude') wasn't found. Install it, then run ./install.sh again."
fi

"$BIN/switchboard" --stop-watch >/dev/null 2>&1 || true
AUTO="$HOME/.config/autostart/switchboard-helper.desktop"
if [ $HELPER = 1 ]; then
  mkdir -p "$HOME/.config/autostart"
  cat > "$AUTO" <<AUTO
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
  (setsid "$BIN/switchboard" --watch </dev/null >/dev/null 2>&1 &)
  echo "Background helper started (it also starts at every login)."
else
  rm -f "$AUTO"
  echo "Installed without the background helper: no alerts or automatic summaries."
fi

# A running phone page keeps the old code: restart it (it exits by itself when switched off).
"$BIN/switchboard" --stop-phone-page >/dev/null 2>&1 || true
sleep 1
(setsid "$BIN/switchboard" --phone-page </dev/null >/dev/null 2>&1 &)

case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to your PATH to run 'switchboard' from a terminal.";; esac
[ "${XDG_SESSION_TYPE:-}" = wayland ] && echo "Note: on Wayland, Switchboard can't bring other windows to the front."
echo
echo "Installed. Open Switchboard from your menu, or run: switchboard"
echo "If it was open already, close and reopen it to get this version."
echo "Settings: ~/.config/switchboard/config.json"
