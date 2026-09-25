#!/usr/bin/env python3
"""Render Phase-3 plots only from persisted grouped-CV/confirmation outputs."""
from pathlib import Path
import json
import pandas as pd
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "artifacts/evaluation"


def main():
    cv = pd.read_csv(EVAL / "phase3_alpha_cv.csv")
    val = pd.read_csv(EVAL / "phase3_validation_metrics.csv")
    frozen = pd.read_csv(EVAL / "phase3_validation_predictions.csv")
    config = json.loads((EVAL / "phase3_frozen_config.json").read_text())
    for target, metric, label, filename in (
        ("track", "mean", "Mean track error (km)", "residual_track_comparison.png"),
        ("wind", "mae", "Wind MAE (kt)", "residual_intensity_comparison.png"),
    ):
        fig, ax = plt.subplots(figsize=(8, 5))
        leads = [6, 12, 24]
        base_name = "constant_velocity" if target == "track" else "full_train_ridge"
        baseline, cv_selected, confirm_baseline, confirm_selected = [], [], [], []
        for lead in leads:
            d = cv[(cv.target == target) & (cv.horizon_hours == lead)]
            base = d[d.alpha == 0].iloc[0]
            # CSV rows preserve all fixed candidates; the frozen confirmation record is the authoritative final comparison.
            selected_row = val[(val.target == target) & (val.model == "frozen_phase3") & (val.horizon_hours == lead)].iloc[0]
            baseline_row = val[(val.target == target) & (val.model == base_name) & (val.horizon_hours == lead)].iloc[0]
            baseline.append(float(base[metric]))
            chosen = next(x for x in config["selected"] if x["target"] == target and x["horizon_hours"] == lead)
            frozen_line = cv[(cv.target == target) & (cv.horizon_hours == lead) & (cv.alpha == chosen["alpha"])]
            frozen_line = frozen_line[frozen_line.candidate == chosen["candidate"]]
            if chosen["k"] is not None:
                frozen_line = frozen_line[frozen_line.k == chosen["k"]]
            cv_selected.append(float(frozen_line.iloc[0][metric]))
            confirm_baseline.append(float(baseline_row[metric]))
            confirm_selected.append(float(selected_row[metric]))
        x = range(len(leads))
        ax.plot(x, baseline, marker="o", label="Grouped-CV baseline")
        ax.plot(x, cv_selected, marker="o", label="Grouped-CV frozen residual")
        ax.plot(x, confirm_baseline, marker="s", linestyle="--", label="Confirmation baseline")
        ax.plot(x, confirm_selected, marker="s", linestyle="--", label="Confirmation Phase 3")
        ax.set_xticks(list(x), [f"+{h} h" for h in leads])
        ax.set_ylabel(label)
        ax.set_title("Phase 3: grouped-CV development and one-time confirmation")
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.25)
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(EVAL / filename, dpi=160)
        plt.close(fig)

    t = frozen[(frozen.target == "track") & frozen.model.isin(["constant_velocity", "frozen_phase3"])]
    b = t[t.model == "constant_velocity"].set_index(["sequence_id", "horizon_hours"])
    c = t[t.model == "frozen_phase3"].set_index(["sequence_id", "horizon_hours"])
    joined = b[["track_error_km", "storm_name"]].join(c[["track_error_km", "storm_name"]], lsuffix="_baseline", rsuffix="_phase3")
    fig, ax = plt.subplots(figsize=(6, 6))
    for storm, g in joined.groupby("storm_name_baseline"):
        ax.scatter(g.track_error_km_baseline, g.track_error_km_phase3, s=18, alpha=0.65, label=storm)
    limit = max(joined.track_error_km_baseline.max(), joined.track_error_km_phase3.max())
    ax.plot([0, limit], [0, limit], color="black", linewidth=1)
    ax.set(xlim=(0, limit), ylim=(0, limit), xlabel="Constant-velocity error (km)", ylabel="Frozen Phase-3 error (km)",
           title="Confirmation track error, same forecast cases")
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(EVAL / "baseline_vs_corrected_scatter.png", dpi=160)
    plt.close(fig)

    oof = pd.read_csv(EVAL / "phase3_oof_predictions.csv")
    fig, axes = plt.subplots(1, 3, figsize=(12, 4), sharey=True)
    for ax, lead in zip(axes, (6, 12, 24)):
        c = next(x for x in config["selected"] if x["target"] == "track" and x["horizon_hours"] == lead)
        g = oof[(oof.target == "track") & (oof.horizon_hours == lead) &
                (oof.candidate == c["candidate"]) & (oof.alpha == c["alpha"])]
        if c["k"] is not None:
            g = g[g.k == c["k"]]
        ax.hist(g.track_error_km.dropna(), bins=24, alpha=0.8)
        ax.set_title(f"+{lead} h")
        ax.set_xlabel("Grouped-OOF track error (km)")
        ax.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Forecast count")
    fig.suptitle("Training-storm OOF error distribution for frozen track configuration")
    fig.tight_layout()
    fig.savefig(EVAL / "track_error_distribution.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    main()
