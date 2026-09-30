"""Train and serve the evaluated, track-history-only intensity baseline.

This is a research forecast component, not operational guidance. It uses only
the four observed best-track fixes represented in its training feature schema;
it does not pretend current GFS/SST/IR fields were inputs during training.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from cycloneai.data import CycloneSequenceDataset, TrainOnlyStandardizer

MODEL_ID = "cyclora-track-history-intensity"
MODEL_VERSION = "track-history-ridge-v1"
ARTIFACT = Path("models/nrt_intensity/track-history-ridge-v1.joblib")
MANIFEST = Path("artifacts/nrt_intensity/track-history-ridge-v1.json")
HORIZONS = (6, 12, 24)
ALPHA = 5.0
FEATURE_NAMES = tuple(
    [f"t{step}_{name}" for step in ("minus18h", "minus12h", "minus6h", "anchor")
     for name in ("relative_north_km", "relative_east_km", "wind_kt", "pressure_hpa")]
    + ["wind_change_18h_kt", "pressure_change_18h_hpa"]
)


def _sequence_features(item: dict[str, Any]) -> np.ndarray:
    track = np.asarray(item["track"], dtype=np.float64)
    if track.shape != (4, 4):
        raise ValueError("Intensity model requires four time-ordered track fixes")
    return np.r_[track.reshape(-1), track[-1, 2] - track[0, 2], track[-1, 3] - track[0, 3]]


def _fit_ridge(x: np.ndarray, y: np.ndarray, storms: list[str]) -> dict[str, Any]:
    prep = TrainOnlyStandardizer().fit(x, ["train"] * len(x))
    z = prep.transform(x).astype(np.float64)
    center = float(np.mean(y))
    coef = np.linalg.solve(z.T @ z + ALPHA * np.eye(z.shape[1]), z.T @ (y - center))
    return {"median": prep.median_, "mean": prep.mean_, "scale": prep.scale_,
            "center": center, "coef": coef, "train_sample_count": int(len(y)),
            "train_storm_count": int(len(set(storms)))}


def _predict(model: dict[str, Any], x: np.ndarray) -> np.ndarray:
    values = np.asarray(x, dtype=np.float64).reshape(-1, len(FEATURE_NAMES))
    imputed = np.where(np.isfinite(values), values, model["median"])
    z = (imputed - model["mean"]) / model["scale"]
    return model["center"] + z @ model["coef"]


def _training_arrays(dataset: CycloneSequenceDataset):
    x, storms = [], []
    for i in range(len(dataset)):
        item = dataset[i]
        x.append(_sequence_features(item))
        storms.append(str(item["storm_id"]))
    return np.asarray(x, dtype=np.float64), storms


def train_and_export(project_root: str | Path) -> dict[str, Any]:
    """Fit on the train partition; use validation solely for reported evidence."""
    root = Path(project_root)
    train = CycloneSequenceDataset(root, split="train", include_targets=True)
    validation = CycloneSequenceDataset(root, split="validation", include_targets=True)
    x_train, train_storms = _training_arrays(train)
    x_val, _ = _training_arrays(validation)
    models: dict[int, dict[str, Any]] = {}
    results: dict[str, Any] = {}

    for horizon in HORIZONS:
        y_train = pd.to_numeric(train.sequences[f"future_wind_speed_kt_{horizon}h"], errors="coerce").to_numpy(float)
        valid_train = np.isfinite(y_train)
        if int(valid_train.sum()) < 30 or len(set(np.asarray(train_storms)[valid_train])) < 3:
            raise ValueError(f"Insufficient training support for +{horizon}h intensity")
        model = _fit_ridge(x_train[valid_train], y_train[valid_train], list(np.asarray(train_storms)[valid_train]))

        y_val = pd.to_numeric(validation.sequences[f"future_wind_speed_kt_{horizon}h"], errors="coerce").to_numpy(float)
        valid_val = np.isfinite(y_val)
        prediction = _predict(model, x_val[valid_val])
        persistence = x_val[valid_val, 14]  # anchor wind, same four-fix schema
        errors = np.abs(prediction - y_val[valid_val])
        persistence_errors = np.abs(persistence - y_val[valid_val])

        # Grouped out-of-fold absolute errors are descriptive uncertainty
        # references; folds hold out whole storms and never affect fitted weights.
        train_indices = np.flatnonzero(valid_train)
        groups = np.asarray(train_storms)[valid_train]
        oof_abs = np.full(len(train_indices), np.nan)
        fold_count = min(3, len(np.unique(groups)))
        splitter = GroupKFold(n_splits=fold_count)
        for fit_idx, hold_idx in splitter.split(x_train[valid_train], y_train[valid_train], groups):
            fold_model = _fit_ridge(x_train[valid_train][fit_idx], y_train[valid_train][fit_idx],
                                    list(groups[fit_idx]))
            oof_abs[hold_idx] = np.abs(_predict(fold_model, x_train[valid_train][hold_idx]) - y_train[valid_train][hold_idx])

        model.update({"horizon_hours": horizon,
            "validation": {"sample_count": int(valid_val.sum()),
                "mae_kt": float(np.mean(errors)),
                "persistence_mae_kt": float(np.mean(persistence_errors)),
                "improvement_over_persistence_kt": float(np.mean(persistence_errors) - np.mean(errors)),
                "absolute_error_p80_kt": float(np.quantile(errors, .8))},
            "grouped_train_oof": {"folds": fold_count,
                "absolute_error_p80_kt": float(np.nanquantile(oof_abs, .8)),
                "sample_count": int(np.isfinite(oof_abs).sum()),
                "note": "Same training OOF rows; descriptive interval width, not independent calibration."}})
        models[horizon] = model
        results[str(horizon)] = model["validation"]

    artifact = {"model_id": MODEL_ID, "model_version": MODEL_VERSION,
                "feature_names": FEATURE_NAMES, "alpha": ALPHA,
                "training_source": "Ocean-Eye processed storm best-track train partition",
                "training_storm_count": int(train.sequences.storm_id.nunique()),
                "training_sequence_count": int(len(train)), "horizons": models,
                "validation": results,
                "limitations": ["Track history only: NRT GFS, OISST, and satellite IR are not model inputs.",
                    "Validation contains three held-out storms; this does not establish operational NRT skill.",
                    "Historical wind averaging conventions may differ from a live bulletin."]}
    artifact_path = root / ARTIFACT
    manifest_path = root / MANIFEST
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, artifact_path)
    manifest = {"model_id": MODEL_ID, "model_version": MODEL_VERSION,
                "artifact_sha256": hashlib.sha256(artifact_path.read_bytes()).hexdigest(),
                "training_storm_count": artifact["training_storm_count"],
                "training_sequence_count": artifact["training_sequence_count"],
                "feature_names": list(FEATURE_NAMES), "alpha": ALPHA,
                "validation": results, "limitations": artifact["limitations"]}
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def forecast(fixes: list[dict[str, Any]], project_root: str | Path) -> dict[str, Any]:
    if len(fixes) < 4:
        raise ValueError("Four official fixes about six hours apart are required for the intensity model")
    ordered = sorted(fixes, key=lambda row: str(row.get("observation_time", "")))[-4:]
    times = [datetime.fromisoformat(str(row["observation_time"]).replace("Z", "+00:00")) for row in ordered]
    if any(time.tzinfo is None for time in times):
        raise ValueError("Track timestamps must include a timezone")
    gaps = [(times[i] - times[i - 1]).total_seconds() / 3600 for i in range(1, 4)]
    if any(gap <= 0 or abs(gap - 6) > 1.5 for gap in gaps):
        raise ValueError("Four fixes spaced at approximately six hours are required")
    track = np.asarray([[float(row["latitude"]), float(row["longitude"]),
                         np.nan if row.get("wind_kt") is None else float(row["wind_kt"]),
                         np.nan if row.get("pressure_hpa") is None else float(row["pressure_hpa"])]
                        for row in ordered], dtype=np.float64)
    if not np.isfinite(track[:, 0:2]).all() or np.any(np.abs(track[:, 0]) > 60):
        raise ValueError("Track coordinates are outside the supported tropical domain")
    if not np.isfinite(track[-1, 2]):
        raise ValueError("The latest official fix must include wind speed to forecast intensity")
    lat0 = track[-1, 0]
    relative = track.copy()
    relative[:, 0] = (track[:, 0] - lat0) * 111.195
    relative[:, 1] = (track[:, 1] - track[-1, 1]) * 111.195 * np.cos(np.radians(lat0))
    features = np.r_[relative.reshape(-1), track[-1, 2] - track[0, 2],
                     track[-1, 3] - track[0, 3]]

    root = Path(project_root)
    artifact_path = root / ARTIFACT
    manifest_path = root / MANIFEST
    manifest = json.loads(manifest_path.read_text())
    digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    if manifest.get("model_id") != MODEL_ID or manifest.get("model_version") != MODEL_VERSION or manifest.get("artifact_sha256") != digest:
        raise ValueError("NRT intensity model artifact failed its version/checksum check")
    model = joblib.load(artifact_path)
    horizons = []
    for lead in HORIZONS:
        row = model["horizons"][lead]
        wind = max(0.0, float(_predict(row, features)[0]))
        model_features = np.asarray(features, dtype=np.float64)
        imputed_features = np.where(np.isfinite(model_features), model_features, row["median"])
        standardized_features = (imputed_features - row["mean"]) / row["scale"]
        contributions = standardized_features * row["coef"]
        ranked_contributions = np.argsort(np.abs(contributions))[::-1][:5]
        explanation = [{"feature": FEATURE_NAMES[index],
                        "contribution_kt": float(contributions[index])}
                       for index in ranked_contributions if abs(contributions[index]) > 1e-8]
        target_time = times[-1] + timedelta(hours=lead)
        horizons.append({"horizon_hours": lead, "valid_time": target_time.isoformat().replace("+00:00", "Z"),
            "predicted_wind_kt": wind, "predicted_wind_kmh": wind * 1.852,
            "retrospective_validation_mae_kt": row["validation"]["mae_kt"],
            "retrospective_oof_error_p80_kt": row["grouped_train_oof"]["absolute_error_p80_kt"],
            "linear_feature_contributions": explanation,
            "explanation_note": "Signed additive ridge contributions relative to the fitted training center; not causal effects."})
    change = horizons[-1]["predicted_wind_kt"] - float(track[-1, 2])
    return {"model_id": MODEL_ID, "model_version": MODEL_VERSION,
        "source_observation_time": times[-1].isoformat().replace("+00:00", "Z"),
        "input_fix_count": len(ordered), "input_feature_scope": "four official track fixes only",
        "horizons": horizons,
        "trend_24h": "strengthening" if change > 5 else "weakening" if change < -5 else "approximately steady",
        "validation": manifest["validation"], "status": "RESEARCH INTENSITY FORECAST · NRT SKILL NOT ESTABLISHED",
        "operational_guidance": False,
        "limitations": model["limitations"]}
