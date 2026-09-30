#!/usr/bin/env python3
"""Train/evaluate a HURSAT multiclass morphology baseline from human consensus.

Only Dawid–Skene consensus labels on the frozen train/validation partitions
are accepted. Former-test rows are refused. Internal evaluation leaves whole
training storms out; validation storms are reported separately once.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import xarray as xr
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, classification_report, confusion_matrix
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import LeaveOneGroupOut

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cycloneai.pattern_labels import PATTERN_CLASSES  # noqa: E402
from cycloneai.pattern_morphology import (  # noqa: E402
    FEATURE_VERSION, MODEL_ID, MODEL_PATH, hursat_morphology_features,
)

OBSERVATIONS = ROOT / "data/metadata/observations.csv"
LABELS = ROOT / "data/metadata/pattern_labels_crowd_consensus.csv"


def _metadata(path: Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        required = {"sample_id", "storm_id", "split", "hursat_path"}
        missing = required - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Observations manifest missing fields: {sorted(missing)}")
        for row in reader:
            if row["sample_id"] in out:
                raise ValueError("Duplicate manifest sample_id")
            out[row["sample_id"]] = {key: row.get(key, "") for key in required}
    return out


def _read_consensus(path: Path, manifest: dict[str, dict[str, str]]) -> pd.DataFrame:
    frame = pd.read_csv(path, keep_default_na=False)
    required = {"sample_id", "storm_id", "split", "consensus_label", "n_ratings",
                "consensus_method", "quorum_status", "posterior_confidence", "posterior_margin"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Consensus file missing required fields: {sorted(missing)}")
    if frame.sample_id.duplicated().any():
        raise ValueError("Duplicate sample_id in consensus label file")
    selected = frame[frame.consensus_label.isin(PATTERN_CLASSES)].copy()
    if not set(selected.split.str.lower()).issubset({"train", "validation"}):
        raise ValueError("Only frozen train and validation labels are accepted; former-test rows are withheld")
    for row in selected.to_dict("records"):
        authoritative = manifest.get(row["sample_id"])
        if authoritative is None:
            raise ValueError(f"Unknown sample {row['sample_id']}")
        if row["split"].lower() != authoritative["split"].lower() or row["storm_id"] != authoritative["storm_id"]:
            raise ValueError(f"Consensus split/storm identity mismatch for {row['sample_id']}")
        if row["split"].lower() == "test":
            raise ValueError("Former-test rows are withheld")
        if row["consensus_method"] != "dawid_skene_storm_isolated_v2":
            raise ValueError("Labels must come from the supported Dawid–Skene aggregation pipeline")
        if int(row["n_ratings"]) < 10:
            raise ValueError(f"Sample {row['sample_id']} does not meet the ten-rater consensus quorum")
        if row["quorum_status"] != "QUORUM_MET" or float(row["posterior_confidence"]) < .65 or float(row["posterior_margin"]) < .15:
            raise ValueError(f"Sample {row['sample_id']} does not meet the frozen consensus probability and margin thresholds")
    return selected


def _extract_features(rows: list[dict[str, Any]], root: Path) -> tuple[np.ndarray, list[str]]:
    features: list[np.ndarray] = []
    names: list[str] | None = None
    for row in rows:
        rel = Path(row["hursat_path"])
        path = (root / rel).resolve()
        try:
            path.relative_to(root.resolve())
        except ValueError as exc:
            raise ValueError("HURSAT manifest path escapes the project root") from exc
        if not path.is_file():
            raise FileNotFoundError(f"Missing HURSAT crop for {row['sample_id']}: {rel}")
        with xr.open_dataset(path, decode_cf=True, mask_and_scale=True) as ds:
            if "IRWIN" not in ds.variables or "lat" not in ds.variables or "lon" not in ds.variables:
                raise ValueError(f"{rel} lacks the exact IRWIN/lat/lon HURSAT input contract")
            image = np.asarray(ds["IRWIN"].squeeze().values, dtype=np.float32)
            lat = np.asarray(ds["lat"].squeeze().values, dtype=np.float32)
            lon = np.asarray(ds["lon"].squeeze().values, dtype=np.float32)
        vector, current_names = hursat_morphology_features(image, lat, lon)
        if names is None:
            names = current_names
        elif names != current_names:
            raise ValueError("Inconsistent HURSAT morphology feature schema")
        features.append(vector)
    if not features or names is None:
        raise ValueError("No labeled HURSAT training scenes were available")
    return np.stack(features), names


def _estimator() -> Any:
    return make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(),
                         LogisticRegression(class_weight="balanced", max_iter=3000, C=1.0, random_state=26070))


def _metrics(y_true: list[str], y_pred: list[str]) -> dict[str, Any]:
    return {"n": len(y_true), "accuracy": float(accuracy_score(y_true, y_pred)),
            "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
            "macro_f1": float(f1_score(y_true, y_pred, labels=list(PATTERN_CLASSES), average="macro", zero_division=0)),
            "per_class": classification_report(y_true, y_pred, labels=list(PATTERN_CLASSES), output_dict=True, zero_division=0),
            "confusion_matrix": confusion_matrix(y_true, y_pred, labels=list(PATTERN_CLASSES)).tolist(),
            "class_order": list(PATTERN_CLASSES)}


def train(labels_path: Path = LABELS, observations_path: Path = OBSERVATIONS,
          root: Path = ROOT, output_path: Path = MODEL_PATH,
          min_scenes_per_class: int = 20, min_storms_per_class: int = 3) -> dict[str, Any]:
    if not labels_path.is_file():
        raise FileNotFoundError(f"No independent morphology consensus labels found at {labels_path}. Aggregate expert/crowd annotations first.")
    manifest = _metadata(observations_path)
    labels = _read_consensus(labels_path, manifest)
    train_rows = labels[labels.split.str.lower().eq("train")].to_dict("records")
    val_rows = labels[labels.split.str.lower().eq("validation")].to_dict("records")
    counts = Counter(r["consensus_label"] for r in train_rows)
    storms: dict[str, set[str]] = defaultdict(set)
    for r in train_rows:
        storms[r["consensus_label"]].add(r["storm_id"])
    per_class = {name: {"scenes": counts[name], "storms": len(storms[name])} for name in PATTERN_CLASSES}
    insufficient = [name for name in PATTERN_CLASSES if counts[name] < min_scenes_per_class or len(storms[name]) < min_storms_per_class]
    if insufficient:
        raise ValueError("Independent morphology training labels are still insufficient. "
            f"Need ≥{min_scenes_per_class} scenes and ≥{min_storms_per_class} storms in each of seven classes; "
            f"observed: {json.dumps(per_class)}. Missing classes: {insufficient}")
    x_train, feature_names = _extract_features(train_rows, root)
    y_train = [r["consensus_label"] for r in train_rows]
    groups = np.asarray([r["storm_id"] for r in train_rows])
    cv_predictions: list[str] = [""] * len(train_rows)
    folds = []
    splitter = LeaveOneGroupOut()
    for train_idx, test_idx in splitter.split(x_train, y_train, groups):
        absent = set(PATTERN_CLASSES) - set(np.asarray(y_train)[train_idx])
        if absent:
            raise ValueError(f"Storm-held-out fold cannot train all classes; absent in fold: {sorted(absent)}")
        model = _estimator().fit(x_train[train_idx], np.asarray(y_train)[train_idx])
        predicted = model.predict(x_train[test_idx])
        for index, prediction in zip(test_idx, predicted):
            cv_predictions[int(index)] = str(prediction)
        folds.append({"held_out_storm": str(groups[test_idx[0]]), "n": int(len(test_idx)),
                      "accuracy": float(accuracy_score(np.asarray(y_train)[test_idx], predicted)),
                      "balanced_accuracy": float(balanced_accuracy_score(np.asarray(y_train)[test_idx], predicted)),
                      "macro_f1": float(f1_score(np.asarray(y_train)[test_idx], predicted, labels=list(PATTERN_CLASSES), average="macro", zero_division=0))})
    cv_metrics = _metrics(y_train, cv_predictions)
    final_model = _estimator().fit(x_train, y_train)
    validation_metrics = None
    if val_rows:
        val_missing = set(PATTERN_CLASSES) - {r["consensus_label"] for r in val_rows}
        x_val, val_feature_names = _extract_features(val_rows, root)
        if feature_names != val_feature_names:
            raise ValueError("Validation feature schema differs from training feature schema")
        y_val = [r["consensus_label"] for r in val_rows]
        validation_metrics = _metrics(y_val, list(map(str, final_model.predict(x_val))))
        validation_metrics["classes_missing_from_validation"] = sorted(val_missing)
    summary = {"model_id": MODEL_ID, "model_version": "1.0.0", "target": "independent human/crowd morphology consensus",
        "input_domain": "NOAA HURSAT-B1 IRWIN fixed 229×229 geolocated crop", "feature_version": FEATURE_VERSION,
        "training_samples": len(train_rows), "training_storms": len(set(groups)), "labels_by_class": per_class,
        "internal_evaluation": "leave-one-training-storm-out cross-validation", "grouped_cv": cv_metrics,
        "grouped_cv_folds": folds, "validation_confirmation": validation_metrics,
        "former_test_used": False, "probability_calibration": "not calibrated; scores are ranking aids only",
        "nrt_insat_transfer": "not validated; inference withheld outside HURSAT input contract"}
    artifact = {"model_id": MODEL_ID, "model_version": "1.0.0", "feature_version": FEATURE_VERSION,
        "feature_names": feature_names, "classes": list(PATTERN_CLASSES), "model": final_model,
        "training_summary": summary}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, output_path)
    report_path = output_path.with_suffix(".evaluation.json")
    report_path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return {"model_path": str(output_path), "evaluation_path": str(report_path), **summary}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=LABELS)
    parser.add_argument("--observations", type=Path, default=OBSERVATIONS)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=MODEL_PATH)
    parser.add_argument("--min-scenes-per-class", type=int, default=20)
    parser.add_argument("--min-storms-per-class", type=int, default=3)
    args = parser.parse_args()
    result = train(args.labels, args.observations, args.root, args.output,
                   args.min_scenes_per_class, args.min_storms_per_class)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
