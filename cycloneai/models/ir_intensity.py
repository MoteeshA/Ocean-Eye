"""Cloud-reading intensity model: storm wind estimated from one infrared picture.

The idea is the one forecasters use with the Dvorak technique: stronger storms
have colder, rounder, more compact cloud tops and, when they are strong enough,
a warm eye. ``analyse`` (cycloneai.api.himawari_ir) measures those things from
the NASA GIBS Band 13 picture; this module turns them into a number of features
and a gradient-boosted model trained on past storms (IBTrACS best-track wind)
maps them to a wind speed, with an 80% error band from held-out storms.

Training: scripts/ml/collect_ir_intensity.py then
    .venv/bin/python -m cycloneai.models.ir_intensity
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np

MODEL_ID = "oceaneye-ir-intensity"
MODEL_VERSION = "gibs-b13-hgb-v1"
ARTIFACT = Path("models/ir_intensity/gibs-b13-hgb-v1.joblib")
REPORT = Path("models/ir_intensity/gibs-b13-hgb-v1.json")
TRAINING_TABLE = Path("data/training/ir_intensity_features.csv")
PATTERNS = ("Eye", "Central dense overcast", "Curved band", "Shear / weak convection", "No deep convection")
RINGS = (50, 100, 150, 200, 300, 400)

FEATURES = (
    ["abs_lat", "coldest_k", "eye_k", "eyewall_k", "eye_contrast_k", "has_eye", "eye_radius_km",
     "cold60_km2", "cold70_km2", "cold_fraction_200", "symmetry"]
    + [f"ring{r}_mean_k" for r in RINGS] + [f"ring{r}_min_k" for r in RINGS]
    + ["profile_slope_k", "inner_outer_k"]
    + [f"pattern_{i}" for i in range(len(PATTERNS))]
)


def _num(v: Any) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return float("nan")
    return f if math.isfinite(f) else float("nan")


def feature_row(result: dict[str, Any], lat: float) -> dict[str, float]:
    """Flatten an ``analyse`` result into the model's feature columns."""
    eye = result.get("eye") or {}
    prof = {p["radius_km"]: p for p in result.get("radial_profile") or []}
    row: dict[str, float] = {
        "abs_lat": abs(float(lat)),
        "coldest_k": _num(result.get("coldest_k")),
        "eye_k": _num(result.get("eye_k")),
        "eyewall_k": _num(result.get("eyewall_k")),
        "eye_contrast_k": _num(result.get("eye_contrast_k")),
        "has_eye": 1.0 if eye else 0.0,
        "eye_radius_km": _num(eye.get("radius_km")) if eye else float("nan"),
        "cold60_km2": _num(result.get("cold_cloud_km2_below_minus60c")),
        "cold70_km2": _num(result.get("cold_cloud_km2_below_minus70c")),
        "cold_fraction_200": _num(result.get("cold_fraction_200km_below_minus40c")),
        "symmetry": _num(result.get("symmetry")),
    }
    for r in RINGS:
        p = prof.get(r, {})
        row[f"ring{r}_mean_k"] = _num(p.get("mean_k"))
        row[f"ring{r}_min_k"] = _num(p.get("min_k"))
    row["profile_slope_k"] = row["ring400_mean_k"] - row["ring50_mean_k"]
    row["inner_outer_k"] = row["ring200_mean_k"] - row["ring100_mean_k"]
    pattern = result.get("pattern")
    for i, name in enumerate(PATTERNS):
        row[f"pattern_{i}"] = 1.0 if pattern == name else 0.0
    return row


def _matrix(rows: list[dict[str, float]]) -> np.ndarray:
    return np.array([[_num(r.get(f)) for f in FEATURES] for r in rows], dtype=np.float64)


# Saffir-Simpson style labels on 1-minute wind, plus the Indian (IMD) names.
def category(wind_kt: float) -> str:
    if wind_kt >= 137:
        return "Category 5"
    if wind_kt >= 113:
        return "Category 4"
    if wind_kt >= 96:
        return "Category 3"
    if wind_kt >= 83:
        return "Category 2"
    if wind_kt >= 64:
        return "Category 1"
    if wind_kt >= 34:
        return "Tropical storm"
    return "Depression"


