"""Leakage-aware, lazy loader for the source-preserving CycloneAI dataset."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

from .netcdf_io import NETCDF_LOCK

LEADS = (6, 12, 24, 48)
OFFSETS = (-18, -12, -6, 0)
CHANNELS = ("IRWIN", "IRWVP", "VSCHN")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance, in km, with coordinates in degrees."""
    radius = 6371.0088
    p1, p2 = np.radians([lat1, lat2])
    dp = p2 - p1
    dl = np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return float(2 * radius * np.arctan2(np.sqrt(a), np.sqrt(max(0.0, 1 - a))))


def assert_storm_split_integrity(splits: pd.DataFrame, sequences: pd.DataFrame) -> None:
    mapping = splits.set_index("storm_id")["split"].to_dict()
    if sequences["storm_id"].map(mapping).isna().any():
        raise ValueError("A sequence references a storm absent from splits.csv")
    expected = sequences["storm_id"].map(mapping)
    if not expected.equals(sequences["split"]):
        raise ValueError("A storm is assigned to more than one split")


def resolve_dataset_path(value: Any, root: str | Path) -> str:
    """Resolve stored source paths against the checkout after relocations.

    Older dataset manifests contain machine-specific absolute paths. When such
    a path points into this repository's ``data`` tree, anchor it to ``root``;
    new manifests may store repository-relative paths directly.
    """
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    text = str(value).strip()
    if not text:
        return ""
    path = Path(text)
    root = Path(root)
    if path.is_absolute():
        parts = path.parts
        if "data" in parts:
            candidate = root.joinpath(*parts[parts.index("data"):])
            if candidate.exists():
                return str(candidate)
        return str(path)
    candidate = root / path
    return str(candidate) if candidate.exists() else str(path)


class TrainOnlyStandardizer:
    """Median-impute and standardize only after explicit TRAIN-only fit."""
    def __init__(self):
        self.median_: np.ndarray | None = None
        self.mean_: np.ndarray | None = None
        self.scale_: np.ndarray | None = None

    def fit(self, x: np.ndarray, splits: list[str] | np.ndarray) -> "TrainOnlyStandardizer":
        if len(splits) != len(x) or set(splits) != {"train"}:
            raise ValueError("Preprocessing statistics may be fitted on train rows only")
        x = np.asarray(x, dtype=float)
        self.median_ = np.asarray([
            float(np.median(col[np.isfinite(col)])) if np.isfinite(col).any() else 0.0
            for col in x.T
        ])
        filled = np.where(np.isfinite(x), x, self.median_)
        self.mean_ = filled.mean(axis=0)
        self.scale_ = filled.std(axis=0)
        self.scale_[self.scale_ == 0] = 1.0
        return self

    def transform(self, x: np.ndarray) -> np.ndarray:
        if self.median_ is None:
            raise RuntimeError("fit must be called first")
        x = np.asarray(x, dtype=float)
        return (np.where(np.isfinite(x), x, self.median_) - self.mean_) / self.scale_


