"""Append-only prospective shadow forecast lab.

Operational NRT guidance stays owned by IMD/RSMC. This module only accepts
fresh, validated official fixes and the frozen track-position research model.
It never accepts candidate-screen output or historical replay data.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
from cycloneai.models.global_track import (
    ARTIFACT as GLOBAL_TRACK_ARTIFACT,
    METRICS as GLOBAL_TRACK_METRICS,
    MODEL_ID as GLOBAL_TRACK_MODEL_ID,
    MODEL_VERSION as GLOBAL_TRACK_MODEL_VERSION,
    forecast as global_track_forecast,
)

MODEL_FILE = Path("models/shadow/cyclora-position-ridge-v1-research.json")
MODEL_ID = "cyclora-position-ridge-track-only"
MODEL_VERSION = "cyclora-position-ridge-v1-research"
SCHEMA_VERSION = "official-track-four-fixes-six-hour-v1"
OFFICIAL_PROVIDER = "India Meteorological Department / RSMC New Delhi"
HORIZONS = (6, 12, 24)
FIX_INTERVAL_HOURS = 6
FIX_TOLERANCE_MINUTES = 30
VERIFICATION_TOLERANCE_MINUTES = 30
MAX_LATEST_FIX_AGE_MINUTES = 30
UNVERIFIED_GRACE_HOURS = 24
GLOBAL_TRACK_SCHEMA_VERSION = "global-track-ibtracs-v1-four-official-fixes"
INTENSITY_MODEL_ID = "cyclora-imd-3min-intensity"
INTENSITY_MODEL_VERSION = "ibtracs-newdelhi-3min-hgb-v1"


def _dt(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        result = value
    else:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return result.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _canonical_hash(value: Any) -> str:
    blob = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(blob).hexdigest()


def _connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def initialize(db_path: str | Path, project_root: str | Path) -> None:
    with _connect(db_path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS model_registry (
          model_id TEXT NOT NULL, model_version TEXT NOT NULL, manifest_json TEXT NOT NULL,
          registered_at TEXT NOT NULL, PRIMARY KEY(model_id, model_version));
        CREATE TABLE IF NOT EXISTS forecasts (
          forecast_id TEXT PRIMARY KEY, provider_id TEXT NOT NULL, system_id TEXT NOT NULL,
          source_observation_time TEXT NOT NULL, issue_time TEXT NOT NULL,
          model_id TEXT NOT NULL, model_version TEXT NOT NULL, feature_schema_version TEXT NOT NULL,
          input_snapshot_hash TEXT NOT NULL, input_snapshot_json TEXT NOT NULL,
          created_at TEXT NOT NULL, overall_status TEXT NOT NULL,
          UNIQUE(provider_id, system_id, source_observation_time, model_version));
        CREATE TABLE IF NOT EXISTS forecast_horizons (
          forecast_id TEXT NOT NULL REFERENCES forecasts(forecast_id), horizon_hours INTEGER NOT NULL,
          valid_time TEXT NOT NULL, predicted_latitude REAL NOT NULL, predicted_longitude REAL NOT NULL,
          predicted_wind_kt REAL, wind_status TEXT NOT NULL, verification_status TEXT NOT NULL DEFAULT 'PENDING',
          PRIMARY KEY(forecast_id, horizon_hours));
        CREATE TABLE IF NOT EXISTS input_provenance (
          forecast_id TEXT NOT NULL REFERENCES forecasts(forecast_id), ordinal INTEGER NOT NULL,
          source_id TEXT NOT NULL, data_valid_time TEXT NOT NULL, retrieved_at TEXT NOT NULL,
          checksum TEXT NOT NULL, units TEXT NOT NULL, PRIMARY KEY(forecast_id, ordinal));
        CREATE TABLE IF NOT EXISTS baseline_outputs (
          forecast_id TEXT NOT NULL, horizon_hours INTEGER NOT NULL, baseline_id TEXT NOT NULL,
          latitude REAL NOT NULL, longitude REAL NOT NULL,
          PRIMARY KEY(forecast_id, horizon_hours, baseline_id),
          FOREIGN KEY(forecast_id, horizon_hours) REFERENCES forecast_horizons(forecast_id, horizon_hours));
        CREATE TABLE IF NOT EXISTS verifications (
          forecast_id TEXT NOT NULL, horizon_hours INTEGER NOT NULL, status TEXT NOT NULL,
          observation_time TEXT, retrieved_at TEXT, provider TEXT, source_url TEXT,
          observed_latitude REAL, observed_longitude REAL, track_error_km REAL,
          constant_velocity_error_km REAL, persistence_error_km REAL,
          wind_error_kt REAL, wind_status TEXT NOT NULL,
          PRIMARY KEY(forecast_id, horizon_hours),
          FOREIGN KEY(forecast_id, horizon_hours) REFERENCES forecast_horizons(forecast_id, horizon_hours));
        CREATE INDEX IF NOT EXISTS idx_horizons_status ON forecast_horizons(verification_status, valid_time);
        CREATE INDEX IF NOT EXISTS idx_forecasts_version ON forecasts(model_id, model_version);
        CREATE TRIGGER IF NOT EXISTS immutable_forecast_fields BEFORE UPDATE ON forecasts
        WHEN NEW.forecast_id!=OLD.forecast_id OR NEW.provider_id!=OLD.provider_id OR NEW.system_id!=OLD.system_id OR
             NEW.source_observation_time!=OLD.source_observation_time OR NEW.issue_time!=OLD.issue_time OR
             NEW.model_id!=OLD.model_id OR NEW.model_version!=OLD.model_version OR
             NEW.feature_schema_version!=OLD.feature_schema_version OR NEW.input_snapshot_hash!=OLD.input_snapshot_hash OR
             NEW.input_snapshot_json!=OLD.input_snapshot_json OR NEW.created_at!=OLD.created_at
        BEGIN SELECT RAISE(ABORT,'issued forecast records are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_delete_forecast BEFORE DELETE ON forecasts
        BEGIN SELECT RAISE(ABORT,'issued forecast records are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_forecast_values BEFORE UPDATE ON forecast_horizons
        WHEN NEW.forecast_id!=OLD.forecast_id OR NEW.horizon_hours!=OLD.horizon_hours OR NEW.valid_time!=OLD.valid_time OR
             NEW.predicted_latitude!=OLD.predicted_latitude OR NEW.predicted_longitude!=OLD.predicted_longitude OR
             NEW.predicted_wind_kt IS NOT OLD.predicted_wind_kt OR NEW.wind_status!=OLD.wind_status
        BEGIN SELECT RAISE(ABORT,'issued forecast values are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_delete_horizon BEFORE DELETE ON forecast_horizons
        BEGIN SELECT RAISE(ABORT,'issued forecast horizons are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_provenance BEFORE UPDATE ON input_provenance
        BEGIN SELECT RAISE(ABORT,'input provenance is immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_delete_provenance BEFORE DELETE ON input_provenance
        BEGIN SELECT RAISE(ABORT,'input provenance is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_baselines BEFORE UPDATE ON baseline_outputs
        BEGIN SELECT RAISE(ABORT,'baseline outputs are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_delete_baselines BEFORE DELETE ON baseline_outputs
        BEGIN SELECT RAISE(ABORT,'baseline outputs are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS immutable_verifications BEFORE UPDATE ON verifications
        BEGIN SELECT RAISE(ABORT,'verification records are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS no_delete_verifications BEFORE DELETE ON verifications
        BEGIN SELECT RAISE(ABORT,'verification records are append-only'); END;
        """)
        artifact_path = Path(project_root) / MODEL_FILE
        if artifact_path.exists():
            artifact = json.loads(artifact_path.read_text())
            manifest = {k: artifact[k] for k in (
                "model_id", "model_version", "methodology_version", "feature_schema_version",
                "feature_definition", "training_partition", "training_storms", "training_sequence_count",
                "training_date_utc", "preprocessing", "alpha", "horizons_hours", "wind_output_supported",
                "readiness_state", "readiness_note", "artifact_sha256")}
            manifest["historical_loso_summary"] = _historical_summary(project_root)
            db.execute("INSERT OR IGNORE INTO model_registry VALUES(?,?,?,?)",
                       (MODEL_ID, MODEL_VERSION, json.dumps(manifest, sort_keys=True), _iso(datetime.now(timezone.utc))))
        global_artifact_path = Path(project_root) / GLOBAL_TRACK_ARTIFACT
        global_metrics_path = Path(project_root) / GLOBAL_TRACK_METRICS
        if global_artifact_path.exists() and global_metrics_path.exists():
            metrics = json.loads(global_metrics_path.read_text())
            manifest = {
                "model_id": GLOBAL_TRACK_MODEL_ID,
                "model_version": GLOBAL_TRACK_MODEL_VERSION,
                "training_source": metrics.get("training_source"),
                "training_method": metrics.get("training_method"),
                "training_storm_count": metrics.get("training_storm_count"),
                "training_sequence_count": metrics.get("training_sequence_count"),
                "heldout_storm_count": metrics.get("heldout_storm_count"),
                "heldout_sequence_count": metrics.get("heldout_sequence_count"),
                "horizons_hours": metrics.get("horizons_hours"),
                "feature_schema_version": GLOBAL_TRACK_SCHEMA_VERSION,
                "artifact_sha256": metrics.get("artifact_sha256"),
                "historical_holdout_metrics": metrics.get("evaluation", metrics.get("heldout_metrics_by_storm", {})),
                "readiness_state": "SHADOW_VALIDATION",
                "readiness_note": "Prospective global-track research issuance; not operational guidance.",
            }
            db.execute("INSERT OR IGNORE INTO model_registry VALUES(?,?,?,?)",
                       (GLOBAL_TRACK_MODEL_ID, GLOBAL_TRACK_MODEL_VERSION, json.dumps(manifest, sort_keys=True), _iso(datetime.now(timezone.utc))))
        from cycloneai.models.imd_intensity import ARTIFACT as INTENSITY_ARTIFACT, MANIFEST as INTENSITY_MANIFEST
        intensity_artifact_path = Path(project_root) / INTENSITY_ARTIFACT
        intensity_manifest_path = Path(project_root) / INTENSITY_MANIFEST
        if intensity_artifact_path.exists() and intensity_manifest_path.exists():
            intensity_metrics = json.loads(intensity_manifest_path.read_text())
            db.execute("INSERT OR IGNORE INTO model_registry VALUES(?,?,?,?)",
                (INTENSITY_MODEL_ID, INTENSITY_MODEL_VERSION,
                 json.dumps({"model_id": INTENSITY_MODEL_ID, "model_version": INTENSITY_MODEL_VERSION,
                     "training_source": intensity_metrics.get("training_source"),
                     "training_method": intensity_metrics.get("training_method"),
                     "training_storm_count": intensity_metrics.get("training_storm_count"),
                     "training_sequence_count": intensity_metrics.get("training_sequence_count"),
                     "heldout_storm_count": intensity_metrics.get("heldout_storm_count"),
                     "heldout_sequence_count": intensity_metrics.get("heldout_sequence_count"),
                     "horizons_hours": [6, 12, 24], "artifact_sha256": intensity_metrics.get("artifact_sha256"),
                     "historical_holdout_metrics": intensity_metrics.get("validation"),
                     "temporal_validation": intensity_metrics.get("temporal_validation"),
                     "readiness_state": "PROSPECTIVE_SHADOW_VALIDATION",
                     "readiness_note": "Trained NRT-compatible research estimate; prospective skill not established."}, sort_keys=True),
                 _iso(datetime.now(timezone.utc))))


