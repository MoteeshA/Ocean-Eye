"""Retrospective leave-one-storm-out evaluation for track/intensity models.

All preprocessing and ridge fits are reconstructed independently inside each
outer storm fold. Results are exploratory because past project decisions have
seen all historical split groups; they are not a blinded final test.
"""
from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cycloneai.baselines import (  # noqa: E402
    _forecast_ll, constant_velocity, fit_ridge, make_features,
    persistence,
)
from cycloneai.data import CycloneSequenceDataset, LEADS, haversine_km  # noqa: E402

HORIZONS = (6, 12, 24)
TRACK = np.arange(18)
FRAME_WIDTH = 18
ENV_WIDTH = 15  # environmental summaries per frame in the 90-feature source schema
ENV = np.concatenate([np.arange(18 + FRAME_WIDTH*i, 18 + FRAME_WIDTH*i + ENV_WIDTH) for i in range(4)])
SST = np.concatenate([np.arange(18 + FRAME_WIDTH*i, 18 + FRAME_WIDTH*i + 4) for i in range(4)])
SAT = np.concatenate([np.arange(18 + FRAME_WIDTH*i + ENV_WIDTH, 18 + FRAME_WIDTH*i + ENV_WIDTH + 3) for i in range(4)])
FEATURES = {
    "position_history_only": np.arange(8),
    "track_only": TRACK,
    "track_sst": np.sort(np.r_[TRACK, SST]),
    "track_environment": np.sort(np.r_[TRACK, ENV]),
    "track_satellite_proxy": np.sort(np.r_[TRACK, SAT]),
    "full_multimodal": np.arange(90),
}


def storm_folds(storm_ids):
    storms = sorted(set(map(str, storm_ids)))
    for heldout in storms:
        train = tuple(s for s in storms if s != heldout)
        if heldout in train or len(train) != len(storms) - 1:
            raise AssertionError("invalid leave-one-storm-out fold")
        yield train, (heldout,)


def _attach_targets(ds, rows):
    by_sequence = ds.sequences.set_index("sequence_id")
    for item in rows:
        seq = by_sequence.loc[item["sequence_id"]]
        item["target_lat"] = {h: float(seq[f"future_latitude_{h}h"]) for h in LEADS}
        item["target_lon"] = {h: float(seq[f"future_longitude_{h}h"]) for h in LEADS}
        item["target_wind"] = {h: float(seq[f"future_wind_speed_kt_{h}h"]) for h in LEADS}


def _target_xy_km(row, lead):
    lat, lon = float(row["anchor_latitude"]), float(row["anchor_longitude"])
    outlat, outlon = float(row["target_lat"][lead]), float(row["target_lon"][lead])
    dlon = (outlon - lon + 180.0) % 360.0 - 180.0
    meanlat = np.radians((outlat + lat) / 2.0)
    return np.array([6371.0088*np.radians(outlat-lat),
                     6371.0088*np.cos(meanlat)*np.radians(dlon)])


def _predict_ridge(x_train, rows_train, x_test, rows_test, lead, feature_idx):
    xtr, xte = x_train[:, feature_idx], x_test[:, feature_idx]
    out = []
    for target in ("north", "east", "wind"):
        ys = []
        for row in rows_train:
            value = row["target_wind"][lead]
            if target in ("north", "east"):
                ok = np.isfinite(row["target_lat"][lead]) and np.isfinite(row["target_lon"][lead])
                value = _target_xy_km(row, lead)[0 if target == "north" else 1] if ok else np.nan
            ys.append(value)
        y = np.asarray(ys, dtype=float)
        valid = np.isfinite(y)
        if not valid.any():
            pred = np.full(len(rows_test), np.nan)
        else:
            _, pred = fit_ridge(xtr[valid], y[valid], xte, ["train"] * int(valid.sum()), alpha=5.0)
        out.append(pred)
    result = []
    for i, row in enumerate(rows_test):
        lat, lon = _forecast_ll(row["anchor_latitude"], row["anchor_longitude"],
                                float(out[0][i]), float(out[1][i]))
        result.append((lat, lon, float(out[2][i])))
    return result


