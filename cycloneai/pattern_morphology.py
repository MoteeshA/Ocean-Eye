"""HURSAT-only multiclass morphology baseline and inference contract.

Training labels must come from independently annotated, Dawid–Skene consensus
rows. ARCHER variables and all intensity/future fields are excluded.
"""
from __future__ import annotations

import json
import math
import csv
from pathlib import Path
from typing import Any

import numpy as np

from .pattern_labels import PATTERN_CLASSES


MODEL_ID = "oceaneye_hursat_morphology_logistic_v1"
MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / f"{MODEL_ID}.joblib"
INPUT_CHANNEL = "IRWIN"
INPUT_SHAPE = (229, 229)
FEATURE_VERSION = "hursat_ir_radial_azimuth_stats_v1"


def hursat_morphology_features(field: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, list[str]]:
    """Extract fixed-domain IR morphology summaries; refuse arbitrary resizing."""
    image = np.asarray(field, dtype=np.float32)
    latitude = np.asarray(lat, dtype=np.float32)
    longitude = np.asarray(lon, dtype=np.float32)
    if image.shape != INPUT_SHAPE:
        raise ValueError("Morphology baseline requires the fixed HURSAT 229×229 IRWIN crop")
    if latitude.ndim == longitude.ndim == 1 and latitude.size == longitude.size == INPUT_SHAPE[0]:
        latitude, longitude = np.meshgrid(latitude, longitude, indexing="ij")
    if latitude.shape != image.shape or longitude.shape != image.shape:
        raise ValueError("HURSAT latitude/longitude grids must match the IR field")
    valid = np.isfinite(image) & (image >= 150) & (image <= 350)
    if float(valid.mean()) < .8:
        raise ValueError("Morphology input has fewer than 80% valid brightness temperatures")
    lat0 = float(latitude[114, 114]); lon0 = float(longitude[114, 114])
    dy = np.deg2rad(latitude.astype(np.float64) - lat0) * 6371.0088
    dlon = np.deg2rad(((longitude.astype(np.float64) - lon0 + 180) % 360) - 180)
    dx = dlon * 6371.0088 * math.cos(math.radians(lat0))
    radius = np.hypot(dx, dy)
    angle = (np.arctan2(dy, dx) + 2 * np.pi) % (2 * np.pi)
    values = image[valid]
    names = ["valid_fraction", "mean", "std", "p05", "p25", "p50", "p75", "p95", "gradient_mean", "gradient_std"]
    features: list[float] = [float(valid.mean()), float(values.mean()), float(values.std()),
        *np.quantile(values, [.05, .25, .5, .75, .95]).astype(float).tolist()]
    gy, gx = np.diff(image, axis=0), np.diff(image, axis=1)
    my, mx = valid[1:, :] & valid[:-1, :], valid[:, 1:] & valid[:, :-1]
    gradients = np.concatenate([np.abs(gy[my]), np.abs(gx[mx])])
    features.extend([float(gradients.mean()), float(gradients.std())])
    radial_bounds = ((0, 50), (50, 100), (100, 200), (200, 400), (400, 800), (800, 1200))
    for lo, hi in radial_bounds:
        ring = valid & (radius >= lo) & (radius < hi)
        names.append(f"radial_{lo}_{hi}km_mean")
        features.append(float(image[ring].mean()) if ring.any() else float("nan"))
    # Azimuthal texture captures asymmetric displacement that a radial-only
    # summary would erase. Empty sectors are imputed by the training pipeline.
    for lo, hi in ((100, 300), (300, 600), (600, 1000)):
        for sector in range(8):
            sector_mask = valid & (radius >= lo) & (radius < hi) & (angle >= sector*np.pi/4) & (angle < (sector+1)*np.pi/4)
            names.append(f"azimuth_{lo}_{hi}km_sector_{sector}")
            features.append(float(image[sector_mask].mean()) if sector_mask.any() else float("nan"))
    return np.asarray(features, dtype=np.float64), names