def train(project_root: Path, seed: int = 17) -> dict[str, Any]:
    import pandas as pd
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.model_selection import GroupKFold

    table = pd.read_csv(project_root / TRAINING_TABLE)
    table = table.dropna(subset=["wind_kt"]).drop_duplicates("sample_id")
    X = table[list(FEATURES)].to_numpy(dtype=np.float64)
    y = table["wind_kt"].to_numpy(dtype=np.float64)
    groups = table["sid"].to_numpy()

    def model() -> HistGradientBoostingRegressor:
        kw: dict[str, Any] = {}
        loss = "squared_error"
        return HistGradientBoostingRegressor(loss=loss, max_iter=500, learning_rate=0.03, max_leaf_nodes=8,
                                             min_samples_leaf=15, l2_regularization=0.5, random_state=seed, **kw)

    # Honest score: whole storms are held out, so the model never sees another picture of a test storm.
    oof = np.full(len(y), np.nan)
    for tr, te in GroupKFold(n_splits=5).split(X, y, groups):
        oof[te] = model().fit(X[tr], y[tr]).predict(X[te])
    err = oof - y
    # Error band from held-out errors (split-conformal style), wider for stronger estimates.
    band_edges = [0, 45, 70, 95, 999]
    bands = []
    for a, b in zip(band_edges, band_edges[1:]):
        m = (oof >= a) & (oof < b)
        res = err[m] if m.sum() >= 30 else err
        bands.append({"from_kt": a, "to_kt": b, "low": float(np.percentile(res, 10)), "high": float(np.percentile(res, 90))})

    def band(pred: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        lo_, hi_ = np.zeros_like(pred), np.zeros_like(pred)
        for bd in bands:
            m = (pred >= bd["from_kt"]) & (pred < bd["to_kt"])
            lo_[m], hi_[m] = pred[m] - bd["high"], pred[m] - bd["low"]
        return lo_, hi_

    lo, hi = band(oof)
    climo = np.full(len(y), y.mean())
    bins = [(20, 34, "Depression"), (34, 64, "Tropical storm"), (64, 96, "Cat 1-2"), (96, 200, "Cat 3-5")]
    by_bin = []
    for a, b, label in bins:
        m = (y >= a) & (y < b)
        if m.any():
            by_bin.append({"label": label, "count": int(m.sum()), "mae_kt": round(float(np.mean(np.abs(err[m]))), 1),
                           "bias_kt": round(float(np.mean(err[m])), 1)})
    cat_hit = float(np.mean([category(p) == category(t) for p, t in zip(oof, y)]))
    report = {
        "model_id": MODEL_ID, "model_version": MODEL_VERSION,
        "samples": int(len(y)), "storms": int(len(set(groups))),
        "years": [str(table["time"].min())[:10], str(table["time"].max())[:10]],
        "satellites": table["satellite"].value_counts().to_dict(),
        "validation": "5-fold, whole storms held out (GroupKFold by storm id)",
        "mae_kt": round(float(np.mean(np.abs(err))), 1),
        "rmse_kt": round(float(np.sqrt(np.mean(err ** 2))), 1),
        "bias_kt": round(float(np.mean(err)), 1),
        "climatology_mae_kt": round(float(np.mean(np.abs(climo - y))), 1),
        "within_15kt": round(float(np.mean(np.abs(err) <= 15)), 2),
        "category_match": round(cat_hit, 2),
        "range_coverage_80": round(float(np.mean((y >= lo) & (y <= hi))), 2),
        "bands": bands,
        "correlation": round(float(np.corrcoef(oof, y)[0, 1]), 2),
        "by_strength": by_bin,
        "scatter": [[round(float(t)), round(float(p))] for t, p in zip(y[::max(1, len(y) // 400)], oof[::max(1, len(y) // 400)])],
        "label_source": "IBTrACS v04r01 best-track wind (agency averaging period as reported)",
        "image_source": "NASA GIBS Band 13 clean IR (Himawari-9, GOES-East, GOES-West), approximate BT decoded from the enhanced image",
    }
    final = {"mean": model().fit(X, y), "bands": bands, "features": FEATURES, "report": report}
    (project_root / ARTIFACT).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(final, project_root / ARTIFACT)
    (project_root / REPORT).write_text(json.dumps(report, indent=1))
    return report


_cache: dict[str, Any] = {}


def load(project_root: Path) -> dict[str, Any] | None:
    path = project_root / ARTIFACT
    if not path.is_file():
        return None
    key = f"{path}:{path.stat().st_mtime}"
    if key not in _cache:
        _cache.clear()
        _cache[key] = joblib.load(path)
    return _cache[key]


def estimate(project_root: Path, result: dict[str, Any], lat: float) -> dict[str, Any]:
    """Wind estimate (kt) from one ``analyse`` result, or an UNAVAILABLE status."""
    bundle = load(project_root)
    if bundle is None:
        return {"status": "UNAVAILABLE", "reason": "The cloud-reading model has not been trained yet."}
    if result.get("status") != "OK":
        return {"status": "NO_COVERAGE", "reason": "No usable infrared picture over the storm."}
    X = _matrix([feature_row(result, lat)])
    mean = float(bundle["mean"].predict(X)[0])
    bd = next((b for b in bundle["bands"] if b["from_kt"] <= mean < b["to_kt"]), bundle["bands"][-1])
    p10, p90 = max(15.0, mean - bd["high"]), mean - bd["low"]
    rep = bundle["report"]
    reasons = []
    if result.get("eye"):
        reasons.append(f"a clear eye {result['eye_contrast_k']:.0f} K warmer than the eyewall")
    elif result.get("pattern"):
        word = result["pattern"].lower()
        reasons.append(f"{'an' if word[0] in 'aeiou' else 'a'} {word} pattern")
    if result.get("coldest_k"):
        reasons.append(f"cloud tops down to {result['coldest_k'] - 273.15:.0f} °C")
    if result.get("cold_cloud_km2_below_minus70c"):
        reasons.append(f"{result['cold_cloud_km2_below_minus70c'] / 1000:,.0f} thousand km² colder than −70 °C")
    if result.get("symmetry") is not None:
        reasons.append("a round, symmetric shape" if result["symmetry"] >= 0.75 else "a lopsided shape")
    return {"status": "OK", "model_id": MODEL_ID, "model_version": MODEL_VERSION,
            "wind_kt": round(mean), "range_kt": [round(p10), round(p90)], "category": category(mean),
            "reasons": reasons,
            "skill": {"mae_kt": rep["mae_kt"], "samples": rep["samples"], "storms": rep["storms"],
                      "category_match": rep["category_match"]},
            "note": "Estimated from the cloud pattern alone, like a forecaster's Dvorak estimate. "
                    "Approximate temperatures from an enhanced image; not an official intensity."}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    print(json.dumps({k: v for k, v in train(root).items() if k != "scatter"}, indent=1))
