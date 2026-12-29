#!/bin/sh
# e-Ducation installer for Linux, macOS and Android (Termux). Usage: sh install.sh [options]  (see: sh install.sh --help)
set -e
cd "$(dirname "$0")"
need_python() { ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; }
if need_python; then
  echo "Python 3.9 or newer is missing. Trying to install it ..."
  if [ -n "$PREFIX" ] && [ -d /data/data/com.termux ]; then pkg install -y python
  elif [ "$(uname)" = "Darwin" ]; then
    if command -v brew >/dev/null 2>&1; then brew install python; else echo "Install Python from https://www.python.org/downloads/ (or install Homebrew), then run this again."; exit 1; fi
  else
    SUDO=""; [ "$(id -u)" != 0 ] && SUDO="sudo"
    if command -v apt-get >/dev/null 2>&1; then $SUDO apt-get update && $SUDO apt-get install -y python3 python3-venv python3-pip
    elif command -v dnf >/dev/null 2>&1; then $SUDO dnf install -y python3
    elif command -v pacman >/dev/null 2>&1; then $SUDO pacman -S --noconfirm python
    elif command -v apk >/dev/null 2>&1; then $SUDO apk add python3 py3-pip
    else echo "Install Python 3.9 or newer, then run this again."; exit 1; fi
  fi
fi
exec python3 installer.py "$@"
