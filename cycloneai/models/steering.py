"""Steering-wind track forecast: the track AI plus the winds that push the storm.

A tropical cyclone is carried along by the large-scale winds around it (the
"steering flow"), mostly the pressure-weighted average from about 850 hPa
(1.5 km up) to 200 hPa (12 km up), and it drifts a little poleward and west on
its own (the "beta drift"). The track AI (cycloneai.models.global_track) only
sees the storm's last 18 hours of motion, so it cannot know the winds ahead are
about to turn it.

This module measures the steering flow on a ring 5 degrees (~550 km) from the
storm centre, far enough out that the storm's own spin cancels, using GFS
upper-air winds from Open-Meteo, and learns per forecast lead how to combine:

* the track AI's displacement,
* the straight-line (constant-velocity) displacement,
* the shallow (850-500 hPa) and deep (850-200 hPa) steering winds,
* a constant term that captures beta drift.

Everything is done in an (east, poleward) frame so one model serves both
hemispheres. The training cases use the wind map at the forecast start time
only ("frozen"), which is what was knowable then.
"""
from __future__ import annotations

import json
import math
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import requests

MODEL_ID = "oceaneye-steering-track"
MODEL_VERSION = "gfs-ring-ridge-v1"
ARTIFACT = Path("models/steering_track/gfs-ring-ridge-v1.joblib")
REPORT = Path("models/steering_track/gfs-ring-ridge-v1.json")
TRAINING_TABLE = Path("data/training/steering_cases.csv")
LEVELS = (850, 700, 500, 300, 200)
LEADS = (6, 12, 24, 48, 72)
RING_DEG = 5.0
BEARINGS = tuple(range(0, 360, 45))
# Pressure-layer thickness weights for the deep-layer mean (hPa of air each level stands for).
DEEP_WEIGHTS = np.array([75.0, 175.0, 200.0, 150.0, 50.0]) / 650.0
SHALLOW_WEIGHTS = np.array([1.0, 1.0, 1.0, 0.0, 0.0]) / 3.0
LIVE_URL = "https://api.open-meteo.com/v1/gfs"
ARCHIVE_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
UA = {"User-Agent": "Ocean-Eye/1.0 (cyclone research demo)"}


def ring_points(lat: float, lon: float, radius_deg: float = RING_DEG) -> list[tuple[float, float]]:
    pts = []
    for b in BEARINGS:
        dlat = radius_deg * math.cos(math.radians(b))
        dlon = radius_deg * math.sin(math.radians(b)) / max(0.3, math.cos(math.radians(lat)))
        pts.append((round(max(-89.0, min(89.0, lat + dlat)), 3), round(((lon + dlon + 180) % 360) - 180, 3)))
    return pts


def _variables() -> str:
    return ",".join(f"wind_speed_{p}hPa,wind_direction_{p}hPa" for p in LEVELS)


def _uv(speed: list[float | None], direction: list[float | None]) -> tuple[np.ndarray, np.ndarray]:
    s = np.array([np.nan if v is None else v for v in speed], dtype=float)
    d = np.radians(np.array([np.nan if v is None else v for v in direction], dtype=float))
    return -s * np.sin(d), -s * np.cos(d)


