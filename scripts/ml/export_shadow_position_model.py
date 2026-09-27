"""Freeze the registered position-only research model using TRAIN storms only."""
from __future__ import annotations
import hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from cycloneai.baselines import fit_ridge, make_features  # noqa: E402
from cycloneai.data import CycloneSequenceDataset, LEADS  # noqa: E402


def export(root=ROOT):
    root = Path(root)
    ds = CycloneSequenceDataset(root, split="train")
    x, rows = make_features(ds)
    x = x[:, :8]  # four past positions, expressed in anchor-relative local km
    for item in rows:
        seq = ds.sequences.loc[ds.sequences.sequence_id == item["sequence_id"]].iloc[0]
        item["target_lat"] = {h: float(seq[f"future_latitude_{h}h"]) for h in LEADS}
        item["target_lon"] = {h: float(seq[f"future_longitude_{h}h"]) for h in LEADS}
        item["target_wind"] = {h: float(seq[f"future_wind_speed_kt_{h}h"]) for h in LEADS}
    models = {}
    for lead in (6, 12, 24):
        target_xy = [[], []]
        for row in rows:
            lat, lon = row["target_lat"][lead], row["target_lon"][lead]
            if np.isfinite(lat) and np.isfinite(lon):
                dlon = (lon-row["anchor_longitude"]+180) % 360-180
                target_xy[0].append(6371.0088*np.radians(lat-row["anchor_latitude"]))
                target_xy[1].append(6371.0088*np.cos(np.radians((lat+row["anchor_latitude"])/2))*np.radians(dlon))
            else:
                target_xy[0].append(np.nan); target_xy[1].append(np.nan)
        outputs = {}
        for name, values in zip(("north_km", "east_km"), target_xy):
            y = np.asarray(values, dtype=float); valid = np.isfinite(y)
            prep, _ = fit_ridge(x[valid], y[valid], x[valid][:1], ["train"]*int(valid.sum()), alpha=5.0)
            # Recover the deterministic ridge coefficients using the same scaler.
            xs = prep.transform(x[valid]); mean = float(y[valid].mean())
            coef = np.linalg.solve(xs.T@xs + 5.0*np.eye(xs.shape[1]), xs.T@(y[valid]-mean))
            outputs[name] = {"mean": mean, "coef": coef.tolist()}
        models[str(lead)] = outputs
    train_storms = sorted(set(map(str, ds.observations.storm_id)))
    payload = {"model_id":"cyclora-position-ridge-track-only",
        "model_version":"cyclora-position-ridge-v1-research",
        "methodology_version":"storm-loso-ridge-alpha5-position-history-v1",
        "feature_schema_version":"official-track-four-fixes-six-hour-v1",
        "feature_definition":"4 official track positions at -18,-12,-6,0 h relative to anchor in local tangent-plane km (north,east); no wind, pressure, satellite, SST, or GFS inputs",
        "training_partition":"existing train storms only",
        "training_storms":train_storms,"training_sequence_count":int(len(rows)),
        "training_date_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "preprocessing":"train-only median imputation and standardization; persisted arrays below",
        "alpha":5.0,"horizons_hours":[6,12,24],"targets":models,
        "input_scaler":{"median":prep.median_.tolist(),"mean":prep.mean_.tolist(),"scale":prep.scale_.tolist()},
        "wind_output_supported":False,
        "readiness_state":"SHADOW_VALIDATION",
        "readiness_note":"Research-only position model registered for prospective shadow evaluation; operational guidance remains withheld."}
    # Prep statistics are identical for position targets because the same x subset is used.
    encoded=json.dumps(payload,sort_keys=True,separators=(",",":" )).encode()
    payload["artifact_sha256"]=hashlib.sha256(encoded).hexdigest()
    out=root/"models/shadow/cyclora-position-ridge-v1-research.json"
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(payload,indent=2)+"\n")
    print(json.dumps({k:payload[k] for k in ("model_id","model_version","training_storms","training_sequence_count","artifact_sha256")},indent=2))
    print(out)

if __name__ == "__main__": export()