def _historical_summary(project_root: str | Path) -> dict[str, Any]:
    path = Path(project_root) / "artifacts/evaluation/storm_loso/aggregate.csv"
    if not path.exists():
        return {"status": "NOT_RUN"}
    import pandas as pd
    df = pd.read_csv(path)
    subset = df[(df.model == "ridge_position_history_only") & (df.metric == "track_mean_km")]
    return {"status": "EXPLORATORY_NOT_BLINDED_FINAL_TEST", "storm_count": 15,
            "by_horizon": [{"horizon_hours": int(r.horizon_hours), "storm_n": int(r.storm_n),
                "mean_track_error_km": float(r.mean), "median_storm_error_km": float(r.median),
                "storm_sd_km": float(r.storm_sd)} for r in subset.itertuples()]}


def _registered_model(db: sqlite3.Connection, project_root: str | Path) -> dict[str, Any]:
    row = db.execute("SELECT manifest_json FROM model_registry WHERE model_id=? AND model_version=?",
                     (MODEL_ID, MODEL_VERSION)).fetchone()
    if not row:
        raise RuntimeError("No fixed shadow model is registered")
    return json.loads(row[0])


def _load_artifact(project_root: str | Path) -> dict[str, Any]:
    path = Path(project_root) / MODEL_FILE
    artifact = json.loads(path.read_text())
    check = dict(artifact); digest = check.pop("artifact_sha256", None)
    if digest != _canonical_hash(check):
        raise ValueError("Frozen model artifact checksum mismatch")
    if artifact.get("model_version") != MODEL_VERSION or artifact.get("feature_schema_version") != SCHEMA_VERSION:
        raise ValueError("Model/version/schema is not eligible for shadow issuance")
    return artifact


