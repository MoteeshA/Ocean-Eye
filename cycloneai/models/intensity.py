"""Strength forecast: how much a cyclone's top wind will change in the next 24 and 48 hours.

Built like the classic statistical intensity models (SHIPS, DeMaria & Kaplan): from what a
forecaster knows at the start time,

* the storm now: wind, how it changed over the last 12 and 24 hours, latitude, forward speed;
* the ocean: sea-surface temperature under the centre, and how far the storm is below the
  strongest wind that water can support (maximum potential intensity, DeMaria & Kaplan 1994);
* the air: vertical wind shear between 850 and 200 hPa (strong shear tears storms apart);
* land: how much of the next 24 / 48 hours the centre spends over land (from the forecast track);

a gradient-boosted model predicts the change in wind. A second model gives the chance of
rapid intensification (+30 kt or more in 24 hours). Trained on storms from 2021-10 onwards
(IBTrACS best tracks; SST and winds from Open-Meteo, ECMWF and GFS analyses), checked with
whole storms held out.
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

MODEL_ID = "oceaneye-strength"
MODEL_VERSION = "shear-sst-hgb-v1"
ARTIFACT = Path("models/intensity/shear-sst-hgb-v1.joblib")
REPORT = Path("models/intensity/shear-sst-hgb-v1.json")
TRAINING_TABLE = Path("data/training/intensity_cases.csv")
LEADS = (24, 48)
RI_KT = 30
KT = 0.5144
FEATURES = ("wind_kt", "dv12", "dv24", "abs_lat", "speed_kmh", "sst_c", "potential_kt", "shear_kt",
            "land24", "land48", "month_sin", "month_cos")
GFS_URL = "https://api.open-meteo.com/v1/gfs"
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
UA = {"User-Agent": "Ocean-Eye/1.0 (cyclone research demo)"}


def mpi_kt(sst_c: float) -> float:
    """Strongest sustained wind the sea surface can support (DeMaria & Kaplan 1994), in knots."""
    return (28.2 + 55.8 * math.exp(0.1813 * (sst_c - 30.0))) / KT


def _km(lat0: float, lon0: float, lat1: float, lon1: float) -> float:
    k = 111.2 * math.cos(math.radians((lat0 + lat1) / 2))
    return math.hypot((((lon1 - lon0 + 180) % 360) - 180) * k, (lat1 - lat0) * 111.2)


def land_share(project_root: Path, path: list[tuple[float, float]]) -> float:
    """Share of evenly spaced points along a path (lat, lon list) that lie over land."""
    from cycloneai.api.storm_surge import is_land

    if len(path) < 2:
        return 0.0
    lat, lon = [], []
    for (a, b), (c, d) in zip(path, path[1:]):
        dlon = ((d - b + 180) % 360) - 180
        for f in np.linspace(0, 1, 7)[:-1]:
            lat.append(a + (c - a) * f)
            lon.append(((b + dlon * f + 180) % 360) - 180)
    lat.append(path[-1][0])
    lon.append(path[-1][1])
    land = is_land(project_root, np.array(lat), np.array(lon))
    return 0.0 if land is None else float(land.mean())


def features(project_root: Path, *, wind_kt: float, wind_m12: float | None, wind_m24: float | None, lat: float, lon: float,
             lat_m12: float | None, lon_m12: float | None, sst_c: float | None, u850: float | None, v850: float | None,
             u200: float | None, v200: float | None, path24: list[tuple[float, float]], path48: list[tuple[float, float]],
             month: int) -> list[float]:
    nan = float("nan")
    shear = nan if None in (u850, v850, u200, v200) else math.hypot(u200 - u850, v200 - v850) / KT
    speed = nan if lat_m12 is None or lon_m12 is None else _km(lat_m12, lon_m12, lat, lon) / 12.0
    return [float(wind_kt),
            nan if wind_m12 is None else wind_kt - wind_m12,
            nan if wind_m24 is None else wind_kt - wind_m24,
            abs(lat), speed,
            nan if sst_c is None else sst_c,
            nan if sst_c is None else mpi_kt(sst_c) - wind_kt,
            shear,
            land_share(project_root, path24), land_share(project_root, path48),
            math.sin(2 * math.pi * month / 12), math.cos(2 * math.pi * month / 12)]


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def table_features(project_root: Path, row: dict[str, Any]) -> list[float]:
    lat, lon = float(row["lat"]), float(row["lon"])
    p24 = (_num(row.get("lat_p24")), _num(row.get("lon_p24")))
    p48 = (_num(row.get("lat_p48")), _num(row.get("lon_p48")))
    path24 = [(lat, lon), p24] if None not in p24 else [(lat, lon)]
    path48 = path24 + ([p48] if None not in p48 and None not in p24 else [])
    return features(project_root, wind_kt=float(row["wind_kt"]), wind_m12=_num(row.get("wind_m12")),
                    wind_m24=_num(row.get("wind_m24")), lat=lat, lon=lon, lat_m12=_num(row.get("lat_m12")),
                    lon_m12=_num(row.get("lon_m12")), sst_c=_num(row.get("sst_c")), u850=_num(row.get("u850")),
                    v850=_num(row.get("v850")), u200=_num(row.get("u200")), v200=_num(row.get("v200")),
                    path24=path24, path48=path48, month=int(str(row["time"])[5:7]))


def _climatology(X: np.ndarray) -> np.ndarray:
    """Simple rule-of-thumb baseline: storms grow when far below their potential over warm water with
    low shear, and weaken over land or in strong shear (a linear fit, refitted per fold)."""
    cols = [FEATURES.index(n) for n in ("potential_kt", "shear_kt", "land24", "wind_kt")]
    Z = np.nan_to_num(X[:, cols], nan=0.0)
    return np.c_[Z, np.ones(len(Z))]


def train(project_root: Path) -> dict[str, Any]:
    import pandas as pd
    from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
    from sklearn.linear_model import LinearRegression
    from sklearn.metrics import brier_score_loss, roc_auc_score
    from sklearn.model_selection import GroupKFold

    table = pd.read_csv(project_root / TRAINING_TABLE)
    rows = table.to_dict("records")
    X = np.array([table_features(project_root, r) for r in rows], dtype=np.float64)
    groups = table["sid"].to_numpy()
    report: dict[str, Any] = {
        "model_id": MODEL_ID, "model_version": MODEL_VERSION, "features": list(FEATURES),
        "cases": int(len(table)), "storms": int(table["sid"].nunique()),
        "years": [str(table["time"].min())[:10], str(table["time"].max())[:10]],
        "validation": "5-fold, whole storms held out (GroupKFold by storm id)",
        "sources": "IBTrACS best tracks; sea temperature from Open-Meteo marine (ECMWF), 850/200 hPa winds from Open-Meteo GFS archive",
        "leads": []}
    models: dict[int, Any] = {}
    for lead in LEADS:
        y_all = table[f"wind_p{lead}"].to_numpy(dtype=float) - table["wind_kt"].to_numpy(dtype=float)
        ok = np.isfinite(y_all)
        Xl, y, g = X[ok], y_all[ok], groups[ok]
        if len(y) < 80:
            continue
        pred = np.zeros_like(y)
        clim = np.zeros_like(y)
        kw = dict(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=20, l2_regularization=1.0)
        for tr, te in GroupKFold(n_splits=5).split(Xl, y, g):
            pred[te] = HistGradientBoostingRegressor(loss="absolute_error", **kw).fit(Xl[tr], y[tr]).predict(Xl[te])
            clim[te] = LinearRegression().fit(_climatology(Xl[tr]), y[tr]).predict(_climatology(Xl[te]))
        # Never forecast a wind below 15 kt.
        floor = 15 - Xl[:, 0]
        pred = np.maximum(pred, floor)
        resid = np.abs(pred - y)
        lead_rep = {"lead_hours": lead, "cases": int(len(y)),
                    "model_mae_kt": round(float(resid.mean()), 1),
                    "persistence_mae_kt": round(float(np.abs(y).mean()), 1),
                    "rule_of_thumb_mae_kt": round(float(np.abs(clim - y).mean()), 1),
                    "improvement_vs_persistence_pct": round(float(100 * (1 - resid.mean() / np.abs(y).mean())), 1),
                    "trend_right_share": round(float(np.mean(np.sign(np.round(pred / 5)) == np.sign(np.round(y / 5)))), 2),
                    "p80_kt": round(float(np.percentile(resid, 80)), 1)}
        fit = HistGradientBoostingRegressor(loss="absolute_error", **kw).fit(Xl, y)
        lo = HistGradientBoostingRegressor(loss="quantile", quantile=0.1, **kw).fit(Xl, y)
        hi = HistGradientBoostingRegressor(loss="quantile", quantile=0.9, **kw).fit(Xl, y)
        models[lead] = {"model": fit, "low": lo, "high": hi, "p80_kt": lead_rep["p80_kt"]}
        if lead == 24:
            ri = (y >= RI_KT).astype(int)
            lead_rep["ri_cases"] = int(ri.sum())
            if ri.sum() >= 15:
                prob = np.zeros_like(y)
                ckw = dict(max_iter=200, learning_rate=0.05, max_leaf_nodes=7, min_samples_leaf=25, l2_regularization=1.0)
                for tr, te in GroupKFold(n_splits=5).split(Xl, ri, g):
                    prob[te] = HistGradientBoostingClassifier(**ckw).fit(Xl[tr], ri[tr]).predict_proba(Xl[te])[:, 1]
                base = float(ri.mean())
                lead_rep["ri"] = {"base_rate": round(base, 3), "auc": round(float(roc_auc_score(ri, prob)), 3),
                                  "brier": round(float(brier_score_loss(ri, prob)), 4),
                                  "brier_climatology": round(float(brier_score_loss(ri, np.full_like(prob, base))), 4)}
                models["ri"] = HistGradientBoostingClassifier(**ckw).fit(Xl, ri)
        report["leads"].append(lead_rep)
    bundle = {"models": models, "report": report, "features": FEATURES}
    (project_root / ARTIFACT).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, project_root / ARTIFACT)
    (project_root / REPORT).write_text(json.dumps(report, indent=1))
    return report


# --- serving ------------------------------------------------------------------

_cache: dict[str, Any] = {}
_env_lock = threading.Lock()
_env: dict[str, dict[str, Any]] = {}


def load(project_root: Path) -> dict[str, Any] | None:
    path = project_root / ARTIFACT
    if not path.is_file():
        return None
    key = f"{path}:{path.stat().st_mtime}"
    if key not in _cache:
        _cache.clear()
        _cache[key] = joblib.load(path)
    return _cache[key]


def _t(v: str) -> datetime:
    return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc)


def _interp(points: list[dict[str, Any]], when: datetime, key_time: str = "time") -> dict[str, Any] | None:
    for a, b in zip(points, points[1:]):
        ta, tb = _t(a[key_time]), _t(b[key_time])
        if ta <= when <= tb:
            f = 0.0 if tb == ta else (when - ta) / (tb - ta)
            dlon = ((b["longitude"] - a["longitude"] + 180) % 360) - 180
            wa, wb = a.get("wind_kt"), b.get("wind_kt")
            return {"latitude": a["latitude"] + (b["latitude"] - a["latitude"]) * f,
                    "longitude": ((a["longitude"] + dlon * f + 180) % 360) - 180,
                    "wind_kt": None if wa is None or wb is None else wa + (wb - wa) * f}
    return None


def live_environment(lat: float, lon: float, when: datetime) -> dict[str, Any]:
    """Sea temperature and 850/200 hPa winds at the centre now (Open-Meteo), cached 45 minutes."""
    key = f"{lat:.1f},{lon:.1f},{when:%Y%m%d%H}"
    with _env_lock:
        hit = _env.get(key)
        if hit and time.time() - hit["at"] < 2700:
            return hit["value"]
    common = {"latitude": f"{lat:.2f}", "longitude": f"{lon:.2f}", "timezone": "GMT", "past_days": 1, "forecast_days": 1}
    g = requests.get(GFS_URL, params={**common, "wind_speed_unit": "ms",
                                      "hourly": "wind_speed_850hPa,wind_direction_850hPa,wind_speed_200hPa,wind_direction_200hPa"},
                     headers=UA, timeout=25)
    g.raise_for_status()
    m = requests.get(MARINE_URL, params={**common, "hourly": "sea_surface_temperature"}, headers=UA, timeout=25)
    m.raise_for_status()
    gh, mh = g.json()["hourly"], m.json()["hourly"]

    def at(h: dict[str, Any], name: str) -> float | None:
        times = [_t(t + "Z") for t in h["time"]]
        i = int(np.argmin([abs((t - when).total_seconds()) for t in times]))
        v = h[name][i]
        return None if v is None else float(v)

    out: dict[str, Any] = {"sst_c": at(mh, "sea_surface_temperature")}
    for lv in (850, 200):
        s, d = at(gh, f"wind_speed_{lv}hPa"), at(gh, f"wind_direction_{lv}hPa")
        out[f"u{lv}"] = None if s is None or d is None else -s * math.sin(math.radians(d))
        out[f"v{lv}"] = None if s is None or d is None else -s * math.cos(math.radians(d))
    if out["sst_c"] is None:  # marine grid has no value on land or next to the coast: look a little out to sea
        out["sst_note"] = "No sea temperature at the centre (over or next to land)."
    with _env_lock:
        _env[key] = {"at": time.time(), "value": out}
    return out


def _explain(f: dict[str, float], change: float) -> list[str]:
    """Plain-language reasons, strongest first."""
    out = []
    if f["land24"] >= 0.3:
        out.append("The centre is forecast to be over land, which cuts off its supply of warm, moist air.")
    if np.isfinite(f["shear_kt"]):
        if f["shear_kt"] >= 25:
            out.append(f"Strong wind shear ({f['shear_kt']:.0f} kt between low and high levels) is tilting and tearing the storm.")
        elif f["shear_kt"] >= 16:
            out.append(f"Moderate wind shear ({f['shear_kt']:.0f} kt) is holding it back somewhat.")
        elif f["shear_kt"] <= 12:
            out.append(f"Light wind shear ({f['shear_kt']:.0f} kt) lets the storm stay upright and organised.")
    if np.isfinite(f["sst_c"]):
        if f["sst_c"] >= 28.5:
            out.append(f"The sea under it is very warm ({f['sst_c']:.1f} °C), plenty of fuel.")
        elif f["sst_c"] < 26:
            out.append(f"The sea under it is cool ({f['sst_c']:.1f} °C), too little fuel to sustain it.")
    if np.isfinite(f["potential_kt"]) and f["potential_kt"] < 15:
        out.append("It is already close to the strongest wind this water can support.")
    if np.isfinite(f["dv12"]) and abs(f["dv12"]) >= 10:
        out.append(f"It has {'strengthened' if f['dv12'] > 0 else 'weakened'} by {abs(f['dv12']):.0f} kt in the last 12 hours, and trends tend to continue.")
    if not out:
        out.append("No single factor dominates; conditions are mixed." if abs(change) < 10 else "Conditions overall favour this change.")
    return out[:4]


def forecast(project_root: Path, storm: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Strength forecast for a live storm (feed record with current, track and official forecast)."""
    bundle = load(project_root)
    if bundle is None:
        return {"status": "UNAVAILABLE", "reason": "The strength model has not been trained yet."}
    cur = storm.get("current") or {}
    if cur.get("wind_kt") is None or cur.get("latitude") is None:
        return {"status": "INSUFFICIENT_DATA", "reason": "No current wind or position."}
    t0 = _t(cur["time"])
    lat, lon, wind = float(cur["latitude"]), float(cur["longitude"]), float(cur["wind_kt"])
    past = sorted([{"time": p["time"], "latitude": p["latitude"], "longitude": p["longitude"], "wind_kt": p.get("wind_kt")}
                   for p in storm.get("track") or []], key=lambda p: _t(p["time"]))
    m12, m24 = _interp(past, t0 - timedelta(hours=12)), _interp(past, t0 - timedelta(hours=24))
    ahead = [{"time": cur["time"], "latitude": lat, "longitude": lon, "wind_kt": wind}] + \
            [{"time": f["valid_time"], "latitude": f["latitude"], "longitude": f["longitude"], "wind_kt": f.get("wind_kt")}
             for f in storm.get("forecast") or []]
    p24, p48 = _interp(ahead, t0 + timedelta(hours=24)), _interp(ahead, t0 + timedelta(hours=48))
    if p24 is None:
        return {"status": "INSUFFICIENT_DATA", "reason": "The official forecast track does not reach 24 hours ahead."}
    try:
        env = live_environment(lat, lon, t0)
    except (requests.RequestException, KeyError, ValueError) as exc:
        return {"status": "ENVIRONMENT_UNAVAILABLE", "reason": f"Sea temperature and upper winds could not be fetched: {exc}"}

    def path_to(h: int) -> list[tuple[float, float]]:
        pts = [(lat, lon)]
        for k in range(6, h + 1, 6):
            p = _interp(ahead, t0 + timedelta(hours=k))
            if p:
                pts.append((p["latitude"], p["longitude"]))
        return pts

    x = features(project_root, wind_kt=wind, wind_m12=m12 and m12["wind_kt"], wind_m24=m24 and m24["wind_kt"],
                 lat=lat, lon=lon, lat_m12=m12 and m12["latitude"], lon_m12=m12 and m12["longitude"],
                 sst_c=env.get("sst_c"), u850=env.get("u850"), v850=env.get("v850"), u200=env.get("u200"),
                 v200=env.get("v200"), path24=path_to(24), path48=path_to(48), month=t0.month)
    X = np.array([x])
    f = dict(zip(FEATURES, x))
    points = []
    for lead in LEADS:
        m = bundle["models"].get(lead)
        if m is None or (lead == 48 and p48 is None):
            continue
        change = max(float(m["model"].predict(X)[0]), 15 - wind)
        lo = max(float(m["low"].predict(X)[0]), 15 - wind)
        hi = max(float(m["high"].predict(X)[0]), change)
        lo = min(lo, change)
        official = (p24 if lead == 24 else p48)["wind_kt"]
        points.append({"lead_hours": lead, "valid_time": (t0 + timedelta(hours=lead)).strftime("%Y-%m-%dT%H:%MZ"),
                       "wind_kt": round(wind + change), "change_kt": round(change),
                       "low_kt": round(wind + lo), "high_kt": round(wind + hi),
                       "official_wind_kt": None if official is None else round(official)})
    ri = bundle["models"].get("ri")
    rep = bundle["report"]
    lead24 = next((r for r in rep["leads"] if r["lead_hours"] == 24), None)
    first = points[0]["change_kt"] if points else 0
    return {"status": "AVAILABLE", "model_id": MODEL_ID, "model_version": MODEL_VERSION,
            "issued_at": t0.strftime("%Y-%m-%dT%H:%MZ"), "wind_kt": round(wind), "points": points,
            "rapid_intensification_chance": None if ri is None else round(float(ri.predict_proba(X)[0, 1]), 2),
            "rapid_intensification_base_rate": (lead24 or {}).get("ri", {}).get("base_rate"),
            "conditions": {"sst_c": None if not np.isfinite(f["sst_c"]) else round(f["sst_c"], 1),
                           "potential_kt": None if not np.isfinite(f["potential_kt"]) else round(f["potential_kt"]),
                           "max_possible_kt": None if not np.isfinite(f["sst_c"]) else round(mpi_kt(f["sst_c"])),
                           "shear_kt": None if not np.isfinite(f["shear_kt"]) else round(f["shear_kt"]),
                           "land_next_24h_pct": round(100 * f["land24"]),
                           "change_last_12h_kt": None if not np.isfinite(f["dv12"]) else round(f["dv12"])},
            "reasons": _explain(f, first),
            "skill": {"lead_24h": lead24, "lead_48h": next((r for r in rep["leads"] if r["lead_hours"] == 48), None),
                      "cases": rep["cases"], "storms": rep["storms"]},
            "source": "Open-Meteo GFS winds and ECMWF sea temperature + Ocean-Eye strength model",
            "note": "Research forecast; intensity is hard to predict. Follow the official agency forecast."}
