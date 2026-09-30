#!/usr/bin/env bash
set -e

echo "========================================================"
echo " Ocean-Eye / SIH26070 — Test Reproducibility Verification"
echo "========================================================"

echo "[1/2] Running Python Backend Test Suite (Pytest)..."
if [ -d ".venv" ]; then
    source .venv/bin/activate
fi
pytest --tb=short

echo "[2/2] Running Frontend Vitest Suite..."
if [ -d "frontend" ]; then
    cd frontend
    npm test -- --run
    cd ..
fi

echo "========================================================"
echo " SUCCESS: Backend and frontend test commands exited successfully."
echo "========================================================"
