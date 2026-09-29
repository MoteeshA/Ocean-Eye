"""Global best-track machine-learning forecast model (track position only).

The model learns 6/12/24-hour displacement from historical IBTrACS fixes. It
does not estimate cyclone genesis, intensity, landfall risk, or warnings.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np

MODEL_ID = "cyclora-global-track-ml"
MODEL_VERSION = "ibtracs-global-track-v1"
ARTIFACT = Path("models/global_track/ibtracs-global-track-v1.joblib")
METRICS = Path("artifacts/global_track/ibtracs-global-track-v1-metrics.json")
HORIZONS = (6, 12, 24)


def _great_circle_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians((lon2 - lon1 + 180) % 360 - 180)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))


def _features(fixes: list[dict[str, Any]]) -> np.ndarray:
    """Build causal features from four six-hourly official/best-track fixes."""
    if len(fixes) < 4:
        raise ValueError("At least four time-ordered track fixes are required")
    fixes = sorted(fixes[-4:], key=lambda x: x["observation_time"])
    times = [datetime.fromisoformat(str(x["observation_time"]).replace("Z", "+00:00")) for x in fixes]
    if any(t.tzinfo is None for t in times):
        raise ValueError("Track timestamps must include timezone information")
    gaps = [(times[i] - times[i - 1]).total_seconds() / 3600 for i in range(1, 4)]
    if any(g <= 0 or abs(g - 6) > 1.5 for g in gaps):
        raise ValueError("Four fixes spaced at approximately six hours are required")
    anchor = fixes[-1]
    lat0, lon0 = float(anchor["latitude"]), float(anchor["longitude"])
    if not (-60 <= lat0 <= 60 and -180 <= lon0 <= 360):
        raise ValueError("Track coordinates are outside the supported tropical domain")
    displacements = []
    for point in fixes[:-1]:
        lat, lon = float(point["latitude"]), float(point["longitude"])
        dlat = lat - lat0
        dlon = (lon - lon0 + 180) % 360 - 180
        displacements.extend([dlon * math.cos(math.radians((lat + lat0) / 2)) * 111.195,
                              dlat * 111.195])
    winds = [float(x["wind_kt"]) if x.get("wind_kt") is not None else np.nan for x in fixes]
    pressure = [float(x["pressure_hpa"]) if x.get("pressure_hpa") is not None else np.nan for x in fixes]
    def delta(values: list[float]) -> float:
        return values[-1] - values[0] if np.isfinite(values[-1]) and np.isfinite(values[0]) else np.nan
    return np.asarray([lat0, math.sin(math.radians(lon0)), math.cos(math.radians(lon0)),
                       *displacements, *gaps,
                       (winds[-1] if np.isfinite(winds[-1]) else np.nan), delta(winds),
                       (pressure[-1] if np.isfinite(pressure[-1]) else np.nan), delta(pressure)], dtype=np.float32)


def _model_path(project_root: str | Path) -> Path:
    return Path(project_root) / ARTIFACT


def _constant_velocity_track(fixes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Project the most recent observed motion as a transparent comparator."""
    if len(fixes) < 2:
        return []
    previous, anchor = fixes[-2], fixes[-1]
    t0 = datetime.fromisoformat(str(previous["observation_time"]).replace("Z", "+00:00"))
    t1 = datetime.fromisoformat(str(anchor["observation_time"]).replace("Z", "+00:00"))
    gap = (t1 - t0).total_seconds() / 3600
    if gap <= 0:
        return []
    lat0, lon0 = float(anchor["latitude"]), float(anchor["longitude"])
    lat1, lon1 = float(previous["latitude"]), float(previous["longitude"])
    dlon = (lon0 - lon1 + 180) % 360 - 180
    east_km = dlon * math.cos(math.radians((lat0 + lat1) / 2)) * 111.195
    north_km = (lat0 - lat1) * 111.195
    result = []
    anchor_time = t1.astimezone(timezone.utc)
    for lead in HORIZONS:
        lat = max(-89.5, min(89.5, lat0 + north_km * lead / gap / 111.195))
        lon = ((lon0 + east_km * lead / gap / (111.195 * max(0.15, math.cos(math.radians(lat0)))) + 180) % 360) - 180
        result.append({"horizon_hours": lead,
                       "valid_time": (anchor_time + timedelta(hours=lead)).isoformat().replace("+00:00", "Z"),
                       "predicted_latitude": lat, "predicted_longitude": lon})
    return result


