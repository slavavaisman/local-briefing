#!/usr/bin/env bash
#
# Start Local Briefing.
#
#   ./run.sh              # http://127.0.0.1:8000
#   ./run.sh 9000         # custom port
#   ./run.sh --dev        # auto-reload while editing code
#   ./run.sh --host 0.0.0.0   # reachable from your phone on the same Wi-Fi
#
# The port can also be set permanently with APP_PORT in .env.
set -euo pipefail

cd "$(dirname "$0")"

# Load .env so APP_HOST, APP_PORT, etc. behave as documented.
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

HOST="${APP_HOST:-127.0.0.1}"
PORT="${APP_PORT:-8000}"
DEV=0

usage() {
  sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dev) DEV=1; shift ;;
    --host) HOST="${2:?--host needs a value}"; shift 2 ;;
    --host=*) HOST="${1#*=}"; shift ;;
    --port) PORT="${2:?--port needs a value}"; shift 2 ;;
    --port=*) PORT="${1#*=}"; shift ;;
    -h|--help) usage; exit 0 ;;
    [0-9]*) PORT="$1"; shift ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
  esac
done

if [[ ! -d .venv ]]; then
  echo "No .venv found. Run ./setup.sh once, or set it up manually:" >&2
  echo "  python3 -m venv .venv" >&2
  echo "  .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

# Friendly message if the port is already taken.
if ! python - "$HOST" "$PORT" <<'PY'
import socket
import sys

host, port = sys.argv[1], int(sys.argv[2])
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    sock.bind((host, port))
except OSError as exc:
    print(f"Port {port} is not available ({exc}).", file=sys.stderr)
    sys.exit(1)
finally:
    sock.close()
PY
then
  echo "Try another port, for example: ./run.sh 8001" >&2
  exit 1
fi

ARGS=(app.main:app --host "$HOST" --port "$PORT")
if [[ "$DEV" == "1" ]]; then
  ARGS+=(--reload --reload-dir app)
fi

if [[ "$HOST" == "0.0.0.0" ]]; then
  echo "Local Briefing -> http://<this-computer-IP>:$PORT"
else
  echo "Local Briefing -> http://$HOST:$PORT"
fi
echo "Daily refresh scheduled in-app. Press Ctrl+C to stop."

exec uvicorn "${ARGS[@]}"
