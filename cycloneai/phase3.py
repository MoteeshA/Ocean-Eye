"""Leakage-aware residual learning utilities for Phase 3."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold

from .baselines import (R_KM, _forecast_ll, constant_velocity, fit_ridge,
                        make_features, target_xy_km)
from .data import CycloneSequenceDataset, TrainOnlyStandardizer
from .netcdf_io import NETCDF_LOCK

HORIZONS = (6, 12, 24)
ALPHAS = (0.0, 0.25, 0.5, 0.75, 1.0)
CANDIDATES = ("residual_ridge", "residual_boosting", "analogue")


def grouped_folds(groups: np.ndarray, n_splits: int = 3):
    """Return deterministic GroupKFold row indices and assert storm isolation."""
    groups = np.asarray(groups)
    splitter = GroupKFold(n_splits=n_splits)
    folds = list(splitter.split(np.zeros(len(groups)), groups=groups))
    for fit_idx, held_idx in folds:
        if set(groups[fit_idx]) & set(groups[held_idx]):
            raise AssertionError("A storm appears on both sides of a grouped fold")
    return folds


def displacement_ne_km(anchor_lat: float, anchor_lon: float, lat: float, lon: float) -> np.ndarray:
    """Local tangent displacement [north,east] using mean-latitude longitude scale."""
    dlat = np.radians(float(lat) - float(anchor_lat))
    dlon = np.radians((float(lon) - float(anchor_lon) + 180.0) % 360.0 - 180.0)
    mean_lat = np.radians((float(lat) + float(anchor_lat)) / 2.0)
    return np.array([R_KM * dlat, R_KM * np.cos(mean_lat) * dlon])


def reconstruct_from_ne(anchor_lat: float, anchor_lon: float, north_km: float, east_km: float):
    """Invert mean-latitude local displacement and wrap longitude to [-180, 180)."""
    p0 = np.radians(float(anchor_lat))
    p1 = p0 + float(north_km) / R_KM
    mean_p = (p0 + p1) / 2.0
    l1 = np.radians(float(anchor_lon)) + float(east_km) / (R_KM * max(np.cos(mean_p), 1e-6))
    lon = (np.degrees(l1) + 180.0) % 360.0 - 180.0
    return float(np.degrees(p1)), float(lon)


def alpha_blend(baseline: np.ndarray, correction: np.ndarray, alpha: float) -> np.ndarray:
    if not 0 <= alpha <= 1:
        raise ValueError("alpha must be in [0, 1]")
    return np.asarray(baseline) + float(alpha) * np.asarray(correction)


def residual_target(actual: np.ndarray, baseline: np.ndarray) -> np.ndarray:
    """Residual is defined as observed target minus its baseline forecast."""
    return np.asarray(actual, dtype=float) - np.asarray(baseline, dtype=float)


def motion_features(item: dict) -> tuple[list[float], list[str]]:
    """Continuous interval vectors, speed/turn changes and accelerations."""
    tr = np.asarray(item["track"], dtype=float)
    hours = np.array([-18.0, -12.0, -6.0, 0.0])
    d = np.diff(tr[:, :2], axis=0)
    dt = np.diff(hours)
    v = d / dt[:, None]  # [north,east] km/h
    speed = np.linalg.norm(v, axis=1)
    unit = np.divide(v, speed[:, None], out=np.zeros_like(v), where=speed[:, None] > 1e-8)
    vals, names = [], []
    for j in range(3):
        vals += [float(d[j, 0]), float(d[j, 1]), float(speed[j]), float(unit[j, 0]), float(unit[j, 1])]
        names += [f"interval{j}_north_km", f"interval{j}_east_km", f"interval{j}_speed_kmh", f"interval{j}_heading_n", f"interval{j}_heading_e"]
    for j in range(2):
        dot = float(np.dot(unit[j], unit[j + 1]))
        cross = float(unit[j, 0] * unit[j + 1, 1] - unit[j, 1] * unit[j + 1, 0])
        vals += [dot, cross, float(speed[j + 1] - speed[j])]
        names += [f"turn{j}_heading_dot", f"turn{j}_heading_cross", f"speed_change{j}_kmh"]
    # Finite differences of velocity across adjacent 6-hour intervals.
    accel = np.diff(v, axis=0) / 6.0
    vals += [float(accel[-1, 0]), float(accel[-1, 1]), float(np.linalg.norm(accel[-1])),
             float(tr[-1, 2] - tr[0, 2]), float(tr[-1, 3] - tr[0, 3])]
    names += ["recent_accel_n_kmh2", "recent_accel_e_kmh2", "recent_accel_magnitude_kmh2", "wind_tendency_kt", "pressure_tendency_hpa"]
    return vals, names


def _satellite_frame_features(path: str, center_lat: float, center_lon: float) -> tuple[list[float], list[str]]:
    """Compact IR-only descriptive summaries; never treats visible imagery as continuous input."""
    import xarray as xr

    values, names = [], []
    channel_stats = []
    try:
        with NETCDF_LOCK, xr.open_dataset(path, decode_cf=True, mask_and_scale=True) as ds:
            lat = np.asarray(ds.lat.values, dtype=float)
            lon = np.asarray(ds.lon.values, dtype=float)
            yy, xx = np.meshgrid(lat, lon, indexing="ij")
            p1, p2 = np.radians(center_lat), np.radians(yy)
            dl = np.radians((xx - center_lon + 180) % 360 - 180)
            aa = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
            radius = 2 * R_KM * np.arctan2(np.sqrt(aa), np.sqrt(np.maximum(0.0, 1 - aa)))
            for channel in ("IRWIN", "IRWVP"):
                if channel not in ds:
                    a = np.full_like(radius, np.nan)
                else:
                    a = np.asarray(ds[channel].values, dtype=float).squeeze()
                    if a.shape != radius.shape:
                        a = np.full_like(radius, np.nan)
                valid = np.isfinite(a)
                stats = []
                if valid.any():
                    stats = [float(np.mean(a[valid])), float(np.std(a[valid])),
                             *[float(np.percentile(a[valid], q)) for q in (10, 50, 90)],
                             float(np.mean(a[valid] < 235.0))]
                else:
                    stats = [np.nan] * 6
                regions = []
                for region in (radius < 200.0, (radius >= 200.0) & (radius < 600.0), radius >= 600.0):
                    m = region & valid
                    regions.append(float(np.mean(a[m])) if m.any() else np.nan)
                ns_n = radius * 0 + (yy >= center_lat)
                ew_n = radius * 0 + (np.cos(np.radians(center_lat)) * dl >= 0)
                means = []
                for half in (ns_n.astype(bool), ~ns_n.astype(bool), ew_n.astype(bool), ~ew_n.astype(bool)):
                    m = half & valid
                    means.append(float(np.mean(a[m])) if m.any() else np.nan)
                stats += regions + [regions[0] - regions[2] if np.isfinite(regions[0]) and np.isfinite(regions[2]) else np.nan,
                                    means[0] - means[1] if np.isfinite(means[0]) and np.isfinite(means[1]) else np.nan,
                                    means[2] - means[3] if np.isfinite(means[2]) and np.isfinite(means[3]) else np.nan]
                channel_stats.append(stats)
                names.extend([f"{channel}_{n}" for n in ("mean_K", "std_K", "p10_K", "p50_K", "p90_K", "cold_fraction_lt235K", "inner_lt2deg_mean_K", "middle2to5deg_mean_K", "outer_gt5deg_mean_K", "inner_minus_outer_K", "north_minus_south_K", "east_minus_west_K")])
                values.extend(stats)
    except Exception:
        for channel in ("IRWIN", "IRWVP"):
            values.extend([np.nan] * 12)
            names.extend([f"{channel}_{n}" for n in ("mean_K", "std_K", "p10_K", "p50_K", "p90_K", "cold_fraction_lt235K", "inner_lt2deg_mean_K", "middle2to5deg_mean_K", "outer_gt5deg_mean_K", "inner_minus_outer_K", "north_minus_south_K", "east_minus_west_K")])
        channel_stats = [[np.nan] * 12, [np.nan] * 12]
    return values, names


def build_training_matrix(dataset: CycloneSequenceDataset, include_targets: bool = True, indices=None):
    """Build deterministic features and target arrays from the supplied split only."""
    from .baselines import make_features

    x_base, items = make_features(dataset, indices=indices)
    motion, satellite = [], []
    motion_names = None
    satellite_names = None
    # These rows are all from the explicitly supplied train partition.
    for item in items:
        mv, mn = motion_features(item)
        motion.append(mv)
        motion_names = mn
        obs = [dataset._obs.loc[sid] for sid in item["sample_ids"]]
        per_frame = [_satellite_frame_features(str(r.hursat_path), float(r.latitude), float(r.longitude)) for r in obs]
        flat = []
        frame_names = []
        for frame_no, (frame, names) in enumerate(per_frame):
            flat.extend(frame)
            frame_names.extend([f"frame{frame_no}_{name}" for name in names])
        # Temporal evolution of broad mean brightness and cold fraction only.
        for c in range(2):
            for stat, stat_name in ((0, "mean"), (5, "coldfrac")):
                for j in range(3):
                    flat.append(per_frame[j + 1][0][c * 12 + stat] - per_frame[j][0][c * 12 + stat]
                                if np.isfinite(per_frame[j + 1][0][c * 12 + stat]) and np.isfinite(per_frame[j][0][c * 12 + stat]) else np.nan)
                    frame_names.append(f"{('IRWIN','IRWVP')[c]}_{stat_name}_change{j}")
        satellite.append(flat)
        satellite_names = frame_names
        if include_targets:
            for lead in HORIZONS:
                target = item["targets"][f"{lead}h"]["values"]
                item.setdefault("target_lat", {})[lead] = float(target[0])
                item.setdefault("target_lon", {})[lead] = float(target[1])
                item.setdefault("target_wind", {})[lead] = float(target[2])
    x = np.column_stack([x_base, np.asarray(motion), np.asarray(satellite)])
    names = []
    for t in ("tminus18", "tminus12", "tminus6", "anchor"):
        names += [f"{t}_{n}" for n in ("relative_north_km", "relative_east_km", "wind_kt", "pressure_hpa")]
    names += ["wind_tendency_18h_kt", "pressure_tendency_18h_hpa"]
    env_one = ["sst_mean_C", "sst_std_C", "sst_north_south_half_diff_C", "sst_east_west_half_diff_C",
               "u850_ms", "u200_ms", "v850_ms", "v200_ms", "slp_mean_Pa", "slp_std_Pa",
               "shear_u_ms", "shear_v_ms", "shear_magnitude_ms", "eye_prob_pct", "eye_completeness", "odt84"]
    for t in ("tminus18", "tminus12", "tminus6", "anchor"):
        names += [f"{t}_{n}" for n in env_one]
    names += motion_names + satellite_names
    y_pos, y_wind, cv = {}, {}, {}
    for h in HORIZONS:
        pos = np.full((len(items), 2), np.nan)
        wind = np.full(len(items), np.nan)
        cv_ne = np.full((len(items), 2), np.nan)
        for i, item in enumerate(items):
            lat, lon, _ = constant_velocity(item, h)
            cv_ne[i] = displacement_ne_km(item["anchor_latitude"], item["anchor_longitude"], lat, lon)
            if include_targets and np.isfinite(item["target_lat"][h]) and np.isfinite(item["target_lon"][h]):
                pos[i] = displacement_ne_km(item["anchor_latitude"], item["anchor_longitude"], item["target_lat"][h], item["target_lon"][h])
            if include_targets:
                wind[i] = item["target_wind"][h]
        y_pos[h] = pos
        y_wind[h] = wind
        cv[h] = cv_ne
    return x, x_base, names, items, y_pos, y_wind, cv


def load_training_partition(root):
    """Single approved Phase-3 loader: the training-development partition only."""
    return CycloneSequenceDataset(root, split="train")


def fit_predict_ridge(x_fit, y_fit, x_pred, alpha=5.0):
    ok = np.isfinite(y_fit)
    if not ok.any():
        return np.full(len(x_pred), np.nan)
    _, pred = fit_ridge(x_fit[ok], y_fit[ok], x_pred, ["train"] * int(ok.sum()), alpha=alpha)
    return pred


def ridge_oof_predictions(x, y, groups, indices, n_splits=3):
    """Group OOF baseline prediction; returns value and fitting-storm provenance."""
    indices = np.asarray(indices, dtype=int)
    g = np.asarray(groups)[indices]
    unique = np.unique(g)
    folds = grouped_folds(g, min(n_splits, len(unique)))
    pred = np.full(len(indices), np.nan)
    provenance = {}
    for fit_local, hold_local in folds:
        fit_idx, hold_idx = indices[fit_local], indices[hold_local]
        fit_storms = set(np.asarray(groups)[fit_idx])
        held_storms = set(np.asarray(groups)[hold_idx])
        if fit_storms & held_storms:
            raise AssertionError("OOF ridge fit included a held-out storm")
        fit_ok = np.isfinite(y[fit_idx])
        pred[hold_local] = fit_predict_ridge(x[fit_idx][fit_ok], y[fit_idx][fit_ok], x[hold_idx], alpha=5.0)
        for idx in hold_idx:
            provenance[int(idx)] = ";".join(sorted(fit_storms))
    return pred, provenance


def fit_residual_model(kind: str, x_fit: np.ndarray, y_fit: np.ndarray, groups_fit: np.ndarray, k: int = 5):
    valid = np.isfinite(y_fit)
    xx, yy, gg = np.asarray(x_fit)[valid], np.asarray(y_fit)[valid], np.asarray(groups_fit)[valid]
    if kind == "residual_ridge":
        prep = TrainOnlyStandardizer().fit(xx, ["train"] * len(xx))
        z = prep.transform(xx)
        mean = float(np.mean(yy))
        coef = np.linalg.solve(z.T @ z + 10.0 * np.eye(z.shape[1]), z.T @ (yy - mean))
        return (kind, prep, mean, coef)
    if kind == "residual_boosting":
        model = HistGradientBoostingRegressor(max_iter=50, learning_rate=0.05, max_leaf_nodes=7,
                                              min_samples_leaf=20, l2_regularization=5.0,
                                              random_state=0, early_stopping=False)
        model.fit(xx, yy)
        return (kind, model)
    if kind == "analogue":
        prep = TrainOnlyStandardizer().fit(xx, ["train"] * len(xx))
        return (kind, prep, prep.transform(xx), yy.copy(), gg.copy(), int(k))
    raise ValueError(kind)


def predict_residual(model, x_pred: np.ndarray, query_storms: np.ndarray | None = None):
    kind = model[0]
    if kind == "residual_ridge":
        _, prep, mean, coef = model
        return mean + prep.transform(x_pred) @ coef
    if kind == "residual_boosting":
        return model[1].predict(x_pred)
    _, prep, zfit, yfit, gfit, k = model
    zq = prep.transform(x_pred)
    out = np.zeros(len(zq), dtype=float)
    for i, z in enumerate(zq):
        d = np.linalg.norm(zfit - z, axis=1)
        if query_storms is not None:
            allowed = gfit != query_storms[i]
            d = np.where(allowed, d, np.inf)
        finite = np.isfinite(d)
        idxs = np.flatnonzero(finite)[np.argsort(d[finite])[:min(k, int(finite.sum()))]]
        if not len(idxs):
            out[i] = 0.0
        elif d[idxs[0]] < 1e-12:
            exact = idxs[d[idxs] < 1e-12]
            out[i] = float(np.mean(yfit[exact]))
        else:
            w = 1.0 / np.maximum(d[idxs], 1e-12)
            out[i] = float(np.dot(w, yfit[idxs]) / w.sum())
    return out


def score_track(pred_ne: np.ndarray, actual_ne: np.ndarray, anchors: list[dict]):
    errs = []
    for i, item in enumerate(anchors):
        if np.isfinite(actual_ne[i]).all() and np.isfinite(pred_ne[i]).all():
            plat, plon = reconstruct_from_ne(item["anchor_latitude"], item["anchor_longitude"], *pred_ne[i])
            alat, alon = reconstruct_from_ne(item["anchor_latitude"], item["anchor_longitude"], *actual_ne[i])
            from .data import haversine_km
            errs.append(haversine_km(plat, plon, alat, alon))
        else:
            errs.append(np.nan)
    return np.asarray(errs)


def score_values(pred, actual):
    return np.asarray(pred, dtype=float) - np.asarray(actual, dtype=float)


def metric_summary(errors: np.ndarray, target: str):
    e = np.asarray(errors, dtype=float)
    e = e[np.isfinite(e)]
    if target == "track":
        return {"n": len(e), "mean": float(e.mean()) if len(e) else np.nan,
                "median": float(np.median(e)) if len(e) else np.nan,
                "p75": float(np.percentile(e, 75)) if len(e) else np.nan,
                "p90": float(np.percentile(e, 90)) if len(e) else np.nan,
                "rmse": float(np.sqrt(np.mean(e ** 2))) if len(e) else np.nan}
    return {"n": len(e), "mae": float(np.mean(np.abs(e))) if len(e) else np.nan,
            "rmse": float(np.sqrt(np.mean(e ** 2))) if len(e) else np.nan}


def distribution_summary(values: np.ndarray):
    a = np.asarray(values, dtype=float)
    a = a[np.isfinite(a)]
    return {"n": len(a), "mean": float(np.mean(a)) if len(a) else np.nan,
            "median": float(np.median(a)) if len(a) else np.nan,
            "std": float(np.std(a, ddof=1)) if len(a) > 1 else np.nan,
            **{f"p{q}": float(np.percentile(a, q)) if len(a) else np.nan for q in (10, 25, 75, 90)}}
