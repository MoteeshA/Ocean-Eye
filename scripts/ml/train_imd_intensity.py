#!/usr/bin/env python3
"""Train and storm-holdout evaluate the New Delhi 3-minute intensity model."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from bisect import bisect_left
import hashlib
import json
import sqlite3
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data/catalog/ibtracs_v04r01.sqlite"
import sys
sys.path.insert(0, str(ROOT))
from cycloneai.models.imd_intensity import ARTIFACT, FEATURE_NAMES, HORIZONS, MANIFEST
MODEL_PARAMS = {"learning_rate": .04, "max_iter": 100, "max_leaf_nodes": 7,
                "min_samples_leaf": 20, "l2_regularization": 5.0, "random_state": 42}


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def holdout(sid: str) -> bool:
    return int(hashlib.sha256(sid.encode()).hexdigest()[:8], 16) % 5 == 0


def nearest(rows, times, target, tolerance_hours=1.51):
    index = bisect_left(times, target)
    choices = [i for i in (index - 1, index) if 0 <= i < len(rows)]
    if not choices:
        return None
    best = min(choices, key=lambda i: abs((times[i] - target).total_seconds()))
    return rows[best] if abs((times[best] - target).total_seconds()) <= tolerance_hours * 3600 else None


def feature(fixes):
    anchor = fixes[-1]
    lat0, lon0 = float(anchor["latitude"]), float(anchor["longitude"])
    winds = [float(row["wind_kt"]) for row in fixes]
    result = []
    for row, wind in zip(fixes, winds):
        lat, lon = float(row["latitude"]), float(row["longitude"])
        result.extend([(lat - lat0) * 111.195,
                       ((lon - lon0 + 180) % 360 - 180) * np.cos(np.radians(lat0)) * 111.195,
                       wind])
    times = [parse_time(row["timestamp"]) for row in fixes]
    gaps = [(times[i] - times[i - 1]).total_seconds() / 3600 for i in range(1, 4)]
    result.extend([lat0, np.sin(np.radians(lon0)), np.cos(np.radians(lon0)),
                   winds[-1] - winds[0], winds[-1] - winds[1], winds[-1] - winds[2], *gaps])
    return np.asarray(result, dtype=np.float64)


def make_model():
    return make_pipeline(SimpleImputer(add_indicator=True), HistGradientBoostingRegressor(**MODEL_PARAMS))


def main():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    storms = defaultdict(list)
    sql = """SELECT sid,timestamp,latitude,longitude,basin,nature,wind_kt
             FROM track_points
             WHERE lower(reporting_agency)='newdelhi'
               AND lower(wind_averaging_period)='3-minute'
               AND wind_kt IS NOT NULL
             ORDER BY sid,timestamp"""
    for row in connection.execute(sql):
        item = dict(row)
        if -60 <= float(item["latitude"]) <= 60:
            item["time"] = parse_time(item["timestamp"])
            storms[item["sid"]].append(item)
    connection.close()

    xs, targets, groups, storm_years = [], {lead: [] for lead in HORIZONS}, [], {}
    for sid, rows in storms.items():
        storm_years[sid] = rows[0]["time"].year
        times = [row["time"] for row in rows]
        for index, anchor in enumerate(rows):
            history = [nearest(rows, times, anchor["time"] - timedelta(hours=hours)) for hours in (18, 12, 6)]
            if any(row is None for row in history):
                continue
            fixes = [*history, anchor]
            gaps = [(fixes[i]["time"] - fixes[i-1]["time"]).total_seconds() / 3600 for i in range(1, 4)]
            if any(gap <= 0 or abs(gap - 6) > 1.51 for gap in gaps):
                continue
            future = {lead: nearest(rows, times, anchor["time"] + timedelta(hours=lead)) for lead in HORIZONS}
            if any(row is None for row in future.values()):
                continue
            xs.append(feature(fixes))
            for lead in HORIZONS:
                targets[lead].append(float(future[lead]["wind_kt"]))
            groups.append(sid)

    x = np.asarray(xs, dtype=np.float64)
    groups = np.asarray(groups)
    is_holdout = np.asarray([holdout(sid) for sid in groups])
    is_later_years = np.asarray([storm_years[sid] >= 2016 for sid in groups])
    if len(x) < 1000 or len(set(groups[is_holdout])) < 20:
        raise RuntimeError(f"Insufficient storm-held-out support: windows={len(x)}, holdout_storms={len(set(groups[is_holdout]))}")
    if set(groups[~is_holdout]) & set(groups[is_holdout]):
        raise RuntimeError("Storm split leakage detected")

    estimators, evidence, temporal_evidence = {}, {}, {}
    for lead in HORIZONS:
        y = np.asarray(targets[lead], dtype=np.float64)
        # Use the same fixed storm bucket for every horizon; no future-window row can cross storms.
        train, test = ~is_holdout, is_holdout
        estimator = make_model().fit(x[train], y[train])
        prediction = np.maximum(0, estimator.predict(x[test]))
        persistence = x[test, 11]  # anchor wind is the third feature at t=0.
        error = np.abs(prediction - y[test])
        baseline_error = np.abs(persistence - y[test])
        per_storm = defaultdict(lambda: {"model": [], "persistence": []})
        for sid, e, b in zip(groups[test], error, baseline_error):
            per_storm[sid]["model"].append(float(e))
            per_storm[sid]["persistence"].append(float(b))
        model_storm_mae = [float(np.mean(value["model"])) for value in per_storm.values()]
        base_storm_mae = [float(np.mean(value["persistence"])) for value in per_storm.values()]
        rng = np.random.default_rng(20260930 + lead)
        paired_gain = np.asarray([np.mean(value["persistence"]) - np.mean(value["model"])
                                  for value in per_storm.values()], dtype=np.float64)
        bootstrap = np.mean(paired_gain[rng.integers(0, len(paired_gain), size=(5000, len(paired_gain)))], axis=1)
        result = {"sample_count": int(test.sum()), "storm_count": len(per_storm),
                  "mae_kt": round(float(mean_absolute_error(y[test], prediction)), 3),
                  "persistence_mae_kt": round(float(mean_absolute_error(y[test], persistence)), 3),
                  "improvement_over_persistence_kt": round(float(mean_absolute_error(y[test], persistence) - mean_absolute_error(y[test], prediction)), 3),
                  "mean_of_storm_mae_kt": round(float(np.mean(model_storm_mae)), 3),
                  "persistence_mean_of_storm_mae_kt": round(float(np.mean(base_storm_mae)), 3),
                  "storms_model_beats_persistence": sum(a < b for a, b in zip(model_storm_mae, base_storm_mae)),
                  "storm_mean_gain_bootstrap_95pct_kt": [round(float(np.quantile(bootstrap, .025)), 3),
                                                         round(float(np.quantile(bootstrap, .975)), 3)],
                  "absolute_error_p80_kt": round(float(np.quantile(error, .8)), 3)}
        estimators[lead] = estimator
        evidence[str(lead)] = result

        # A second, strictly later-year whole-storm audit checks temporal drift.
        earlier, later = ~is_later_years, is_later_years
        temporal_train_storms = set(groups[earlier])
        temporal_test_storms = set(groups[later])
        if temporal_train_storms & temporal_test_storms:
            raise RuntimeError("Temporal storm split leakage detected")
        if later.sum() and len(temporal_test_storms) >= 20:
            temporal_model = make_model().fit(x[earlier], y[earlier])
            temporal_prediction = np.maximum(0, temporal_model.predict(x[later]))
            temporal_baseline = x[later, 11]
            storm_gains = defaultdict(list)
            for sid, predicted, actual, baseline in zip(groups[later], temporal_prediction, y[later], temporal_baseline):
                storm_gains[sid].append((abs(float(baseline) - float(actual)) - abs(float(predicted) - float(actual))))
            per_storm_gain = np.asarray([np.mean(value) for value in storm_gains.values()], dtype=np.float64)
            temporal_bootstrap = np.mean(per_storm_gain[rng.integers(0, len(per_storm_gain), size=(5000, len(per_storm_gain)))], axis=1)
            temporal_evidence[str(lead)] = {
                "train_storm_count": len(temporal_train_storms), "train_sequence_count": int(earlier.sum()),
                "test_storm_count": len(temporal_test_storms), "test_sequence_count": int(later.sum()),
                "test_period_start_year": 2016,
                "mae_kt": round(float(mean_absolute_error(y[later], temporal_prediction)), 3),
                "persistence_mae_kt": round(float(mean_absolute_error(y[later], temporal_baseline)), 3),
                "mean_of_storm_mae_gain_kt": round(float(np.mean([np.mean(v) for v in storm_gains.values()])), 3),
                "storm_mean_gain_bootstrap_95pct_kt": [round(float(np.quantile(temporal_bootstrap, .025)), 3),
                                                       round(float(np.quantile(temporal_bootstrap, .975)), 3)],
                "storms_model_beats_persistence": int(sum(bool(np.mean(v) > 0) for v in storm_gains.values())),
            }

    limitations = ["Training and fixed holdout include only IBTrACS rows attributed to New Delhi with 3-minute sustained winds.",
                   "Fixed 20% SHA-256 storm holdout is retrospective; it does not establish prospective live skill.",
                   "Bulletin wind ranges are represented by their midpoint at inference; this choice adds uncertainty.",
                   "This model predicts maximum sustained wind only; it does not issue official intensity classifications or warnings.",
                   "No +48-hour output or calibrated prediction interval is provided."]
    artifact = {"model_id": "cyclora-imd-3min-intensity", "model_version": "ibtracs-newdelhi-3min-hgb-v1",
                "feature_names": FEATURE_NAMES, "training_storm_count": len(set(groups[~is_holdout])),
                "training_sequence_count": int((~is_holdout).sum()), "heldout_storm_count": len(set(groups[is_holdout])),
                "heldout_sequence_count": int(is_holdout.sum()), "estimators": estimators,
                "horizons": {lead: {"holdout": evidence[str(lead)]} for lead in HORIZONS},
                "validation": evidence, "temporal_validation": temporal_evidence,
                "limitations": limitations}
    model_path, manifest_path = ROOT / ARTIFACT, ROOT / MANIFEST
    model_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, model_path, compress=3)
    manifest = {key: value for key, value in artifact.items() if key != "estimators"}
    manifest["artifact_sha256"] = hashlib.sha256(model_path.read_bytes()).hexdigest()
    manifest["training_source"] = "IBTrACS v04r01, reporting_agency=newdelhi, wind_averaging_period=3-minute"
    manifest["training_method"] = "HistGradientBoostingRegressor, train-only imputation, fixed whole-storm hash holdout"
    manifest["holdout_rule"] = "SHA256(sid) bucket 0/5, fixed for model version"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    print(f"Saved {model_path.relative_to(ROOT)} and {manifest_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
