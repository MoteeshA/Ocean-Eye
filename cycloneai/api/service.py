"""Historical replay and visualization products with a strict truth boundary."""
from __future__ import annotations

import base64
import functools
import json
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

from cycloneai.baselines import _environment_summary, constant_velocity, fit_ridge, make_features
from cycloneai.data import CycloneSequenceDataset, TrainOnlyStandardizer, haversine_km
from cycloneai.phase3 import build_training_matrix
from cycloneai.netcdf_io import NETCDF_LOCK

LEADS = (6, 12, 24)
CHANNEL_META = {
    "IRWIN": {"unit_fallback": "K", "display_range": [190.0, 310.0], "palette": "thermal"},
    "IRWVP": {"unit_fallback": "K", "display_range": [190.0, 270.0], "palette": "water_vapour"},
    "VSCHN": {"unit_fallback": "reflectance (source unit)", "display_range": [0.0, 1.0], "palette": "gray"},
}


def _json_number(x):
    try:
        v = float(x)
        return v if np.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _array_product(values: np.ndarray) -> dict[str, Any]:
    a = np.asarray(values, dtype="<f4")
    mask = np.isfinite(a)
    clean = np.where(mask, a, 0).astype("<f4", copy=False)
    return {"shape": list(a.shape), "dtype": "float32-le", "encoding": "zlib+base64",
            "values": base64.b64encode(zlib.compress(clean.tobytes(), 6)).decode("ascii"),
            "mask_encoding": "packbits-little+base64", "valid_mask": base64.b64encode(np.packbits(mask.ravel(), bitorder="little").tobytes()).decode("ascii")}


