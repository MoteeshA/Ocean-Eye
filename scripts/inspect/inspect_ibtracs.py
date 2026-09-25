#!/usr/bin/env python3
"""Inspect IBTrACS NI source columns and produce a provenance-preserving table."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOG = logging.getLogger("inspect_ibtracs")


def read_ibtracs(path: Path) -> pd.DataFrame:
    # IBTrACS CSV row 2 contains units, not data.
    frame = pd.read_csv(path, skiprows=[1], dtype=str, low_memory=False)
    frame.columns = [str(c).strip().upper() for c in frame.columns]
    return frame


def first_available(row: pd.Series, candidates: list[str]) -> tuple[str, str]:
    for col in candidates:
        value = row.get(col)
        if pd.notna(value) and str(value).strip() not in {"", "", "-9999", "-999"}:
            try:
                if float(value) < 0:
                    continue
            except (TypeError, ValueError):
                continue
            return str(value), col
    return "", ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="Source CSV (defaults to configured download)")
    args = parser.parse_args()
    config = yaml.safe_load((ROOT / "configs/project.yaml").read_text())["ibtracs"]
    source = Path(args.input) if args.input else ROOT / config["raw_path"]
    if not source.is_absolute():
        source = ROOT / source
    if not source.exists():
        LOG.error("Input not found: %s. Run scripts/download/download_ibtracs.py first.", source)
        return 1

    df = read_ibtracs(source)
    LOG.info("Rows: %d | Columns: %d", len(df), len(df.columns))
    LOG.info("Columns: %s", ", ".join(df.columns))
    for col in ["SID", "NAME", "ISO_TIME", "LAT", "LON", "BASIN", "WMO_WIND", "USA_WIND", "WMO_PRES", "USA_PRES"]:
        if col in df:
            LOG.info("%s missing/blank: %d", col, df[col].isna().sum() + df[col].fillna("").eq("").sum())

    if "BASIN" in df:
        ni = df[df.BASIN.str.strip().eq(config["basin"])].copy()
    else:
        LOG.error("Expected BASIN column is absent; no subset created.")
        return 1
    LOG.info("North Indian observations: %d | storms: %d", len(ni), ni.get("SID", pd.Series(dtype=str)).nunique())

    required = ["SID", "NAME", "ISO_TIME", "LAT", "LON"]
    missing = [c for c in required if c not in ni]
    if missing:
        LOG.error("Required source fields absent: %s", missing)
        return 1
    cleaned = pd.DataFrame({
        "storm_id": ni.SID,
        "storm_name": ni.NAME,
        "timestamp": pd.to_datetime(ni.ISO_TIME, errors="coerce", utc=True).astype("string"),
        "latitude": pd.to_numeric(ni.LAT, errors="coerce"),
        "longitude": pd.to_numeric(ni.LON, errors="coerce"),
        "basin": ni.BASIN,
    })
    for out, candidates in [("wind_speed_kt", config["wind_candidates"]), ("central_pressure_hpa", config["pressure_candidates"])]:
        if all(c not in ni.columns for c in candidates):
            LOG.warning("No candidate source columns available for %s: %s", out, candidates)
            cleaned[out] = pd.NA
            cleaned[out + "_source"] = pd.NA
        else:
            picked = ni.apply(lambda row: first_available(row, candidates), axis=1)
            cleaned[out] = pd.to_numeric(picked.map(lambda x: x[0]), errors="coerce")
            cleaned[out + "_source"] = picked.map(lambda x: x[1]).replace("", pd.NA)
    status_col = "USA_STATUS" if "USA_STATUS" in ni.columns else None
    cleaned["storm_status"] = ni[status_col] if status_col else pd.NA
    cleaned["storm_status_source"] = status_col or pd.NA

    output = ROOT / config["cleaned_path"]
    output.parent.mkdir(parents=True, exist_ok=True)
    cleaned.to_csv(output, index=False)
    LOG.info("Wrote cleaned NI table: %s", output)
    if "SID" in ni:
        summary = ni.groupby("SID", dropna=False).agg(
            storm_name=("NAME", "first"), start=("ISO_TIME", "min"), end=("ISO_TIME", "max"), observations=("ISO_TIME", "size")
        ).sort_values("start")
        print("\nStorm summary (first 30):")
        print(summary.head(30).to_string())
    print("\nSource agency-related columns:")
    print(", ".join(c for c in ni.columns if any(token in c for token in ("WMO", "USA", "NEW", "AGENCY"))))
    print("\nWind/pressure policy: choose first valid nonnegative value in configured candidates; record the selected source field. Units remain knots and hPa as documented by the source CSV.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
