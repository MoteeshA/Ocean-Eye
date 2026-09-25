#!/usr/bin/env python3
"""Run persistence, constant-velocity and train-only tabular baselines."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import pandas as pd
from cycloneai.baselines import run_baselines
from cycloneai.data import LEADS

def main():
    ready = pd.read_csv(ROOT / "data/metadata/sequence_index.csv")
    ready = ready[ready.sequence_status == "READY"]
    rows = []
    for split, group in ready.groupby("split"):
        for lead in LEADS:
            pos = group[[f"future_latitude_{lead}h", f"future_longitude_{lead}h"]].notna().all(axis=1).sum()
            wind = group[f"future_wind_speed_kt_{lead}h"].notna().sum()
            full = group[[f"future_latitude_{lead}h", f"future_longitude_{lead}h", f"future_wind_speed_kt_{lead}h"]].notna().all(axis=1).sum()
            rows.append({"split": split, "horizon_hours": lead, "ready_sequences": len(group),
                         "valid_position_targets": int(pos), "valid_wind_targets": int(wind),
                         "valid_position_and_wind_targets": int(full)})
    out = ROOT / "artifacts/evaluation"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out / "target_coverage.csv", index=False)
    baselines, per_storm, info = run_baselines(ROOT)
    baselines.to_csv(out / "baselines.csv", index=False)
    per_storm.to_csv(out / "per_storm.csv", index=False)
    print("TARGET COVERAGE\n" + pd.DataFrame(rows).to_string(index=False))
    print("\nBASELINE SUMMARY\n" + baselines.to_string(index=False))
    print("\nPER-STORM VALIDATION\n" + per_storm.to_string(index=False))
    print("\nFEATURES", info)

if __name__ == "__main__":
    main()