def _official_fixes(feed: dict[str, Any], storm: dict[str, Any]) -> list[dict[str, Any]]:
    # Preserve well-formed historical fixes for an eligibility explanation,
    # even when the latest one is aged. assess_eligibility separately blocks
    # issuance unless the feed and anchor fix are current and fresh.
    if feed.get("status") != "AVAILABLE":
        return []
    if storm.get("provider") not in (None, OFFICIAL_PROVIDER) and storm.get("source") not in (None, OFFICIAL_PROVIDER):
        return []
    rows = list(storm.get("recent_official_fixes") or []) + [storm]
    retrieved = feed.get("retrieved_at")
    result = []
    for row in rows:
        if row.get("latitude") is None or row.get("longitude") is None or not row.get("observation_time"):
            continue
        max_wind = row.get("max_wind") or {}
        unit = str(max_wind.get("unit") or "").lower()
        minimum, maximum = max_wind.get("minimum"), max_wind.get("maximum")
        def to_kt(value):
            if value is None: return None
            if unit in ("kt", "knot", "knots"): return float(value)
            if unit in ("km/h", "kmh", "kph"): return float(value) / 1.852
            if unit in ("mph", "mi/h"): return float(value) / 1.15078
            return None
        wind_midpoint = None if minimum is None or maximum is None else (to_kt(minimum) + to_kt(maximum)) / 2 if to_kt(minimum) is not None and to_kt(maximum) is not None else None
        result.append({"observation_time": row["observation_time"], "latitude": float(row["latitude"]),
            "longitude": float(row["longitude"]), "provider": OFFICIAL_PROVIDER,
            "source_url": row.get("source_url") or feed.get("source_url"), "retrieved_at": row.get("retrieved_at") or retrieved,
            "wind_kt": wind_midpoint, "wind_averaging_period": max_wind.get("averaging_period"),
            "pressure_hpa": row.get("pressure_hpa"), "validated": True,
            "system_id": storm.get("system_id") or storm.get("id") or storm.get("provider_id") or storm.get("name") or storm.get("classification")})
    return sorted(result, key=lambda x: x["observation_time"])


