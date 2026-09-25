"""Train-only feature transforms and scientific environmental summaries."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json

import numpy as np
import pandas as pd
import xarray as xr

from .data import CycloneSequenceDataset, LEADS, OFFSETS
from .netcdf_io import NETCDF_LOCK

EARTH_KM = 6371.0088
SAT_CHANNELS = ("IRWIN", "IRWVP", "VSCHN")
SAT_SIZE = (229, 229)


def track_history_features(track: np.ndarray) -> np.ndarray:
    """Per frame: rel N/E km, kt, hPa, interval dN/dE km, speed km/h,
    heading sin/cos, wind tendency kt/6h, pressure tendency hPa/6h.
    Heading is a bearing clockwise from north represented continuously.
    """
    x = np.asarray(track, dtype=np.float32)
    out = np.zeros((4, 11), dtype=np.float32)
    out[:, :4] = x
    out[:, 4:] = np.nan  # interval-derived values are undefined at the first frame
    for i in range(1, 4):
        dn = x[i, 0] - x[i - 1, 0]
        de = x[i, 1] - x[i - 1, 1]
        speed = np.hypot(dn, de) / 6.0
        out[i, 4:7] = (dn, de, speed)
        if np.isfinite(speed) and speed > 1e-8:
            out[i, 7] = de / np.hypot(dn, de)  # sin(bearing)
            out[i, 8] = dn / np.hypot(dn, de)  # cos(bearing)
        out[i, 9] = x[i, 2] - x[i - 1, 2]
        out[i, 10] = x[i, 3] - x[i - 1, 3]
    return out


def local_displacement_km(anchor_lat: float, anchor_lon: float,
                          future_lat: float, future_lon: float) -> np.ndarray:
    """Return [east_km, north_km] tangent-plane offsets; wraps dateline."""
    dlat = np.radians(future_lat - anchor_lat)
    dlon = np.radians((future_lon - anchor_lon + 180) % 360 - 180)
    mean_lat = np.radians((future_lat + anchor_lat) / 2)
    north = EARTH_KM * dlat
    east = EARTH_KM * np.cos(mean_lat) * dlon
    return np.asarray([east, north], dtype=np.float32)


def displacement_to_latlon(anchor_lat: float, anchor_lon: float,
                           east_km: float, north_km: float) -> tuple[float, float]:
    """Approximate inverse tangent-plane map, accurate over these short leads."""
    lat = anchor_lat + np.degrees(north_km / EARTH_KM)
    lon = anchor_lon + np.degrees(east_km / (EARTH_KM * max(np.cos(np.radians(anchor_lat)), 1e-8)))
    return float(lat), float((lon + 180) % 360 - 180)


def pad_satellite_frame(values: np.ndarray, mask: np.ndarray,
                       output_shape: tuple[int, int] = SAT_SIZE) -> tuple[np.ndarray, np.ndarray]:
    """Bottom/right pad a 2D channel without resampling or altering valid pixels."""
    a = np.asarray(values, dtype=np.float32)
    m = np.asarray(mask, dtype=bool)
    if a.shape != m.shape or a.ndim != 2:
        raise ValueError("channel values and mask must be matching 2D arrays")
    oh, ow = output_shape
    if a.shape[0] > oh or a.shape[1] > ow:
        raise ValueError(f"crop {a.shape} exceeds fixed padded shape {output_shape}")
    out = np.zeros(output_shape, np.float32)
    out_mask = np.zeros(output_shape, bool)
    out[:a.shape[0], :a.shape[1]] = np.where(m, a, 0.0)
    out_mask[:a.shape[0], :a.shape[1]] = m
    return out, out_mask


def solar_daylight_proxy(timestamp, longitude: float) -> bool:
    """Rough local-solar-time flag (06:00–18:00), not a solar-elevation model."""
    stamp = pd.Timestamp(timestamp)
    hour = (stamp.hour + stamp.minute / 60 + float(longitude) / 15.0) % 24
    return 6 <= hour < 18


def visible_mask_with_daylight(mask: np.ndarray, is_daylight: bool) -> np.ndarray:
    """Suppress visible reflectance outside the rough daylight proxy."""
    valid = np.asarray(mask, dtype=bool)
    return valid.copy() if is_daylight else np.zeros_like(valid, dtype=bool)


def _finite_stats(a: np.ndarray) -> tuple[float, float, float, float]:
    v = np.asarray(a, dtype=float)
    v = v[np.isfinite(v)]
    if not len(v):
        return (np.nan,) * 4
    return float(v.mean()), float(v.min()), float(v.max()), float(v.std())


def _half_difference(a: np.ndarray, coords: np.ndarray, axis: int) -> float:
    c = np.asarray(coords, dtype=float)
    mid = np.nanmedian(c)
    lo = np.take(a, np.where(c <= mid)[0], axis=axis)
    hi = np.take(a, np.where(c > mid)[0], axis=axis)
    return _finite_stats(hi)[0] - _finite_stats(lo)[0]


ENV_FEATURE_NAMES = (
    "sst_nearest_c", "sst_mean_c", "sst_min_c", "sst_max_c", "sst_std_c",
    "sst_north_south_half_difference_c", "sst_east_west_half_difference_c",
    "u850_mean_ms", "v850_mean_ms", "u200_mean_ms", "v200_mean_ms",
    "shear_u_200_minus_850_ms", "shear_v_200_minus_850_ms", "shear_magnitude_ms",
    "slp_nearest_pa", "slp_mean_pa", "slp_min_pa", "slp_max_pa", "slp_std_pa",
)


def environmental_summary(row: pd.Series) -> np.ndarray:
    """19 compact descriptors of each already-cropped native-grid sample."""
    lat, lon = float(row.latitude), float(row.longitude)
    values: list[float] = []
    try:
        with NETCDF_LOCK, xr.open_dataset(row.sst_path, decode_cf=True, mask_and_scale=True) as ds:
            da = ds["sst"].squeeze(drop=True)
            a = np.asarray(da.values, dtype=float)
            lats, lons = np.asarray(ds.lat.values, float), np.asarray(ds.lon.values, float)
            ilat, ilon = int(np.argmin(abs(lats - lat))), int(np.argmin(abs(lons - lon)))
            values.extend([float(a[ilat, ilon]) if np.isfinite(a[ilat, ilon]) else np.nan, *_finite_stats(a),
                           _half_difference(a, lats, 0), _half_difference(a, lons, 1)])
    except Exception:
        values.extend([np.nan] * 7)
    try:
        with NETCDF_LOCK, xr.open_dataset(row.wind_path, decode_cf=True, mask_and_scale=True) as ds:
            levels = np.asarray(ds.level.values, float)
            indices = {p: int(np.argmin(abs(levels - p))) for p in (850, 200)}
            uv = {}
            for var in ("u_wind", "v_wind"):
                for level in (850, 200):
                    arr = np.asarray(ds[var].isel(level=indices[level]).values, float)
                    uv[(var, level)] = arr
                    values.append(_finite_stats(arr)[0])
            du = _finite_stats(uv[("u_wind", 200)] - uv[("u_wind", 850)])[0]
            dv = _finite_stats(uv[("v_wind", 200)] - uv[("v_wind", 850)])[0]
            values.extend([du, dv, float(np.hypot(du, dv))])
            slp = np.asarray(ds.slp.values, float)
            lats, lons = np.asarray(ds.lat.values, float), np.asarray(ds.lon.values, float)
            ilat, ilon = int(np.argmin(abs(lats - lat))), int(np.argmin(abs(lons - lon)))
            smean, smin, smax, sstd = _finite_stats(slp)
            values.extend([float(slp[ilat, ilon]) if np.isfinite(slp[ilat, ilon]) else np.nan,
                           smean, smin, smax, sstd])
    except Exception:
        values.extend([np.nan] * 12)
    return np.asarray(values, dtype=np.float32)


class TrainOnlyNormalizer:
    """Feature normalization with median imputation and missing flags.

    The storm IDs are checked against a split map on every fit. Transform never
    updates statistics and returns standardized values plus missing indicators.
    """
    def __init__(self, append_missing_indicators: bool = True):
        self.append_missing_indicators = append_missing_indicators
        self.median = self.mean = self.scale = None

    def fit(self, values: np.ndarray, storm_ids: list[str], split_map: dict[str, str]):
        if len(storm_ids) != len(values) or not storm_ids:
            raise ValueError("fit needs aligned training rows and storm IDs")
        if any(split_map.get(str(s)) != "train" for s in storm_ids):
            raise ValueError("Normalizer fit may use training storms only")
        x = np.asarray(values, dtype=np.float64).reshape(-1, values.shape[-1])
        self.median = np.asarray([np.median(c[np.isfinite(c)]) if np.isfinite(c).any() else 0.0 for c in x.T])
        filled = np.where(np.isfinite(x), x, self.median)
        self.mean = filled.mean(axis=0)
        self.scale = filled.std(axis=0)
        self.scale[self.scale == 0] = 1.0
        return self

    def transform(self, values: np.ndarray) -> np.ndarray:
        if self.mean is None:
            raise RuntimeError("Normalizer must be fitted first")
        original = np.asarray(values, dtype=np.float32)
        shape = original.shape
        x = original.reshape(-1, shape[-1])
        missing = ~np.isfinite(x)
        filled = np.where(missing, self.median, x)
        normalized = (filled - self.mean) / self.scale
        if self.append_missing_indicators:
            normalized = np.concatenate([normalized, missing.astype(np.float32)], axis=1)
        return normalized.reshape(*shape[:-1], normalized.shape[-1]).astype(np.float32)

    def state_dict(self) -> dict:
        if self.mean is None:
            raise RuntimeError("Normalizer must be fitted first")
        return {"median": self.median.tolist(), "mean": self.mean.tolist(),
                "scale": self.scale.tolist(), "append_missing_indicators": self.append_missing_indicators}


@dataclass
class PreparedSplits:
    train_track: np.ndarray
    val_track: np.ndarray
    train_env: np.ndarray
    val_env: np.ndarray
    train_y: np.ndarray
    val_y: np.ndarray
    train_mask: np.ndarray
    val_mask: np.ndarray
    train_items: list[dict]
    val_items: list[dict]
    track_normalizer: TrainOnlyNormalizer
    env_normalizer: TrainOnlyNormalizer
    target_mean: np.ndarray
    target_scale: np.ndarray
    train_observations: list[pd.Series]
    val_observations: list[pd.Series]
    satellite_bank: np.ndarray | None = None
    train_satellite_index: np.ndarray | None = None
    val_satellite_index: np.ndarray | None = None
    satellite_stats: dict | None = None
    satellite_audit: pd.DataFrame | None = None


def _make_split_inputs(dataset: CycloneSequenceDataset):
    items, tracks, envs, ys, masks, obs_sets = [], [], [], [], [], []
    obs_by_id = dataset._obs
    for i in range(len(dataset)):
        item = dataset[i]
        samples = [obs_by_id.loc[sid] for sid in item["sample_ids"]]
        track = track_history_features(item["track"])
        env = np.stack([environmental_summary(r) for r in samples])
        target = np.full((3, 3), np.nan, dtype=np.float32)
        for hidx, lead in enumerate((6, 12, 24)):
            seq = dataset.sequences.iloc[i]
            if np.isfinite(seq[f"future_latitude_{lead}h"]) and np.isfinite(seq[f"future_longitude_{lead}h"]):
                dxdy = local_displacement_km(item["anchor_latitude"], item["anchor_longitude"],
                                               seq[f"future_latitude_{lead}h"], seq[f"future_longitude_{lead}h"])
                target[hidx, :2] = dxdy
            if np.isfinite(seq[f"future_wind_speed_kt_{lead}h"]):
                target[hidx, 2] = float(seq[f"future_wind_speed_kt_{lead}h"])
        items.append(item); tracks.append(track); envs.append(env); ys.append(target); masks.append(np.isfinite(target)); obs_sets.append(samples)
    return items, np.asarray(tracks), np.asarray(envs), np.asarray(ys), np.asarray(masks), obs_sets


def _load_satellite_frames(train_ds, val_ds):
    """Load only train/validation frame crops; pad to the observed common max.

    Padding is bottom/right-only (no resampling); mask=0 marks padding and missing
    source pixels. The observed phase-2 crop maximum is expected to be 229×229.
    """
    split_datasets = {"train": train_ds, "validation": val_ds}
    ids_by_split = {}
    obs_rows = {}
    for split, ds in split_datasets.items():
        ids = []
        for i in range(len(ds)):
            item = ds[i]
            ids.extend(item["sample_ids"])
        ids_by_split[split] = ids
        for sid, row in ds._obs.iterrows():
            obs_rows[str(sid)] = row
    unique_ids = list(dict.fromkeys(ids_by_split["train"] + ids_by_split["validation"]))
    # Determine max H/W from input examples only. Inspection never opens test crops.
    shapes = {}
    for sid in unique_ids:
        row = obs_rows[sid]
        with NETCDF_LOCK, xr.open_dataset(row.hursat_path) as ds:
            shapes[sid] = (int(ds.sizes["lat"]), int(ds.sizes["lon"]))
    height = max(SAT_SIZE[0], max(v[0] for v in shapes.values()))
    width = max(SAT_SIZE[1], max(v[1] for v in shapes.values()))
    hpos = {sid: i for i, sid in enumerate(unique_ids)}
    bank = np.zeros((len(unique_ids), 6, height, width), dtype=np.float32)
    raw_audit = {}
    for sid in unique_ids:
        row = obs_rows[sid]
        values, masks = [], []
        with NETCDF_LOCK, xr.open_dataset(row.hursat_path, decode_cf=True, mask_and_scale=True) as ds:
            h, w = int(ds.sizes["lat"]), int(ds.sizes["lon"])
            for cidx, channel in enumerate(SAT_CHANNELS):
                if channel in ds:
                    a = np.asarray(ds[channel].values, dtype=np.float32).squeeze()
                    m = np.isfinite(a)
                else:
                    a = np.full((h, w), np.nan, np.float32)
                    m = np.zeros((h, w), bool)
                values.append(a); masks.append(m)
        is_day = solar_daylight_proxy(row.timestamp, row.longitude)
        raw_audit[sid] = (is_day, [float(m.mean()) for m in masks], [bool(m.any()) for m in masks])
        # Visible reflectance is only supplied to the CNN under the rough local
        # solar-day proxy; at night its channel mask is forced false (raw arrays
        # remain untouched on disk), preventing nighttime values being read as
        # daylight structure.
        if not is_day:
            masks[2] = visible_mask_with_daylight(masks[2], is_daylight=False)
        # Preserve original pixels and put any odd extra padding on bottom/right.
        for cidx in range(3):
            padded, padded_mask = pad_satellite_frame(values[cidx], masks[cidx], (height, width))
            bank[hpos[sid], cidx] = padded
            bank[hpos[sid], cidx + 3] = padded_mask.astype(np.float32)
    # Train-only per-channel mean/std across unique training frames and valid pixels.
    train_ids = list(dict.fromkeys(ids_by_split["train"]))
    stats = {}
    for cidx, channel in enumerate(SAT_CHANNELS):
        mask = np.stack([bank[hpos[sid], cidx + 3] > 0 for sid in train_ids])
        vals = np.stack([bank[hpos[sid], cidx] for sid in train_ids])
        v = vals[mask]
        mean = float(v.mean()) if len(v) else 0.0
        scale = float(v.std()) if len(v) else 1.0
        if scale <= 0 or not np.isfinite(scale): scale = 1.0
        stats[channel] = {"mean": mean, "scale": scale, "valid_train_pixels": int(mask.sum())}
        for sid in unique_ids:
            m = bank[hpos[sid], cidx + 3] > 0
            bank[hpos[sid], cidx] = np.where(m, (bank[hpos[sid], cidx] - mean) / scale, 0.0)
    # Build a small audit table weighted by input frame occurrences (windows),
    # plus separately provide pixel validity and day/night availability.
    audit_rows = []
    for split in split_datasets:
        ids = ids_by_split[split]
        for cidx, channel in enumerate(SAT_CHANNELS):
            denom = sum(shapes[sid][0] * shapes[sid][1] for sid in ids)
            valid = sum(float(bank[hpos[sid], cidx + 3, :shapes[sid][0], :shapes[sid][1]].sum()) for sid in ids)
            for daylight in ("day", "night"):
                group = []
                for sid in ids:
                    row = obs_rows[sid]
                    is_day = raw_audit[sid][0]
                    if ("day" if is_day else "night") != daylight:
                        continue
                    mask = bank[hpos[sid], cidx + 3, :shapes[sid][0], :shapes[sid][1]] > 0
                    group.append((raw_audit[sid][1][cidx], raw_audit[sid][2][cidx], float(mask.mean()), bool(mask.any())))
                audit_rows.append({"split": split, "channel": channel, "daylight_proxy": daylight,
                                   "input_frames": len(group), "raw_channel_present_frames": sum(r[1] for r in group),
                                   "model_channel_present_frames": sum(r[3] for r in group),
                                   "mean_raw_valid_pixel_percent": 100 * float(np.mean([r[0] for r in group])) if group else np.nan,
                                   "mean_model_valid_pixel_percent": 100 * float(np.mean([r[2] for r in group])) if group else np.nan,
                                   "all_frames_model_valid_pixel_percent": 100 * valid / denom if denom else np.nan})
    indices = {s: np.asarray([[hpos[sid] for sid in ids[i:i+4]] for i in range(0, len(ids), 4)], dtype=np.int64)
               for s, ids in ids_by_split.items()}
    return bank, indices, stats, pd.DataFrame(audit_rows), (height, width)


def prepare_splits(root: Path | str, with_satellite: bool = True) -> PreparedSplits:
    train_ds = CycloneSequenceDataset(root, split="train")
    val_ds = CycloneSequenceDataset(root, split="validation")
    train_items, train_track_raw, train_env_raw, train_y_raw, train_mask, train_obs = _make_split_inputs(train_ds)
    val_items, val_track_raw, val_env_raw, val_y_raw, val_mask, val_obs = _make_split_inputs(val_ds)
    split_map = dict(zip(train_ds.splits.storm_id.astype(str), train_ds.splits.split.astype(str)))
    train_storms = [str(x["storm_id"]) for x in train_items]
    track_norm = TrainOnlyNormalizer().fit(train_track_raw, train_storms, split_map)
    env_norm = TrainOnlyNormalizer().fit(train_env_raw, train_storms, split_map)
    train_track = track_norm.transform(train_track_raw)
    val_track = track_norm.transform(val_track_raw)
    train_env = env_norm.transform(train_env_raw)
    val_env = env_norm.transform(val_env_raw)
    target_mean = np.zeros((3, 3), dtype=np.float32)
    target_scale = np.ones((3, 3), dtype=np.float32)
    for h in range(3):
        for k in range(3):
            values = train_y_raw[:, h, k][train_mask[:, h, k]]
            target_mean[h, k] = float(values.mean()) if len(values) else 0.0
            scale = float(values.std()) if len(values) else 1.0
            target_scale[h, k] = scale if scale > 0 and np.isfinite(scale) else 1.0
    train_y = np.where(train_mask, (train_y_raw - target_mean) / target_scale, 0.0).astype(np.float32)
    val_y = np.where(val_mask, (val_y_raw - target_mean) / target_scale, 0.0).astype(np.float32)
    result = PreparedSplits(train_track, val_track, train_env, val_env, train_y, val_y,
                            train_mask, val_mask, train_items, val_items, track_norm, env_norm,
                            target_mean, target_scale, train_obs, val_obs)
    if with_satellite:
        bank, indices, stats, audit, _ = _load_satellite_frames(train_ds, val_ds)
        result.satellite_bank, result.train_satellite_index, result.val_satellite_index = bank, indices["train"], indices["validation"]
        result.satellite_stats, result.satellite_audit = stats, audit
    return result
