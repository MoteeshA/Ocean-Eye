"""Deterministic CPU training, early stopping and validation-only ablation."""
from __future__ import annotations

import json
import os
from pathlib import Path
import random
import time

import numpy as np
import pandas as pd
import torch
from torch import nn

from .data import haversine_km
from .features import ENV_FEATURE_NAMES, PreparedSplits, displacement_to_latlon, prepare_splits
from .models.forecast import ForecastModel, count_parameters

DEVICE = torch.device("cpu")
HORIZONS = (6, 12, 24)
VARIANTS = ("track", "track_env", "track_sat", "full")
SEEDS = (17, 42, 73)


def assert_train_validation_only(train_ids, validation_ids, split_map):
    train_ids, validation_ids = set(map(str, train_ids)), set(map(str, validation_ids))
    if train_ids & validation_ids:
        raise ValueError("train/validation storm overlap")
    if any(split_map.get(s) != "train" for s in train_ids):
        raise ValueError("non-training storm entered model fitting")
    if any(split_map.get(s) != "validation" for s in validation_ids):
        raise ValueError("non-validation storm entered model selection/evaluation")


def masked_forecast_loss(prediction, target, mask):
    """Equal sum of normalized position and intensity losses; masked by target."""
    pos_mask = mask[..., :2]
    wind_mask = mask[..., 2]
    pos_sq = (prediction[..., :2] - target[..., :2]).square()
    wind_sq = (prediction[..., 2] - target[..., 2]).square()
    track_loss = (pos_sq * pos_mask).sum() / pos_mask.sum().clamp_min(1)
    wind_loss = (wind_sq * wind_mask).sum() / wind_mask.sum().clamp_min(1)
    return track_loss + wind_loss, track_loss, wind_loss


def _seed_everything(seed: int):
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(min(4, os.cpu_count() or 1))


def _tensor(x, dtype=torch.float32):
    return torch.as_tensor(x, dtype=dtype, device=DEVICE)


def _pick_inputs(prepared: PreparedSplits, variant: str, train_idx, val_idx):
    train = {"track": _tensor(prepared.train_track[train_idx]),
             "env": _tensor(prepared.train_env[train_idx]),
             "y": _tensor(prepared.train_y[train_idx]),
             "mask": _tensor(prepared.train_mask[train_idx], torch.bool)}
    val = {"track": _tensor(prepared.val_track[val_idx]),
           "env": _tensor(prepared.val_env[val_idx]),
           "y": _tensor(prepared.val_y[val_idx]),
           "mask": _tensor(prepared.val_mask[val_idx], torch.bool)}
    if variant in {"track_sat", "full"}:
        bank = _tensor(prepared.satellite_bank)
        train_idx_sat = prepared.train_satellite_index[train_idx]
        val_idx_sat = prepared.val_satellite_index[val_idx]
        train["sat_ref"], val["sat_ref"] = bank, bank
        train["sat_index"], val["sat_index"] = _tensor(train_idx_sat, torch.long), _tensor(val_idx_sat, torch.long)
    return train, val


def _forward(model, data, indices):
    sat = None
    if "sat_index" in data:
        sat = data["sat_ref"][data["sat_index"][indices]]
    env = data["env"][indices] if model.variant in {"track_env", "full"} else None
    return model(data["track"][indices], env=env, satellite=sat)


def _evaluate_loss(model, data, batch_size=16):
    model.eval(); losses = []
    with torch.no_grad():
        for start in range(0, len(data["track"]), batch_size):
            ids = torch.arange(start, min(start + batch_size, len(data["track"])), device=DEVICE)
            pred = _forward(model, data, ids)
            total, track, wind = masked_forecast_loss(pred, data["y"][ids], data["mask"][ids])
            losses.append([float(total), float(track), float(wind)])
    return np.mean(losses, axis=0)