def forecast(fixes: list[dict[str, Any]], project_root: str | Path,
             issued_at: datetime | None = None) -> dict[str, Any]:
    """Return a versioned AI position track anchored to the latest supplied fix."""
    if not fixes:
        raise ValueError("No official track fixes supplied")
    ordered = sorted(fixes, key=lambda x: x["observation_time"])
    x = _features(ordered).reshape(1, -1)
    path = _model_path(project_root)
    manifest_path = Path(project_root) / METRICS
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("model_id") != MODEL_ID or manifest.get("model_version") != MODEL_VERSION:
        raise ValueError("Global track model manifest/version mismatch")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != manifest.get("artifact_sha256"):
        raise ValueError("Global track model artifact checksum mismatch")
    model = joblib.load(path)
    anchor = ordered[-1]
    anchor_time = datetime.fromisoformat(str(anchor["observation_time"]).replace("Z", "+00:00")).astimezone(timezone.utc)
    issued_at = (issued_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    predictions = model.predict(x)[0].reshape(len(HORIZONS), 2)
    horizons = []
    for lead, (east_km, north_km) in zip(HORIZONS, predictions):
        lat0, lon0 = float(anchor["latitude"]), float(anchor["longitude"])
        lat = max(-89.5, min(89.5, lat0 + float(north_km) / 111.195))
        lon = ((lon0 + float(east_km) / (111.195 * max(0.15, math.cos(math.radians(lat0)))) + 180) % 360) - 180
        historical_reference = manifest.get("holdout_metrics", {}).get(str(lead), {}).get("model", {})
        radius_quantiles = historical_reference.get("error_radius_quantiles_km", {})
        horizons.append({"horizon_hours": lead, "valid_time": (anchor_time + timedelta(hours=lead)).isoformat().replace("+00:00", "Z"),
                         "predicted_latitude": lat, "predicted_longitude": lon,
                         "retrospective_median_error_km": historical_reference.get("median_error_km"),
                         "uncertainty": {"method": "fixed storm-held-out empirical radial error quantiles",
                             "p50_radius_km": radius_quantiles.get("50"),
                             "p67_radius_km": radius_quantiles.get("67"),
                             "p80_radius_km": radius_quantiles.get("80"),
                             "p90_radius_km": radius_quantiles.get("90"),
                             "reference_sample_count": historical_reference.get("quantile_sample_count"),
                             "calibrated_probability": False,
                             "note": "P80 means 80% of errors in the fixed historical holdout fell within this radius; it is not a calibrated probability for this storm."},
                         "uncertainty_note": "Historical pooled radial error references; not per-storm calibrated probabilities."})
    comparison = []
    for lead in HORIZONS:
        item = manifest.get("heldout_metrics_by_storm", {}).get(str(lead), {})
        model_score = item.get("model", {})
        cv_score = item.get("constant_velocity", {})
        comparison.append({"horizon_hours": lead,
                          "retrospective_mean_error_km": model_score.get("mean_of_storm_mean_error_km"),
                          "constant_velocity_retrospective_mean_error_km": cv_score.get("mean_of_storm_mean_error_km"),
                          "heldout_storm_count": model_score.get("storm_count"),
                          "status": "RETROSPECTIVE HOLDOUT · NOT LIVE SKILL"})
    return {"forecast_id": f"{MODEL_ID}:{MODEL_VERSION}:{anchor_time.isoformat()}", "model_id": MODEL_ID,
            "model_version": MODEL_VERSION, "source_observation_time": anchor_time.isoformat().replace("+00:00", "Z"),
            "issue_time": issued_at.isoformat().replace("+00:00", "Z"), "horizons": horizons,
            "constant_velocity_horizons": _constant_velocity_track(ordered),
            "model_comparison": comparison,
            "status": "AI TRACK FORECAST · EVALUATION REQUIRED", "input_fix_count": len(ordered),
            "training_source": "NOAA/NCEI IBTrACS v04r01 global best tracks", "artifact_sha256": digest,
            "operational_guidance": False}
