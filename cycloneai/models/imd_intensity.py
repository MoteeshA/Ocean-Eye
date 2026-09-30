"""New Delhi-compatible track-history intensity model.

Trained and evaluated only on IBTrACS fixes explicitly attributed to RSMC
New Delhi with a 3-minute wind averaging period. This is a research forecast,
not official warning guidance or evidence of prospective skill.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np

MODEL_ID = "cyclora-imd-3min-intensity"
MODEL_VERSION = "ibtracs-newdelhi-3min-hgb-v1"
ARTIFACT = Path("models/imd_intensity/ibtracs-newdelhi-3min-hgb-v1.joblib")
MANIFEST = Path("artifacts/imd_intensity/ibtracs-newdelhi-3min-hgb-v1.json")
HORIZONS = (6, 12, 24)
FEATURE_NAMES = tuple(
    [f"t{step}_{field}" for step in ("minus18h", "minus12h", "minus6h", "anchor")
     for field in ("north_km", "east_km", "wind_kt")]
    + ["anchor_latitude", "anchor_longitude_sin", "anchor_longitude_cos",
       "wind_change_18h_kt", "wind_change_12h_kt", "wind_change_6h_kt",
       "gap_1_hours", "gap_2_hours", "gap_3_hours"]
)


def _features(fixes: list[dict[str, Any]]) -> np.ndarray:
    if len(fixes) < 4:
        raise ValueError("Four official fixes are required for intensity inference")
    ordered = sorted(fixes, key=lambda row: str(row.get("observation_time", "")))[-4:]
    for row in ordered:
        convention = str(row.get("wind_averaging_period") or "")
        if not convention.lower().startswith("3-minute"):
            raise ValueError("Intensity model requires 3-minute sustained wind observations matching its training source")
    times = [datetime.fromisoformat(str(row["observation_time"]).replace("Z", "+00:00")) for row in ordered]
    if any(time.tzinfo is None for time in times):
        raise ValueError("Track timestamps must include timezone information")
    gaps = [(times[i] - times[i - 1]).total_seconds() / 3600 for i in range(1, 4)]
    if any(gap <= 0 or abs(gap - 6) > 1.5 for gap in gaps):
        raise ValueError("Four official fixes spaced at approximately six hours are required")
    track = np.asarray([[float(row["latitude"]), float(row["longitude"]),
                         np.nan if row.get("intensity_wind_kt", row.get("wind_kt")) is None
                         else float(row.get("intensity_wind_kt", row.get("wind_kt")))]
                        for row in ordered], dtype=np.float64)
    if not np.isfinite(track[:, :2]).all() or np.any(np.abs(track[:, 0]) > 60):
        raise ValueError("Track coordinates are outside the model's tropical training domain")
    if not np.isfinite(track[-1, 2]):
        raise ValueError("Latest official fix must include a sustained wind value")
    lat0, lon0 = track[-1, :2]
    values: list[float] = []
    for lat, lon, wind in track:
        values.extend([(lat - lat0) * 111.195,
                       ((lon - lon0 + 180) % 360 - 180) * 111.195 * np.cos(np.radians(lat0)),
                       wind])
    winds = track[:, 2]
    values.extend([lat0, np.sin(np.radians(lon0)), np.cos(np.radians(lon0)),
                   winds[-1] - winds[0] if np.isfinite(winds[0]) else np.nan,
                   winds[-1] - winds[1] if np.isfinite(winds[1]) else np.nan,
                   winds[-1] - winds[2] if np.isfinite(winds[2]) else np.nan,
                   *gaps])
    return np.asarray(values, dtype=np.float64)


def _load(project_root: str | Path) -> tuple[dict[str, Any], dict[str, Any]]:
    root = Path(project_root)
    artifact_path, manifest_path = root / ARTIFACT, root / MANIFEST
    manifest = json.loads(manifest_path.read_text())
    digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    if (manifest.get("model_id") != MODEL_ID or manifest.get("model_version") != MODEL_VERSION
            or manifest.get("artifact_sha256") != digest):
        raise ValueError("New Delhi intensity model version/checksum validation failed")
    return joblib.load(artifact_path), manifest


def forecast(fixes: list[dict[str, Any]], project_root: str | Path) -> dict[str, Any]:
    """Issue +6/+12/+24 research intensity estimates from compatible official fixes."""
    x = _features(fixes)
    ordered = sorted(fixes, key=lambda row: str(row.get("observation_time", "")))[-4:]
    anchor_time = datetime.fromisoformat(str(ordered[-1]["observation_time"]).replace("Z", "+00:00")).astimezone(timezone.utc)
    model, manifest = _load(project_root)
    horizons = []
    for lead in HORIZONS:
        record = model["horizons"][lead]
        prediction = float(model["estimators"][lead].predict(x.reshape(1, -1))[0])
        prediction = max(0.0, prediction)
        validation = record["holdout"]
        horizons.append({
            "horizon_hours": lead,
            "valid_time": (anchor_time + timedelta(hours=lead)).isoformat().replace("+00:00", "Z"),
            "predicted_wind_kt": prediction,
            "predicted_wind_kmh": prediction * 1.852,
            "retrospective_holdout_mae_kt": validation["mae_kt"],
            "persistence_holdout_mae_kt": validation["persistence_mae_kt"],
            "heldout_storm_count": validation["storm_count"],
            "absolute_error_p80_kt": validation["absolute_error_p80_kt"],
            "error_reference_calibrated": False,
        })
    return {
        "model_id": MODEL_ID, "model_version": MODEL_VERSION,
        "source_observation_time": anchor_time.isoformat().replace("+00:00", "Z"),
        "input_fix_count": 4, "input_feature_scope": "four official positions and IMD 3-minute sustained wind midpoint",
        "wind_averaging_period": "3-minute sustained (IMD convention)",
        "horizons": horizons,
        "validation": manifest["validation"],
        "status": "RESEARCH INTENSITY MODEL · RETROSPECTIVE HOLDOUT VALIDATION",
        "operational_guidance": False,
        "limitations": manifest["limitations"],
    }
