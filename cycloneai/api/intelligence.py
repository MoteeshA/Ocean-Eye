"""Satellite-upload analysis helpers for the Ocean-Eye research workspace.

Uploaded images are never treated as calibrated IR. Numerical NetCDF and
native INSAT products retain units, geolocation and source time where present.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import math

import numpy as np
from cycloneai.netcdf_io import NETCDF_LOCK


def _find(ds: Any, names: tuple[str, ...]) -> str | None:
    for name in names:
        if name in ds.variables:
            return name
    lower = {str(k).lower(): str(k) for k in ds.variables}
    return next((lower[n.lower()] for n in names if n.lower() in lower), None)


def read_netcdf(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, str, str]:
    import xarray as xr
    with NETCDF_LOCK, xr.open_dataset(path, decode_cf=True, mask_and_scale=True) as ds:
        data_name = _find(ds, ("IRWIN", "brightness_temperature", "brightness_temp", "bt", "tir1", "IMG_TIR1"))
        lat_name = _find(ds, ("lat", "latitude", "Latitude"))
        lon_name = _find(ds, ("lon", "longitude", "Longitude"))
        if not data_name or not lat_name or not lon_name:
            raise ValueError("NetCDF needs a brightness-temperature field and latitude/longitude coordinates")
        field = np.asarray(ds[data_name].squeeze().values, dtype=np.float32)
        lat = np.asarray(ds[lat_name].squeeze().values, dtype=np.float32)
        lon = np.asarray(ds[lon_name].squeeze().values, dtype=np.float32)
        if field.ndim != 2:
            raise ValueError("Upload one two-dimensional satellite frame at a time")
        if lat.ndim == lon.ndim == 1 and lat.size == field.shape[0] and lon.size == field.shape[1]:
            lat, lon = np.meshgrid(lat, lon, indexing="ij")
        if lat.shape != field.shape or lon.shape != field.shape:
            raise ValueError("Field and geolocation dimensions do not match")
        units = str(ds[data_name].attrs.get("units", "unknown")).strip()
        if units.lower() not in {"k", "kelvin", "degrees_k", "degree_k"}:
            raise ValueError(f"Brightness-temperature units must be Kelvin; this file reports {units}")
        stamp = str(ds.attrs.get("time_coverage_start") or ds.attrs.get("start_time") or "")
        if not stamp:
            time_name = _find(ds, ("time", "observation_time"))
            if time_name:
                try: stamp = np.datetime_as_string(np.asarray(ds[time_name].values).reshape(-1)[0], unit="s") + "Z"
                except (TypeError, ValueError): pass
        return field, lat, lon, data_name, stamp


def analyze_numeric_frame(field: np.ndarray, lat: np.ndarray, lon: np.ndarray,
                          observation_time: str | None, filename: str, source: str) -> dict[str, Any]:
    from cycloneai.nrt.candidate_detection import detect_frame
    finite = np.isfinite(field) & np.isfinite(lat) & np.isfinite(lon)
    finite &= (field >= 150) & (field <= 350)
    if int(finite.sum()) < 100:
        raise ValueError("Frame has fewer than 100 valid Kelvin/geolocation pixels")
    candidates = detect_frame(field, lat, lon, observation_time, source)
    values = field[finite]
    result: dict[str, Any] = {
        "analysis_id": "", "filename": filename, "source": source,
        "observation_time": observation_time or None, "units": "K",
        "field_shape": list(field.shape), "valid_pixels": int(finite.sum()),
        "brightness_temperature": {"min": float(values.min()), "mean": float(values.mean()),
                                   "median": float(np.median(values)), "p10": float(np.quantile(values, .1))},
        "cloud_organization_screen": {"method": "scc-screen-0.1.0", "candidate_count": len(candidates),
            "candidates": candidates, "status": "EXPERIMENTAL SCREEN — NOT CYCLONE DETECTION"},
        "pattern_model": eye_proxy(field, lat, lon),
        "forecast": {"status": "NO UPLOAD-BASED FORECAST ISSUED",
            "track_model_requirement": "four official positions about six hours apart; see track forecast tool",
            "intensity": "No independently validated upload-based intensity model is available."},
        "impact": {"status": "NOT COMPUTED", "reason": "No validated wind/rain hazard field is available in this upload."},
        "evidence": ["Valid Kelvin pixel fraction and brightness-temperature summary",
                     "Cold-cloud connected components and organization metrics are thresholds, not probabilities"],
        "limits": ["This is a research aid, not operational cyclone detection or warning.",
                   "Cloud-top IR alone cannot establish surface circulation or cyclone intensity.",
                   "The eye result, when available, predicts a narrow ARCHER-derived proxy, not cyclone stage."],
    }
    result["preview"] = {"width": int(field.shape[1]), "height": int(field.shape[0]),
        "lat_min": float(np.nanmin(lat[finite])), "lat_max": float(np.nanmax(lat[finite])),
        "lon_min": float(np.nanmin(lon[finite])), "lon_max": float(np.nanmax(lon[finite]))}
    result["pipeline"] = {
        "detection": {"status": "COLD-CLOUD SCREEN ONLY" if candidates else "NO QUALIFYING COLD-CLOUD COMPONENT",
                      "candidates": candidates, "cyclone_confidence": None,
                      "note": "INSAT cloud-top temperature cannot confirm surface circulation; no cyclone probability is produced."},
        "pattern": result["pattern_model"],
        "intensity": {"status": "NOT SUPPORTED FOR UPLOAD INFERENCE",
                      "reason": "The historical intensity model is tied to its storm-held-out replay features; no separately validated upload model is available."},
        "track": {"status": "AWAITING TRACK INPUT",
                  "requirement": "Four time-ordered track fixes approximately six hours apart; positions must be checked against an official source."},
        "uncertainty": {"status": "NO LIVE CONE",
                        "note": "Retrospective median errors are available after a supported track forecast; they are not a calibrated per-storm probability region."},
        "risk_impact": {"status": "WITHHELD",
                         "reason": "District risk needs a validated wind/rain hazard forecast and administrative exposure data; neither is inferred from satellite texture."},
        "explainability": {"available_evidence": ["brightness-temperature distribution", "valid-pixel count",
            "cold-core and organization metrics", "model version and validation scope"],
            "language_model": "not required; narrative generation is optional and disabled for this workflow"},
    }
    return result


def eye_proxy(field: np.ndarray, lat: np.ndarray, lon: np.ndarray, *, trusted_hursat: bool = False) -> dict[str, Any]:
    """Run the narrow HURSAT proxy only when provenance was verified by caller.

    A 229×229 shape is not evidence of HURSAT provenance. Generic uploads and
    live INSAT imagery must never enter this model based on dimensions alone.
    """
    if not trusted_hursat:
        return {"status": "NOT RUN", "reason": "The ARCHER-proxy model is limited to provenance-verified HURSAT-B1 IRWIN archive crops; this frame's source is not verified HURSAT."}
    if field.shape != (229, 229):
        return {"status": "NOT RUN", "reason": "Needs the model's fixed 229×229 geolocated IR crop."}
    try:
        if lat.ndim == lon.ndim == 1 and lat.size == lon.size == 229:
            lat_grid, lon_grid = np.meshgrid(lat, lon, indexing="ij")
        elif lat.shape == lon.shape == field.shape:
            lat_grid, lon_grid = lat, lon
        else:
            return {"status": "NOT RUN", "reason": "Needs matching 1D axes or 2D geolocation for the fixed crop."}
        import joblib
        root = Path(__file__).resolve().parents[2]
        model_path = root / "models/cycloneai_EXPERIMENTAL_ARCHER_PROXY_stats_ir.joblib"
        if not model_path.is_file():
            return {"status": "MODEL UNAVAILABLE"}
        mask = np.isfinite(field) & (field >= 150) & (field <= 350)
        vals = field[mask]
        if vals.size < .8 * field.size:
            return {"status": "NOT RUN", "reason": "Too many invalid IR pixels for the model's input contract."}
        center_lat, center_lon = float(lat_grid[114, 114]), float(lon_grid[114, 114])
        dy = np.deg2rad(lat_grid.astype(float) - center_lat) * 6371.0088
        dx = np.deg2rad(((lon_grid.astype(float) - center_lon + 180) % 360 - 180)) * 6371.0088 * math.cos(math.radians(center_lat))
        radius = np.hypot(dx, dy)
        grad_y = np.diff(field, axis=0); grad_x = np.diff(field, axis=1)
        grad = np.concatenate([np.abs(grad_y[mask[1:] & mask[:-1]]), np.abs(grad_x[mask[:, 1:] & mask[:, :-1]])])
        row = [float(mask.mean()), float(vals.mean()), float(vals.std()),
               *np.quantile(vals, [.05, .25, .5, .75, .95]).astype(float).tolist(),
               float(grad.mean()) if grad.size else np.nan, float(grad.std()) if grad.size else np.nan]
        for lo, hi in ((0,50),(50,100),(100,200),(200,400),(400,800)):
            ring = mask & (radius >= lo) & (radius < hi)
            row.append(float(field[ring].mean()) if ring.any() else np.nan)
        artifact = joblib.load(model_path)
        model = artifact["model"]
        probability = float(model.predict_proba(np.asarray(row, dtype=float).reshape(1,-1))[0,1])
        threshold = float(artifact.get("threshold", .5))
        return {"status": "RESEARCH PROXY ONLY", "proxy": "ARCHER-derived eye-signal proxy",
                "score": probability, "threshold": threshold,
                "class": "EYE-SIGNAL PROXY" if probability >= threshold else "NO EYE-SIGNAL PROXY",
                "model_id": artifact.get("model_id", "phase5b_stats_ir_archer_proxy"),
                "input_domain": "HURSAT-B1 IRWIN 229×229 geolocated archive crop",
                "validation": "67 frames from 3 storms; balanced accuracy 0.683; uncalibrated and storm-dependent",
                "warning": "Not a physical-eye diagnosis, intensity estimate, storm stage, or warning."}
    except Exception as exc:
        return {"status": "UNAVAILABLE", "reason": str(exc)}


def normalize_time(value: str | None, *, assume_utc: bool = False) -> str:
    """Return an ISO UTC timestamp without silently reinterpreting user input.

    Satellite products commonly encode a timezone-naive datetime even though
    their time coordinate is defined as UTC.  ``assume_utc`` is reserved for
    that embedded product metadata.  Manually supplied form values remain
    strict and must include a timezone.
    """
    if not value:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        if not assume_utc:
            raise ValueError("Observation time must include a timezone")
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
