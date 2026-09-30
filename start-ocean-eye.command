#!/bin/zsh
set -e

project_dir="${0:A:h}"
cd "$project_dir"

if curl --silent --fail --max-time 2 http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
  echo "Ocean-Eye is already running at http://127.0.0.1:8000/"
  open "http://127.0.0.1:8000/"
  exit 0
fi

echo "Starting Ocean-Eye…"
echo "Keep this window open while using the application."
echo "Historical replay: http://127.0.0.1:8000/?research=2015309N14067"
open "http://127.0.0.1:8000/?research=2015309N14067"
exec .venv/bin/uvicorn cycloneai.api.app:app --host 127.0.0.1 --port 8000
