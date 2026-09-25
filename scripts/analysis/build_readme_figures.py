"""Build README charts from the checked-in CycloraAI evaluation CSVs."""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

BG = "#07131a"
PANEL = "#0b1d26"
TEXT = "#e4eee8"
MUTED = "#a3b6b1"
GRID = "#29414a"
PALETTE = {
    "Position persistence": "#788d99",
    "Constant velocity": "#71d5bd",
    "Tabular ridge": "#f0bc68",
    "Track GRU": "#78a9ff",
    "Track + environment GRU": "#bb96f3",
    "Track + satellite GRU": "#55c6df",
    "Full multimodal GRU": "#ff927c",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def style_axes(ax: plt.Axes) -> None:
    ax.set_facecolor(PANEL)
    ax.grid(axis="y", color=GRID, linewidth=0.65, alpha=0.8)
    ax.tick_params(colors=MUTED, labelsize=9)
    for edge in ax.spines.values():
        edge.set_color(GRID)
    ax.title.set_color(TEXT)
    ax.xaxis.label.set_color(MUTED)
    ax.yaxis.label.set_color(MUTED)


def metrics_figure() -> None:
    baselines = read_csv(ROOT / "artifacts/evaluation/baselines.csv")
    neural = read_csv(ROOT / "artifacts/evaluation/ablation.csv")
    horizons = [6, 12, 24]
    baseline_names = {
        "persistence": "Position persistence",
        "constant_velocity": "Constant velocity",
        "tabular_ridge": "Tabular ridge",
    }
    neural_names = {
        "track": "Track GRU",
        "track_env": "Track + environment GRU",
        "track_sat": "Track + satellite GRU",
        "full": "Full multimodal GRU",
    }
    series: dict[str, dict[int, tuple[float, float, float]]] = defaultdict(dict)
    for row in baselines:
        name = baseline_names[row["model"]]
        h = int(row["horizon_hours"])
        series[name][h] = (float(row["track_mean_km"]), 0.0, float(row["wind_mae_kt"]))
    for row in neural:
        if row["model"] not in neural_names:
            continue
        name = neural_names[row["model"]]
        h = int(row["horizon_hours"])
        series[name][h] = (
            float(row["track_mean_km"]),
            float(row["track_mean_km_seed_std"]),
            float(row["wind_mae_kt"]),
        )

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.8), facecolor=BG)
    fig.subplots_adjust(left=0.08, right=0.98, top=0.69, bottom=0.16, wspace=0.24)
    for ax in axes:
        style_axes(ax)
        ax.set_xticks(horizons, [f"+{h} h" for h in horizons])
    for name, color in PALETTE.items():
        if not series.get(name):
            continue
        track = [series[name][h][0] for h in horizons]
        wind = [series[name][h][2] for h in horizons]
        spread = [series[name][h][1] for h in horizons]
        axes[0].errorbar(horizons, track, yerr=spread, marker="o", lw=2, ms=5,
                         capsize=3, color=color, label=name)
        axes[1].plot(horizons, wind, marker="o", lw=2, ms=5, color=color, label=name)
    axes[0].set_title("Mean track position error", loc="left", fontsize=12, pad=12, color=TEXT)
    axes[0].set_ylabel("Kilometres (lower is better)")
    axes[1].set_title("Wind intensity error", loc="left", fontsize=12, pad=12, color=TEXT)
    axes[1].set_ylabel("MAE · knots (lower is better)")
    fig.suptitle("Historical forecast evaluation · confirmation validation", color=TEXT,
                 fontsize=16, fontweight="bold", x=0.08, y=0.96, ha="left")
    fig.text(0.08, 0.885,
             "SIDR · HUDHUD · MEGH · error bars show across-seed SD for neural ablations",
             color=MUTED, fontsize=9)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.82), ncol=4,
               frameon=False, labelcolor=TEXT, fontsize=8, handlelength=1.5, columnspacing=1.5)
    fig.text(0.08, 0.06,
             "Small three-storm confirmation set; not a final independent test or operational skill claim. "
             "Data: artifacts/evaluation/{baselines,ablation}.csv",
             color=MUTED, fontsize=8)
    fig.savefig(OUT / "readme-forecast-metrics.png", dpi=180, facecolor=BG)
    plt.close(fig)


