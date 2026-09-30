"""Import and aggregate expert/crowd tropical-cyclone morphology labels.

This module deliberately separates a real morphology taxonomy from the
ARCHER eye-signal proxy. It produces soft consensus targets; it never invents
labels from intensity or from satellite brightness temperatures.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

import numpy as np


PATTERN_CLASSES = (
    "EYE", "EMBEDDED_CENTER", "CDO", "CURVED_BAND", "SHEAR", "POST_TROPICAL", "NO_STORM"
)
ANNOTATION_COLUMNS = ("sample_id", "annotator_id", "label")
LABEL_ALIASES = {
    "EMB": "EMBEDDED_CENTER", "EMBEDDED": "EMBEDDED_CENTER",
    "CENTRAL_DENSE_OVERCAST": "CDO",
    "CBD": "CURVED_BAND", "SHR": "SHEAR", "PT": "POST_TROPICAL", "NS": "NO_STORM",
}


def _read_manifest(path: Path) -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        required = {"sample_id", "storm_id", "split", "timestamp", "storm_name"}
        missing = required - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Observations manifest is missing fields: {sorted(missing)}")
        for row in reader:
            sample_id = (row.get("sample_id") or "").strip()
            if not sample_id or sample_id in rows:
                raise ValueError("Observations manifest has an empty or duplicate sample_id")
            rows[sample_id] = {key: row.get(key, "") for key in required}
    return rows


def _read_annotations(path: Path) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = set(ANNOTATION_COLUMNS) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Annotation CSV is missing fields: {sorted(missing)}")
        seen: set[tuple[str, str]] = set()
        for row_number, raw in enumerate(reader, start=2):
            sample_id = (raw.get("sample_id") or "").strip()
            annotator = (raw.get("annotator_id") or "").strip()
            label = (raw.get("label") or "").strip().upper().replace(" ", "_").replace("-", "_")
            label = LABEL_ALIASES.get(label, label)
            if not sample_id or not annotator or len(annotator) > 128:
                raise ValueError(f"Annotation row {row_number} needs sample_id and annotator_id")
            if label not in PATTERN_CLASSES:
                raise ValueError(f"Annotation row {row_number} has unsupported label {label!r}")
            key = (sample_id, annotator)
            if key in seen:
                raise ValueError(f"Annotator {annotator!r} labeled sample {sample_id!r} more than once")
            seen.add(key)
            normalized.append({"sample_id": sample_id, "annotator_id": annotator, "label": label})
    if not normalized:
        raise ValueError("No annotations found")
    return normalized


def dawid_skene(annotations: Iterable[dict[str, str]], *, max_iter: int = 200,
                tolerance: float = 1e-7, smoothing: float = 0.5) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], int]:
    """Estimate per-image class probabilities and annotator confusion matrices.

    The model is estimated jointly with a symmetric Dirichlet pseudocount.
    Its posterior is a consensus estimate, not ground truth. Reliability is
    not identifiable for tiny panels, so callers must enforce a rating quorum.
    """
    rows = list(annotations)
    if max_iter < 1 or smoothing <= 0:
        raise ValueError("max_iter and smoothing must be positive")
    images = sorted({row["sample_id"] for row in rows})
    workers = sorted({row["annotator_id"] for row in rows})
    class_index = {name: i for i, name in enumerate(PATTERN_CLASSES)}
    observed: dict[str, list[tuple[str, int]]] = defaultdict(list)
    counts = np.full((len(images), len(PATTERN_CLASSES)), smoothing, dtype=np.float64)
    image_index = {name: i for i, name in enumerate(images)}
    for row in rows:
        image, worker, label = row["sample_id"], row["annotator_id"], row["label"]
        observed[image].append((worker, class_index[label]))
        counts[image_index[image], class_index[label]] += 1
    posterior = counts / counts.sum(axis=1, keepdims=True)
    worker_index = {name: i for i, name in enumerate(workers)}
    confusion = np.full((len(workers), len(PATTERN_CLASSES), len(PATTERN_CLASSES)), smoothing, dtype=np.float64)
    iters = 0
    for iters in range(1, max_iter + 1):
        confusion.fill(smoothing)
        for image, ratings in observed.items():
            probs = posterior[image_index[image]]
            for worker, observed_class in ratings:
                confusion[worker_index[worker], :, observed_class] += probs
        confusion /= confusion.sum(axis=2, keepdims=True)
        next_posterior = np.empty_like(posterior)
        for image_i, image in enumerate(images):
            logp = np.log(np.full(len(PATTERN_CLASSES), 1.0 / len(PATTERN_CLASSES)))
            for worker, observed_class in observed[image]:
                logp += np.log(np.maximum(confusion[worker_index[worker], :, observed_class], 1e-12))
            logp -= logp.max()
            probs = np.exp(logp)
            next_posterior[image_i] = probs / probs.sum()
        delta = float(np.max(np.abs(next_posterior - posterior)))
        posterior = next_posterior
        if delta < tolerance:
            break
    posteriors = {image: posterior[i] for i, image in enumerate(images)}
    matrices = {worker: confusion[i] for i, worker in enumerate(workers)}
    return posteriors, matrices, iters


def aggregate_pattern_annotations(annotation_csv: Path, observations_csv: Path, *,
                                  output_csv: Path | None = None,
                                  min_ratings: int = 10,
                                  min_posterior: float = 0.65,
                                  min_margin: float = 0.15) -> dict[str, Any]:
    """Validate, aggregate and optionally write labels joined to safe metadata.

    Former-test samples are explicitly rejected: that partition is already
    compromised in this project and must not be used for training or claims.
    """
    if min_ratings < 2 or not 0.5 <= min_posterior <= 1 or not 0 <= min_margin <= 1:
        raise ValueError("Invalid quorum or consensus thresholds")
    manifest = _read_manifest(observations_csv)
    annotations = _read_annotations(annotation_csv)
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in annotations:
        meta = manifest.get(row["sample_id"])
        if meta is None:
            raise ValueError(f"Unknown sample_id {row['sample_id']!r}; only manifest-linked HURSAT frames are accepted")
        split = meta["split"].lower()
        if split == "test":
            raise ValueError("Former-test samples are withheld and cannot be used for fitting or confirmation")
        if split not in {"train", "validation"}:
            raise ValueError(f"Sample {row['sample_id']} is not in a supported development partition")
        groups[row["sample_id"]].append(row)
    # Infer consensus independently within each storm. Neither validation votes
    # nor votes in a held-out CV storm may alter training-storm labels.
    by_storm: dict[str, list[dict[str, str]]] = defaultdict(list)
    for annotation in annotations:
        by_storm[manifest[annotation["sample_id"]]["storm_id"]].append(annotation)
    posteriors, workers, iterations = {}, {}, 0
    for storm_id, storm_annotations in by_storm.items():
        probabilities, reliability, n_iterations = dawid_skene(storm_annotations)
        posteriors.update(probabilities)
        workers.update({(storm_id, worker): matrix for worker, matrix in reliability.items()})
        iterations = max(iterations, n_iterations)
    output: list[dict[str, Any]] = []
    for sample_id in sorted(groups):
        meta = manifest[sample_id]
        ratings = groups[sample_id]
        posterior = posteriors[sample_id]
        ranked = np.argsort(posterior)[::-1]
        top, runner_up = float(posterior[ranked[0]]), float(posterior[ranked[1]])
        enough = len(ratings) >= min_ratings
        consensus = PATTERN_CLASSES[int(ranked[0])] if enough and top >= min_posterior and top - runner_up >= min_margin else "AMBIGUOUS"
        row: dict[str, Any] = {"sample_id": sample_id, "storm_id": meta["storm_id"],
            "storm_name": meta["storm_name"], "timestamp": meta["timestamp"],
            "split": meta["split"], "n_ratings": len(ratings), "consensus_label": consensus,
            "posterior_confidence": round(top, 8), "posterior_margin": round(top-runner_up, 8),
            "consensus_method": "dawid_skene_storm_isolated_v2", "label_source": "independent human/crowd annotations",
            "quorum_status": "QUORUM_MET" if enough else "NEEDS_MORE_ANNOTATIONS"}
        row.update({f"p_{name.lower()}": round(float(posterior[i]), 8) for i, name in enumerate(PATTERN_CLASSES)})
        output.append(row)
    if output_csv:
        if output_csv.resolve() in {annotation_csv.resolve(), observations_csv.resolve()}:
            raise ValueError("Output must not overwrite annotations or the observations manifest")
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        fields = list(output[0])
        with output_csv.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(output)
    class_counts: dict[str, int] = {name: sum(r["consensus_label"] == name for r in output) for name in PATTERN_CLASSES}
    train_rows = [r for r in output if r["split"].lower() == "train" and r["consensus_label"] in PATTERN_CLASSES]
    train_class_storms = {name: len({r["storm_id"] for r in train_rows if r["consensus_label"] == name}) for name in PATTERN_CLASSES}
    train_class_counts = {name: sum(r["consensus_label"] == name for r in train_rows) for name in PATTERN_CLASSES}
    all_classes_ready = all(train_class_counts[name] >= 20 and train_class_storms[name] >= 3 for name in PATTERN_CLASSES)
    return {"items": output, "annotated_samples": len(output), "annotation_count": len(annotations),
        "quorum_met": sum(r["quorum_status"] == "QUORUM_MET" for r in output),
        "ambiguous_samples": sum(r["consensus_label"] == "AMBIGUOUS" for r in output),
        "class_counts": class_counts, "train_storms_per_class": train_class_storms,
        "model_training_ready": all_classes_ready,
        "training_readiness_note": "Needs at least 20 scenes across three independent training storms in every class; grouped held-out storm validation is still required." if not all_classes_ready else "Training labels cover all classes across at least three development storms. Run the storm-grouped training and validation pipeline.",
        "method": "Dawid–Skene latent consensus; probability columns retain disagreement.",
        "iterations": iterations, "annotators": len(workers)}