def _train_one(prepared: PreparedSplits, variant: str, seed: int,
               max_epochs=120, patience=14, batch_size=16):
    _seed_everything(seed)
    ntrain, nval = len(prepared.train_items), len(prepared.val_items)
    train_idx, val_idx = np.arange(ntrain), np.arange(nval)
    train, val = _pick_inputs(prepared, variant, train_idx, val_idx)
    env_dim = prepared.train_env.shape[-1]
    model = ForecastModel(variant, prepared.train_track.shape[-1], env_dim).to(DEVICE)
    params = count_parameters(model)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.001, weight_decay=0.001)
    history = []
    best_val, best_epoch, best_state, best_train = float("inf"), 0, None, None
    stale = 0
    start_time = time.perf_counter()
    generator = torch.Generator(device="cpu"); generator.manual_seed(seed)
    for epoch in range(1, max_epochs + 1):
        model.train()
        order = torch.randperm(ntrain, generator=generator)
        losses = []
        for start in range(0, ntrain, batch_size):
            ids = order[start:start + batch_size]
            optimizer.zero_grad(set_to_none=True)
            pred = _forward(model, train, ids)
            loss, track_loss, wind_loss = masked_forecast_loss(pred, train["y"][ids], train["mask"][ids])
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            losses.append([float(loss.detach()), float(track_loss.detach()), float(wind_loss.detach())])
        train_metrics = np.mean(losses, axis=0)
        val_metrics = _evaluate_loss(model, val, batch_size)
        history.append({"model": variant, "seed": seed, "epoch": epoch,
                        "train_loss": train_metrics[0], "train_track_loss": train_metrics[1],
                        "train_intensity_loss": train_metrics[2], "validation_loss": val_metrics[0],
                        "validation_track_loss": val_metrics[1], "validation_intensity_loss": val_metrics[2]})
        if val_metrics[0] < best_val - 1e-5:
            best_val, best_epoch, best_train = float(val_metrics[0]), epoch, train_metrics.copy()
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            stale = 0
        else:
            stale += 1
            if stale >= patience:
                break
    model.load_state_dict(best_state)
    model.eval()
    predictions = []
    with torch.no_grad():
        for start in range(0, nval, batch_size):
            ids = torch.arange(start, min(start + batch_size, nval), device=DEVICE)
            predictions.append(_forward(model, val, ids).cpu().numpy())
    pred_norm = np.concatenate(predictions)
    pred_raw = pred_norm * prepared.target_scale[None, :, :] + prepared.target_mean[None, :, :]
    elapsed = time.perf_counter() - start_time
    return model, pred_raw, history, {"model": variant, "seed": seed, "epochs_run": epoch,
                                      "best_epoch": best_epoch, "best_validation_loss": best_val,
                                      "best_train_loss": float(best_train[0]), "best_train_track_loss": float(best_train[1]),
                                      "best_train_intensity_loss": float(best_train[2]),
                                      "best_validation_track_loss": history[best_epoch-1]["validation_track_loss"],
                                      "best_validation_intensity_loss": history[best_epoch-1]["validation_intensity_loss"],
                                      "runtime_seconds": elapsed, "parameters": params}


def _metric_rows(pred_raw: np.ndarray, items: list[dict], model_name: str, seed: int):
    rows = []
    for i, item in enumerate(items):
        for hidx, lead in enumerate(HORIZONS):
            dx, dy, wind = map(float, pred_raw[i, hidx])
            lat, lon = displacement_to_latlon(item["anchor_latitude"], item["anchor_longitude"], dx, dy)
            target = item["targets"][f"{lead}h"]["values"]
            row = {"model": model_name, "seed": seed, "horizon_hours": lead,
                   "storm_id": item["storm_id"], "storm_name": item["storm_name"],
                   "position_error_km": np.nan, "wind_error_kt": np.nan}
            if np.isfinite(target[0]) and np.isfinite(target[1]):
                row["position_error_km"] = haversine_km(lat, lon, target[0], target[1])
            if np.isfinite(target[2]):
                row["wind_error_kt"] = wind - float(target[2])
            rows.append(row)
    return pd.DataFrame(rows)


