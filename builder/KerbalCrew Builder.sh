#!/usr/bin/env bash
# KerbalCrew builder for Linux.
#   Double-click it, or run it with no options: opens the builder window (needs Python's tkinter).
#   Run it with options, or with --cli first: builds in the terminal instead.
# It uses the system's Python 3 (every Linux desktop has it) and fetches the packages the build needs on
# the first run; no pip or venv required. If the window can't be used, it re-opens itself in a terminal.
set -e
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$SELF")"
PY="$(command -v python3 || true)"

if [ "$1" = "--cli" ]; then
  shift
  FORCE_CLI=1
fi

if [ -n "$PY" ] && [ -z "$FORCE_CLI" ] && [ $# -eq 0 ] && [ -z "$KERBALCREW_IN_TERMINAL" ] && \
   { [ -n "$DISPLAY" ] || [ -n "$WAYLAND_DISPLAY" ]; }; then
  if "$PY" -c 'import tkinter' >/dev/null 2>&1; then
    exec "$PY" -E -s -X utf8 kerbalcrew_gui.py
  fi
  export KERBALCREW_NO_TK=1
fi

if [ ! -t 0 ] && [ -z "$KERBALCREW_IN_TERMINAL" ]; then
  export KERBALCREW_IN_TERMINAL=1
  for t in konsole gnome-terminal kgx xfce4-terminal mate-terminal alacritty kitty xterm x-terminal-emulator; do
    command -v "$t" >/dev/null 2>&1 || continue
    case "$t" in
      gnome-terminal|kgx)            exec "$t" -- bash "$SELF" "$@" ;;
      xfce4-terminal|mate-terminal)  exec "$t" -x bash "$SELF" "$@" ;;
      kitty)                         exec kitty bash "$SELF" "$@" ;;
      *)                             exec "$t" -e bash "$SELF" "$@" ;;
    esac
  done
fi

pause_if_windowed() {
  if [ -n "$KERBALCREW_IN_TERMINAL" ] && [ -t 0 ]; then
    echo
    read -r -p "Press Enter to close this window..." _ || true
  fi
}
trap pause_if_windowed EXIT

if [ -z "$PY" ]; then
  echo "Python 3 was not found. Install python3 with your package manager, then run this again."
  exit 1
fi
if [ -n "$KERBALCREW_NO_TK" ]; then
  echo "(The builder window needs Python's tkinter, which isn't installed. Install python3-tk (Ubuntu, Debian,"
  echo " Mint), tk (Arch) or python3-tkinter (Fedora) to get the window. Building in this terminal instead.)"
  echo
fi
"$PY" -E -s -X utf8 build_kerbalcrew.py "$@"
