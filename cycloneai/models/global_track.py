"""Global best-track machine-learning forecast model (track position only).

The model learns 6/12/24/48/72-hour displacement from historical IBTrACS fixes. It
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
MODEL_VERSION = "ibtracs-track-ensemble-v2"
ARTIFACT = Path("models/global_track/ibtracs-track-ensemble-v2.joblib")
METRICS = Path("artifacts/global_track/ibtracs-track-ensemble-v2-metrics.json")
HORIZONS = (6, 12, 24, 48, 72)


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
    for point in fixes:
        lat, lon = float(point["latitude"]), float(point["longitude"])
        if not np.isfinite([lat, lon]).all() or not (-60 <= lat <= 60 and -180 <= lon <= 360):
            raise ValueError("Every track fix must have finite tropical coordinates")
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
    """Run the trained five-lead ensemble through the shared serving contract."""
    from .track_ensemble import forecast as ensemble_forecast
    return ensemble_forecast(fixes, project_root, issued_at)
