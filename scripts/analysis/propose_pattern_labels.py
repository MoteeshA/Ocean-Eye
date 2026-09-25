#!/usr/bin/env python3
"""Create a training-only, non-destructive ARCHER eye-proxy label proposal.

No targets, validation rows, former-test rows, or future information are read
into the label rule. The output is an audit/proposal artifact, not model truth.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Iterable

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xarray as xr

ROOT = Path(__file__).resolve().parents[2]
OBSERVATIONS = ROOT / "data/metadata/observations.csv"
DEFAULT_OUTPUT = ROOT / "data/metadata/pattern_labels_proposed.csv"
DEFAULT_GALLERY = ROOT / "docs/figures/pattern_label_gallery.png"
RULE_VERSION = "archer_eye_proxy_v1"
SOURCE = "HURSAT-B1 v06 ARCHER eye_prob and eye_comp; Wimmers et al. 2018 published threshold comparison"
ALLOWED_INPUTS = (
    "sample_id", "storm_id", "storm_name", "timestamp", "split",
    "hursat_eye_prob_pct", "hursat_eye_completeness", "hursat_odt84",
    "satellite_file", "satellite", "hursat_path",
    "ir_path", "wv_path", "vis_path", "longitude", "quality_flag",
    "wind_speed_kt",
)


def _finite_nonnegative(raw: object) -> float | None:
    try:
        x = float(raw)
    except (TypeError, ValueError):
        return None
    return x if np.isfinite(x) and x >= 0 else None


def label_row(row: dict[str, object]) -> dict[str, object]:
    """Deterministic conservative proxy labels. eye_prob is in percent."""
    p = _finite_nonnegative(row.get("hursat_eye_prob_pct"))
    c = _finite_nonnegative(row.get("hursat_eye_completeness"))
    if c is not None and c > 1:
        c = None
    if p is None or c is None:
        label, status, reason = "AMBIGUOUS", "AMBIGUOUS", "MISSING_ARCHER_METRIC"
    elif p > 5.0 and c > 0.95:
        label, status, reason = "EYE_PRESENT_PROXY", "HIGH_PROXY_RULE_SUPPORT", "PUBLISHED_EYE_THRESHOLD_MET"
    elif p <= 5.0 and c <= 0.90:
        label, status, reason = "NO_EYE_SIGNAL_PROXY", "HIGH_PROXY_RULE_SUPPORT", "LOW_EYE_SIGNAL_ON_BOTH_METRICS"
    else:
        label, status = "AMBIGUOUS", "AMBIGUOUS"
        reason = "THRESHOLD_DISAGREEMENT" if (p > 5.0) != (c > 0.95) else "BORDERLINE_EYE_COMPLETENESS"
    return {
        "storm_id": row["storm_id"], "timestamp": row["timestamp"],
        "candidate_pattern_label": label, "label_confidence_status": status,
        "label_reason": reason, "label_source": SOURCE,
        "source_eye_prob_pct": "" if p is None else p,
        "source_eye_completeness": "" if c is None else c,
        "source_odt84": row.get("hursat_odt84", ""),
        "source_satellite": row.get("satellite", ""),
        "source_scene_file": row.get("satellite_file", ""),
        "source_crop_file": row.get("hursat_path", ""),
        "rule_version": RULE_VERSION,
        "development_split": "train",
        "sample_id": row["sample_id"], "storm_name": row["storm_name"],
    }


def training_rows(path: Path) -> list[dict[str, object]]:
    """Read only the training rows and explicitly whitelist fields used later."""
    rows: list[dict[str, object]] = []
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = set(ALLOWED_INPUTS) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"observations.csv is missing required audit fields: {sorted(missing)}")
        for raw in reader:
            # Check partition before retaining any row metrics or source paths.
            if raw.get("split") != "train":
                continue
            rows.append({key: raw[key] for key in ALLOWED_INPUTS})
    return rows


def build_proposal(rows: Iterable[dict[str, object]]) -> pd.DataFrame:
    train = [r for r in rows if r.get("split") == "train"]
    if not train:
        raise ValueError("No training-development observations found")
    # The selection/output depends only on current-row ARCHER fields and identity.
    return pd.DataFrame([label_row(r) for r in train])


def write_proposal(labels: pd.DataFrame, output: Path, observations: Path) -> None:
    if output.resolve() == observations.resolve():
        raise ValueError("Refusing to overwrite observations.csv")
    output.parent.mkdir(parents=True, exist_ok=True)
    labels.to_csv(output, index=False, quoting=csv.QUOTE_MINIMAL)


def write_gallery(rows: list[dict[str, object]], labels: pd.DataFrame, path: Path) -> None:
    joined = pd.DataFrame(rows).merge(
        labels[["sample_id", "candidate_pattern_label", "label_reason", "source_eye_prob_pct", "source_eye_completeness"]],
        on="sample_id", how="inner", validate="one_to_one",
    )
    # Representative examples are chosen mechanically within each proposed
    # state; no manual visual relabeling is permitted.
    selected: list[pd.Series] = []
    for name in ("EYE_PRESENT_PROXY", "NO_EYE_SIGNAL_PROXY", "AMBIGUOUS"):
        group = joined[joined.candidate_pattern_label.eq(name)].copy()
        if group.empty:
            continue
        p = pd.to_numeric(group.source_eye_prob_pct, errors="coerce")
        c = pd.to_numeric(group.source_eye_completeness, errors="coerce")
        if name == "EYE_PRESENT_PROXY":
            group["rank"] = p + c * 100
        elif name == "NO_EYE_SIGNAL_PROXY":
            group["rank"] = -(p.fillna(1e6) + c.fillna(1e6) * 100)
        else:
            # Prefer disagreements (high eye probability, incomplete eyewall).
            group["rank"] = p.fillna(-1) - c.fillna(1) * 100
        # Diversify storms first, then take the strongest representative.
        for storm_id in group.sort_values("rank", ascending=False).storm_id.drop_duplicates().head(2):
            selected.append(group[group.storm_id.eq(storm_id)].sort_values("rank", ascending=False).iloc[0])

    n = len(selected)
    if n == 0:
        raise ValueError("No labeled examples available for gallery")
    fig, axes = plt.subplots(n, 4, figsize=(18, max(3.0 * n, 5)), squeeze=False,
                             gridspec_kw={"width_ratios": [2.2, 1, 1, 1]})
    channels = (("IRWIN", "IR brightness temperature (K)", "magma", (180, 310)),
                ("IRWVP", "Water-vapour brightness temperature (K)", "viridis", (190, 270)),
                ("VSCHN", "Visible reflectance", "gray", (0, 1)))
    for i, row in enumerate(selected):
        info_ax = axes[i, 0]
        info_ax.set_axis_off()
        stamp = pd.Timestamp(row.timestamp)
        local_hour = (stamp.hour + stamp.minute / 60 + float(row.longitude) / 15) % 24
        daylight_proxy = 6 <= local_hour < 18
        ds = xr.open_dataset(str(row.ir_path))
        try:
            for j, (var, label, cmap, limits) in enumerate(channels):
                ax = axes[i, j + 1]
                if var == "VSCHN" and (not daylight_proxy or not str(row.vis_path)):
                    ax.text(.5, .5, "Not shown\n(night by rough local-solar proxy or unavailable)",
                            ha="center", va="center", transform=ax.transAxes, fontsize=9)
                    ax.set_axis_off()
                    ax.set_title(label)
                    continue
                if var not in ds:
                    ax.text(.5, .5, "Channel unavailable", ha="center", va="center", transform=ax.transAxes)
                    ax.set_axis_off(); ax.set_title(label); continue
                arr = np.asarray(ds[var].squeeze().values, dtype=float)
                arr[(arr < limits[0]) | (arr > limits[1])] = np.nan
                im = ax.imshow(arr, origin="lower", cmap=cmap, vmin=limits[0], vmax=limits[1])
                ax.set_title(label, fontsize=9)
                ax.set_xticks([]); ax.set_yticks([])
                fig.colorbar(im, ax=ax, fraction=.046, pad=.03)
        finally:
            ds.close()
        p = row.source_eye_prob_pct
        c = row.source_eye_completeness
        info_ax.text(0.02, .98,
                     f"{row.storm_name} · {row.timestamp}\n{row.candidate_pattern_label}\n"
                     f"ARCHER eye probability: {p if pd.notna(p) else 'missing'}%\n"
                     f"ARCHER eyewall completeness: {c if pd.notna(c) else 'missing'}\n"
                     f"Rule: {row.label_reason}\nODT84 intensity estimate: {row.hursat_odt84}\n"
                     f"Best-track wind: {row.wind_speed_kt} kt",
                     ha="left", va="top", fontsize=9, wrap=True, transform=info_ax.transAxes)
    fig.suptitle("Training development examples — mechanical ARCHER proxy states; not manual pattern labels", y=.999)
    fig.tight_layout(rect=(0, 0, 1, .985))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, default=OBSERVATIONS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--gallery", type=Path, default=DEFAULT_GALLERY)
    args = parser.parse_args()
    rows = training_rows(args.observations)
    labels = build_proposal(rows)
    write_proposal(labels, args.output, args.observations)
    write_gallery(rows, labels, args.gallery)
    print(labels.candidate_pattern_label.value_counts(dropna=False).to_string())
    print(f"Wrote training-only proposed labels: {args.output}")
    print(f"Wrote diagnostic gallery: {args.gallery}")


if __name__ == "__main__":
    main()