def training_figure() -> None:
    rows = read_csv(ROOT / "artifacts/training/training_curves.csv")
    values: dict[int, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    seeds: set[str] = set()
    for row in rows:
        if row["model"] != "full":
            continue
        epoch = int(row["epoch"])
        seeds.add(row["seed"])
        for key in ("train_loss", "validation_loss"):
            values[epoch][key].append(float(row[key]))
    epochs = sorted(values)
    fig, ax = plt.subplots(figsize=(10.5, 4.7), facecolor=BG)
    style_axes(ax)
    for key, label, color in (
        ("train_loss", "Training loss", "#71d5bd"),
        ("validation_loss", "Validation loss", "#f0bc68"),
    ):
        means = np.array([np.mean(values[e][key]) for e in epochs])
        stds = np.array([np.std(values[e][key], ddof=0) for e in epochs])
        ax.plot(epochs, means, color=color, lw=2.4, label=label)
        ax.fill_between(epochs, means - stds, means + stds, color=color, alpha=0.16,
                        linewidth=0, label="Across-seed SD" if key == "train_loss" else None)
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Masked normalized loss")
    ax.set_title("Full multimodal model · training history", color=TEXT, fontsize=15,
                 fontweight="bold", loc="left", pad=18)
    ax.legend(frameon=False, labelcolor=TEXT, fontsize=9, ncol=3, loc="upper right")
    fig.text(0.12, 0.03,
             f"Mean and SD across seeds {', '.join(sorted(seeds))}; early stopping on validation loss. "
             "Training curves are diagnostics, not proof of generalization.",
             color=MUTED, fontsize=8)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(OUT / "readme-training-curves.png", dpi=180, facecolor=BG)
    plt.close(fig)


def proxy_figure() -> None:
    rows = read_csv(ROOT / "artifacts/pattern_classification/validation_confirmation_per_storm.csv")
    rows.sort(key=lambda row: row["storm_name"])
    names = [row["storm_name"] for row in rows]
    scores = [float(row["balanced_accuracy"]) for row in rows]
    fig, ax = plt.subplots(figsize=(8.8, 3.8), facecolor=BG)
    style_axes(ax)
    bars = ax.bar(names, scores, color=["#71d5bd", "#f0bc68", "#ff927c"], width=0.52)
    ax.axhline(float(np.mean(scores)), color="#9db2bb", linestyle="--", linewidth=1.2,
               label=f"Unweighted storm mean: {np.mean(scores):.3f}")
    ax.set_ylim(0, 1)
    ax.set_ylabel("Balanced accuracy")
    ax.set_title("ARCHER eye-signal proxy · frozen confirmation", color=TEXT,
                 fontsize=14, fontweight="bold", loc="left", pad=14)
    ax.legend(frameon=False, labelcolor=TEXT, fontsize=8, loc="upper left")
    for bar, row in zip(bars, rows):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.025,
                f"{float(row['balanced_accuracy']):.3f}\nn={row['n']}",
                ha="center", va="bottom", color=TEXT, fontsize=8)
    fig.text(0.12, 0.025,
             "n=67 frames · 3 storms · ARCHER-derived proxy target, not independent physical-eye truth.",
             color=MUTED, fontsize=8)
    fig.tight_layout(rect=(0, 0.11, 1, 1))
    fig.savefig(OUT / "readme-proxy-confirmation.png", dpi=180, facecolor=BG)
    plt.close(fig)


if __name__ == "__main__":
    metrics_figure()
    training_figure()
    proxy_figure()
    print(f"Wrote README figures to {OUT}")
