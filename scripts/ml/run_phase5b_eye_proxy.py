#!/usr/bin/env python3
"""Phase 5B: small grouped-CV experiment for reproducing ARCHER eye proxy.

The development command uses only non-ambiguous rows in the frozen Phase-5A
training-only proposal. --confirm-validation may be run once after development
selection freezes; no former-test measurement rows are consumed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score,
                             balanced_accuracy_score, confusion_matrix,
                             f1_score, precision_score, recall_score,
                             roc_auc_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import xarray as xr

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.analysis.propose_pattern_labels import (  # noqa: E402
    DEFAULT_OUTPUT as PHASE5A_LABELS,
    RULE_VERSION,
    label_row,
)

OBSERVATIONS = ROOT / "data/metadata/observations.csv"
OUT = ROOT / "artifacts/pattern_classification"
MODEL_DIR = ROOT / "models"
TARGET_SIZE = 229  # fixed from ±8° crop / ~0.07° native HURSAT grid; not fold-fitted
LABEL_MAP = {"NO_EYE_SIGNAL_PROXY": 0, "EYE_PRESENT_PROXY": 1}
PROHIBITED_MODEL_FEATURES = {
    "eye_prob", "eye_comp", "ARCHER ring scores", "ARCHER combo scores",
    "eye_conf", "rad_eye", "rad_eyewall", "bt_eye", "bt_eyewall",
    "odt84", "wind_speed_kt", "central_pressure_hpa", "future fields", "label fields",
}
CHANNELS = {"ir": ("IRWIN",), "ir_wv": ("IRWIN", "IRWVP")}
MODEL_ORDER = ("stats_ir", "stats_ir_wv", "cnn_ir", "cnn_ir_wv")
CNN_EPOCHS = 25
CNN_BATCH_SIZE = 32
CNN_LEARNING_RATE = 0.001
CNN_WEIGHT_DECAY = 0.01
LOGISTIC_C = 1.0
MIN_CONFIRM_PER_CLASS = 10
MIN_CONFIRM_STORMS_PER_CLASS = 2


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _optional_number(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def development_labels(path: Path = PHASE5A_LABELS) -> pd.DataFrame:
    labels = pd.read_csv(path, keep_default_na=False)
    if set(labels.development_split) != {"train"}:
        raise ValueError("Phase-5A proposal must contain training rows only")
    if set(labels.rule_version) != {RULE_VERSION}:
        raise ValueError("Unexpected Phase-5A rule version")
    labels = labels[labels.candidate_pattern_label.isin(LABEL_MAP)].copy()
    labels["target"] = labels.candidate_pattern_label.map(LABEL_MAP).astype(int)
    if labels.sample_id.duplicated().any():
        raise ValueError("Duplicate sample_id in Phase-5A proposal")
    return labels


def _selected_observations(path: Path, sample_ids: set[str], split: str) -> dict[str, dict[str, str]]:
    """Stream observations; inspect model/label fields only for requested IDs.

    In development this receives IDs from the training-only proposal. The
    compromised former-test rows are never materialized as features or labels.
    """
    wanted: dict[str, dict[str, str]] = {}
    required = {"sample_id", "split", "storm_id", "storm_name", "timestamp",
                "hursat_path", "longitude", "wind_speed_kt", "central_pressure_hpa",
                "quality_flag", "hursat_eye_prob_pct", "hursat_eye_completeness",
                "hursat_odt84", "wv_path", "vis_path"}
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"observations.csv missing required fields: {sorted(missing)}")
        for raw in reader:
            sample_id = raw.get("sample_id", "")
            if sample_id not in sample_ids:
                continue
            if raw.get("split") != split:
                raise ValueError(f"Requested ID {sample_id} is not in requested split {split}")
            # Whitelist current-row audit fields. No target/future columns survive.
            wanted[sample_id] = {key: raw[key] for key in required}
    absent = sample_ids - set(wanted)
    if absent:
        raise ValueError(f"Missing observations for {len(absent)} requested {split} sample IDs")
    return wanted


def development_records(labels: pd.DataFrame, obs_path: Path = OBSERVATIONS) -> list[dict[str, Any]]:
    obs = _selected_observations(obs_path, set(labels.sample_id), "train")
    out = []
    for label in labels.to_dict("records"):
        row = obs[label["sample_id"]]
        out.append({**label,
                    "hursat_path": row["hursat_path"],
                    "longitude": float(row["longitude"]),
                    "wind_speed_kt": float(row["wind_speed_kt"]),
                    "central_pressure_hpa": float(row["central_pressure_hpa"]),
                    "quality_flag": row["quality_flag"],
                    "hursat_eye_prob_pct": row["hursat_eye_prob_pct"],
                    "hursat_eye_completeness": row["hursat_eye_completeness"],
                    "hursat_odt84": row["hursat_odt84"],
                    "wv_path": row["wv_path"], "vis_path": row["vis_path"],
                    "split": "train"})
    return out


def validation_records(obs_path: Path = OBSERVATIONS) -> tuple[list[dict[str, Any]], int]:
    """Apply frozen Phase-5A rule once to validation only after model freeze."""
    rows: list[dict[str, Any]] = []
    required = {"sample_id", "split", "storm_id", "storm_name", "timestamp",
                "hursat_path", "longitude", "wind_speed_kt", "central_pressure_hpa",
                "quality_flag", "hursat_eye_prob_pct", "hursat_eye_completeness", "hursat_odt84"}
    with obs_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            # Partition gate first: skip train/test rows without parsing their values.
            if raw.get("split") != "validation":
                continue
            row = {key: raw[key] for key in required}
            proposal = label_row(row)
            if proposal["candidate_pattern_label"] == "AMBIGUOUS":
                continue
            rows.append({**proposal, "target": LABEL_MAP[proposal["candidate_pattern_label"]],
                         "hursat_path": row["hursat_path"], "longitude": float(row["longitude"]),
                         "wind_speed_kt": _optional_number(row["wind_speed_kt"]),
                         "central_pressure_hpa": _optional_number(row["central_pressure_hpa"]),
                         "quality_flag": row["quality_flag"], "split": "validation"})
    return rows, len(rows)


def _channel_data(ds: xr.Dataset, channel: str) -> tuple[np.ndarray, np.ndarray]:
    if channel not in ds:
        raise ValueError(f"Required channel {channel} missing from {ds.encoding.get('source','HURSAT crop')}")
    arr = np.asarray(ds[channel].squeeze().values, dtype=np.float32)
    if arr.ndim != 2:
        raise ValueError(f"Unexpected {channel} shape {arr.shape}")
    valid = np.isfinite(arr) & (arr >= 150.0) & (arr <= 350.0)
    return np.where(valid, arr, np.nan).astype(np.float32), valid


def load_scenes(records: list[dict[str, Any]], channels: tuple[str, ...]) -> list[dict[str, Any]]:
    scenes: list[dict[str, Any]] = []
    for rec in records:
        with xr.open_dataset(rec["hursat_path"], decode_cf=True, mask_and_scale=True) as ds:
            fields: dict[str, np.ndarray] = {}
            masks: dict[str, np.ndarray] = {}
            for channel in channels:
                fields[channel], masks[channel] = _channel_data(ds, channel)
            lat = np.asarray(ds["lat"].values, dtype=np.float32)
            lon = np.asarray(ds["lon"].values, dtype=np.float32)
            if any(max(a.shape) > TARGET_SIZE for a in fields.values()):
                raise ValueError(f"Scene larger than fixed {TARGET_SIZE} crop; refuse to resample")
        scenes.append({**rec, "fields": fields, "masks": masks, "lat": lat, "lon": lon})
    return scenes


def _center_pad(array: np.ndarray, size: int = TARGET_SIZE, fill: float = 0.0) -> np.ndarray:
    h, w = array.shape
    if h > size or w > size:
        raise ValueError("Refusing to crop/resample a source scene")
    top = (size - h) // 2
    left = (size - w) // 2
    out = np.full((size, size), fill, dtype=np.float32)
    out[top:top + h, left:left + w] = array
    return out


def _radial_km(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    lat0 = float(lat[(len(lat) - 1) // 2])
    lon0 = float(lon[(len(lon) - 1) // 2])
    dlat = np.deg2rad(lat.astype(np.float64)[:, None] - lat0)
    dlon = np.deg2rad(((lon.astype(np.float64) - lon0 + 180) % 360 - 180)[None, :])
    x = 6371.0088 * dlon * math.cos(math.radians(lat0))
    y = 6371.0088 * dlat
    return np.sqrt(y * y + x * x)


def image_statistics(scenes: list[dict[str, Any]], channels: tuple[str, ...]) -> tuple[np.ndarray, list[str]]:
    names: list[str] = []
    for channel in channels:
        names.extend([f"{channel}_valid_fraction", f"{channel}_mean", f"{channel}_std",
                      f"{channel}_p05", f"{channel}_p25", f"{channel}_p50",
                      f"{channel}_p75", f"{channel}_p95", f"{channel}_gradient_mean",
                      f"{channel}_gradient_std"])
        names.extend(f"{channel}_radial_{a}_{b}km_mean" for a, b in ((0, 50), (50, 100), (100, 200), (200, 400), (400, 800)))
    rows = []
    for scene in scenes:
        row: list[float] = []
        radius = _radial_km(scene["lat"], scene["lon"])
        for channel in channels:
            image = scene["fields"][channel]
            mask = scene["masks"][channel]
            vals = image[mask]
            if vals.size:
                row.extend([float(mask.mean()), float(vals.mean()), float(vals.std()),
                            *np.quantile(vals, [.05, .25, .5, .75, .95]).astype(float).tolist()])
            else:
                row.extend([float(mask.mean())] + [np.nan] * 7)
            dy = np.diff(image, axis=0); my = mask[1:, :] & mask[:-1, :]
            dx = np.diff(image, axis=1); mx = mask[:, 1:] & mask[:, :-1]
            grad = np.concatenate([np.abs(dy[my]), np.abs(dx[mx])])
            row.extend([float(grad.mean()), float(grad.std())] if grad.size else [np.nan, np.nan])
            for lo, hi in ((0, 50), (50, 100), (100, 200), (200, 400), (400, 800)):
                ring = mask & (radius >= lo) & (radius < hi)
                row.append(float(image[ring].mean()) if ring.any() else np.nan)
        rows.append(row)
    return np.asarray(rows, dtype=np.float64), names


def cnn_arrays(scenes: list[dict[str, Any]], channels: tuple[str, ...], means: dict[str, float], stds: dict[str, float]) -> np.ndarray:
    result = []
    for scene in scenes:
        tensors = []
        for channel in channels:
            mask = scene["masks"][channel]
            normalized = np.zeros_like(scene["fields"][channel], dtype=np.float32)
            normalized[mask] = (scene["fields"][channel][mask] - means[channel]) / stds[channel]
            tensors.extend([_center_pad(normalized), _center_pad(mask.astype(np.float32))])
        result.append(np.stack(tensors, axis=0))
    return np.stack(result).astype(np.float32)


def fit_pixel_normalization(scenes: list[dict[str, Any]], channels: tuple[str, ...]) -> tuple[dict[str, float], dict[str, float]]:
    means: dict[str, float] = {}; stds: dict[str, float] = {}
    for channel in channels:
        count = 0; total = 0.0; total_sq = 0.0
        for scene in scenes:
            x = scene["fields"][channel][scene["masks"][channel]].astype(np.float64)
            count += x.size; total += float(x.sum()); total_sq += float(np.square(x).sum())
        if count == 0:
            means[channel], stds[channel] = 0.0, 1.0
        else:
            mean = total / count
            std = math.sqrt(max(total_sq / count - mean * mean, 1e-12))
            means[channel], stds[channel] = mean, std
    return means, stds


def positive_class_weight(y_train: np.ndarray) -> float:
    y = np.asarray(y_train, dtype=int)
    positives = int(y.sum()); negatives = int(len(y) - positives)
    if positives == 0 or negatives == 0:
        raise ValueError("Class weighting requires both classes in a training fold")
    return negatives / positives


def leave_one_storm_out(storm_ids: list[str] | np.ndarray) -> list[tuple[np.ndarray, np.ndarray, str]]:
    ids = np.asarray(storm_ids, dtype=str)
    return [(np.flatnonzero(ids != heldout), np.flatnonzero(ids == heldout), heldout)
            for heldout in sorted(set(ids.tolist()))]


def model_provenance(model_name: str, records: list[dict[str, Any]], labels_path: Path = PHASE5A_LABELS) -> dict[str, Any]:
    return {"model_name": model_name, "target_version": RULE_VERSION,
            "training_sample_ids": [r["sample_id"] for r in records],
            "training_storm_ids": sorted({r["storm_id"] for r in records}),
            "phase5a_labels_sha256": sha256(labels_path),
            "prohibited_model_inputs": sorted(PROHIBITED_MODEL_FEATURES)}


class TinyCNN(torch.nn.Module):
    def __init__(self, in_channels: int):
        super().__init__()
        self.features = torch.nn.Sequential(
            torch.nn.Conv2d(in_channels, 8, kernel_size=5, stride=2, padding=2),
            torch.nn.ReLU(inplace=True), torch.nn.MaxPool2d(2),
            torch.nn.Conv2d(8, 16, kernel_size=3, padding=1),
            torch.nn.ReLU(inplace=True), torch.nn.MaxPool2d(2),
            torch.nn.Conv2d(16, 24, kernel_size=3, padding=1),
            torch.nn.ReLU(inplace=True), torch.nn.AdaptiveAvgPool2d(1),
        )
        self.head = torch.nn.Linear(24, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(self.features(x).flatten(1)).squeeze(1)


def cnn_parameter_count(in_channels: int) -> int:
    return sum(p.numel() for p in TinyCNN(in_channels).parameters())


def train_cnn(x_train: np.ndarray, y_train: np.ndarray, x_eval: np.ndarray, seed: int) -> tuple[np.ndarray, TinyCNN, float]:
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    model = TinyCNN(x_train.shape[1]).cpu()
    pos_weight = positive_class_weight(y_train)
    optimizer = torch.optim.AdamW(model.parameters(), lr=CNN_LEARNING_RATE, weight_decay=CNN_WEIGHT_DECAY)
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=torch.tensor(pos_weight, dtype=torch.float32))
    tx = torch.from_numpy(x_train); ty = torch.from_numpy(y_train.astype(np.float32))
    generator = torch.Generator().manual_seed(seed)
    for _epoch in range(CNN_EPOCHS):
        order = torch.randperm(len(ty), generator=generator)
        model.train()
        for start in range(0, len(order), CNN_BATCH_SIZE):
            idx = order[start:start + CNN_BATCH_SIZE]
            optimizer.zero_grad(set_to_none=True)
            loss = loss_fn(model(tx[idx]), ty[idx])
            loss.backward(); optimizer.step()
    model.eval()
    with torch.no_grad():
        logits = model(torch.from_numpy(x_eval)).numpy()
    scores = 1.0 / (1.0 + np.exp(-np.clip(logits, -40, 40)))
    return scores.astype(float), model, float(pos_weight)


def metric_dict(y: np.ndarray, scores: np.ndarray) -> dict[str, Any]:
    y = np.asarray(y, dtype=int); scores = np.asarray(scores, dtype=float); pred = (scores >= .5).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel().tolist()
    both = len(np.unique(y)) == 2
    return {
        "n": int(len(y)), "n_negative": int((y == 0).sum()), "n_positive": int((y == 1).sum()),
        "accuracy": float(accuracy_score(y, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)) if both else np.nan,
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall_sensitivity": float(recall_score(y, pred, zero_division=0)) if (y == 1).any() else np.nan,
        "specificity": float(tn / (tn + fp)) if (y == 0).any() else np.nan,
        "f1": float(f1_score(y, pred, zero_division=0)),
        "roc_auc": float(roc_auc_score(y, scores)) if both else np.nan,
        "pr_auc_average_precision": float(average_precision_score(y, scores)) if (y == 1).any() else np.nan,
        "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp),
        "balanced_accuracy_undefined_reason": "single class in evaluation storm" if not both else "",
        "roc_auc_undefined_reason": "single class in evaluation storm" if not both else "",
        "pr_auc_undefined_reason": "no positive examples in evaluation storm" if not (y == 1).any() else "",
    }


def _stats_pipeline() -> Any:
    return make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                         StandardScaler(),
                         LogisticRegression(C=LOGISTIC_C, class_weight="balanced", max_iter=2000,
                                            solver="liblinear", random_state=42))


def _model_specs() -> dict[str, tuple[str, tuple[str, ...]]]:
    return {"stats_ir": ("stats", CHANNELS["ir"]),
            "stats_ir_wv": ("stats", CHANNELS["ir_wv"]),
            "cnn_ir": ("cnn", CHANNELS["ir"]),
            "cnn_ir_wv": ("cnn", CHANNELS["ir_wv"])}


def run_grouped_cv(records: list[dict[str, Any]]) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    y = np.asarray([int(r["target"]) for r in records], dtype=int)
    storms = np.asarray([str(r["storm_id"]) for r in records])
    sample_ids = [str(r["sample_id"]) for r in records]
    prediction_rows: list[dict[str, Any]] = []
    storm_metric_rows: list[dict[str, Any]] = []
    specs = _model_specs()
    scene_cache: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for channels in set(spec[1] for spec in specs.values()):
        scene_cache[channels] = load_scenes(records, channels)
    for model_name in MODEL_ORDER:
        family, channels = specs[model_name]
        scores_all = np.full(len(records), np.nan, dtype=float)
        for fold_i, (train_idx, eval_idx, storm) in enumerate(leave_one_storm_out(storms)):
            y_train = y[train_idx]; y_eval = y[eval_idx]
            if len(np.unique(y_train)) < 2:
                raise ValueError(f"Training fold without both classes for held-out storm {storm}")
            train_scenes = [scene_cache[channels][i] for i in train_idx]
            eval_scenes = [scene_cache[channels][i] for i in eval_idx]
            if family == "stats":
                x_all, feature_names = image_statistics(scene_cache[channels], channels)
                model = _stats_pipeline()
                model.fit(x_all[train_idx], y_train)
                scores = model.predict_proba(x_all[eval_idx])[:, 1]
                logistic = model.named_steps["logisticregression"]
                model_params = int(logistic.coef_.size + logistic.intercept_.size)
            else:
                means, stds = fit_pixel_normalization(train_scenes, channels)
                x_train = cnn_arrays(train_scenes, channels, means, stds)
                x_eval = cnn_arrays(eval_scenes, channels, means, stds)
                scores, model, _pos_weight = train_cnn(x_train, y_train, x_eval, 5100 + fold_i)
                model_params = cnn_parameter_count(x_train.shape[1])
            scores_all[eval_idx] = scores
            metrics = metric_dict(y_eval, scores)
            storm_metric_rows.append({"model": model_name, "storm_id": storm,
                                      "storm_name": records[eval_idx[0]]["storm_name"],
                                      "fold_train_storms": int(len(set(storms[train_idx]))),
                                      "model_parameter_count": model_params, **metrics})
            for k, idx in enumerate(eval_idx):
                r = records[idx]
                prediction_rows.append({"model": model_name, "split": "grouped_cv_oof",
                                        "sample_id": sample_ids[idx], "storm_id": storms[idx],
                                        "storm_name": r["storm_name"], "timestamp": r["timestamp"],
                                        "true_class": "EYE_PRESENT_PROXY" if y[idx] else "NO_EYE_SIGNAL_PROXY",
                                        "target": int(y[idx]), "model_score": float(scores[k]),
                                        "predicted_class": int(scores[k] >= .5),
                                        "fold_held_out_storm": storm})
        if not np.isfinite(scores_all).all():
            raise AssertionError(f"Every row must have exactly one OOF score for {model_name}")
    predictions = pd.DataFrame(prediction_rows)
    per_storm = pd.DataFrame(storm_metric_rows)
    summaries = []
    for model_name in MODEL_ORDER:
        g = per_storm[per_storm.model.eq(model_name)]
        valid = g.balanced_accuracy.dropna()
        p = predictions[predictions.model.eq(model_name)]
        pooled = metric_dict(p.target.to_numpy(), p.model_score.to_numpy())
        summaries.append({"model": model_name,
                          "macro_storm_balanced_accuracy": float(valid.mean()),
                          "std_storm_balanced_accuracy": float(valid.std(ddof=0)),
                          "valid_two_class_storms": int(valid.size),
                          "undefined_single_class_storms": int(g.balanced_accuracy.isna().sum()),
                          "mean_storm_f1": float(g.f1.mean()),
                          "pooled_accuracy": pooled["accuracy"],
                          "pooled_balanced_accuracy": pooled["balanced_accuracy"],
                          "pooled_precision": pooled["precision"],
                          "pooled_recall_sensitivity": pooled["recall_sensitivity"],
                          "pooled_specificity": pooled["specificity"],
                          "pooled_f1": pooled["f1"],
                          "pooled_roc_auc": pooled["roc_auc"],
                          "pooled_pr_auc_average_precision": pooled["pr_auc_average_precision"],
                          "pooled_brier_uncalibrated": float(np.mean((p.model_score.to_numpy() - p.target.to_numpy()) ** 2)),
                          "training_observations": int(len(p)),
                          "eye_proxy_support": int(p.target.sum()),
                          "no_eye_signal_support": int(len(p) - p.target.sum())})
    summary = pd.DataFrame(summaries)
    # Preregistered choice: maximize mean per-storm balanced accuracy on valid
    # two-class held-out storms; ties within 0.01 use lower storm-to-storm SD,
    # then fewer parameters, then the fixed model order.
    sd = per_storm.groupby("model").balanced_accuracy.agg(lambda x: float(x.std(ddof=0)) if x.notna().any() else np.inf)
    params = {"stats_ir": 100, "stats_ir_wv": 200,
              "cnn_ir": cnn_parameter_count(2), "cnn_ir_wv": cnn_parameter_count(4)}
    best_score = float(summary.macro_storm_balanced_accuracy.max())
    eligible = summary[summary.macro_storm_balanced_accuracy >= best_score - 0.01].copy()
    eligible["_sd"] = eligible.model.map(sd.to_dict())
    eligible["_params"] = eligible.model.map(params)
    eligible["_order"] = eligible.model.map({m: i for i, m in enumerate(MODEL_ORDER)})
    selected = str(eligible.sort_values(["_sd", "_params", "_order"]).iloc[0].model)
    result = {"summary": summary, "per_storm": per_storm, "predictions": predictions,
              "selected_model": selected, "feature_names": image_statistics(scene_cache[CHANNELS["ir"]], CHANNELS["ir"])[1],
              "scenes": scene_cache}
    return summary, per_storm, result


def _fit_final_stats(records: list[dict[str, Any]], channels: tuple[str, ...]) -> dict[str, Any]:
    scenes = load_scenes(records, channels)
    x, names = image_statistics(scenes, channels)
    y = np.asarray([int(r["target"]) for r in records])
    pipe = _stats_pipeline().fit(x, y)
    return {"family": "stats", "channels": list(channels), "feature_names": names, "model": pipe}


def _fit_final_cnn(records: list[dict[str, Any]], channels: tuple[str, ...]) -> dict[str, Any]:
    scenes = load_scenes(records, channels)
    means, stds = fit_pixel_normalization(scenes, channels)
    x = cnn_arrays(scenes, channels, means, stds)
    y = np.asarray([int(r["target"]) for r in records], dtype=int)
    scores, model, pos_weight = train_cnn(x, y, x[:1], 95001)
    return {"family": "cnn", "channels": list(channels), "means": means,
            "stds": stds, "state_dict": model.state_dict(),
            "architecture": "TinyCNN-8-16-24-gap", "input_channels": int(x.shape[1]),
            "parameter_count": cnn_parameter_count(x.shape[1]), "pos_weight": pos_weight,
            "epochs": CNN_EPOCHS, "batch_size": CNN_BATCH_SIZE,
            "learning_rate": CNN_LEARNING_RATE, "weight_decay": CNN_WEIGHT_DECAY}


def fit_final_candidate(records: list[dict[str, Any]], name: str) -> tuple[dict[str, Any], Path]:
    family, channels = _model_specs()[name]
    fitted = _fit_final_stats(records, channels) if family == "stats" else _fit_final_cnn(records, channels)
    fitted.update(model_provenance(name, records))
    fitted.update({"threshold": 0.5})
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    path = MODEL_DIR / f"cycloneai_EXPERIMENTAL_ARCHER_PROXY_{name}.{'joblib' if family == 'stats' else 'pt'}"
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite experimental model: {path}")
    if family == "stats":
        joblib.dump(fitted, path)
    else:
        payload = {k: v for k, v in fitted.items() if k != "state_dict"}
        payload["state_dict"] = {k: v.detach().cpu() for k, v in fitted["state_dict"].items()}
        torch.save(payload, path)
    return fitted, path


def predict_fitted(fitted: dict[str, Any], records: list[dict[str, Any]]) -> np.ndarray:
    channels = tuple(fitted["channels"])
    scenes = load_scenes(records, channels)
    if fitted["family"] == "stats":
        x, names = image_statistics(scenes, channels)
        if names != fitted["feature_names"]:
            raise ValueError("Feature protocol differs from frozen model")
        return fitted["model"].predict_proba(x)[:, 1]
    x = cnn_arrays(scenes, channels, fitted["means"], fitted["stds"])
    model = TinyCNN(fitted["input_channels"])
    model.load_state_dict(fitted["state_dict"]); model.eval()
    with torch.no_grad():
        logits = model(torch.from_numpy(x)).numpy()
    return (1.0 / (1.0 + np.exp(-np.clip(logits, -40, 40)))).astype(float)


def _summary_metrics(summary: pd.DataFrame, per_storm: pd.DataFrame, predictions: pd.DataFrame, selected: str) -> dict[str, Any]:
    row = summary[summary.model.eq(selected)].iloc[0].to_dict()
    storms = per_storm[per_storm.model.eq(selected)]
    preds = predictions[predictions.model.eq(selected)]
    chapala = storms[storms.storm_name.eq("CHAPALA")].iloc[0].to_dict()
    without = storms[(~storms.storm_name.eq("CHAPALA")) & storms.balanced_accuracy.notna()]
    row["chapala_heldout_balanced_accuracy"] = chapala["balanced_accuracy"]
    row["chapala_heldout_support_positive"] = chapala["n_positive"]
    row["chapala_heldout_support_negative"] = chapala["n_negative"]
    row["macro_storm_balanced_accuracy_without_chapala"] = float(without.balanced_accuracy.mean())
    row["macro_storm_balanced_accuracy_with_chapala"] = row["macro_storm_balanced_accuracy"]
    row["macro_delta_chapala_included"] = row["macro_storm_balanced_accuracy_with_chapala"] - row["macro_storm_balanced_accuracy_without_chapala"]
    return row


def write_development_artifacts(records: list[dict[str, Any]], summary: pd.DataFrame,
                                per_storm: pd.DataFrame, result: dict[str, Any]) -> dict[str, Any]:
    OUT.mkdir(parents=True, exist_ok=True)
    summary.to_csv(OUT / "grouped_cv_metrics.csv", index=False)
    per_storm.to_csv(OUT / "per_storm_metrics.csv", index=False)
    preds = result["predictions"]
    preds.to_csv(OUT / "predictions.csv", index=False)
    selected = result["selected_model"]
    selected_preds = preds[preds.model.eq(selected)].copy()
    selected_storm = per_storm[per_storm.model.eq(selected)].copy()
    cm = confusion_matrix(selected_preds.target, selected_preds.predicted_class, labels=[0, 1])
    pd.DataFrame(cm, index=["true_no_eye_signal", "true_eye_present"],
                 columns=["pred_no_eye_signal", "pred_eye_present"]).to_csv(OUT / "confusion_matrix.csv")
    fig, ax = plt.subplots(figsize=(5, 4))
    ax.imshow(cm, cmap="Blues")
    ax.set(xticks=[0, 1], yticks=[0, 1], xticklabels=["No-eye signal", "Eye proxy"],
           yticklabels=["No-eye signal", "Eye proxy"], xlabel="Predicted class", ylabel="Target class",
           title=f"Grouped OOF confusion matrix — {selected}")
    for i in range(2):
        for j in range(2): ax.text(j, i, int(cm[i, j]), ha="center", va="center", color="black")
    fig.tight_layout(); fig.savefig(OUT / "confusion_matrix.png", dpi=160); plt.close(fig)
    errors = selected_preds[selected_preds.target.ne(selected_preds.predicted_class)].copy()
    record_by_id = {r["sample_id"]: r for r in records}
    errors["error_type"] = np.where(errors.target.eq(1), "FALSE_NEGATIVE", "FALSE_POSITIVE")
    for col in ("wind_speed_kt", "central_pressure_hpa", "quality_flag", "hursat_eye_prob_pct",
                "hursat_eye_completeness", "hursat_odt84"):
        errors[col] = errors.sample_id.map(lambda sid: record_by_id[sid].get(col, ""))
    errors["has_wv_path"] = errors.sample_id.map(lambda sid: bool(record_by_id[sid].get("wv_path")))
    errors["has_visible_path"] = errors.sample_id.map(lambda sid: bool(record_by_id[sid].get("vis_path")))
    errors["day_night_proxy"] = errors.sample_id.map(lambda sid: _day_night(record_by_id[sid]))
    errors["daytime_visible_candidate"] = errors.has_visible_path & errors.day_night_proxy.eq("DAY_PROXY")
    errors.to_csv(OUT / "failure_cases.csv", index=False)
    # Confusion counts by storm are a clearer graphic for dependence than pooled frames.
    storm_plot = selected_storm.sort_values("storm_name")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.bar(storm_plot.storm_name, storm_plot.balanced_accuracy, color="#5fa6ad")
    ax.axhline(.5, color="black", linestyle="--", linewidth=1)
    ax.set_ylim(0, 1); ax.set_ylabel("Balanced accuracy (undefined for one-class fold)")
    ax.set_title(f"Leave-one-storm-out results — {selected}"); ax.tick_params(axis="x", rotation=35)
    fig.tight_layout(); fig.savefig(OUT / "per_storm_metrics.png", dpi=160); plt.close(fig)
    ablation_rows = []
    for family, ir_name, irwv_name in (("statistics_logistic", "stats_ir", "stats_ir_wv"),
                                       ("small_cnn", "cnn_ir", "cnn_ir_wv")):
        ir = summary[summary.model.eq(ir_name)].iloc[0]
        irwv = summary[summary.model.eq(irwv_name)].iloc[0]
        ablation_rows.append({"family": family, "ir_model": ir_name, "ir_wv_model": irwv_name,
                              "ir_macro_storm_balanced_accuracy": ir.macro_storm_balanced_accuracy,
                              "ir_wv_macro_storm_balanced_accuracy": irwv.macro_storm_balanced_accuracy,
                              "delta_ir_wv_minus_ir_macro_storm_balanced_accuracy": irwv.macro_storm_balanced_accuracy - ir.macro_storm_balanced_accuracy,
                              "ir_pooled_balanced_accuracy": ir.pooled_balanced_accuracy,
                              "ir_wv_pooled_balanced_accuracy": irwv.pooled_balanced_accuracy,
                              "delta_ir_wv_minus_ir_pooled_balanced_accuracy": irwv.pooled_balanced_accuracy - ir.pooled_balanced_accuracy,
                              "ir_pooled_roc_auc": ir.pooled_roc_auc,
                              "ir_wv_pooled_roc_auc": irwv.pooled_roc_auc,
                              "ir_wv_uncertainty_note": "development-only OOF comparison; same storm folds; no independent inference"})
    pd.DataFrame(ablation_rows).to_csv(OUT / "ablation.csv", index=False)
    chosen = _summary_metrics(summary, per_storm, preds, selected)
    model, model_path = fit_final_candidate(records, selected)
    frozen = {
        "phase": "5B", "claim": "Satellite eye-signal proxy classification",
        "target_rule_version": RULE_VERSION, "selected_model": selected,
        "selection_status": "BEST_DEVELOPMENT_CANDIDATE_NOT_VALIDATED_AS_PHYSICAL_EYE_DETECTOR",
        "selection_criterion": "highest macro mean per-storm balanced accuracy across two-class leave-one-storm-out folds; ties within 0.01 use lower storm-to-storm SD, then fewer parameters, then fixed model order",
        "development_summary": chosen,
        "decision_threshold": 0.5, "score_interpretation": "uncalibrated model score; not confidence",
        "models_compared": MODEL_ORDER, "cnn_epochs": CNN_EPOCHS,
        "input_features": model.get("channels", []),
        "prohibited_model_inputs": ["eye_prob", "eye_comp", "ARCHER ring/combination/eye metrics", "odt84", "wind_speed_kt", "central_pressure_hpa", "future fields", "labels"],
        "fixed_target_size": TARGET_SIZE, "phase5a_label_sha256": sha256(PHASE5A_LABELS),
        "selected_model_path": str(model_path), "selected_parameter_count": model.get("parameter_count"),
        "training_storm_ids": sorted({r["storm_id"] for r in records}),
        "training_observations": len(records),
        "confirmation_policy": "one validation evaluation only; no redesign after result; skip if fewer than configured support",
        "confirmation_min_each_class": MIN_CONFIRM_PER_CLASS,
        "confirmation_min_storms_per_class": MIN_CONFIRM_STORMS_PER_CLASS,
    }
    frozen_path = OUT / "frozen_selection.json"
    if frozen_path.exists():
        raise FileExistsError(f"Refusing to overwrite frozen selection: {frozen_path}")
    frozen_path.write_text(json.dumps(frozen, indent=2, allow_nan=False, default=_json_default) + "\n")
    return frozen


def _day_night(record: dict[str, Any]) -> str:
    try:
        stamp = pd.Timestamp(record["timestamp"])
        local_hour = (stamp.hour + stamp.minute / 60 + float(record["longitude"]) / 15) % 24
        return "DAY_PROXY" if 6 <= local_hour < 18 else "NIGHT_PROXY"
    except Exception:
        return "UNKNOWN"


def _json_default(value: Any) -> Any:
    if isinstance(value, (np.integer,)): return int(value)
    if isinstance(value, (np.floating,)): return None if not np.isfinite(value) else float(value)
    return str(value)


def develop() -> None:
    if (OUT / "frozen_selection.json").exists() or (OUT / "validation_confirmation.json").exists():
        raise FileExistsError("Phase 5B development already frozen/confirmed; refusing to rerun and overwrite")
    labels = development_labels()
    records = development_records(labels)
    classes = pd.Series([r["target"] for r in records]).value_counts().to_dict()
    if len(records) != 170 or classes.get(0) != 114 or classes.get(1) != 56:
        raise ValueError(f"Phase-5A frozen proxy support changed; refusing labels: {classes}")
    summary, per_storm, result = run_grouped_cv(records)
    frozen = write_development_artifacts(records, summary, per_storm, result)
    print(json.dumps({"selected_model": frozen["selected_model"],
                      "development_summary": frozen["development_summary"],
                      "model_path": frozen["selected_model_path"]}, indent=2, default=_json_default))


def _load_frozen_model(path: Path) -> dict[str, Any]:
    name = json.loads((OUT / "frozen_selection.json").read_text())["selected_model"]
    family, _channels = _model_specs()[name]
    if family == "stats":
        model_path = MODEL_DIR / f"cycloneai_EXPERIMENTAL_ARCHER_PROXY_{name}.joblib"
        return joblib.load(model_path)
    model_path = MODEL_DIR / f"cycloneai_EXPERIMENTAL_ARCHER_PROXY_{name}.pt"
    try:
        payload = torch.load(model_path, map_location="cpu", weights_only=False)
    except TypeError:  # PyTorch 2.2
        payload = torch.load(model_path, map_location="cpu")
    payload["family"] = "cnn"
    payload["model_name"] = name
    return payload


def confirm_validation() -> None:
    frozen_path = OUT / "frozen_selection.json"
    result_path = OUT / "validation_confirmation.json"
    started_path = OUT / "validation_confirmation_started.json"
    if not frozen_path.exists():
        raise FileNotFoundError("Freeze development model selection before validation confirmation")
    if result_path.exists() or started_path.exists():
        raise FileExistsError("Validation confirmation already performed; refusing a second evaluation")
    frozen = json.loads(frozen_path.read_text())
    if frozen["target_rule_version"] != RULE_VERSION:
        raise ValueError("Frozen model target version differs from Phase 5A")
    started_path.write_text(json.dumps({"selected_model": frozen["selected_model"],
                                        "target_rule_version": RULE_VERSION,
                                        "phase5a_label_sha256": frozen["phase5a_label_sha256"],
                                        "status": "ONE_SHOT_CONFIRMATION_STARTED"}, indent=2) + "\n")
    # Confirmation labels are generated with the frozen Phase-5A function and
    # exact thresholds, after the development choice and model are saved.
    rows: list[dict[str, Any]] = []
    eligible_count = 0
    required = {"sample_id", "split", "storm_id", "storm_name", "timestamp", "hursat_path",
                "longitude", "wind_speed_kt", "central_pressure_hpa", "quality_flag",
                "hursat_eye_prob_pct", "hursat_eye_completeness", "hursat_odt84"}
    with OBSERVATIONS.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            if raw.get("split") != "validation":
                continue
            current = {key: raw[key] for key in required}
            proposal = label_row(current)
            if proposal["candidate_pattern_label"] == "AMBIGUOUS":
                continue
            eligible_count += 1
            rows.append({**proposal,
                         "target": LABEL_MAP[proposal["candidate_pattern_label"]],
                         "hursat_path": current["hursat_path"],
                         "longitude": float(current["longitude"]),
                         "wind_speed_kt": _optional_number(current["wind_speed_kt"]),
                         "central_pressure_hpa": _optional_number(current["central_pressure_hpa"]),
                         "quality_flag": current["quality_flag"], "split": "validation"})
    validation_counts = pd.Series([int(r["target"]) for r in rows]).value_counts().to_dict()
    by_class_storms: dict[str, int] = {}
    for target, name in ((0, "no_eye_signal_storms"), (1, "eye_proxy_storms")):
        by_class_storms[name] = len({r["storm_id"] for r in rows if r["target"] == target})
    enough = (validation_counts.get(0, 0) >= MIN_CONFIRM_PER_CLASS and
              validation_counts.get(1, 0) >= MIN_CONFIRM_PER_CLASS and
              by_class_storms["no_eye_signal_storms"] >= MIN_CONFIRM_STORMS_PER_CLASS and
              by_class_storms["eye_proxy_storms"] >= MIN_CONFIRM_STORMS_PER_CLASS)
    status: dict[str, Any] = {
        "status": "PERFORMED" if enough else "SKIPPED_INSUFFICIENT_NON_AMBIGUOUS_VALIDATION_SUPPORT",
        "selected_model": frozen["selected_model"], "target_rule_version": RULE_VERSION,
        "eligible_observations": len(rows), "label_counts": {("EYE_PRESENT_PROXY" if int(k) else "NO_EYE_SIGNAL_PROXY"): int(v) for k, v in validation_counts.items()},
        "storms_per_class": by_class_storms,
        "minimum_per_class": MIN_CONFIRM_PER_CLASS,
        "minimum_storms_per_class": MIN_CONFIRM_STORMS_PER_CLASS,
        "models_or_thresholds_changed_after_confirmation": False,
    }
    if enough:
        model = _load_frozen_model(Path(frozen["selected_model_path"]))
        scores = predict_fitted(model, rows)
        y = np.asarray([r["target"] for r in rows], dtype=int)
        status["metrics"] = metric_dict(y, scores)
        status["warning"] = "Single frozen confirmation only; proxy target, small storm count, uncalibrated scores. Do not tune from this result."
        detail = []
        for r, score in zip(rows, scores):
            detail.append({"split": "validation_confirmation", "sample_id": r["sample_id"],
                           "storm_id": r["storm_id"], "storm_name": r["storm_name"],
                           "timestamp": r["timestamp"], "target": r["target"],
                           "true_class": r["candidate_pattern_label"], "model_score": float(score),
                           "predicted_class": int(score >= frozen["decision_threshold"])})
        pd.DataFrame(detail).to_csv(OUT / "validation_confirmation.csv", index=False)
        per_storm_rows = []
        for storm_id in sorted({r["storm_id"] for r in rows}):
            idx = [i for i, r in enumerate(rows) if r["storm_id"] == storm_id]
            m = metric_dict(y[idx], scores[idx])
            per_storm_rows.append({"storm_id": storm_id, "storm_name": rows[idx[0]]["storm_name"], **m})
        pd.DataFrame(per_storm_rows).to_csv(OUT / "validation_confirmation_per_storm.csv", index=False)
    result_path.write_text(json.dumps(status, indent=2, allow_nan=False, default=_json_default) + "\n")
    print(json.dumps(status, indent=2, default=_json_default))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--develop-only", action="store_true", help="Run training-storm grouped CV and freeze model selection")
    group.add_argument("--confirm-validation", action="store_true", help="Run the single frozen validation confirmation")
    args = parser.parse_args()
    if args.develop_only: develop()
    else: confirm_validation()


if __name__ == "__main__":
    main()