def fetch_points(points: list[tuple[float, float]], *, archive: bool, start: datetime | None = None,
                 end: datetime | None = None, forecast_days: int = 4, session: requests.Session | None = None,
                 retries: int = 4) -> dict[str, Any]:
    """Six-hourly u/v (m/s) at each level for each point: arrays shaped [time, point, level]."""
    params: dict[str, Any] = {
        "latitude": ",".join(str(p[0]) for p in points), "longitude": ",".join(str(p[1]) for p in points),
        "hourly": _variables(), "wind_speed_unit": "ms", "temporal_resolution": "hourly_6", "timezone": "GMT"}
    if archive:
        params["start_date"], params["end_date"] = f"{start:%Y-%m-%d}", f"{end:%Y-%m-%d}"
    else:
        params["forecast_days"] = forecast_days
    s = session or requests.Session()
    for attempt in range(retries):
        r = s.get(ARCHIVE_URL if archive else LIVE_URL, params=params, headers=UA, timeout=60)
        if r.status_code == 429:
            time.sleep(30 * (attempt + 1))
            continue
        r.raise_for_status()
        break
    else:
        raise RuntimeError("Open-Meteo rate limit")
    data = r.json()
    if isinstance(data, dict):
        data = [data]
    times = [datetime.fromisoformat(t).replace(tzinfo=timezone.utc) for t in data[0]["hourly"]["time"]]
    U = np.full((len(times), len(points), len(LEVELS)), np.nan)
    V = np.full_like(U, np.nan)
    for j, loc in enumerate(data):
        h = loc["hourly"]
        for k, p in enumerate(LEVELS):
            u, v = _uv(h[f"wind_speed_{p}hPa"], h[f"wind_direction_{p}hPa"])
            U[:, j, k], V[:, j, k] = u, v
    return {"times": times, "u": U, "v": V}


