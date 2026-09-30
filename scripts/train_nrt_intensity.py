#!/usr/bin/env python3
"""Fit Ocean-Eye's research NRT intensity baseline using train partition only."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cycloneai.models.live_intensity import train_and_export


if __name__ == "__main__":
    result = train_and_export(ROOT)
    print(f"Wrote {result['model_id']} {result['model_version']}")
    for horizon, metrics in result["validation"].items():
        print(f"+{horizon}h: MAE {metrics['mae_kt']:.2f} kt; "
              f"persistence {metrics['persistence_mae_kt']:.2f} kt; "
              f"n={metrics['sample_count']}")
