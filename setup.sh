#!/usr/bin/env bash
#
# First-time setup for Local Briefing (macOS / Linux).
#
# Creates .venv, installs the dependencies, then starts the app.
# Run this once; afterwards use ./run.sh.
#
#   ./setup.sh              # http://127.0.0.1:8000
#   ./setup.sh 9000         # custom port, forwarded to run.sh
#   PYTHON=python3.12 ./setup.sh
#
set -euo pipefail

cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "Python 3 was not found." >&2
  echo "Install Python 3.11 or newer, then run this script again." >&2
  exit 1
fi

if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Local Briefing needs Python 3.11 or newer; found $("$PYTHON" --version 2>&1)." >&2
  echo "If a newer version is installed under another name, try:" >&2
  echo "  PYTHON=python3.12 ./setup.sh" >&2
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  echo "Creating .venv with $("$PYTHON" --version 2>&1)..."
  if ! "$PYTHON" -m venv .venv; then
    echo "Could not create .venv." >&2
    echo "On Debian or Ubuntu, install the venv package first:" >&2
    echo "  sudo apt install python3-venv" >&2
    exit 1
  fi
fi

echo "Installing dependencies..."
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt

echo
exec bash ./run.sh "$@"