def ring_mean(u: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mean over ring points per level -> (u[level], v[level])."""
    with np.errstate(all="ignore"):
        return np.nanmean(u, axis=0), np.nanmean(v, axis=0)


def layer_winds(u_lv: np.ndarray, v_lv: np.ndarray) -> dict[str, tuple[float, float]]:
    return {"deep": (float(u_lv @ DEEP_WEIGHTS), float(v_lv @ DEEP_WEIGHTS)),
            "shallow": (float(u_lv @ SHALLOW_WEIGHTS), float(v_lv @ SHALLOW_WEIGHTS))}


# --- geometry -----------------------------------------------------------------

def _offset_km(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    dlon = ((lon - lon0 + 180) % 360) - 180
    return dlon * 111.2 * math.cos(math.radians((lat + lat0) / 2)), (lat - lat0) * 111.2


def _move(lat0: float, lon0: float, east_km: float, north_km: float) -> tuple[float, float]:
    lat = lat0 + north_km / 111.2
    lon = lon0 + east_km / (111.2 * max(0.2, math.cos(math.radians((lat + lat0) / 2))))
    return lat, ((lon + 180) % 360) - 180


def case_features(lead: int, ai: tuple[float, float], cv: tuple[float, float], winds: dict[str, tuple[float, float]],
                  wind_kt: float | None, hemi: float) -> list[float]:
    """Features in the (east, poleward) frame. ``ai``/``cv`` are (east, north) km displacements."""
    km = lead * 3.6  # m/s -> km over the lead
    w = min(1.4, max(0.2, (wind_kt or 50.0) / 100.0))
    du, dv = winds["deep"]
    su, sv = winds["shallow"]
    return [ai[0], ai[1] * hemi, cv[0], cv[1] * hemi,
            du * km, dv * hemi * km, su * km, sv * hemi * km,
            du * km * w, dv * hemi * km * w]


FEATURE_NAMES = ("ai_east", "ai_pole", "line_east", "line_pole", "deep_east", "deep_pole",
                 "shallow_east", "shallow_pole", "deep_east_x_strength", "deep_pole_x_strength")


# --- training -----------------------------------------------------------------

def train(project_root: Path) -> dict[str, Any]:
    import pandas as pd
    from sklearn.linear_model import Ridge
    from sklearn.model_selection import GroupKFold

    table = pd.read_csv(project_root / TRAINING_TABLE).dropna()
    report: dict[str, Any] = {"model_id": MODEL_ID, "model_version": MODEL_VERSION,
                              "cases": int(table["case_id"].nunique()), "storms": int(table["sid"].nunique()),
                              "years": [str(table["anchor_time"].min())[:10], str(table["anchor_time"].max())[:10]],
                              "validation": "5-fold, whole storms held out (GroupKFold by storm id)",
                              "wind_source": "GFS upper-air winds via Open-Meteo (historical-forecast archive), frozen at the start time",
                              "leads": []}
    models: dict[int, Any] = {}
    for lead in LEADS:
        part = table[table["lead"] == lead]
        if len(part) < 40:
            continue
        hemi = np.where(part["anchor_lat"] >= 0, 1.0, -1.0)
        X = part[[f"f{i}" for i in range(len(FEATURE_NAMES))]].to_numpy()
        Y = np.c_[part["true_east"], part["true_north"] * hemi]
        groups = part["sid"].to_numpy()
        pred = np.zeros_like(Y)
        for tr, te in GroupKFold(n_splits=5).split(X, Y, groups):
            pred[te] = Ridge(alpha=50.0).fit(X[tr], Y[tr]).predict(X[te])

        def err(east: np.ndarray, pole: np.ndarray) -> np.ndarray:
            return np.hypot(east - Y[:, 0], pole - Y[:, 1])

        e_new = err(pred[:, 0], pred[:, 1])
        e_ai = err(X[:, 0], X[:, 1])
        e_cv = err(X[:, 2], X[:, 3])
        fit = Ridge(alpha=50.0).fit(X, Y)
        models[lead] = {"model": fit, "p80_km": float(np.percentile(e_new, 80)), "p50_km": float(np.percentile(e_new, 50))}
        report["leads"].append({
            "lead_hours": lead, "cases": int(len(part)),
            "steering_mean_km": round(float(e_new.mean()), 1), "ai_mean_km": round(float(e_ai.mean()), 1),
            "line_mean_km": round(float(e_cv.mean()), 1),
            "steering_median_km": round(float(np.median(e_new)), 1),
            "beats_line_share": round(float(np.mean(e_new < e_cv)), 2),
            "beats_ai_share": round(float(np.mean(e_new < e_ai)), 2),
            "improvement_vs_line_pct": round(float(100 * (1 - e_new.mean() / e_cv.mean())), 1),
            "p80_radius_km": round(models[lead]["p80_km"]),
            "weights": {n: round(float(c), 3) for n, c in zip(FEATURE_NAMES, fit.coef_[0])},
        })
    # Honest per-forecast 80% circles for the track AI itself, from the same held-out 2021+ cases.
    ai_p80 = {}
    for lead in LEADS:
        part = table[table["lead"] == lead]
        if len(part) >= 40:
            hemi = np.where(part["anchor_lat"] >= 0, 1.0, -1.0)
            e = np.hypot(part["f0"] - part["true_east"], part["f1"] - part["true_north"] * hemi)
            ai_p80[str(lead)] = {"p80_km": round(float(np.percentile(e, 80)), 1), "cases": int(len(part))}
    p80_path = project_root / "artifacts" / "global_track" / "forecast_level_p80.json"
    p80_path.parent.mkdir(parents=True, exist_ok=True)
    p80_path.write_text(json.dumps({"source": "data/training/steering_cases.csv (storms 2021-10 onwards)", "leads": ai_p80}, indent=1))
    report["ai_forecast_p80_km"] = ai_p80
    bundle = {"models": models, "report": report, "features": FEATURE_NAMES}
    (project_root / ARTIFACT).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, project_root / ARTIFACT)
    (project_root / REPORT).write_text(json.dumps(report, indent=1))
    return report


# --- serving ------------------------------------------------------------------

_cache: dict[str, Any] = {}
_live_lock = threading.Lock()
_live_winds: dict[str, dict[str, Any]] = {}


def load(project_root: Path) -> dict[str, Any] | None:
    path = project_root / ARTIFACT
    if not path.is_file():
        return None
    key = f"{path}:{path.stat().st_mtime}"
    if key not in _cache:
        _cache.clear()
        _cache[key] = joblib.load(path)
    return _cache[key]


def live_steering(lat: float, lon: float, when: datetime) -> dict[str, Any]:
    """Ring-mean steering winds now (GFS via Open-Meteo), cached for 45 minutes per rounded position."""
    key = f"{lat:.1f},{lon:.1f},{when:%Y%m%d%H}"
    with _live_lock:
        hit = _live_winds.get(key)
        if hit and time.time() - hit["at"] < 2700:
            return hit["value"]
    pts = ring_points(lat, lon)
    data = fetch_points(pts, archive=False, forecast_days=2)
    i = int(np.argmin([abs((t - when).total_seconds()) for t in data["times"]]))
    u_lv, v_lv = ring_mean(data["u"][i], data["v"][i])
    winds = layer_winds(u_lv, v_lv)
    arrows = [{"latitude": p[0], "longitude": p[1],
               "u": round(float(data["u"][i, j] @ DEEP_WEIGHTS), 2), "v": round(float(data["v"][i, j] @ DEEP_WEIGHTS), 2)}
              for j, p in enumerate(pts)]
    value = {"valid_time": data["times"][i].strftime("%Y-%m-%dT%H:%MZ"), "winds": winds, "ring": arrows,
             "levels": {str(p): [round(float(u_lv[k]), 2), round(float(v_lv[k]), 2)] for k, p in enumerate(LEVELS)}}
    with _live_lock:
        _live_winds[key] = {"at": time.time(), "value": value}
    return value


def _speed_dir(u: float, v: float) -> tuple[float, float]:
    """Speed (km/h) and the compass direction the wind blows TOWARDS."""
    return math.hypot(u, v) * 3.6, (math.degrees(math.atan2(u, v)) + 360) % 360


def forecast(project_root: Path, fixes: list[dict[str, Any]], issued_at: datetime | None = None) -> dict[str, Any]:
    """Steering-wind forecast for a live storm from its last four six-hourly fixes."""
    from cycloneai.models.global_track import forecast as track_forecast

    bundle = load(project_root)
    if bundle is None:
        return {"status": "UNAVAILABLE", "reason": "The steering-wind model has not been trained yet."}
    anchor = fixes[-1]
    lat0, lon0 = float(anchor["latitude"]), float(anchor["longitude"])
    t0 = datetime.fromisoformat(str(anchor["observation_time"]).replace("Z", "+00:00"))
    ai = track_forecast(fixes, project_root, issued_at=issued_at or t0)
    try:
        steer = live_steering(lat0, lon0, t0)
    except (requests.RequestException, RuntimeError, KeyError, ValueError) as exc:
        return {"status": "WINDS_UNAVAILABLE", "reason": f"Upper-air winds could not be fetched: {exc}"}
    hemi = 1.0 if lat0 >= 0 else -1.0
    wind_kt = anchor.get("wind_kt")
    points = []
    for h, cv in zip(ai["horizons"], ai["constant_velocity_horizons"]):
        lead = int(h["horizon_hours"])
        m = bundle["models"].get(lead)
        if m is None:
            continue
        a = _offset_km(lat0, lon0, h["predicted_latitude"], h["predicted_longitude"])
        c = _offset_km(lat0, lon0, cv["predicted_latitude"], cv["predicted_longitude"])
        x = np.array([case_features(lead, a, c, steer["winds"], wind_kt, hemi)])
        east, pole = m["model"].predict(x)[0]
        lat, lon = _move(lat0, lon0, float(east), float(pole) * hemi)
        points.append({"tau_hours": lead, "valid_time": h["valid_time"], "latitude": round(lat, 2),
                       "longitude": round(lon, 2), "p80_radius_km": round(m["p80_km"]),
                       "ai": {"latitude": h["predicted_latitude"], "longitude": h["predicted_longitude"]}})
    speed, toward = _speed_dir(*steer["winds"]["deep"])
    rep = bundle["report"]
    lead24 = next((r for r in rep["leads"] if r["lead_hours"] == 24), None)
    return {"status": "AVAILABLE", "model_id": MODEL_ID, "model_version": MODEL_VERSION,
            "issued_at": anchor["observation_time"], "points": points,
            "steering": {"valid_time": steer["valid_time"], "deep_kmh": round(speed), "deep_toward_deg": round(toward),
                         "shallow_kmh": round(_speed_dir(*steer["winds"]["shallow"])[0]),
                         "ring": steer["ring"], "levels": steer["levels"]},
            "skill": {"lead_24h": lead24, "cases": rep["cases"], "storms": rep["storms"]},
            "source": "GFS upper-air winds via Open-Meteo + Ocean-Eye track AI",
            "note": "Research forecast. Combines the track AI with the large-scale winds around the storm; "
                    "not official guidance."}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    out = train(root)
    print(json.dumps(out, indent=1))