def _aggregate_metrics(metric_frame: pd.DataFrame, include_seed_stats=True):
    rows = []
    for (model, lead), group in metric_frame.groupby(["model", "horizon_hours"]):
        # First reduce within each seed; then mean/std over seeds to avoid
        # treating repeated windows as independent random initializations.
        seed_metrics = []
        for seed, sg in group.groupby("seed"):
            pe = sg.position_error_km.dropna().to_numpy()
            we = sg.wind_error_kt.dropna().to_numpy()
            seed_metrics.append({"seed": seed, "position_n": len(pe), "wind_n": len(we),
                                 "track_mean_km": float(pe.mean()) if len(pe) else np.nan,
                                 "track_median_km": float(np.median(pe)) if len(pe) else np.nan,
                                 "track_p75_km": float(np.percentile(pe, 75)) if len(pe) else np.nan,
                                 "track_p90_km": float(np.percentile(pe, 90)) if len(pe) else np.nan,
                                 "track_rmse_km": float(np.sqrt(np.mean(pe ** 2))) if len(pe) else np.nan,
                                 "wind_mae_kt": float(np.mean(np.abs(we))) if len(we) else np.nan,
                                 "wind_rmse_kt": float(np.sqrt(np.mean(we ** 2))) if len(we) else np.nan})
        sm = pd.DataFrame(seed_metrics)
        row = {"model": model, "horizon_hours": lead, "split": "validation",
               "seed_count": len(sm), "position_n": int(sm.position_n.iloc[0]), "wind_n": int(sm.wind_n.iloc[0])}
        for metric in ("track_mean_km", "track_median_km", "track_p75_km", "track_p90_km", "track_rmse_km", "wind_mae_kt", "wind_rmse_kt"):
            row[metric] = float(sm[metric].mean())
            row[metric + "_seed_std"] = float(sm[metric].std(ddof=1)) if len(sm) > 1 else 0.0
        rows.append(row)
    return pd.DataFrame(rows)


def _storm_aggregate(metric_frame):
    rows = []
    for (model, lead, storm, name), group in metric_frame.groupby(["model", "horizon_hours", "storm_id", "storm_name"]):
        per_seed = []
        for seed, sg in group.groupby("seed"):
            pe, we = sg.position_error_km.dropna().to_numpy(), sg.wind_error_kt.dropna().to_numpy()
            per_seed.append((float(pe.mean()) if len(pe) else np.nan,
                             float(np.mean(np.abs(we))) if len(we) else np.nan))
        a = np.asarray(per_seed)
        rows.append({"model": model, "horizon_hours": lead, "storm_id": storm, "storm_name": name,
                     "position_n": int(group.position_error_km.notna().sum() / group.seed.nunique()),
                     "wind_n": int(group.wind_error_kt.notna().sum() / group.seed.nunique()),
                     "track_mean_km": float(np.nanmean(a[:, 0])),
                     "track_mean_km_seed_std": float(np.nanstd(a[:, 0], ddof=1)) if len(a) > 1 else 0.0,
                     "wind_mae_kt": float(np.nanmean(a[:, 1])),
                     "wind_mae_kt_seed_std": float(np.nanstd(a[:, 1], ddof=1)) if len(a) > 1 else 0.0})
    return pd.DataFrame(rows)


def _unique_checkpoint_path(base: Path) -> Path:
    if not base.exists(): return base
    for i in range(2, 1000):
        alt = base.with_name(base.stem + f"_run{i:02d}" + base.suffix)
        if not alt.exists(): return alt
    raise FileExistsError(f"No free checkpoint name for {base}")


def _save_checkpoint(path: Path, model, prepared, seed, variant, split_map):
    h, w = prepared.satellite_bank.shape[-2:] if prepared.satellite_bank is not None else (None, None)
    payload = {"model_state": model.state_dict(), "model_config": {"variant": variant,
               "track_features": prepared.train_track.shape[-1], "environment_features": prepared.train_env.shape[-1],
               "output_shape": [3, 3]}, "feature_config": {"track_features_per_timestep": ["relative_north_km", "relative_east_km", "wind_speed_kt", "pressure_hpa",
                   "delta_north_km_per_6h", "delta_east_km_per_6h", "translation_speed_km_per_hour", "heading_sin", "heading_cos",
                   "wind_tendency_kt_per_6h", "pressure_tendency_hpa_per_6h"], "track_missing_indicators": True,
               "environment_features_per_timestep": list(ENV_FEATURE_NAMES), "environment_missing_indicators": True,
               "satellite_channels": ["IRWIN", "IRWVP", "VSCHN"], "satellite_visible_daylight_proxy": "UTC + longitude/15, local solar time in [06:00,18:00)",
               "satellite_padding_shape": [h, w], "satellite_padding": "preserve pixels, pad bottom/right, padded mask false",
               "satellite_mask_planes": True, "target_order": ["dx_east_km", "dy_north_km", "wind_kt"],
               "horizons_hours": list(HORIZONS)},
               "normalization": {"track": prepared.track_normalizer.state_dict(),
                                 "environment": prepared.env_normalizer.state_dict(),
                                 "targets_mean": prepared.target_mean.tolist(), "targets_scale": prepared.target_scale.tolist(),
                                 "satellite": prepared.satellite_stats},
               "seed": seed, "training_storms": sorted({x["storm_id"] for x in prepared.train_items}),
               "validation_storms": sorted({x["storm_id"] for x in prepared.val_items}),
               "test_storms_used": False, "split_map": split_map}
    torch.save(payload, path)