def assess_eligibility(feed: dict[str, Any], storm: dict[str, Any] | None,
                       now: datetime | None = None) -> dict[str, Any]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    reasons: list[str] = []
    if not storm:
        last_known=feed.get("last_known_storms") or []
        if feed.get("status")!="AVAILABLE":
            state=str(feed.get("status") or "UNKNOWN")
            if last_known:
                latest=max(last_known,key=lambda x:x.get("observation_time", ""))
                try: age=now-_dt(latest["observation_time"]); age_text=f" Latest validated fix is {int(age.total_seconds()//3600)} hours old."
                except (ValueError,KeyError,TypeError): age_text=""
            else: age_text=""
            reasons.append(f"Official IMD/RSMC feed is {state}; stale/unavailable feed data cannot issue a shadow forecast.{age_text}")
        else:
            reasons.append("The available official IMD/RSMC feed contains no validated current system.")
        return {"eligible": False, "reasons": reasons, "required_fixes": 4, "available_fixes": 0}
    if feed.get("status") != "AVAILABLE" or storm.get("status") != "CURRENT":
        reasons.append(f"Official IMD/RSMC latest fix is {storm.get('status', 'unavailable')}; a CURRENT fix is required to issue.")
    fixes = _official_fixes(feed, storm)
    if len(fixes) < 4:
        reasons.append(f"Waiting for sufficient official observation history: {len(fixes)}/4 validated fixes.")
    if fixes:
        parsed = [_dt(x["observation_time"]) for x in fixes]
        if any(t > now for t in parsed):
            reasons.append("A future-valid observation is present; causal issuance is blocked.")
        if any(not x.get("validated") or x.get("provider") != OFFICIAL_PROVIDER for x in fixes):
            reasons.append("Only validated official IMD/RSMC observations are eligible.")
        if any(_dt(x["retrieved_at"]) > now for x in fixes if x.get("retrieved_at")):
            reasons.append("An input was retrieved after issue time; causal issuance is blocked.")
        if now - parsed[-1] > timedelta(minutes=MAX_LATEST_FIX_AGE_MINUTES):
            reasons.append("Latest official fix is older than the 30-minute input freshness limit.")
        if len(fixes) >= 4:
            for earlier, later in zip(parsed[-4:-1], parsed[-3:]):
                delta = abs((later-earlier).total_seconds()/60 - FIX_INTERVAL_HOURS*60)
                if delta > FIX_TOLERANCE_MINUTES:
                    reasons.append("Required four-fix history is not aligned to the model's 6-hour input cadence.")
                    break
    return {"eligible": not reasons, "reasons": reasons, "required_fixes": 4, "available_fixes": len(fixes),
            "feature_schema_version": SCHEMA_VERSION, "model_version": MODEL_VERSION,
            "required_inputs": "four validated IMD/RSMC positions at -18h, -12h, -6h, and now; exact official feed retrieval provenance"}


def _position_features(fixes: list[dict[str, Any]]) -> np.ndarray:
    fixes = fixes[-4:]
    anchor_lat, anchor_lon = fixes[-1]["latitude"], fixes[-1]["longitude"]
    result = []
    for fix in fixes:
        dlon = (fix["longitude"]-anchor_lon+180) % 360-180
        result.extend([(fix["latitude"]-anchor_lat)*111.195,
                       dlon*111.195*math.cos(math.radians(anchor_lat))])
    return np.asarray(result, dtype=float)


def _apply_model(artifact: dict[str, Any], x: np.ndarray, lead: int) -> tuple[float, float]:
    scaler = artifact["input_scaler"]
    x = (np.where(np.isfinite(x), x, scaler["median"]) - np.asarray(scaler["mean"])) / np.asarray(scaler["scale"])
    pred = artifact["targets"][str(lead)]
    north = pred["north_km"]["mean"] + float(x @ np.asarray(pred["north_km"]["coef"]))
    east = pred["east_km"]["mean"] + float(x @ np.asarray(pred["east_km"]["coef"]))
    lat, lon = _forecast_latlon(float(artifact["_anchor_lat"]), float(artifact["_anchor_lon"]), north, east)
    return lat, lon


def _forecast_latlon(lat: float, lon: float, north_km: float, east_km: float) -> tuple[float, float]:
    radius = 6371.0088
    outlat = math.degrees(math.radians(lat)+north_km/radius)
    outlon = (lon + math.degrees(east_km/(radius*max(math.cos(math.radians(lat)), 1e-6)))+180) % 360-180
    return outlat, outlon


def _great_circle_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2-p1; dl = math.radians((lon2-lon1+180)%360-180)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*6371.0088*math.atan2(math.sqrt(a), math.sqrt(max(0,1-a)))


def _baseline_positions(fixes: list[dict[str, Any]], lead: int) -> dict[str, tuple[float, float]]:
    positions = _position_features(fixes).reshape(4, 2)
    times = np.asarray([-18.0, -12.0, -6.0, 0.0])
    north_speed, east_speed = np.polyfit(times, positions[:, 0], 1)[0], np.polyfit(times, positions[:, 1], 1)[0]
    anchor = fixes[-1]
    return {"constant_velocity": _forecast_latlon(anchor["latitude"], anchor["longitude"], north_speed*lead, east_speed*lead),
            "position_persistence": (anchor["latitude"], anchor["longitude"])}


