#!/usr/bin/env bash
# Musterpoint installer: for your user only, no sudo needed.
#   ./install.sh               install (or update) and start the background helper
#   ./install.sh --no-helper   without the background helper (no alerts or automatic summaries)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/share/musterpoint/app"
BIN="$HOME/.local/bin"
HELPER=1
case "${1:-}" in
  "") ;;
  --no-helper) HELPER=0 ;;
  -h|--help) sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) echo "Unknown option: $1 (try --help). Nothing was installed."; exit 1 ;;
esac
if [ "$(id -u)" = 0 ]; then
  echo "Please run this as yourself, without sudo: Musterpoint is installed for one user."
  echo "Nothing was installed."
  exit 1
fi

echo "Checking what Musterpoint needs…"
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

# Musterpoint was called Switchboard until 0.10.0: its folders move to the new name once, and the
# old name stays as a link to the new folder, so nothing that remembers an old path breaks.
OLD_LAUNCHER=0
if [ -e "$BIN/switchboard" ] || [ -L "$BIN/switchboard" ]; then OLD_LAUNCHER=1; fi
move_old() {
  local old="$1/switchboard" new="$1/musterpoint" extra
  [ -e "$old" ] || [ -L "$old" ] || return 0                       # nothing under the old name
  if [ -L "$old" ] && [ "$(readlink -f "$old")" = "$(readlink -f "$new" 2>/dev/null)" ]; then
    return 0                                                         # moved before
  fi
  if [ -e "$new" ] || [ -L "$new" ]; then
    # An older get.sh made the new folder only for the download (source) or the app: those go
    # in with the rest, then the whole folder moves.
    extra="$(ls -A "$new" 2>/dev/null | grep -vxE 'source|app' || true)"
    if [ -d "$new" ] && [ ! -L "$new" ] && [ -z "$extra" ] && [ -d "$old" ]; then
      for e in source app; do
        if [ -e "$new/$e" ]; then rm -rf "${old:?}/$e" && mv -T "$new/$e" "$old/$e"; fi
      done
      rmdir "$new"
    else
      echo "Note: $old and $new both exist, so neither was changed. Musterpoint uses $new."
      return 0
    fi
  fi
  if ! mv -T "$old" "$new"; then
    echo "Couldn't move $old to $new: it was left as it is."
    return 0
  fi
  if ln -s "$new" "$old"; then
    echo "Moved your settings and data: $old is now $new"
  else
    mv -T "$new" "$old"
    echo "Couldn't leave a link at $old, so it was put back as it was."
  fi
}
for parent in "${XDG_CONFIG_HOME:-$HOME/.config}" "$HOME/.local/state" "$HOME/.local/share"; do
  move_old "$parent"
done
if [ $OLD_LAUNCHER = 1 ]; then         # the old helper, started under the old name, stops here
  "$BIN/switchboard" --stop-watch >/dev/null 2>&1 || true
  "$BIN/switchboard" --stop-phone-page >/dev/null 2>&1 || true
fi

mkdir -p "$APP" "$BIN" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/scalable/apps"
# Copy beside the old one first, so a failed copy can't leave half an app
NEW="$APP/.new"
rm -rf "$NEW" && mkdir -p "$NEW"
cp -r "$HERE/musterpoint" "$HERE/bin" "$HERE/data" "$NEW/"
find "$NEW" -name __pycache__ -prune -exec rm -rf {} +
for f in musterpoint musterpoint-statusline musterpoint-permission-hook; do
  sed -i "1s|.*|#!$PY|" "$NEW/bin/$f"            # the Python that was just checked
