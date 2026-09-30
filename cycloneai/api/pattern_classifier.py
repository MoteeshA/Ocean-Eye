"""Safe inference entry point for the narrow historical HURSAT eye proxy."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import numpy as np

from .intelligence import eye_proxy
from cycloneai.pattern_morphology import classify_hursat_morphology, morphology_model_status
from cycloneai.netcdf_io import NETCDF_LOCK


def list_hursat_samples(root: Path, limit: int = 100) -> dict[str, Any]:
    manifest = root / "data/metadata/observations.csv"
    if not manifest.is_file():
        raise FileNotFoundError("Historical HURSAT observations manifest is not installed.")
    rows = []
    with manifest.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if (row.get("split") or "").lower() not in {"train", "validation"} or not row.get("hursat_path"):
                continue
            path = (root / row["hursat_path"]).resolve()
            try:
                path.relative_to(root.resolve())
            except ValueError:
                continue
            if path.is_file():
                rows.append({key: row.get(key, "") for key in ("sample_id", "storm_id", "storm_name", "timestamp", "split")})
                if len(rows) >= max(1, min(limit, 500)):
                    break
    return {"items": rows, "total_returned": len(rows), "scope": "Only manifest-linked train/validation HURSAT crops; test examples excluded."}


def classify_hursat_sample(root: Path, sample_id: str) -> dict[str, Any]:
    """Classify a known train/validation HURSAT sample without opening labels.

    Test-split examples are deliberately unavailable, and generic uploads/NRT
    do not use this route. Only manifest identity, split, source path and basic
    chronology are read; target/proxy columns are excluded.
    """
    manifest = root / "data/metadata/observations.csv"
    if not manifest.is_file():
        raise FileNotFoundError("Historical HURSAT observations manifest is not installed.")
    safe_id = sample_id.strip()
    if not safe_id or len(safe_id) > 128 or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for ch in safe_id):
        raise ValueError("Invalid HURSAT sample identifier.")
    selected: dict[str, str] | None = None
    with manifest.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row.get("sample_id") != safe_id:
                continue
            split = (row.get("split") or "").lower()
            if split == "test":
                raise PermissionError("Held-out test samples are not available for interactive inference.")
            if split not in {"train", "validation"}:
                raise ValueError("Sample does not belong to an approved HURSAT development split.")
            selected = {key: row.get(key, "") for key in ("sample_id", "storm_id", "storm_name", "timestamp", "split", "hursat_path")}
            break
    if selected is None:
        raise KeyError("HURSAT sample not found.")

    source_path = (root / selected["hursat_path"]).resolve()
    try:
        source_path.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("HURSAT manifest path escapes the project data directory.") from exc
    if not source_path.is_file() or source_path.suffix.lower() not in {".nc", ".netcdf"}:
        raise FileNotFoundError("The manifest-linked HURSAT NetCDF crop is unavailable.")

    import xarray as xr
    # FastAPI runs sync endpoints in worker threads. The installed NetCDF/HDF5
    # C stack is not thread-safe, so classification must share the same lock as
    # replay/satellite reads or rapid playback can terminate the whole server.
    with NETCDF_LOCK, xr.open_dataset(source_path, decode_cf=True, mask_and_scale=True) as ds:
        # Exact variable names establish compatibility; no arbitrary field
        # aliases or resizing are accepted for this experimental model.
        if "IRWIN" not in ds.variables or "lat" not in ds.variables or "lon" not in ds.variables:
            raise ValueError("HURSAT crop must contain IRWIN, lat and lon variables.")
        field = np.asarray(ds["IRWIN"].squeeze().values, dtype=np.float32)
        lat = np.asarray(ds["lat"].squeeze().values, dtype=np.float32)
        lon = np.asarray(ds["lon"].squeeze().values, dtype=np.float32)
    if field.shape != (229, 229):
        raise ValueError("HURSAT crop does not match the model's fixed 229×229 input contract.")
    if lat.shape == lon.shape == (229,):
        lat, lon = np.meshgrid(lat, lon, indexing="ij")
    if lat.shape != field.shape or lon.shape != field.shape:
        raise ValueError("HURSAT geolocation does not match its IR field.")
    prediction = eye_proxy(field, lat, lon, trusted_hursat=True)
    morphology = classify_hursat_morphology(field, lat, lon, root / "models/oceaneye_hursat_morphology_logistic_v1.joblib")
    from cycloneai.adt_scene import classify
    adt_scene = classify(root, field, lat, lon)
    return {
        "sample_id": selected["sample_id"], "storm_id": selected["storm_id"],
        "storm_name": selected["storm_name"], "observation_time": selected["timestamp"],
        "development_split": selected["split"], "source": "HURSAT-B1 · IRWIN · manifest-verified archive crop",
        "prediction": prediction,
        "morphology": morphology,
        "adt_scene": adt_scene,
        "scope": "Historical research proxy only; not a physical eye diagnosis or operational cyclone classification.",
        "labels_used_for_inference": False,
    }


def get_morphology_model_status(root: Path | None = None) -> dict[str, Any]:
    """Describe the independently labeled multiclass model availability."""
    labels = (root / "data/metadata/pattern_labels_crowd_consensus.csv") if root else None
    return morphology_model_status(labels_path=labels)


def match_verified_upload(root: Path, path: Path) -> str | None:
    """Recognize an exact development archive file; filename/shape are insufficient."""
    import hashlib
    manifest = root / 'data/metadata/observations.csv'
    if not manifest.is_file():
        return None
    size = path.stat().st_size
    digest = hashlib.sha256(path.read_bytes()).digest()
    with manifest.open(newline='', encoding='utf-8') as stream:
        for row in csv.DictReader(stream):
            if row.get('split') not in {'train', 'validation'} or not row.get('hursat_path'):
                continue
            source = (root / row['hursat_path']).resolve()
            try: source.relative_to(root.resolve())
            except ValueError: continue
            if source.is_file() and source.stat().st_size == size and hashlib.sha256(source.read_bytes()).digest() == digest:
                return row['sample_id']
    return None