class CycloneSequenceDataset:
    """Four-frame sequence loader. Scientific grids remain separate and unresized.

    Index metadata is read at construction; NetCDF arrays are opened only when a
    sample is requested with ``include_fields=True``. Returned spatial frames are
    lists because crop dimensions/grids differ by product and timestamp.
    """
    def __init__(self, root: str | Path, split: str | None = None,
                 include_incomplete: bool = False, include_targets: bool = True):
        self.root = Path(root)
        self.include_targets = bool(include_targets)
        if split is not None:
            if split not in {"train", "validation", "test"}:
                raise ValueError(f"Unknown split: {split}")
            # Split-specific materialized indexes ensure a train/validation
            # experiment never reads held-out test target or observation rows.
            partition = self.root / "data/processed" / split
            self.observations = pd.read_csv(partition / "observations.csv")
            sequence_path = partition / "sequence_index.csv"
            if self.include_targets:
                self.sequences = pd.read_csv(sequence_path)
            else:
                # Target headers are known metadata, but target values are not loaded
                # into a forecast-serving process.
                self.sequences = pd.read_csv(sequence_path, usecols=lambda c: not c.startswith("future_") and not c.startswith("wind_target_"))
            if set(self.sequences["split"].dropna()) - {split} or set(self.observations["split"].dropna()) - {split}:
                raise ValueError(f"Partition-specific files contain a non-{split} row")
            self.splits = pd.DataFrame({"storm_id": self.observations.storm_id.unique(), "split": split})
            if set(self.sequences.storm_id.unique()) - set(self.splits.storm_id):
                raise ValueError(f"{split} sequence references a storm missing from its observations index")
        else:
            self.observations = pd.read_csv(self.root / "data/metadata/observations.csv")
            self.sequences = pd.read_csv(self.root / "data/metadata/sequence_index.csv")
            self.splits = pd.read_csv(self.root / "data/metadata/splits.csv")
            assert_storm_split_integrity(self.splits, self.sequences)
        for frame in (self.observations, self.sequences):
            for column in frame.columns:
                if column.endswith("_path"):
                    frame[column] = frame[column].map(lambda value: resolve_dataset_path(value, self.root))
        if not include_incomplete:
            self.sequences = self.sequences[self.sequences.sequence_status == "READY"]
        self.sequences = self.sequences.reset_index(drop=True)
        self._obs = self.observations.set_index("sample_id", drop=False)

    def __len__(self) -> int:
        return len(self.sequences)

    @staticmethod
    def _read(path: str, variables: tuple[str, ...]) -> dict[str, Any]:
        if not isinstance(path, str) or not path:
            return {name: {"values": None, "mask": False, "dims": (), "coords": {}, "units": None, "missing": True} for name in variables}
        with NETCDF_LOCK, xr.open_dataset(path, decode_cf=True, mask_and_scale=True) as ds:
            out = {}
            for name in variables:
                if name not in ds:
                    out[name] = {"values": None, "mask": False, "dims": (), "coords": {}, "units": None, "missing": True}
                    continue
                arr = np.asarray(ds[name].values, dtype=np.float32)
                out[name] = {"values": arr, "mask": np.isfinite(arr),
                             "dims": tuple(ds[name].dims),
                             "coords": {d: np.asarray(ds[d].values) for d in ds[name].dims if d in ds.coords},
                             "units": ds[name].attrs.get("units")}
                out[name]["missing"] = False
            return out

    def __getitem__(self, index: int, include_fields: bool = False) -> dict[str, Any]:
        seq = self.sequences.iloc[index]
        samples = [self._obs.loc[seq[f"sample_id_{suffix}"]] for suffix in ("t_minus_18h", "t_minus_12h", "t_minus_6h", "t")]
        times = pd.to_datetime([r.timestamp for r in samples], utc=True)
        anchor = pd.Timestamp(seq.anchor_timestamp)
        if not all(t <= anchor for t in times) or list(times) != sorted(times):
            raise ValueError(f"Invalid input cutoff/order for {seq.sequence_id}")
        track_cols = ("latitude", "longitude", "wind_speed_kt", "central_pressure_hpa")
        track = np.asarray([[r[c] for c in track_cols] for _, r in pd.DataFrame(samples).iterrows()], dtype=np.float32)
        # Position history in a local tangent plane relative to the current center.
        lat0, lon0 = track[-1, :2]
        north_km = (track[:, 0] - lat0) * 111.195
        east_km = (track[:, 1] - lon0) * 111.195 * np.cos(np.radians(lat0))
        track_features = np.column_stack([north_km, east_km, track[:, 2:]])
        targets = {}
        if self.include_targets:
            for lead in LEADS:
                target = np.asarray([seq[f"future_latitude_{lead}h"], seq[f"future_longitude_{lead}h"], seq[f"future_wind_speed_kt_{lead}h"]], dtype=float)
                targets[f"{lead}h"] = {"values": target, "mask": np.isfinite(target)}
        result = {"sequence_id": seq.sequence_id, "storm_id": seq.storm_id, "storm_name": seq.storm_name,
                  "split": seq.split, "anchor_time": anchor.isoformat(), "input_times": [t.isoformat() for t in times],
                  "anchor_latitude": float(lat0), "anchor_longitude": float(lon0),
                  "track": track_features, "track_columns": ("relative_north_km", "relative_east_km", "wind_speed_kt", "pressure_hpa"),
                  "track_mask": np.isfinite(track_features), "targets": targets,
                  "masks": {"track": np.isfinite(track_features), "targets": {k: v["mask"] for k, v in targets.items()}},
                  "sample_ids": [r.sample_id for r in samples],
                  "quality_flags": [r.quality_flag for r in samples]}
        if include_fields:
            result["satellite"] = [self._read(r.hursat_path, CHANNELS) for r in samples]
            result["sst"] = [self._read(r.sst_path, ("sst",)) for r in samples]
            result["environment"] = [self._read(r.wind_path, ("u_wind", "v_wind", "slp")) for r in samples]
        return result
