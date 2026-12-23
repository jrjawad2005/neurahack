#!/usr/bin/env bash
# Beyonders NRW Command Platform - one-click runner for macOS / Linux / WSL
#
#   ./start.sh            set up (first time only) and run the platform, open the browser
#   ./start.sh test       run all automated checks (tests + validation)
#   ./start.sh load       run the load test against a platform that is already running
#   ./start.sh reset      delete the local database so the next start is completely fresh
#   ./start.sh docker     run the official way: docker compose up --build
set -euo pipefail
MODE="${1:-run}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

say()  { printf '\033[36m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[32m    %s\033[0m\n' "$*"; }
fail() { printf '\033[31mERROR: %s\033[0m\n' "$*"; exit 1; }
open_url() { (command -v open >/dev/null && open "$1") || (command -v xdg-open >/dev/null && xdg-open "$1") || true; } >/dev/null 2>&1

case "$MODE" in
  docker)
    command -v docker >/dev/null || fail "Docker is not installed. Install Docker Desktop or run ./start.sh without 'docker'."
    say "Starting with Docker Compose (first build takes a few minutes). Ctrl+C to stop."
    (sleep 45; open_url http://localhost:8000) &
    exec docker compose up --build ;;
  reset)
    rm -rf "$ROOT/var"; ok "Local database deleted. The next start loads the baseline again."; exit 0 ;;
  run|test|load) ;;
  *) fail "Unknown mode '$MODE'. Use: run | test | load | reset | docker" ;;
esac

# ---------------------------------------------------------------- Python env
VPY="$ROOT/.venv/bin/python"
if [[ -n "${NO_VENV:-}" ]]; then
  VPY="$(command -v python3)"          # use an already-prepared interpreter (CI / offline machines)
elif [[ ! -x "$VPY" ]]; then
  say "First-time setup: looking for Python 3.11 or newer"
  PY=""
  for c in python3.12 python3.13 python3.11 python3 python; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      PY="$c"; break
    fi
  done
  [[ -n "$PY" ]] || fail "Python 3.11+ not found. macOS: 'brew install python@3.12' or python.org. Ubuntu: 'sudo apt install python3 python3-venv'."
  ok "Found $("$PY" --version)"
  say "Creating a private Python environment in .venv"
  "$PY" -m venv "$ROOT/.venv" || fail "Could not create .venv (Ubuntu/Debian: sudo apt install python3-venv)"
fi

if [[ -z "${NO_VENV:-}" ]]; then
  HASH="$("$VPY" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' requirements.txt)"
  MARK="$ROOT/.venv/.requirements.sha256"
  if [[ "$(cat "$MARK" 2>/dev/null || true)" != "$HASH" ]]; then
    say "Installing packages (one time, needs internet, 1-3 minutes)"
    "$VPY" -m pip install --upgrade pip --quiet
    "$VPY" -m pip install -r requirements.txt || fail "Package install failed. Check your internet connection and run again."
    echo "$HASH" > "$MARK"; ok "Packages installed"
  fi
fi

if [[ "$MODE" == "test" ]]; then
  say "Running automated tests (about 1 minute)"
  "$VPY" -m pytest -q tests
  say "Re-running the validation report (docs/VALIDATION.md)"
  "$VPY" scripts/validate.py
  ok "ALL CHECKS PASSED"; exit 0
fi
if [[ "$MODE" == "load" ]]; then
  say "Running the load test against http://localhost:8000 (platform must be running in another terminal)"
  exec "$VPY" loadtest/loadtest.py --base http://localhost:8000
fi

# ---------------------------------------------------------------- run
port_busy() { "$VPY" -c 'import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(0 if s.connect_ex(("127.0.0.1",int(sys.argv[1])))==0 else 1)' "$1"; }
wait_url()  { "$VPY" - "$1" "$2" <<'EOF'
import sys, time, urllib.request
url, deadline = sys.argv[1], time.time() + float(sys.argv[2])
while time.time() < deadline:
    try:
        urllib.request.urlopen(url, timeout=2); sys.exit(0)
    except Exception:
        time.sleep(0.5)
sys.exit(1)
EOF
}
for p in 8000 8001; do
  if port_busy "$p"; then fail "Port $p is already in use. Stop the other copy (or 'docker compose down') and try again."; fi
done

mkdir -p "$ROOT/var"
export PYTHONUNBUFFERED=1
INTEL_PID=""; API_PID=""
cleanup() { trap - EXIT INT TERM; say "Stopping services"; kill $API_PID $INTEL_PID 2>/dev/null || true; wait 2>/dev/null || true; }
trap cleanup EXIT
trap 'cleanup; exit 130' INT TERM

say "Starting the intelligence service on port 8001"
"$VPY" -m intel.service >"$ROOT/var/intel.log" 2>&1 & INTEL_PID=$!
wait_url http://127.0.0.1:8001/health 60 || fail "Intel service did not start. See var/intel.log"
ok "intel is up (pid $INTEL_PID)"

say "Starting the API + operator UI on port 8000"
INTEL_URL=http://127.0.0.1:8001 "$VPY" -m app.main >"$ROOT/var/api.log" 2>&1 & API_PID=$!
wait_url http://127.0.0.1:8000/ready 90 || fail "API did not start. See var/api.log"
ok "api is up (pid $API_PID)"

open_url http://localhost:8000
echo
printf '\033[32m  Platform running:  http://localhost:8000\033[0m\n'
echo   "  Health:            http://localhost:8000/ready"
echo   "  Logs:              var/api.log  var/intel.log"
echo   "  Demo 'intel down': kill $INTEL_PID   (in another terminal)"
echo
printf '\033[33m  Leave this terminal open. Ctrl+C stops everything.\033[0m\n'
wait "$API_PID"