class ReplayService:
    """Validation-only replay. Forecast process never loads target columns."""
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.replay_ds = CycloneSequenceDataset(self.root, split="validation", include_targets=False)
        self.train_ds = CycloneSequenceDataset(self.root, split="train", include_targets=True)
        self._sequence = {str(r.sequence_id): i for i, r in self.replay_ds.sequences.iterrows()}
        self._storm_names = {str(r.storm_id): str(r.storm_name) for _, r in self.replay_ds.sequences.drop_duplicates("storm_id").iterrows()}
        self._train_cache = None
        self._uncertainty_cache = None
        self._query_cache = {}

    @staticmethod
    def _normalize_time(value: str) -> str:
        t = pd.to_datetime(value, utc=True, errors="raise")
        return t.isoformat().replace("+00:00", "Z")

    def _index(self, storm_id: str, timestamp: str) -> int:
        stamp = pd.Timestamp(self._normalize_time(timestamp))
        rows = self.replay_ds.sequences
        found = rows[(rows.storm_id.astype(str) == str(storm_id)) & (pd.to_datetime(rows.anchor_timestamp, utc=True) == stamp)]
        if found.empty:
            raise KeyError("No ready validation replay exists for that storm and anchor time")
        return self._sequence[str(found.iloc[0].sequence_id)]

    def _item(self, idx: int, fields: bool = False) -> dict:
        item = self.replay_ds[idx]
        if fields:
            item = self.replay_ds.__getitem__(idx, include_fields=True)
        return item

    def _training(self):
        if self._train_cache is None:
            x, xbase, names, items, y_pos, y_wind, cv = build_training_matrix(self.train_ds, include_targets=True)
            prep = TrainOnlyStandardizer().fit(x, ["train"] * len(x))
            self._train_cache = {"x": x, "xbase": xbase, "names": names, "items": items, "y_pos": y_pos,
                                 "y_wind": y_wind, "cv": cv, "prep": prep,
                                 "z": prep.transform(x)}
        return self._train_cache

    def _query(self, idx: int):
        if idx not in self._query_cache:
            result = build_training_matrix(self.replay_ds, include_targets=False, indices=[idx])
            x, xbase, names, items, *_ = result
            if items[0].get("targets"):
                raise AssertionError("Forecast query unexpectedly included target fields")
            self._query_cache[idx] = (x, xbase, items[0])
        return self._query_cache[idx]

    def _uncertainty(self):
        if self._uncertainty_cache is None:
            path = self.root / "artifacts/evaluation/phase3_uncertainty_oof.csv"
            oof = pd.read_csv(path)
            result = {}
            for h in LEADS:
                part = oof[(oof.horizon_hours.eq(h)) & oof.error_quantile_percent.eq(80)].set_index("target")
                track_row, wind_row = part.loc["track"], part.loc["wind"]
                tq = float(track_row.empirical_radius_or_abs_error)
                wq = float(wind_row.empirical_radius_or_abs_error)
                track_n, wind_n = int(track_row.oof_n), int(wind_row.oof_n)
                result[h] = {
                    "track": {"method": "Training grouped-OOF 80th-percentile absolute constant-velocity error radius",
                              "radius_km": _json_number(tq), "percentile": 80,
                              "empirical_coverage_on_same_oof_rows": _json_number(track_row.coverage_on_same_oof_errors),
                              "sample_count": track_n, "coverage_note": "Descriptive coverage on the same OOF rows; not independent calibration or a confidence guarantee."},
                    "intensity": {"method": "Training grouped-OOF 80th-percentile absolute ridge wind error interval",
                                  "half_width_kt": _json_number(wq), "percentile": 80,
                                  "empirical_coverage_on_same_oof_rows": _json_number(wind_row.coverage_on_same_oof_errors),
                                  "sample_count": wind_n, "coverage_note": "Descriptive coverage on the same OOF rows; not independent calibration or a confidence guarantee."}}
            self._uncertainty_cache = result
        return self._uncertainty_cache

    def _forecasts(self, idx: int) -> dict:
        xfull, xbase, item = self._query(idx)
        train = self._training()
        out = {}
        for h in LEADS:
            lat, lon, _ = constant_velocity(item, h)
            out[h] = {"horizon_hours": h, "track": {"latitude": lat, "longitude": lon, "method": "constant_velocity"}}
            # Refit exactly the fixed alpha=5 train-only ridge model per horizon,
            # matching Phase 2. Missing target rows are excluded independently.
            y = np.asarray([float(self.train_ds.sequences.iloc[i][f"future_wind_speed_kt_{h}h"]) for i in range(len(self.train_ds))])
            valid = np.isfinite(y)
            prep, pred = fit_ridge(train["xbase"][valid], y[valid], xbase, ["train"] * int(valid.sum()), alpha=5.0)
            wind = float(pred[0])
            out[h]["intensity"] = {"wind_speed_kt": wind, "method": "train-fitted tabular ridge (alpha=5)"}
            out[h]["uncertainty"] = self._uncertainty()[h]
        current_wind = _json_number(item["track"][-1, 2])
        delta_24 = out[24]["intensity"]["wind_speed_kt"] - current_wind if current_wind is not None else None
        out[24]["intensity_trend_24h"] = ("strengthening" if delta_24 is not None and delta_24 > 5 else
                                                "weakening" if delta_24 is not None and delta_24 < -5 else
                                                "approximately steady" if delta_24 is not None else "unavailable")
        out[24]["intensity_change_24h_kt"] = delta_24
        return out

    def _observed_history(self, item: dict) -> list[dict]:
        obs = self.replay_ds.observations
        t = pd.to_datetime(obs.timestamp, utc=True)
        selected = obs[(obs.storm_id.astype(str) == str(item["storm_id"])) & (t <= pd.Timestamp(item["anchor_time"]))].copy()
        selected = selected.sort_values("timestamp")
        return [{"timestamp": self._normalize_time(r.timestamp), "latitude": _json_number(r.latitude),
                 "longitude": _json_number(r.longitude), "wind_speed_kt": _json_number(r.wind_speed_kt),
                 "pressure_hpa": _json_number(r.central_pressure_hpa)} for r in selected.itertuples(index=False)]

    def _current(self, item: dict) -> dict:
        tr = np.asarray(item["track"], float)
        dt = 6.0
        dn, de = tr[-1, 0] - tr[-2, 0], tr[-1, 1] - tr[-2, 1]
        speed_kmh = float(np.hypot(dn, de) / dt)
        heading = float((np.degrees(np.arctan2(de, dn)) + 360.0) % 360.0)
        return {"latitude": item["anchor_latitude"], "longitude": item["anchor_longitude"],
                "wind_speed_kt": _json_number(tr[-1, 2]), "pressure_hpa": _json_number(tr[-1, 3]),
                "movement_speed_kt": speed_kmh * 0.539957, "movement_direction_deg": heading}

    def _analogues(self, idx: int, limit: int = 5) -> list[dict]:
        train = self._training()
        x, _, query = self._query(idx)
        zq = train["prep"].transform(x)[0]
        dist = np.linalg.norm(train["z"] - zq, axis=1) / np.sqrt(train["z"].shape[1])
        order = np.argsort(dist)
        seen, result = set(), []
        for j in order:
            case = train["items"][int(j)]
            if case["storm_id"] in seen or case["storm_id"] == query["storm_id"]:
                continue
            seen.add(case["storm_id"])
            ts = pd.Timestamp(case["anchor_time"])
            future = {}
            for h in LEADS:
                # Candidate future evolution is allowed because candidates are training storms.
                lat, lon = case["target_lat"][h], case["target_lon"][h]
                future[f"+{h}h"] = {"latitude": _json_number(lat), "longitude": _json_number(lon),
                                     "wind_speed_kt": _json_number(case["target_wind"][h])}
            tr = np.asarray(case["track"])
            dn, de = tr[-1, 0] - tr[-2, 0], tr[-1, 1] - tr[-2, 1]
            movement_bearing = float((np.degrees(np.arctan2(de, dn)) + 360.0) % 360.0)
            result.append({"storm_id": case["storm_id"], "storm_name": case["storm_name"],
                           "year": ts.year, "timestamp": ts.isoformat(),
                           "current_at_match": {"latitude": case["anchor_latitude"], "longitude": case["anchor_longitude"],
                                                "wind_speed_kt": _json_number(tr[-1, 2]), "pressure_hpa": _json_number(tr[-1, 3]),
                                                "movement_speed_kmh": float(np.hypot(dn, de) / 6.0),
                                                "movement_direction_deg": movement_bearing},
                           "distance": float(dist[j]), "distance_definition": "Train-standardized Euclidean distance divided by sqrt(feature count)",
                           "similarity": float(1.0 / (1.0 + dist[j])), "subsequent_evolution": future})
            if len(result) >= limit:
                break
        return result

    def _frame_row(self, idx: int, timestamp: str | None = None):
        item = self._item(idx)
        frame_ts = timestamp or item["anchor_time"]
        obs = self.replay_ds.observations
        row = obs[(obs.storm_id.astype(str) == str(item["storm_id"])) & (pd.to_datetime(obs.timestamp, utc=True) == pd.Timestamp(self._normalize_time(frame_ts)))]
        if row.empty:
            raise KeyError("Satellite timestamp is not an indexed observation for this storm")
        return row.iloc[0]

    @functools.lru_cache(maxsize=24)
    def satellite(self, idx: int, timestamp: str, channel: str) -> dict:
        channel = channel.upper()
        if channel not in CHANNEL_META:
            raise ValueError("Channel must be IRWIN, IRWVP, or VSCHN")
        row = self._frame_row(idx, timestamp)
        path = str(row.hursat_path)
        with NETCDF_LOCK, xr.open_dataset(path, decode_cf=True, mask_and_scale=True) as ds:
            if channel not in ds:
                raise KeyError(f"{channel} is missing in this source frame")
            da = ds[channel]
            values = np.asarray(da.values, dtype=np.float32).squeeze()
            coords = {name: np.asarray(ds[name].values, dtype=float).squeeze().tolist() for name in ("lat", "lon") if name in ds}
            units = da.attrs.get("units") or CHANNEL_META[channel]["unit_fallback"]
        return {"storm_id": str(row.storm_id), "sample_id": str(row.sample_id), "timestamp": self._normalize_time(row.timestamp),
                "channel": channel, "units": str(units), "source": "NOAA HURSAT-B1 v06", "coordinates": coords,
                "display": {"range": CHANNEL_META[channel]["display_range"], "palette": CHANNEL_META[channel]["palette"]},
                "data": _array_product(values)}

    def structure(self, idx: int, timestamp: str) -> dict:
        sat = self.satellite(idx, timestamp, "IRWIN")
        row = self._frame_row(idx, timestamp)
        with NETCDF_LOCK, xr.open_dataset(str(row.hursat_path), decode_cf=True, mask_and_scale=True) as ds:
            temp = np.asarray(ds.IRWIN.values, dtype=np.float32).squeeze()
            lat = np.asarray(ds.lat.values, dtype=float).squeeze().tolist()
            lon = np.asarray(ds.lon.values, dtype=float).squeeze().tolist()
        structure = np.clip((280.0 - temp) / 80.0, 0.0, 1.0)
        structure[~np.isfinite(temp)] = np.nan
        return {"timestamp": sat["timestamp"], "storm_id": sat["storm_id"], "channel": "IRWIN", "raw_units": "K",
                "method": "relative convection index = clip((280 K - IRWIN brightness temperature) / 80 K, 0, 1)",
                "z_axis": "unitless relative IR convection structure index; not geometric cloud height",
                "structure_scale_options": [1, 5, 10, 20], "coordinates": {"lat": lat, "lon": lon},
                "raw_brightness_temperature": sat["data"], "structure_index": _array_product(structure)}

    def list_storms(self) -> list[dict]:
        seq = self.replay_ds.sequences
        out = []
        for storm_id, part in seq.groupby("storm_id", sort=True):
            out.append({"storm_id": str(storm_id), "storm_name": str(part.iloc[0].storm_name),
                        "replay_anchors": int(len(part)), "first_anchor": self._normalize_time(part.anchor_timestamp.min()),
                        "last_anchor": self._normalize_time(part.anchor_timestamp.max()), "split": "confirmation_validation"})
        return out

    def storm(self, storm_id: str) -> dict:
        rows = self.replay_ds.sequences[self.replay_ds.sequences.storm_id.astype(str) == str(storm_id)]
        if rows.empty: raise KeyError("Storm is not available for historical replay")
        return {"storm_id": str(storm_id), "storm_name": str(rows.iloc[0].storm_name), "split": "confirmation_validation",
                "anchor_count": int(len(rows)), "timeline": [self._normalize_time(x) for x in rows.anchor_timestamp]}

    def replay(self, storm_id: str, timestamp: str) -> dict:
        idx = self._index(storm_id, timestamp)
        item = self._item(idx)
        forecasts = self._forecasts(idx)
        satframes = [{"timestamp": self._normalize_time(item["input_times"][k]), "sample_id": str(item["sample_ids"][k]), "offset_hours": (-18, -12, -6, 0)[k]} for k in range(4)]
        anchor_obs = self._frame_row(idx)
        env = _environment_summary(anchor_obs)
        return {"storm": {"storm_id": str(item["storm_id"]), "storm_name": str(item["storm_name"]), "split": "confirmation_validation"},
                "anchor_time": self._normalize_time(timestamp), "observed_track": self._observed_history(item),
                "current_state": self._current(item), "satellite_frames": satframes,
                "environment_summary": {"source": "OISST and NCEP/NCAR Reanalysis 1 native crops", "available": bool(np.isfinite(env).any()),
                                         "feature_names": ["sst_mean_C", "sst_std_C", "sst_north_south_half_diff_C", "sst_east_west_half_diff_C", "u850_ms", "u200_ms", "v850_ms", "v200_ms", "slp_mean_Pa", "slp_std_Pa", "shear_u_ms", "shear_v_ms", "shear_magnitude_ms"],
                                         "values": [_json_number(v) for v in env],
                                         "wind_time_difference_minutes": _json_number(anchor_obs["wind_time_difference_minutes"])},
                "forecast": {f"+{h}h": forecasts[h] for h in LEADS}, "analogues": self._analogues(idx),
                "truth_state": "hidden; request /api/actual explicitly to reveal validation truth"}

    def forecast(self, storm_id: str, timestamp: str) -> dict:
        idx = self._index(storm_id, timestamp)
        return {"storm_id": str(storm_id), "anchor_time": self._normalize_time(timestamp),
                "forecast": {f"+{h}h": self._forecasts(idx)[h] for h in LEADS}, "truth_state": "not_loaded"}

    def actual(self, storm_id: str, timestamp: str) -> dict:
        idx = self._index(storm_id, timestamp)
        # Finish target-free forecast construction before opening the truth-bearing index.
        forecast = self._forecasts(idx)
        actual_ds = CycloneSequenceDataset(self.root, split="validation", include_targets=True)
        seq_id = self.replay_ds.sequences.iloc[idx].sequence_id
        actual_row = actual_ds.sequences[actual_ds.sequences.sequence_id == seq_id].iloc[0]
        out = {}
        for h in LEADS:
            lat = _json_number(actual_row.get(f"future_latitude_{h}h")); lon = _json_number(actual_row.get(f"future_longitude_{h}h")); wind = _json_number(actual_row.get(f"future_wind_speed_kt_{h}h"))
            error = None
            if lat is not None and lon is not None:
                p = forecast[h]["track"]
                error = haversine_km(p["latitude"], p["longitude"], lat, lon)
            werr = wind - forecast[h]["intensity"]["wind_speed_kt"] if wind is not None else None
            out[f"+{h}h"] = {"actual": {"latitude": lat, "longitude": lon, "wind_speed_kt": wind},
                             "forecast_error": {"track_error_km": error, "wind_error_kt_forecast_minus_actual": -werr if werr is not None else None}}
        return {"storm_id": str(storm_id), "anchor_time": self._normalize_time(timestamp), "label": "ACTUAL FUTURE — revealed on request", "actual_future": out}

    def methodology(self) -> dict:
        return {"historical_only": True, "operational_warning_system": False,
                "track": "Constant-velocity extrapolation from four observed best-track positions.",
                "intensity": "Fixed-alpha ridge regression (alpha=5), fit on training storms only.",
                "uncertainty": "Descriptive grouped training-OOF empirical error percentiles; not confidence intervals.",
                "analogues": "Nearest states among training storms; similarity is descriptive, not causal.",
                "satellite": "NOAA HURSAT-B1 v06 native crop fields and coordinates.",
                "intensity_trend_threshold_kt_24h": {"strengthening": "> +5 kt", "weakening": "< -5 kt", "steady": "otherwise"},
                "splits": {"replay": "validation: SIDR, HUDHUD, MEGH", "analogue_reference": "train: nine development storms"},
                "compromised_former_test": "Not accessed or exposed by the Phase 4A replay API."}

    def evaluation(self) -> dict:
        base = pd.read_csv(self.root / "artifacts/evaluation/baselines.csv")
        ablation = pd.read_csv(self.root / "artifacts/evaluation/ablation.csv")
        phase3 = pd.read_csv(self.root / "artifacts/evaluation/phase3_validation_metrics.csv")
        oof = pd.read_csv(self.root / "artifacts/evaluation/phase3_oof_metrics.csv")
        def records(frame):
            return json.loads(frame.replace({np.nan: None}).to_json(orient="records"))
        return {"baseline_validation": records(base), "phase2_confirmation_validation": records(ablation),
                "phase3_confirmation_validation": records(phase3), "phase3_training_grouped_cv": records(oof),
                "former_test": "omitted; compromised and not loaded", "independent_blinded_final_test_available": False}
