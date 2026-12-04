#!/usr/bin/env bash
# Start / stop / check the app in the background on a Linux server (e.g., SimonBB).
#
#   bash scripts/run_app.sh start <PORT>   # start in background, survives closing the terminal
#   bash scripts/run_app.sh status         # is it running? last log lines
#   bash scripts/run_app.sh stop           # stop it
#
# Use the port and any extra Streamlit flags required by the course instructions.
# Extra flags can be passed with the STREAMLIT_EXTRA_ARGS environment variable, e.g.
#   STREAMLIT_EXTRA_ARGS="--server.baseUrlPath /user/<you>/proxy/<PORT>" bash scripts/run_app.sh start <PORT>
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs
PID_FILE=logs/app.pid
LOG_FILE=logs/streamlit.log

case "${1:-}" in
  start)
    PORT="${2:?Usage: bash scripts/run_app.sh start <PORT>}"
    if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
      echo "Already running (PID $(cat "$PID_FILE")). Run: bash scripts/run_app.sh stop"; exit 1
    fi
    nohup python -m streamlit run app.py --server.port "$PORT" --server.address 0.0.0.0 \
      ${STREAMLIT_EXTRA_ARGS:-} > "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 4
    if kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
      echo "Started on port $PORT (PID $(cat "$PID_FILE")). Log: $LOG_FILE"
      tail -n 5 "$LOG_FILE"
    else
      echo "Failed to start. Log:"; cat "$LOG_FILE"; exit 1
    fi
    ;;
  status)
    if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
      echo "Running (PID $(cat "$PID_FILE"))"
    else
      echo "Not running"
    fi
    [[ -f "$LOG_FILE" ]] && tail -n 15 "$LOG_FILE" || true
    ;;
  stop)
    if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
      kill "$(cat "$PID_FILE")" && rm -f "$PID_FILE" && echo "Stopped"
    else
      echo "Not running"; rm -f "$PID_FILE"
    fi
    ;;
  *)
    echo "Usage: bash scripts/run_app.sh {start <PORT>|status|stop}"; exit 1
    ;;
esac
