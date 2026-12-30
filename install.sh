#!/usr/bin/env bash
set -euo pipefail

PYTHON="${PYTHON:-python3}"
ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
VENV="$ROOT/venv"

usage() {
    cat <<'TEXT'
Usage: bash install.sh [--no-menu | --uninstall | --help]

  (no option)   create ./venv, install the dependencies and add Guild
                to the application menu
  --no-menu     do the same, but do not touch the application menu
  --uninstall   remove the application menu entry and icons
                (the project folder, ./venv and your data are kept)
  -h, --help    show this text

Set PYTHON to choose the interpreter, for example: PYTHON=python3.12 bash install.sh
TEXT
}

fail() {
    echo "Error: $*" >&2
    exit 1
}

menu=1
action=install
for argument in "$@"; do
    case "$argument" in
        --no-menu) menu=0 ;;
        --uninstall) action=uninstall ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

command -v "$PYTHON" >/dev/null 2>&1 || fail "$PYTHON was not found. Install Python 3.10 or newer."

if [ "$action" = uninstall ]; then
    interpreter="$VENV/bin/python"
    [ -x "$interpreter" ] || interpreter="$PYTHON"
    cd "$ROOT"
    "$interpreter" -m guild.desktop_entry uninstall
    exit 0
fi

"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
    || fail "Python 3.10 or newer is required (found $("$PYTHON" -c 'import platform; print(platform.python_version())'))."

if [ ! -x "$VENV/bin/python" ]; then
    echo "Creating the virtual environment in $VENV"
    if ! "$PYTHON" -m venv "$VENV"; then
        rm -rf "$VENV"
        fail "could not create the virtual environment. On Debian and Ubuntu, install the python3-venv package."
    fi
fi

echo "Installing the dependencies (this can take a few minutes)"
"$VENV/bin/python" -m pip install --disable-pip-version-check -r "$ROOT/requirements.txt"

if ! output="$(QT_QPA_PLATFORM=offscreen "$VENV/bin/python" -c 'from PySide6.QtWebEngineWidgets import QWebEngineView' 2>&1)"; then
    echo "$output" >&2
    fail "Qt WebEngine could not be loaded. A system library is probably missing; the message above names it."
fi

if [ "$menu" -eq 1 ]; then
    cd "$ROOT"
    QT_QPA_PLATFORM=offscreen "$VENV/bin/python" -m guild.desktop_entry install
fi

echo
echo "Guild is installed."
echo "Run it with: $VENV/bin/python $ROOT/main.py"
if [ "$menu" -eq 1 ]; then
    echo "It is also in your application menu. If you move this folder, run this script again."
fi