def issue_shadow_forecast(db_path: str | Path, project_root: str | Path, feed: dict[str, Any],
                          storm: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    fixes = _official_fixes(feed, storm)
    gate = assess_eligibility(feed, storm, now)
    if not gate["eligible"]:
        return {"issued": False, "status": "UNAVAILABLE", "eligibility": gate}
    issue_time = now
    fixes = fixes[-4:]
    for fix in fixes:
        if _dt(fix["observation_time"]) > issue_time or _dt(fix["retrieved_at"]) > issue_time:
            return {"issued": False, "status": "UNAVAILABLE", "eligibility": {**gate, "eligible": False,
                "reasons": ["Issue-time causality check failed: an input is future-valid or not yet retrieved."]}}
    artifact = _load_artifact(project_root)
    feature = _position_features(fixes)
    snapshot = {"provider": OFFICIAL_PROVIDER, "system_id": fixes[-1]["system_id"],
        "issue_time": _iso(issue_time), "observations": [{k:f[k] for k in (
            "observation_time","latitude","longitude","provider","source_url","retrieved_at","validated","system_id")} for f in fixes],
        "feature_schema_version": SCHEMA_VERSION, "derived_position_features_km": feature.tolist(),
        "model_id": MODEL_ID, "model_version": MODEL_VERSION,
        "gfs_used": False, "satellite_used": False, "sst_used": False,
        "display_context":{"official_rsmc_forecast":[{"valid_time":p["valid_time"],"latitude":p["latitude"],
            "longitude":p["longitude"],"classification":p.get("classification"),"source_url":p.get("source_url")}
            for p in storm.get("official_forecast",[]) if p.get("valid_time") and p.get("latitude") is not None and p.get("longitude") is not None]}}
    snapshot_hash = _canonical_hash(snapshot)
    source_time = fixes[-1]["observation_time"]
    system_id = str(fixes[-1]["system_id"])
    forecast_id = _canonical_hash([OFFICIAL_PROVIDER,system_id,source_time,MODEL_VERSION])[:32]
    initialize(db_path, project_root)
    with _connect(db_path) as db:
        manifest = _registered_model(db, project_root)
        if manifest["readiness_state"] != "SHADOW_VALIDATION":
            return {"issued": False,"status":"UNAVAILABLE","eligibility":{**gate,"eligible":False,
                "reasons":["Fixed model is not registered for shadow validation."]}}
        existed = db.execute("SELECT forecast_id FROM forecasts WHERE provider_id=? AND system_id=? AND source_observation_time=? AND model_version=?",
            (OFFICIAL_PROVIDER,system_id,source_time,MODEL_VERSION)).fetchone()
        if existed:
            return {"issued": False,"status":"ALREADY_ISSUED","forecast_id":existed[0],"eligibility":gate}
        inserted=db.execute("INSERT OR IGNORE INTO forecasts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (forecast_id,OFFICIAL_PROVIDER,system_id,source_time,_iso(issue_time),MODEL_ID,MODEL_VERSION,SCHEMA_VERSION,
             snapshot_hash,json.dumps(snapshot,sort_keys=True),_iso(datetime.now(timezone.utc)),"PENDING"))
        if inserted.rowcount == 0:
            prior=db.execute("SELECT forecast_id FROM forecasts WHERE provider_id=? AND system_id=? AND source_observation_time=? AND model_version=?",
                (OFFICIAL_PROVIDER,system_id,source_time,MODEL_VERSION)).fetchone()
            return {"issued":False,"status":"ALREADY_ISSUED","forecast_id":prior[0] if prior else forecast_id,"eligibility":gate}
        for index, fix in enumerate(fixes):
            db.execute("INSERT INTO input_provenance VALUES(?,?,?,?,?,?,?)",
                (forecast_id,index,OFFICIAL_PROVIDER,fix["observation_time"],fix["retrieved_at"],
                 _canonical_hash(fix),"latitude/longitude degrees"))
        for lead in HORIZONS:
            model_artifact = dict(artifact); model_artifact["_anchor_lat"]=fixes[-1]["latitude"]; model_artifact["_anchor_lon"]=fixes[-1]["longitude"]
            lat,lon=_apply_model(model_artifact,feature,lead)
            valid_time=_iso(issue_time+timedelta(hours=lead))
            db.execute("INSERT INTO forecast_horizons VALUES(?,?,?,?,?,?,?,?)",
                (forecast_id,lead,valid_time,lat,lon,None,"UNAVAILABLE · no compatible wind target", "PENDING"))
            for name,(blat,blon) in _baseline_positions(fixes,lead).items():
                db.execute("INSERT INTO baseline_outputs VALUES(?,?,?,?,?)",(forecast_id,lead,name,blat,blon))
    return {"issued":True,"status":"PENDING","forecast_id":forecast_id,"forecast_count":3,"eligibility":gate}


