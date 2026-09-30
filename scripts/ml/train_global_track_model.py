#!/usr/bin/env python3
"""Train/evaluate the global IBTrACS track ML model using storm-group holdout."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.multioutput import MultiOutputRegressor

from cycloneai.models.global_track import _features, _great_circle_km
ARTIFACT = Path("models/global_track/ibtracs-global-track-v1.joblib")
METRICS = Path("artifacts/global_track/ibtracs-global-track-v1-metrics.json")
HORIZONS = (6, 12, 24)

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data/catalog/ibtracs_v04r01.sqlite"


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def local_delta(anchor: dict, target: dict) -> tuple[float, float]:
    lat0, lon0 = float(anchor["latitude"]), float(anchor["longitude"])
    lat1, lon1 = float(target["latitude"]), float(target["longitude"])
    dlon = (lon1 - lon0 + 180) % 360 - 180
    return dlon * np.cos(np.radians((lat1 + lat0) / 2)) * 111.195, (lat1 - lat0) * 111.195


def nearest_at(rows: list[dict], times: list[datetime], target: datetime, tolerance_hours: float = 1.51):
    idx = bisect_left(times, target)
    choices = [i for i in (idx - 1, idx) if 0 <= i < len(rows)]
    if not choices:
        return None
    best = min(choices, key=lambda i: abs((times[i] - target).total_seconds()))
    return rows[best] if abs((times[best] - target).total_seconds()) <= tolerance_hours * 3600 else None


def holdout(sid: str) -> bool:
    # Stable storm-level split: approximately 20% held out, without relying on
    # row/window randomness. The holdout stays untouched for this model version.
    return int(hashlib.sha256(sid.encode()).hexdigest()[:8], 16) % 5 == 0


def main():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    storms = defaultdict(list)
    for row in db.execute("SELECT sid,timestamp,latitude,longitude,basin,wind_kt,pressure_hpa FROM track_points ORDER BY sid,timestamp"):
        item = dict(row)
        if not (-60 <= float(item["latitude"]) <= 60):
            continue
        storms[item["sid"]].append(item)
    db.close()

    X_train, Y_train, X_test, Y_test, meta = [], [], [], [], []
    skipped_spacing = skipped_targets = 0
    for sid, rows in storms.items():
        times = [parse_time(row["timestamp"]) for row in rows]
        for anchor_index in range(len(rows)):
            anchor_time = times[anchor_index]
            history = [nearest_at(rows, times, anchor_time - timedelta(hours=h)) for h in (18, 12, 6)]
            if any(point is None for point in history):
                skipped_spacing += 1
                continue
            sample = [{**point, "observation_time": point["timestamp"]} for point in [*history, rows[anchor_index]]]
            sample_times = [parse_time(point["timestamp"]) for point in sample]
            gaps = [(sample_times[i] - sample_times[i - 1]).total_seconds() / 3600 for i in range(1, 4)]
            if any(g <= 0 or abs(g - 6) > 1.51 for g in gaps):
                skipped_spacing += 1
                continue
            targets = [nearest_at(rows, times, times[anchor_index] + timedelta(hours=h)) for h in HORIZONS]
            if any(t is None for t in targets):
                skipped_targets += 1
                continue
            try:
                x = _features(sample)
            except (ValueError, TypeError):
                continue
            y = np.asarray([v for target in targets for v in local_delta(rows[anchor_index], target)], dtype=np.float32)
            destination = (X_test, Y_test) if holdout(sid) else (X_train, Y_train)
            destination[0].append(x)
            destination[1].append(y)
            meta.append((sid, rows[anchor_index]["basin"], holdout(sid), rows[anchor_index], rows[anchor_index - 1], targets))

    if len(X_train) < 1000 or not X_test:
        raise RuntimeError(f"Insufficient samples for versioned model: train={len(X_train)} test={len(X_test)}")
    xtr, ytr = np.asarray(X_train), np.asarray(Y_train)
    xte, yte = np.asarray(X_test), np.asarray(Y_test)
    model = MultiOutputRegressor(HistGradientBoostingRegressor(
        learning_rate=0.06, max_iter=120, max_leaf_nodes=15, min_samples_leaf=60,
        l2_regularization=2.0, random_state=20260929), n_jobs=-1)
    model.fit(xtr, ytr)
    predictions = model.predict(xte)

    by_horizon = {h: {"model": [], "constant_velocity": [], "persistence": [], "model_error_radii": []} for h in HORIZONS}
    per_basin = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    per_storm = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    test_i = 0
    for sid, basin, is_test, anchor, previous, targets in meta:
        if not is_test:
            continue
        lat0, lon0 = float(anchor["latitude"]), float(anchor["longitude"])
        prev_time = parse_time(previous["timestamp"])
        anchor_time = parse_time(anchor["timestamp"])
        dt = max(1e-6, (anchor_time - prev_time).total_seconds() / 3600)
        last_e, last_n = local_delta(anchor, previous)
        for j, horizon in enumerate(HORIZONS):
            e, n = predictions[test_i, j * 2:j * 2 + 2]
            pred_lat = lat0 + float(n) / 111.195
            pred_lon = lon0 + float(e) / (111.195 * max(0.15, np.cos(np.radians(lat0))))
            actual = targets[j]
            model_error = _great_circle_km(pred_lat, pred_lon, float(actual["latitude"]), float(actual["longitude"]))
            cv_lat = lat0 - last_n / 111.195 * horizon / dt
            cv_lon = lon0 - last_e / (111.195 * max(0.15, np.cos(np.radians(lat0)))) * horizon / dt
            cv_error = _great_circle_km(cv_lat, cv_lon, float(actual["latitude"]), float(actual["longitude"]))
            persistence_error = _great_circle_km(lat0, lon0, float(actual["latitude"]), float(actual["longitude"]))
            by_horizon[horizon]["model"].append(model_error)
            by_horizon[horizon]["model_error_radii"].append(model_error)
            by_horizon[horizon]["constant_velocity"].append(cv_error)
            by_horizon[horizon]["persistence"].append(persistence_error)
            per_basin[basin][str(horizon)]["model"].append(model_error)
            per_basin[basin][str(horizon)]["constant_velocity"].append(cv_error)
            per_basin[basin][str(horizon)]["persistence"].append(persistence_error)
            per_storm[sid][str(horizon)]["model"].append(model_error)
            per_storm[sid][str(horizon)]["constant_velocity"].append(cv_error)
            per_storm[sid][str(horizon)]["persistence"].append(persistence_error)
        test_i += 1

    summary = {}
    for horizon, methods in by_horizon.items():
        summary[str(horizon)] = {name: {"n": len(values), "mean_error_km": round(float(np.mean(values)), 2),
                                        "median_error_km": round(float(np.median(values)), 2)}
                                 for name, values in methods.items() if name != "model_error_radii"}
        radii = np.asarray(methods["model_error_radii"], dtype=float)
        summary[str(horizon)]["model"]["error_radius_quantiles_km"] = {
            str(percentile): round(float(np.quantile(radii, percentile / 100)), 2)
            for percentile in (50, 67, 80, 90)}
        summary[str(horizon)]["model"]["quantile_sample_count"] = int(radii.size)
    basin_summary = {basin: {h: {name: {"n": len(vals), "mean_error_km": round(float(np.mean(vals)), 2)}
                                    for name, vals in methods.items()} for h, methods in leads.items()}
                     for basin, leads in per_basin.items()}
    storm_summary = {h: {name: {"storm_count": len(values),
                                "mean_of_storm_mean_error_km": round(float(np.mean([np.mean(v[h][name]) for v in values.values()])), 2),
                                "median_storm_mean_error_km": round(float(np.median([np.mean(v[h][name]) for v in values.values()])), 2)}
                         for name in ("model", "constant_velocity", "persistence")}
                     for h in map(str, HORIZONS) for values in [per_storm]}
    manifest = {"model_id": "cyclora-global-track-ml", "model_version": "ibtracs-global-track-v1",
                "training_source": "NOAA/NCEI IBTrACS v04r01", "training_method": "multioutput histogram gradient boosting",
                "feature_schema": "four approximately six-hourly track fixes; local east/north displacement targets",
                "horizons_hours": list(HORIZONS), "training_storm_count": len({m[0] for m in meta if not m[2]}),
                "heldout_storm_count": len({m[0] for m in meta if m[2]}), "training_sequence_count": len(xtr),
                "heldout_sequence_count": len(xte), "training_fix_period": "1980-2025 catalog period",
                "holdout_rule": "storm-id SHA256 bucket 0/5; fixed by model version",
                "holdout_metrics": summary, "heldout_metrics_by_storm": storm_summary,
                "heldout_metrics_by_ibtracs_basin": basin_summary,
                "uncertainty_method": "Empirical radial error quantiles from the fixed storm-level held-out split; descriptive, not calibrated probabilities",
                "limitations": ["historical best-track motion only; no current GFS or satellite features",
                                "held-out retrospective scores are not prospective operational validation",
                                "held-out error quantiles are not calibrated forecast probabilities",
                                "track position only; no intensity, genesis, or warning output"]}
    artifact_path = ROOT / ARTIFACT
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, artifact_path, compress=3)
    manifest["artifact_sha256"] = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    metrics_path = ROOT / METRICS
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    print(f"Skipped for input cadence: {skipped_spacing}; missing future targets: {skipped_targets}")
    print(f"Saved model: {artifact_path.relative_to(ROOT)}")
    print(f"Saved evaluation: {metrics_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