def run_ablation(root: Path | str, seeds=SEEDS, max_epochs=120, patience=14, batch_size=16, variants=VARIANTS):
    root = Path(root)
    out_dir = root / "artifacts/evaluation"; train_dir = root / "artifacts/training"; models_dir = root / "models"
    out_dir.mkdir(parents=True, exist_ok=True); train_dir.mkdir(parents=True, exist_ok=True); models_dir.mkdir(parents=True, exist_ok=True)
    # Deliberately only instantiate train and validation partitions. No test row,
    # feature, target, or NetCDF path is passed to this experiment.
    prepared = prepare_splits(root, with_satellite=True)
    train_ids = [x["storm_id"] for x in prepared.train_items]
    val_ids = [x["storm_id"] for x in prepared.val_items]
    split_map = {storm: "train" for storm in set(train_ids)}
    split_map.update({storm: "validation" for storm in set(val_ids)})
    assert_train_validation_only(train_ids, val_ids, split_map)
    audit_path = out_dir / "satellite_validity.csv"
    prepared.satellite_audit.to_csv(audit_path, index=False)
    all_metrics, seed_rows, history_rows = [], [], []
    for variant in variants:
        for seed in seeds:
            model, pred, history, seed_info = _train_one(prepared, variant, int(seed), max_epochs, patience, batch_size)
            ckpt = _unique_checkpoint_path(models_dir / f"cycloneai_{variant}_seed{seed}.pt")
            _save_checkpoint(ckpt, model, prepared, int(seed), variant, split_map)
            seed_info["checkpoint"] = str(ckpt.relative_to(root))
            seed_rows.append(seed_info); history_rows.extend(history)
            all_metrics.append(_metric_rows(pred, prepared.val_items, variant, int(seed)))
            print(f"{variant} seed={seed}: epoch {seed_info['best_epoch']}/{seed_info['epochs_run']}, "
                  f"val loss={seed_info['best_validation_loss']:.4f}, {seed_info['runtime_seconds']:.1f}s", flush=True)
    neural_metrics = pd.concat(all_metrics, ignore_index=True)
    neural_agg = _aggregate_metrics(neural_metrics)
    # Reuse the previously completed validation baselines only; exclude +48 h
    # from architecture comparison here (it stays supported but experimental).
    base = pd.read_csv(out_dir / "baselines.csv")
    base = base[(base.split == "validation") & base.model.isin(["persistence", "constant_velocity", "tabular_ridge"]) & base.horizon_hours.isin(HORIZONS)]
    base_rows = []
    for _, r in base.iterrows():
        baseline_name = "position_persistence" if r.model == "persistence" else r.model
        base_rows.append({"model": baseline_name, "horizon_hours": int(r.horizon_hours), "split": "validation", "seed_count": 1,
                          "position_n": int(r.position_n), "wind_n": int(r.wind_n),
                          **{m: r[src] for m, src in (("track_mean_km", "track_mean_km"), ("track_median_km", "track_median_km"),
                              ("track_p75_km", "track_p75_km"), ("track_p90_km", "track_p90_km"), ("track_rmse_km", "track_rmse_km"),
                              ("wind_mae_kt", "wind_mae_kt"), ("wind_rmse_kt", "wind_rmse_kt"))},
                          **{m + "_seed_std": 0.0 for m in ("track_mean_km", "track_median_km", "track_p75_km", "track_p90_km", "track_rmse_km", "wind_mae_kt", "wind_rmse_kt")}})
    ablation = pd.concat([pd.DataFrame(base_rows), neural_agg], ignore_index=True)
    ablation.to_csv(out_dir / "ablation.csv", index=False)
    neural_storm = _storm_aggregate(neural_metrics)
    # Per-storm baselines, already validation-only.
    base_storm = pd.read_csv(out_dir / "per_storm.csv")
    base_storm = base_storm[base_storm.model.isin(["persistence", "constant_velocity", "tabular_ridge"]) & base_storm.horizon_hours.isin(HORIZONS)]
    base_storm.loc[base_storm.model == "persistence", "model"] = "position_persistence"
    base_storm["track_mean_km_seed_std"] = 0.0; base_storm["wind_mae_kt_seed_std"] = 0.0
    storm_cols = ["model", "horizon_hours", "storm_id", "storm_name", "position_n", "wind_n", "track_mean_km", "track_mean_km_seed_std", "wind_mae_kt", "wind_mae_kt_seed_std"]
    pd.concat([base_storm[storm_cols], neural_storm[storm_cols]], ignore_index=True).to_csv(out_dir / "ablation_per_storm.csv", index=False)
    pd.DataFrame(seed_rows).to_csv(out_dir / "training_seeds.csv", index=False)
    pd.DataFrame(history_rows).to_csv(train_dir / "training_curves.csv", index=False)
    _make_plots(ablation, pd.DataFrame(history_rows), out_dir)
    return ablation, pd.DataFrame(seed_rows), pd.DataFrame(history_rows), prepared