def run(root=ROOT):
    root = Path(root)
    ds = CycloneSequenceDataset(root)
    x, rows = make_features(ds)
    _attach_targets(ds, rows)
    if x.shape[1] != 90:
        raise RuntimeError(f"Unexpected frozen feature schema: {x.shape[1]} != 90")
    fold_rows, prediction_rows = [], []
    for fold_num, (train_storms, held_storms) in enumerate(storm_folds([r["storm_id"] for r in rows]), 1):
        if set(train_storms) & set(held_storms):
            raise AssertionError("storm leakage across fold")
        train_idx = np.asarray([i for i, r in enumerate(rows) if r["storm_id"] in train_storms])
        test_idx = np.asarray([i for i, r in enumerate(rows) if r["storm_id"] in held_storms])
        tr, te = [rows[i] for i in train_idx], [rows[i] for i in test_idx]
        fold_rows.append({"fold": fold_num, "heldout_storm": held_storms[0],
                          "train_storms": list(train_storms), "train_windows": len(tr),
                          "heldout_windows": len(te), "preprocessing_fit_storms": list(train_storms)})
        for lead in HORIZONS:
            for baseline, fn in (("position_persistence", persistence), ("constant_velocity", constant_velocity)):
                preds = [fn(row, lead) for row in te]
                for row, pred in zip(te, preds):
                    prediction_rows.append(_prediction_record(fold_num, held_storms[0], row, lead, baseline, pred,
                                                              score_wind=False))
            # Persistence wind is useful alongside position persistence.
            for row in te:
                prediction_rows.append(_prediction_record(fold_num, held_storms[0], row, lead,
                    "wind_persistence", (row["anchor_latitude"], row["anchor_longitude"], float(row["track"][-1, 2])),
                    score_track=False))
            for name, feature_idx in FEATURES.items():
                preds = _predict_ridge(x[train_idx], tr, x[test_idx], te, lead, feature_idx)
                model_name = f"ridge_{name}"
                for row, pred in zip(te, preds):
                    prediction_rows.append(_prediction_record(fold_num, held_storms[0], row, lead, model_name, pred))

    pred = pd.DataFrame(prediction_rows)
    # First average overlapping forecast windows within each held-out storm.
    storm_metrics = []
    for (storm, name, lead), group in pred.groupby(["storm_id", "model", "horizon_hours"]):
        track_errors = group.position_error_km.dropna().to_numpy()
        wind_errors = group.wind_error_kt.dropna().to_numpy()
        storm_metrics.append({"storm_id": storm, "storm_name": group.storm_name.iloc[0], "model": name,
            "horizon_hours": int(lead), "track_windows": len(track_errors), "wind_windows": len(wind_errors),
            "track_mean_km": float(track_errors.mean()) if len(track_errors) else np.nan,
            "track_median_km": float(np.median(track_errors)) if len(track_errors) else np.nan,
            "track_rmse_km": float(np.sqrt(np.mean(track_errors**2))) if len(track_errors) else np.nan,
            "wind_mae_kt": float(np.mean(np.abs(wind_errors))) if len(wind_errors) else np.nan,
            "wind_rmse_kt": float(np.sqrt(np.mean(wind_errors**2))) if len(wind_errors) else np.nan})
    per_storm = pd.DataFrame(storm_metrics)
    summaries = []
    for (name, lead), group in per_storm.groupby(["model", "horizon_hours"]):
        for metric in ("track_mean_km", "wind_mae_kt"):
            vals = group[metric].dropna().to_numpy()
            summaries.append({"model": name, "horizon_hours": int(lead), "metric": metric,
                "storm_n": int(len(vals)), "mean": float(vals.mean()) if len(vals) else np.nan,
                "median": float(np.median(vals)) if len(vals) else np.nan,
                "storm_sd": float(vals.std(ddof=1)) if len(vals)>1 else np.nan,
                "min": float(vals.min()) if len(vals) else np.nan,
                "max": float(vals.max()) if len(vals) else np.nan})
    aggregate = pd.DataFrame(summaries)
    paired = []
    for lead in HORIZONS:
        for model in [*map(lambda n: f"ridge_{n}", FEATURES), "constant_velocity", "position_persistence", "wind_persistence"]:
            for target, base in (("track_mean_km", "constant_velocity"), ("wind_mae_kt", "wind_persistence")):
                a = per_storm[(per_storm.model == model) & (per_storm.horizon_hours == lead)].set_index("storm_id")[target]
                b = per_storm[(per_storm.model == base) & (per_storm.horizon_hours == lead)].set_index("storm_id")[target]
                common = pd.concat([a.rename("model"), b.rename("baseline")], axis=1).dropna()
                paired.append({"model": model, "baseline": base, "metric": target, "horizon_hours": lead,
                    "paired_storms": len(common), "model_lower_error_storms": int((common.model < common.baseline).sum()),
                    "baseline_lower_error_storms": int((common.model > common.baseline).sum()),
                    "ties": int((common.model == common.baseline).sum()),
                    "mean_paired_difference_model_minus_baseline": float((common.model-common.baseline).mean()) if len(common) else np.nan})
    out = root / "artifacts/evaluation/storm_loso"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(fold_rows).to_json(out / "folds.json", orient="records", indent=2)
    pred.to_csv(out / "window_predictions.csv", index=False)
    per_storm.to_csv(out / "per_storm.csv", index=False)
    aggregate.to_csv(out / "aggregate.csv", index=False)
    pd.DataFrame(paired).to_csv(out / "paired_comparisons.csv", index=False)
    manifest = {"methodology": "retrospective outer leave-one-storm-out cross-validation",
        "status": "EXPLORATORY_NOT_BLINDED_FINAL_TEST", "storms": sorted(per_storm.storm_id.unique().tolist()),
        "fold_count": len(fold_rows), "feature_count": int(x.shape[1]), "feature_schema": list(FEATURES),
        "ridge_alpha": 5.0, "horizons_hours": HORIZONS, "metric_aggregation": "first mean overlapping windows per storm; then summarize storms equally",
        "preprocessing": "fold-train-only median imputation/standardization inside fixed-alpha ridge; no outer held-out storms in fit",
        "python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__, "scikit_learn": sklearn.__version__,
        "git_revision": __import__("subprocess").check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip(),
        "limitations": ["Prior development/confirmation outputs have exposed all historical split groups; LOSO is not a new blinded final test.",
          "Sequence windows overlap within held-out storms; storm is the unit for headline summaries, not the individual window.",
          "Historical source-data limitations and availability constrain transfer to NRT." ]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    print(aggregate.to_string(index=False))
    print("\nPaired comparisons\n", pd.DataFrame(paired).to_string(index=False))
    print(f"\nSaved: {out}")


def _prediction_record(fold, storm, row, lead, model, prediction, *, score_track=True, score_wind=True):
    tlat, tlon = row["target_lat"][lead], row["target_lon"][lead]
    twind = row["target_wind"][lead]
    return {"fold": fold, "storm_id": storm, "storm_name": row["storm_name"],
        "sequence_id": row["sequence_id"], "anchor_time": row["anchor_time"],
        "horizon_hours": lead, "valid_latitude": tlat, "valid_longitude": tlon,
        "valid_wind_kt": twind, "model": model, "predicted_latitude": prediction[0],
        "predicted_longitude": prediction[1], "predicted_wind_kt": prediction[2],
        "position_error_km": haversine_km(prediction[0], prediction[1], tlat, tlon)
            if score_track and np.isfinite(tlat) and np.isfinite(tlon) else np.nan,
        "wind_error_kt": float(prediction[2])-float(twind)
            if score_wind and np.isfinite(twind) else np.nan}


if __name__ == "__main__":
    run()
