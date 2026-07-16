#!/usr/bin/env bash
# AI-Tutor launcher: starts FastAPI backend (:8000) and Streamlit UI (:8501).
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "Creating venv..."
  python3 -m venv .venv
  # shellcheck disable=SC1091
  . .venv/bin/activate
  pip install -q --upgrade pip
  # Prefer the committed, pinned lockfile for reproducible/offline installs.
  if [ -f requirements.lock.txt ]; then
    pip install -q -r requirements.lock.txt
  else
    pip install -q -e ".[dev]"
  fi
  pip install -q -e .
else
  # shellcheck disable=SC1091
  . .venv/bin/activate
fi

export AI_TUTOR_API="${AI_TUTOR_API:-http://localhost:8000}"

echo "Starting API on :8000 and UI on :8501 ..."
uvicorn ai_tutor.app.main:app --host 0.0.0.0 --port 8000 &
API_PID=$!
streamlit run ai_tutor/ui/app.py --server.port 8501 --server.address 0.0.0.0 &
UI_PID=$!

trap "kill $API_PID $UI_PID 2>/dev/null" EXIT INT TERM
wait