def load_morphology_model(path: Path = MODEL_PATH) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    import joblib
    artifact = joblib.load(path)
    if artifact.get("model_id") != MODEL_ID or artifact.get("feature_version") != FEATURE_VERSION:
        raise ValueError("Morphology artifact identity or feature version is not supported")
    return artifact


def classify_hursat_morphology(field: np.ndarray, lat: np.ndarray, lon: np.ndarray,
                               model_path: Path = MODEL_PATH) -> dict[str, Any]:
    artifact = load_morphology_model(model_path)
    if artifact is None:
        return {"status": "NOT_TRAINED", "reason": "No multiclass morphology model is available. Import independent expert/crowd labels, aggregate consensus, then run the storm-grouped trainer.",
                "classes": list(PATTERN_CLASSES), "input_domain": "HURSAT-B1 IRWIN 229×229 only"}
    features, names = hursat_morphology_features(field, lat, lon)
    if names != artifact.get("feature_names"):
        raise ValueError("Morphology feature contract does not match the installed model")
    estimator = artifact["model"]
    probabilities = estimator.predict_proba(features.reshape(1, -1))[0]
    class_order = [str(value) for value in estimator.classes_]
    ranked = np.argsort(probabilities)[::-1]
    return {"status": "RESEARCH_CLASSIFICATION", "model_id": MODEL_ID,
        "class": class_order[int(ranked[0])],
        "probabilities": {name: float(probabilities[class_order.index(name)]) for name in PATTERN_CLASSES if name in class_order},
        "score_is_calibrated": False,
        "training": artifact.get("training_summary", {}),
        "input_domain": "HURSAT-B1 IRWIN 229×229 only",
        "warning": "Not validated for INSAT/NRT transfer, official Dvorak analysis, cyclone intensity, or warnings."}


def morphology_model_status(path: Path = MODEL_PATH, labels_path: Path | None = None) -> dict[str, Any]:
    label_file = labels_path or Path(__file__).resolve().parents[1] / "data/metadata/pattern_labels_crowd_consensus.csv"
    class_counts = {name: 0 for name in PATTERN_CLASSES}
    class_storms = {name: set() for name in PATTERN_CLASSES}
    if label_file.is_file():
        with label_file.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            for row in reader:
                label = row.get("consensus_label", "")
                if row.get("split", "").lower() == "train" and label in class_counts:
                    class_counts[label] += 1
                    class_storms[label].add(row.get("storm_id", ""))
    label_coverage = {name: {"train_scenes": class_counts[name], "train_storms": len(class_storms[name])} for name in PATTERN_CLASSES}
    training_eligible = all(class_counts[name] >= 20 and len(class_storms[name]) >= 3 for name in PATTERN_CLASSES)
    artifact = load_morphology_model(path)
    if artifact is None:
        return {"status": "AWAITING_INDEPENDENT_LABELS", "model_id": MODEL_ID,
                "classes": list(PATTERN_CLASSES), "model_available": False,
                "labels_available": label_file.is_file(), "label_coverage": label_coverage,
                "training_eligible": training_eligible,
                "training_command": "python scripts/classification/train_pattern_morphology.py --labels data/metadata/pattern_labels_crowd_consensus.csv",
                "label_command": "python scripts/classification/aggregate_pattern_labels.py annotations.csv",
                "input_domain": "HURSAT-B1 IRWIN 229×229 only",
                "limitation": "The local project has no independent morphology labels; ARCHER metrics are not used as seven-class truth."}
    return {"status": "TRAINED_RESEARCH_MODEL", "model_id": MODEL_ID, "model_available": True,
            "classes": list(PATTERN_CLASSES), "training": artifact.get("training_summary", {}),
            "labels_available": label_file.is_file(), "label_coverage": label_coverage,
            "training_eligible": training_eligible,
            "input_domain": "HURSAT-B1 IRWIN 229×229 only"}
