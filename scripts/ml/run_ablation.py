#!/usr/bin/env python3
"""Train phase-2 neural variants and compare them on validation storms only."""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cycloneai.training import run_ablation, SEEDS, VARIANTS

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-epochs", type=int, default=120)
    parser.add_argument("--patience", type=int, default=14)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    parser.add_argument("--models", choices=VARIANTS, nargs="+", default=list(VARIANTS))
    args = parser.parse_args()
    table, seed_rows, _, prepared = run_ablation(ROOT, args.seeds, args.max_epochs,
                                                   args.patience, args.batch_size, args.models)
    print("\nVALIDATION ABLATION\n", table.to_string(index=False))
    print("\nSEED RUNS\n", seed_rows.to_string(index=False))
    print("\nSATELLITE VALIDITY\n", prepared.satellite_audit.to_string(index=False))
    print("\nDEVICE=CPU")

if __name__ == "__main__":
    main()
