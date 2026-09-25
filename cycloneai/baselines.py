"""Train-only tabular baseline and deterministic physical baselines."""
from __future__ import annotations

import numpy as np
import pandas as pd
import xarray as xr

from .data import CycloneSequenceDataset, LEADS, OFFSETS, TrainOnlyStandardizer, haversine_km
from .netcdf_io import NETCDF_LOCK

R_KM = 6371.0088


def _finite_mean(a) -> float:
    a = np.asarray(a, dtype=float)
    a = a[np.isfinite(a)]
    return float(a.mean()) if len(a) else np.nan


def _environment_summary(row) -> list[float]:
    """Per-frame native-grid summaries; no resampling or spatial interpolation."""
    vals = []
    # SST summaries over the already cropped ±8° native 0.25° product.
    try:
        with NETCDF_LOCK, xr.open_dataset(row.sst_path) as ds:
            a = np.asarray(ds.sst.values, dtype=float).squeeze()
            lat_axis = ds.sst.dims.index("lat")
            lon_axis = ds.sst.dims.index("lon")
            vals.extend([_finite_mean(a), float(np.nanstd(a)) if np.isfinite(a).any() else np.nan])
            # Broad north-south / east-west half-crop differences (°C); descriptive, not a local gradient diagnostic.
            lat_half = np.array_split(np.arange(a.shape[lat_axis]), 2)
            lon_half = np.array_split(np.arange(a.shape[lon_axis]), 2)
            north_south = np.take(a, lat_half[-1], axis=lat_axis)
            north_south0 = np.take(a, lat_half[0], axis=lat_axis)
            east_west = np.take(a, lon_half[-1], axis=lon_axis)
            east_west0 = np.take(a, lon_half[0], axis=lon_axis)
            vals.extend([_finite_mean(north_south) - _finite_mean(north_south0),
                         _finite_mean(east_west) - _finite_mean(east_west0)])
    except Exception:
        vals.extend([np.nan] * 4)
    try:
        with NETCDF_LOCK, xr.open_dataset(row.wind_path) as ds:
            lev = np.asarray(ds.level.values, dtype=float)
            for name in ("u_wind", "v_wind"):
                for pressure in (850, 200):
                    idx = int(np.argmin(np.abs(lev - pressure)))
                    vals.append(_finite_mean(ds[name].isel(level=idx).values))
            slp = np.asarray(ds.slp.values, dtype=float)
            vals.extend([_finite_mean(slp), float(np.nanstd(slp)) if np.isfinite(slp).any() else np.nan])
    except Exception:
        vals.extend([np.nan] * 6)
    # 200–850 hPa environmental shear vector and magnitude (m/s).
    u850, u200, v850, v200 = vals[4], vals[5], vals[6], vals[7]
    du, dv = u200 - u850, v200 - v850
    vals.extend([du, dv, float(np.hypot(du, dv))])
    return vals


def make_features(dataset: CycloneSequenceDataset, indices=None) -> tuple[np.ndarray, list[dict]]:
    rows = []
    x = []
    for i in (range(len(dataset)) if indices is None else indices):
        item = dataset[i]
        obs_rows = [dataset._obs.loc[sid] for sid in item["sample_ids"]]
        track = item["track"]
        # History vectors in local km relative to anchor, wind (kt), pressure (hPa).
        feat = list(track.reshape(-1))
        feat.extend([track[-1, 2] - track[0, 2], track[-1, 3] - track[0, 3]])
        # Compact covariates retained at each input time; all input timestamps are <= anchor.
        for r in obs_rows:
            feat.extend(_environment_summary(r))
            feat.extend([r.hursat_eye_prob_pct, r.hursat_eye_completeness, r.hursat_odt84])
        rows.append(item)
        x.append(feat)
    return np.asarray(x, dtype=float), rows


def target_xy_km(row: dict, lead: int) -> np.ndarray:
    lat, lon = float(row["anchor_latitude"]), float(row["anchor_longitude"])
    outlat = float(row["target_lat"][lead]); outlon = float(row["target_lon"][lead])
    dlat = np.radians(outlat - lat)
    dlon = np.radians(outlon - lon)
    meanlat = np.radians((outlat + lat) / 2)
    return np.array([R_KM * dlat, R_KM * np.cos(meanlat) * dlon])


def _forecast_ll(lat: float, lon: float, north_km: float, east_km: float) -> tuple[float, float]:
    p = np.radians(lat)
    p2 = p + north_km / R_KM
    l2 = np.radians(lon) + east_km / (R_KM * max(np.cos(p), 1e-6))
    return float(np.degrees(p2)), float((np.degrees(l2) + 180) % 360 - 180)


def persistence(row: dict, lead: int) -> tuple[float, float, float]:
    return float(row["anchor_latitude"]), float(row["anchor_longitude"]), float(row["track"][-1, 2])


def constant_velocity(row: dict, lead: int) -> tuple[float, float, float]:
    # Fit local tangent-plane displacement against all four known input times.
    lat, lon = row["anchor_latitude"], row["anchor_longitude"]
    y_north, y_east = row["track"][:, 0], row["track"][:, 1]
    hours = np.asarray(OFFSETS, dtype=float)
    speed_n = np.polyfit(hours, y_north, 1)[0]
    speed_e = np.polyfit(hours, y_east, 1)[0]
    outlat, outlon = _forecast_ll(lat, lon, speed_n * lead, speed_e * lead)
    return outlat, outlon, float(row["track"][-1, 2])


