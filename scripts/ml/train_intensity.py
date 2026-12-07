"""Train the strength (intensity-change) forecast from data/training/intensity_cases.csv.

    .venv/bin/python scripts/ml/train_intensity.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cycloneai.models.intensity import train  # noqa: E402

print(json.dumps(train(ROOT), indent=1))
