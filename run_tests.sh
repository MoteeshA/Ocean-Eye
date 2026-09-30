#!/usr/bin/env bash
set -e

echo "========================================================"
echo " Ocean-Eye / SIH26070 — Test Reproducibility Verification"
echo "========================================================"

echo "[1/2] Running Python Backend Test Suite (Pytest)..."
if [ -x ".venv/bin/pytest" ]; then
    .venv/bin/pytest --tb=short
elif command -v pytest >/dev/null 2>&1; then
    pytest --tb=short
else
    echo "pytest is unavailable. Install requirements or create the project .venv first." >&2
    exit 127
fi

echo "[2/2] Running Frontend Vitest Suite..."
if [ -d "frontend" ]; then
    cd frontend
    npm test -- --run
    cd ..
fi

echo "========================================================"
echo " SUCCESS: Backend and frontend test commands exited successfully."
echo "========================================================"