def _make_plots(ablation, curves, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    display = {"constant_velocity": "Constant velocity", "position_persistence": "Position persistence", "tabular_ridge": "Tabular ridge",
               "track": "Track only", "track_env": "Track + environment", "track_sat": "Track + satellite", "full": "Full multimodal"}
    horizons = list(HORIZONS)
    for metric, ylabel, filename in (("track_mean_km", "Mean Haversine error (km)", "ablation_track.png"),
                                     ("wind_mae_kt", "Wind MAE (kt)", "ablation_intensity.png")):
        fig, ax = plt.subplots(figsize=(9, 5))
        for model in ("position_persistence", "constant_velocity", "tabular_ridge", "track", "track_env", "track_sat", "full"):
            rows = ablation[ablation.model == model].set_index("horizon_hours").reindex(horizons)
            ax.plot(horizons, rows[metric], marker="o", label=display[model])
            if model not in {"constant_velocity", "tabular_ridge"}:
                sd_col = metric + "_seed_std"
                if sd_col in rows:
                    ax.fill_between(horizons, rows[metric] - rows[sd_col], rows[metric] + rows[sd_col], alpha=0.12)
        ax.set_xticks(horizons, ["+6h", "+12h", "+24h"]); ax.set_ylabel(ylabel); ax.set_xlabel("Forecast horizon")
        ax.grid(alpha=0.25); ax.legend(fontsize=8); fig.tight_layout(); fig.savefig(out_dir / filename, dpi=150); plt.close(fig)
    if len(curves):
        fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
        for ax, (train_metric, val_metric, title) in zip(axes, (
            ("train_loss", "validation_loss", "Combined loss"),
            ("train_track_loss", "validation_track_loss", "Track loss"),
            ("train_intensity_loss", "validation_intensity_loss", "Intensity loss"),
        )):
            for model, g in curves.groupby("model"):
                averaged = g.groupby("epoch")[[train_metric, val_metric]].mean()
                ax.plot(averaged.index, averaged[train_metric], label=f"{display[model]} train")
                ax.plot(averaged.index, averaged[val_metric], linestyle="--", label=f"{display[model]} val")
            ax.set_title(title); ax.set_xlabel("Epoch"); ax.grid(alpha=0.25)
        axes[0].set_ylabel("Normalized masked loss")
        axes[-1].legend(fontsize=6, ncol=2, loc="upper right")
        fig.tight_layout(); fig.savefig(out_dir / "training_curves.png", dpi=150); plt.close(fig)
    # Baseline-vs-neural means by target and horizon, with unmanipulated linear axes.
    for metric, ylabel, filename in (("track_mean_km", "Mean Haversine error (km)", "track_error_by_horizon.png"),
                                     ("wind_mae_kt", "Wind MAE (kt)", "intensity_error_by_horizon.png")):
        fig, ax = plt.subplots(figsize=(9, 5))
        for model in ("position_persistence", "constant_velocity", "tabular_ridge", "track", "track_env", "track_sat", "full"):
            rows = ablation[ablation.model == model].set_index("horizon_hours").reindex(horizons)
            ax.plot(horizons, rows[metric], marker="o", label=display[model])
        ax.set_xticks(horizons, ["+6h", "+12h", "+24h"]); ax.set_ylabel(ylabel); ax.set_xlabel("Forecast horizon")
        ax.grid(alpha=0.25); ax.legend(fontsize=8); fig.tight_layout(); fig.savefig(out_dir / filename, dpi=150); plt.close(fig)
