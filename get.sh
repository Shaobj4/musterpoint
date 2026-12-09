#!/usr/bin/env bash
# One-line install or update of Musterpoint (see README). It downloads the newest release into
# ~/.local/share/musterpoint/source and runs install.sh from there. No sudo.
set -euo pipefail
main() {
  SRC="$HOME/.local/share/musterpoint/source"
  REPO="https://github.com/Shaobj4/musterpoint"
  for t in curl tar; do command -v $t >/dev/null || { echo "Please install $t first."; exit 1; }; done
  if [ "$(id -u)" = 0 ]; then echo "Please run this as yourself, without sudo."; exit 1; fi
  TAG="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "$REPO/releases/latest")"
  TAG="${TAG##*/}"
  case "$TAG" in v[0-9]*) ;; *) echo "Couldn't find the newest version on GitHub. Nothing was installed."; exit 1 ;; esac
  echo "Downloading Musterpoint ${TAG#v}…"
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  curl -fsSL "$REPO/archive/refs/tags/$TAG.tar.gz" -o "$TMP/sb.tar.gz"
  mkdir "$TMP/sb"
  tar -xzf "$TMP/sb.tar.gz" -C "$TMP/sb" --strip-components=1
  [ -f "$TMP/sb/install.sh" ] || { echo "The download looks wrong. Nothing was installed."; exit 1; }
  # Musterpoint was called Switchboard until 0.10.0: move its folder first, so the download
  # doesn't make a new, empty one beside your data (install.sh moves the others).
  OLD="$HOME/.local/share/switchboard"; NEWD="$HOME/.local/share/musterpoint"
  if { [ -e "$OLD" ] || [ -L "$OLD" ]; } && [ ! -L "$OLD" -o "$(readlink -f "$OLD")" != "$(readlink -f "$NEWD" 2>/dev/null)" ] \
      && [ ! -e "$NEWD" ] && [ ! -L "$NEWD" ]; then
    mv -T "$OLD" "$NEWD" && { ln -s "$NEWD" "$OLD" || mv -T "$NEWD" "$OLD"; }
  fi
  mkdir -p "$(dirname "$SRC")"
  rm -rf "$SRC"
  mv "$TMP/sb" "$SRC"
  cd "$SRC"
  ./install.sh "$@"
}
main "$@"          # on the last line: a half-finished download does nothing