def issue_global_track_forecast(db_path: str | Path, project_root: str | Path,
                                feed: dict[str, Any], storm: dict[str, Any],
                                now: datetime | None = None) -> dict[str, Any]:
    """Issue and persist a gated global-track model run for later verification."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    fixes = _official_fixes(feed, storm)[-4:]
    gate = assess_eligibility(feed, storm, now)
    if not gate["eligible"]:
        return {"issued": False, "status": "UNAVAILABLE", "eligibility": gate}
    for fix in fixes:
        if _dt(fix["observation_time"]) > now or _dt(fix["retrieved_at"]) > now:
            return {"issued": False, "status": "UNAVAILABLE", "eligibility": {**gate, "eligible": False,
                "reasons": ["Issue-time causality check failed: an input is future-valid or not yet retrieved."]}}

    raw_fixes = list(storm.get("recent_official_fixes") or []) + [storm]
    by_time = {str(row.get("observation_time")): row for row in raw_fixes}
    normalized = []
    for fix in fixes:
        source = by_time.get(str(fix["observation_time"]), {})
        max_wind = source.get("max_wind") or {}
        unit = str(max_wind.get("unit") or "").lower()
        value = max_wind.get("maximum")
        wind = (float(value) if unit in ("kt", "knot", "knots") else
                float(value) / 1.852 if unit in ("km/h", "kmh", "kph") else
                float(value) / 1.15078 if unit in ("mph", "mi/h") else None) if value is not None else None
        minimum = max_wind.get("minimum")
        if minimum is None:
            intensity_wind = wind
        else:
            minimum_kt = (float(minimum) if unit in ("kt", "knot", "knots") else
                          float(minimum) / 1.852 if unit in ("km/h", "kmh", "kph") else
                          float(minimum) / 1.15078 if unit in ("mph", "mi/h") else None)
            intensity_wind = (None if wind is None or minimum_kt is None
                              else (wind + minimum_kt) / 2)
        normalized.append({"observation_time": fix["observation_time"], "latitude": fix["latitude"],
                           "longitude": fix["longitude"], "wind_kt": wind,
                           "intensity_wind_kt": intensity_wind,
                           "wind_averaging_period": max_wind.get("averaging_period"),
                           "pressure_hpa": source.get("pressure_hpa")})
    try:
        prediction = global_track_forecast(normalized, project_root, issued_at=now)
    except (ValueError, OSError, KeyError) as exc:
        return {"issued": False, "status": "MODEL_UNAVAILABLE", "reason": str(exc), "eligibility": gate}

    try:
        from cycloneai.models.imd_intensity import forecast as imd_intensity_forecast, MANIFEST as INTENSITY_MANIFEST
        intensity = imd_intensity_forecast(normalized, project_root)
        intensity_manifest = json.loads((Path(project_root) / INTENSITY_MANIFEST).read_text())
        intensity_outputs = {int(row["horizon_hours"]): row for row in intensity["horizons"]}
        intensity_state = "RESEARCH ESTIMATE · PROSPECTIVE WIND VERIFICATION PENDING"
    except (ValueError, OSError, KeyError) as exc:
        intensity = {"status": "UNAVAILABLE", "reason": str(exc)}
        intensity_outputs = {}
        intensity_manifest = {}
        intensity_state = "UNAVAILABLE · NO WIND ESTIMATE ISSUED"

    initialize(db_path, project_root)
    system_id = str(fixes[-1]["system_id"])
    source_time = fixes[-1]["observation_time"]
    forecast_id = _canonical_hash([OFFICIAL_PROVIDER, system_id, source_time, GLOBAL_TRACK_MODEL_VERSION])[:32]
    snapshot = {"provider": OFFICIAL_PROVIDER, "system_id": system_id, "issue_time": _iso(now),
        "observations": [{**{k: fix[k] for k in ("observation_time", "latitude", "longitude", "provider", "source_url", "retrieved_at", "validated", "system_id")},
            "track_wind_kt": normalized[index]["wind_kt"], "intensity_wind_midpoint_kt": normalized[index]["intensity_wind_kt"],
            "wind_averaging_period": (by_time.get(str(fix["observation_time"]), {}).get("max_wind") or {}).get("averaging_period")}
            for index, fix in enumerate(fixes)],
        "model_id": GLOBAL_TRACK_MODEL_ID, "model_version": GLOBAL_TRACK_MODEL_VERSION,
        "feature_schema_version": GLOBAL_TRACK_SCHEMA_VERSION, "wind_inputs_available": any(x["wind_kt"] is not None for x in normalized),
        "intensity_model_id": intensity.get("model_id"), "intensity_model_version": intensity.get("model_version"),
        "intensity_model_sha256": intensity_manifest.get("artifact_sha256"),
        "intensity_forecast": intensity,
        "gfs_used": False, "satellite_used": False, "sst_used": False}
    with _connect(db_path) as db:
        manifest = db.execute("SELECT manifest_json FROM model_registry WHERE model_id=? AND model_version=?",
                              (GLOBAL_TRACK_MODEL_ID, GLOBAL_TRACK_MODEL_VERSION)).fetchone()
        if not manifest or json.loads(manifest[0]).get("readiness_state") != "SHADOW_VALIDATION":
            return {"issued": False, "status": "MODEL_UNAVAILABLE", "reason": "Global-track model is not registered for shadow validation.", "eligibility": gate}
        existing = db.execute("SELECT forecast_id FROM forecasts WHERE provider_id=? AND system_id=? AND source_observation_time=? AND model_version=?",
            (OFFICIAL_PROVIDER, system_id, source_time, GLOBAL_TRACK_MODEL_VERSION)).fetchone()
        if not existing:
            db.execute("INSERT INTO forecasts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (forecast_id, OFFICIAL_PROVIDER, system_id, source_time, _iso(now), GLOBAL_TRACK_MODEL_ID,
                 GLOBAL_TRACK_MODEL_VERSION, GLOBAL_TRACK_SCHEMA_VERSION, _canonical_hash(snapshot),
                 json.dumps(snapshot, sort_keys=True), _iso(now), "PENDING"))
            for index, fix in enumerate(fixes):
                db.execute("INSERT INTO input_provenance VALUES(?,?,?,?,?,?,?)",
                    (forecast_id, index, OFFICIAL_PROVIDER, fix["observation_time"], fix["retrieved_at"],
                     _canonical_hash({**fix, "track_wind_kt": normalized[index]["wind_kt"],
                                      "intensity_wind_midpoint_kt": normalized[index]["intensity_wind_kt"]}),
                     "position degrees; wind kt (IBTrACS track source value and IMD range midpoint)"))
            anchor = normalized[-1]
            cv_points = {point["horizon_hours"]: point for point in prediction["constant_velocity_horizons"]}
            for point in prediction["horizons"]:
                lead = int(point["horizon_hours"])
                wind = intensity_outputs.get(lead)
                db.execute("INSERT INTO forecast_horizons VALUES(?,?,?,?,?,?,?,?)",
                    (forecast_id, lead, point["valid_time"], point["predicted_latitude"], point["predicted_longitude"],
                     wind.get("predicted_wind_kt") if wind else None,
                     intensity_state if wind else "UNAVAILABLE · no compatible intensity estimate", "PENDING"))
                cv = cv_points[lead]
                db.execute("INSERT INTO baseline_outputs VALUES(?,?,?,?,?)",
                    (forecast_id, lead, "constant_velocity", cv["predicted_latitude"], cv["predicted_longitude"]))
                db.execute("INSERT INTO baseline_outputs VALUES(?,?,?,?,?)",
                    (forecast_id, lead, "position_persistence", anchor["latitude"], anchor["longitude"]))
    prediction["forecast_id"] = forecast_id
    prediction["system_id"] = system_id
    prediction["overall_status"] = "PENDING"
    prediction["readiness"] = "PROSPECTIVE SHADOW VALIDATION · NOT OPERATIONAL"
    prediction["intensity"] = intensity
    return {"issued": existing is None, "status": "PENDING" if existing is None else "ALREADY_ISSUED",
            "forecast_id": forecast_id, "prediction": prediction, "eligibility": gate}


def process_official_feed(db_path: str | Path, project_root: str | Path,
                          feed: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    initialize(db_path,project_root)
    attempts=[]
    global_attempts=[]
    for storm in feed.get("storms",[]) if feed.get("status")=="AVAILABLE" else []:
        attempts.append(issue_shadow_forecast(db_path,project_root,feed,storm,now))
        global_attempts.append(issue_global_track_forecast(db_path,project_root,feed,storm,now))
    verified=verify_pending(db_path,feed,now)
    return {"issuance":attempts,"global_track_issuance":global_attempts,"verification":verified}


def verify_pending(db_path: str | Path, feed: dict[str, Any], now: datetime | None = None) -> dict[str, int]:
    now=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    fixes=[]
    if feed.get("status")=="AVAILABLE":
        for storm in feed.get("storms",[]):
            fixes.extend(_official_fixes(feed,storm))
    counts={"verified":0,"unverified":0,"pending":0}
    with _connect(db_path) as db:
        rows=db.execute("SELECT f.forecast_id,f.system_id,h.horizon_hours,h.valid_time FROM forecasts f JOIN forecast_horizons h USING(forecast_id) WHERE h.verification_status='PENDING'").fetchall()
        for row in rows:
            valid=_dt(row["valid_time"])
            matching=[obs for obs in fixes if obs.get("system_id")==row["system_id"] and
                      abs((_dt(obs["observation_time"])-valid).total_seconds())<=VERIFICATION_TOLERANCE_MINUTES*60
                      and _dt(obs["retrieved_at"])<=now and obs.get("validated")]
            matching.sort(key=lambda obs: abs((_dt(obs["observation_time"])-valid).total_seconds()))
            if len(matching)>1 and abs((_dt(matching[0]["observation_time"])-valid).total_seconds()) == abs((_dt(matching[1]["observation_time"])-valid).total_seconds()):
                matching=[]
            if matching:
                # The nearest valid-time observation is the deterministic match.
                obs=matching[0]
                predicted=db.execute("SELECT predicted_latitude,predicted_longitude,predicted_wind_kt,wind_status FROM forecast_horizons WHERE forecast_id=? AND horizon_hours=?",
                    (row["forecast_id"],row["horizon_hours"])).fetchone()
                baselines=db.execute("SELECT baseline_id,latitude,longitude FROM baseline_outputs WHERE forecast_id=? AND horizon_hours=?",
                    (row["forecast_id"],row["horizon_hours"])).fetchall()
                errors={b["baseline_id"]:_great_circle_km(b["latitude"],b["longitude"],obs["latitude"],obs["longitude"]) for b in baselines}
                error=_great_circle_km(predicted[0],predicted[1],obs["latitude"],obs["longitude"])
                wind_error = (abs(float(predicted[2]) - float(obs["wind_kt"]))
                    if predicted[2] is not None and obs.get("wind_kt") is not None
                    and str(obs.get("wind_averaging_period") or "").lower().startswith("3-minute") else None)
                wind_status = ("VERIFIED · 3-minute IMD range midpoint; interval information is not scored"
                    if wind_error is not None else
                    "UNAVAILABLE · matched official fix lacks a compatible 3-minute sustained-wind range")
                db.execute("INSERT OR IGNORE INTO verifications VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (row["forecast_id"],row["horizon_hours"],"VERIFIED",obs["observation_time"],obs["retrieved_at"],
                     obs["provider"],obs["source_url"],obs["latitude"],obs["longitude"],error,
                     errors.get("constant_velocity"),errors.get("position_persistence"),wind_error,wind_status))
                db.execute("UPDATE forecast_horizons SET verification_status='VERIFIED' WHERE forecast_id=? AND horizon_hours=?",
                    (row["forecast_id"],row["horizon_hours"]))
                counts["verified"]+=1
            elif now > valid+timedelta(hours=UNVERIFIED_GRACE_HOURS):
                db.execute("INSERT OR IGNORE INTO verifications VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (row["forecast_id"],row["horizon_hours"],"UNVERIFIED",None,_iso(now),OFFICIAL_PROVIDER,None,
                     None,None,None,None,None,None,"No exact-time official observation arrived within the 24-hour grace period."))
                db.execute("UPDATE forecast_horizons SET verification_status='UNVERIFIED' WHERE forecast_id=? AND horizon_hours=?",
                    (row["forecast_id"],row["horizon_hours"]))
                counts["unverified"]+=1
            else:
                counts["pending"]+=1
        db.execute("UPDATE forecasts SET overall_status=CASE WHEN EXISTS (SELECT 1 FROM forecast_horizons h WHERE h.forecast_id=forecasts.forecast_id AND h.verification_status='PENDING') THEN 'PENDING' WHEN NOT EXISTS (SELECT 1 FROM forecast_horizons h WHERE h.forecast_id=forecasts.forecast_id AND h.verification_status!='VERIFIED') THEN 'COMPLETE' WHEN EXISTS (SELECT 1 FROM forecast_horizons h WHERE h.forecast_id=forecasts.forecast_id AND h.verification_status='VERIFIED') THEN 'PARTIALLY_VERIFIED' ELSE 'UNVERIFIED' END")
    return counts


def _dict_rows(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def lab_status(db_path: str | Path, project_root: str | Path, feed: dict[str, Any] | None = None) -> dict[str, Any]:
    initialize(db_path,project_root)
    with _connect(db_path) as db:
        models=_dict_rows(db.execute("SELECT model_id,model_version,manifest_json,registered_at FROM model_registry ORDER BY registered_at"))
        forecasts=db.execute("SELECT COUNT(*) n FROM forecasts").fetchone()[0]
        pending=db.execute("SELECT COUNT(*) n FROM forecast_horizons WHERE verification_status='PENDING'").fetchone()[0]
        verified=db.execute("SELECT COUNT(*) n FROM forecast_horizons WHERE verification_status='VERIFIED'").fetchone()[0]
        unverified=db.execute("SELECT COUNT(*) n FROM forecast_horizons WHERE verification_status='UNVERIFIED'").fetchone()[0]
        manifest=[json.loads(row["manifest_json"]) for row in models]
    eligible=assess_eligibility(feed or {},(feed or {}).get("storms",[None])[0] if (feed or {}).get("storms") else None) if feed is not None else None
    return {"title":"AI Forecast & Verification","operational_guidance":"IMD/RSMC official guidance",
        "cyclora_operational_status":"WITHHELD","label":"RESEARCH MODEL OUTPUT · NOT OFFICIAL GUIDANCE",
        "models":manifest,"eligible_input":eligible,"counts":{"forecasts_issued":forecasts,"horizons_pending":pending,
            "horizons_verified":verified,"horizons_unverified":unverified},
        "small_sample_warning":"Too few prospective cases for a reliable performance conclusion."}


def list_forecasts(db_path: str | Path) -> list[dict[str, Any]]:
    with _connect(db_path) as db:
        forecasts=_dict_rows(db.execute("SELECT * FROM forecasts ORDER BY issue_time DESC"))
        for forecast in forecasts:
            forecast["input_snapshot_json"]=json.loads(forecast["input_snapshot_json"])
            forecast["horizons"]=_dict_rows(db.execute("SELECT h.*,b.baseline_id,b.latitude AS baseline_latitude,b.longitude AS baseline_longitude,v.status AS verified_status,v.observation_time AS verified_observation_time,v.retrieved_at AS verified_retrieved_at,v.provider AS verification_provider,v.source_url AS verification_source_url,v.observed_latitude,v.observed_longitude,v.track_error_km,v.constant_velocity_error_km,v.persistence_error_km,v.wind_error_kt,v.wind_status FROM forecast_horizons h LEFT JOIN baseline_outputs b USING(forecast_id,horizon_hours) LEFT JOIN verifications v USING(forecast_id,horizon_hours) WHERE h.forecast_id=? ORDER BY h.horizon_hours,b.baseline_id",(forecast["forecast_id"],)))
            forecast["provenance"]=_dict_rows(db.execute("SELECT * FROM input_provenance WHERE forecast_id=? ORDER BY ordinal",(forecast["forecast_id"],)))
        return forecasts


def prospective_metrics(db_path: str | Path) -> dict[str, Any]:
    with _connect(db_path) as db:
        versions=_dict_rows(db.execute("SELECT model_id,model_version,COUNT(DISTINCT forecast_id) AS forecasts FROM forecasts GROUP BY model_id,model_version ORDER BY model_id,model_version"))
        output=[]
        for version in versions:
            for lead in HORIZONS:
                rows=db.execute("SELECT v.track_error_km,v.constant_velocity_error_km,v.persistence_error_km,v.wind_error_kt FROM forecasts f JOIN verifications v USING(forecast_id) WHERE f.model_id=? AND f.model_version=? AND v.horizon_hours=? AND v.status='VERIFIED' AND v.track_error_km IS NOT NULL AND v.constant_velocity_error_km IS NOT NULL AND v.persistence_error_km IS NOT NULL",(version["model_id"],version["model_version"],lead)).fetchall()
                ai=[r[0] for r in rows]; cv=[r[1] for r in rows]; persistence=[r[2] for r in rows]
                wind_errors=[r[3] for r in rows if r[3] is not None]
                output.append({"model_id":version["model_id"],"model_version":version["model_version"],"horizon_hours":lead,
                    "matched_n":len(ai),"cyclora_mean_track_error_km":float(np.mean(ai)) if ai else None,
                    "cyclora_median_track_error_km":float(np.median(ai)) if ai else None,
                    "constant_velocity_mean_track_error_km":float(np.mean(cv)) if cv else None,
                    "constant_velocity_median_track_error_km":float(np.median(cv)) if cv else None,
                    "position_persistence_mean_track_error_km":float(np.mean(persistence)) if persistence else None,
                    "position_persistence_median_track_error_km":float(np.median(persistence)) if persistence else None,
                    "cyclora_lower_error_fraction":float(np.mean(np.asarray(ai)<np.asarray(cv))) if ai else None,
                    "cyclora_lower_error_fraction_vs_persistence":float(np.mean(np.asarray(ai)<np.asarray(persistence))) if ai else None,
                    "wind_verified_n":len(wind_errors),
                    "wind_mae_kt":float(np.mean(wind_errors)) if wind_errors else None,
                    "wind_status":("VERIFIED · IMD 3-minute range midpoint" if wind_errors
                                   else "PENDING · no compatible 3-minute prospective wind verification")})
    return {"versions":versions,"by_horizon":output,
        "warning":"Too few prospective cases for a reliable performance conclusion."}


def model_manifest(db_path: str | Path, project_root: str | Path) -> list[dict[str, Any]]:
    initialize(db_path,project_root)
    with _connect(db_path) as db:
        return [json.loads(r[0]) for r in db.execute("SELECT manifest_json FROM model_registry ORDER BY model_id,model_version")]