done
for d in musterpoint bin data; do rm -rf "${APP:?}/$d" && mv "$NEW/$d" "$APP/$d"; done
rm -rf "$NEW" "${APP:?}/switchboard"                # (the code under its old name)
ln -sfnT "$APP/bin/musterpoint" "$BIN/musterpoint"
ln -sfnT "$APP/bin/musterpoint-statusline" "$BIN/musterpoint-statusline"   # for Live Claude limits (off until chosen)
ln -sfnT "$APP/bin/musterpoint-permission-hook" "$BIN/musterpoint-permission-hook"   # for answering permission questions (off until chosen)
# The old command keeps working for anyone who had it: a keyboard shortcut, a script.
if [ $OLD_LAUNCHER = 1 ]; then ln -sfnT "$APP/bin/musterpoint" "$BIN/switchboard"; fi
rm -f "$HOME/.local/share/applications/switchboard.desktop" "$HOME/.config/autostart/switchboard-helper.desktop"
for what in phone reopen; do          # (a reopen after a restart may be waiting: keep it, renamed)
  if [ -f "$HOME/.config/autostart/switchboard-$what.desktop" ]; then
    sed 's|switchboard|musterpoint|g; s|Switchboard|Musterpoint|g' "$HOME/.config/autostart/switchboard-$what.desktop" \
      > "$HOME/.config/autostart/musterpoint-$what.desktop" && rm -f "$HOME/.config/autostart/switchboard-$what.desktop"
  fi
done
cp "$HERE/data/musterpoint.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/musterpoint.svg"
# Picture versions too, for docks and panels that prefer them over SVG
"$PY" - "$HERE/data/musterpoint.svg" "$HOME/.local/share/icons/hicolor" <<'PY' || true
import sys, os, gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf
for n in (16, 24, 32, 48, 64, 128, 256):
    d = os.path.join(sys.argv[2], f"{n}x{n}", "apps")
    os.makedirs(d, exist_ok=True)
    GdkPixbuf.Pixbuf.new_from_file_at_size(sys.argv[1], n, n).savev(
        os.path.join(d, "musterpoint.png"), "png", [], [])
PY
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
cat > "$HOME/.local/share/applications/musterpoint.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Musterpoint
Comment=Every AI coding session in one window: who needs you, search, handovers
Exec="$BIN/musterpoint"
Icon=musterpoint
Terminal=false
Categories=Development;
Keywords=claude;codex;opencode;session;resume;remote;agent;ai;switchboard;
StartupWMClass=musterpoint
DESK

# Programs started from a menu often can't see your terminal's PATH: note where claude is.
CLAUDE="$(command -v claude || true)"
if [ -n "$CLAUDE" ]; then
  "$PY" - "$CLAUDE" "$APP" <<'PY' || true
import sys
sys.path.insert(0, sys.argv[2])
from musterpoint import config
config.put("claude_bin", sys.argv[1])
PY
else
  echo "Note: Claude Code ('claude') wasn't found. Install it, then run ./install.sh again."
fi

"$BIN/musterpoint" --stop-watch >/dev/null 2>&1 || true
AUTO="$HOME/.config/autostart/musterpoint-helper.desktop"
if [ $HELPER = 1 ]; then
  mkdir -p "$HOME/.config/autostart"
  cat > "$AUTO" <<AUTO
[Desktop Entry]
Type=Application
Name=Musterpoint helper
Comment=Alerts when an AI coding session needs you; keeps summaries and search fresh
Exec="$BIN/musterpoint" --watch
Icon=musterpoint
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
AUTO
  (setsid "$BIN/musterpoint" --watch </dev/null >/dev/null 2>&1 &)
  echo "Background helper started (it also starts at every login)."
else
  rm -f "$AUTO"
  echo "Installed without the background helper: no alerts or automatic summaries."
fi

# A running phone page keeps the old code: restart it (it exits by itself when switched off).
"$BIN/musterpoint" --stop-phone-page >/dev/null 2>&1 || true
sleep 1
(setsid "$BIN/musterpoint" --phone-page </dev/null >/dev/null 2>&1 &)

case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to your PATH to run 'musterpoint' from a terminal.";; esac
[ "${XDG_SESSION_TYPE:-}" = wayland ] && echo "Note: on Wayland, Musterpoint can't bring other windows to the front."
echo
echo "Installed. Open Musterpoint from your menu, or run: musterpoint"
echo "If it was open already, close and reopen it to get this version."
echo "Settings: ~/.config/musterpoint/config.json"
