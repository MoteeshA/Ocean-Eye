#!/usr/bin/env python3
"""Aggregate independently assigned morphology labels with Dawid–Skene."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cycloneai.pattern_labels import aggregate_pattern_annotations  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path, help="CSV: sample_id,annotator_id,label")
    parser.add_argument("--observations", type=Path, default=ROOT / "data/metadata/observations.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "data/metadata/pattern_labels_crowd_consensus.csv")
    parser.add_argument("--min-ratings", type=int, default=10)
    parser.add_argument("--min-posterior", type=float, default=.65)
    parser.add_argument("--min-margin", type=float, default=.15)
    args = parser.parse_args()
    result = aggregate_pattern_annotations(args.annotations, args.observations,
        output_csv=args.output, min_ratings=args.min_ratings,
        min_posterior=args.min_posterior, min_margin=args.min_margin)
    summary = {key: value for key, value in result.items() if key != "items"}
    summary["output"] = str(args.output)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