def metrics(pred: list[tuple[float, float, float]], rows: list[dict], lead: int) -> dict:
    pos_err, wind_err = [], []
    for p, r in zip(pred, rows):
        tlat, tlon = r["target_lat"][lead], r["target_lon"][lead]
        if np.isfinite(tlat) and np.isfinite(tlon):
            pos_err.append(haversine_km(p[0], p[1], tlat, tlon))
        tw = r["target_wind"][lead]
        if np.isfinite(tw):
            wind_err.append(p[2] - tw)
    pe = np.asarray(pos_err); we = np.asarray(wind_err)
    return {"position_n": len(pe), "track_mean_km": float(pe.mean()) if len(pe) else np.nan,
            "track_median_km": float(np.median(pe)) if len(pe) else np.nan,
            "track_rmse_km": float(np.sqrt(np.mean(pe ** 2))) if len(pe) else np.nan,
            "track_p50_km": float(np.percentile(pe, 50)) if len(pe) else np.nan,
            "track_p75_km": float(np.percentile(pe, 75)) if len(pe) else np.nan,
            "track_p90_km": float(np.percentile(pe, 90)) if len(pe) else np.nan,
            "wind_n": len(we), "wind_mae_kt": float(np.mean(np.abs(we))) if len(we) else np.nan,
            "wind_rmse_kt": float(np.sqrt(np.mean(we ** 2))) if len(we) else np.nan}


def fit_ridge(x_train: np.ndarray, y_train: np.ndarray, x_val: np.ndarray,
              train_splits: list[str], alpha: float = 5.0) -> np.ndarray:
    prep = TrainOnlyStandardizer().fit(x_train, train_splits)
    a, b = prep.transform(x_train), prep.transform(x_val)
    # Fixed alpha, no validation/test fitting or hyperparameter search.
    y_mean = float(np.mean(y_train))
    coef = np.linalg.solve(a.T @ a + alpha * np.eye(a.shape[1]), a.T @ (y_train - y_mean))
    return prep, y_mean + (b @ coef)


def per_storm_metrics(model: str, lead: int, predictions: list[tuple[float, float, float]], rows: list[dict]) -> list[dict]:
    result = []
    for storm in sorted({r["storm_id"] for r in rows}):
        indices = [i for i, r in enumerate(rows) if r["storm_id"] == storm]
        m = metrics([predictions[i] for i in indices], [rows[i] for i in indices], lead)
        result.append({"model": model, "horizon_hours": lead, "storm_id": storm, "storm_name": rows[indices[0]]["storm_name"], **m})
    return result


def run_baselines(root) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    train_ds = CycloneSequenceDataset(root, split="train")
    val_ds = CycloneSequenceDataset(root, split="validation")
    x_train, train_rows = make_features(train_ds)
    x_val, val_rows = make_features(val_ds)
    def enrich(ds, items):
        for item in items:
            seq = ds.sequences[ds.sequences.sequence_id == item["sequence_id"]].iloc[0]
            item["target_lat"] = {h: float(seq[f"future_latitude_{h}h"]) for h in LEADS}
            item["target_lon"] = {h: float(seq[f"future_longitude_{h}h"]) for h in LEADS}
            item["target_wind"] = {h: float(seq[f"future_wind_speed_kt_{h}h"]) for h in LEADS}
    enrich(train_ds, train_rows); enrich(val_ds, val_rows)
    aggregate, per_storm = [], []
    for lead in LEADS:
        for name, fn in (("persistence", persistence), ("constant_velocity", constant_velocity)):
            pred = [fn(r, lead) for r in val_rows]
            m = metrics(pred, val_rows, lead)
            aggregate.append({"model": name, "horizon_hours": lead, "split": "validation", **m})
            per_storm.extend(per_storm_metrics(name, lead, pred, val_rows))
        # Tabular ridge targets are east/north displacement in km and wind in kt.
        train_targets = {"north": [], "east": [], "wind": []}
        for r in train_rows:
            okpos = np.isfinite(r["target_lat"][lead]) and np.isfinite(r["target_lon"][lead])
            if okpos:
                xy = target_xy_km(r, lead); train_targets["north"].append(xy[0]); train_targets["east"].append(xy[1])
            else:
                train_targets["north"].append(np.nan); train_targets["east"].append(np.nan)
            train_targets["wind"].append(r["target_wind"][lead])
        val_preds = []
        fitted = {}
        for col, values in train_targets.items():
            y = np.asarray(values, dtype=float); valid = np.isfinite(y)
            prep, coefs = fit_ridge(x_train[valid], y[valid], x_val, ["train"] * int(valid.sum()))
            fitted[col] = (prep, coefs)
        for j, r in enumerate(val_rows):
            lat0, lon0 = r["anchor_latitude"], r["anchor_longitude"]
            n = float(fitted["north"][1][j]); e = float(fitted["east"][1][j]); w = float(fitted["wind"][1][j])
            lat, lon = _forecast_ll(lat0, lon0, n, e)
            val_preds.append((lat, lon, w))
        m = metrics(val_preds, val_rows, lead)
        aggregate.append({"model": "tabular_ridge", "horizon_hours": lead, "split": "validation", **m})
        per_storm.extend(per_storm_metrics("tabular_ridge", lead, val_preds, val_rows))
    return pd.DataFrame(aggregate), pd.DataFrame(per_storm), {"train_sequences": len(train_ds), "validation_sequences": len(val_ds), "feature_count": x_train.shape[1]}
