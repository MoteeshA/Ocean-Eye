#!/usr/bin/env python3
"""Run grouped train-only residual CV, freeze, then one confirmation pass."""
from __future__ import annotations

import json
import sys
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cycloneai.data import CycloneSequenceDataset
from cycloneai import phase3
from cycloneai.phase3 import (ALPHAS, CANDIDATES, HORIZONS, build_training_matrix,
                              alpha_blend, distribution_summary, fit_predict_ridge, fit_residual_model,
                              grouped_folds, load_training_partition, metric_summary, predict_residual,
                              residual_target, ridge_oof_predictions, score_track)
from cycloneai.baselines import fit_ridge

OUT = ROOT / "artifacts/evaluation"
FROZEN = OUT / "phase3_frozen_config.json"
VAL_PRED = OUT / "phase3_validation_predictions.csv"


def _groups(items):
    return np.asarray([x["storm_id"] for x in items])


def _load_training():
    # Never open all-split metadata or the former test partition here.
    train_ds = load_training_partition(ROOT)
    return train_ds, build_training_matrix(train_ds)


def _track_errors(ne, actual, items):
    return score_track(ne, actual, items)


def _write_folds(items, folds):
    rows = []
    for fold, (fit_idx, hold_idx) in enumerate(folds, 1):
        for idx in fit_idx:
            rows.append({"fold": fold, "storm_id": items[idx]["storm_id"], "sequence_id": items[idx]["sequence_id"], "role": "fit"})
        for idx in hold_idx:
            rows.append({"fold": fold, "storm_id": items[idx]["storm_id"], "sequence_id": items[idx]["sequence_id"], "role": "oof_evaluation"})
    pd.DataFrame(rows).to_csv(OUT / "phase3_cv_folds.csv", index=False)


def _fit_predict_candidate(kind, xfit, yfit, gfit, xhold, ghold):
    if kind == "analogue":
        preds = []
        for k in (5, 15):
            model = fit_residual_model(kind, xfit, yfit, gfit, k=k)
            preds.append(predict_residual(model, xhold, query_storms=ghold))
        return {5: preds[0], 15: preds[1]}
    model = fit_residual_model(kind, xfit, yfit, gfit)
    return {None: predict_residual(model, xhold)}


def run_cv(x, xbase, items, y_pos, y_wind, cv_ne, feature_names):
    groups = _groups(items)
    folds = grouped_folds(groups, 3)
    _write_folds(items, folds)
    n = len(items)
    candidate_rows, oof_rows, ridge_oof_rows, residual_rows = [], [], [], []

    # Global storm-excluded OOF ridge predictions are persisted for diagnostics.
    global_ridge_oof = {}
    global_ridge_resid = {}
    for lead in HORIZONS:
        oof, provenance = ridge_oof_predictions(xbase, y_wind[lead], groups, np.arange(n), 3)
        global_ridge_oof[lead] = oof
        global_ridge_resid[lead] = residual_target(y_wind[lead], oof)
        for i, item in enumerate(items):
            if np.isfinite(oof[i]):
                ridge_oof_rows.append({"sequence_id": item["sequence_id"], "storm_id": item["storm_id"],
                                       "horizon_hours": lead, "actual_wind_kt": y_wind[lead][i],
                                       "ridge_oof_wind_kt": oof[i], "residual_wind_kt": global_ridge_resid[lead][i],
                                       "ridge_fit_storms": provenance[i],
                                       "heldout_storm_excluded": item["storm_id"] not in provenance[i].split(";")})

    # Training-only residual distributions and per-storm descriptions.
    for lead in HORIZONS:
        train_track_res = residual_target(y_pos[lead], cv_ne[lead])
        for target, residual in (("track_north_km", train_track_res[:, 0]), ("track_east_km", train_track_res[:, 1]),
                                 ("wind_kt", global_ridge_resid[lead])):
            residual_rows.append({"storm_id": "ALL_TRAIN", "horizon_hours": lead, "target": target,
                                  **distribution_summary(residual)})
            for storm in sorted(set(groups)):
                ix = groups == storm
                residual_rows.append({"storm_id": storm, "horizon_hours": lead, "target": target,
                                      **distribution_summary(residual[ix])})
        track_target_rows = []
        for i, item in enumerate(items):
            if np.isfinite(train_track_res[i]).all():
                track_target_rows.append({"sequence_id": item["sequence_id"], "storm_id": item["storm_id"],
                                          "horizon_hours": lead, "cv_north_km": cv_ne[lead][i, 0],
                                          "cv_east_km": cv_ne[lead][i, 1],
                                          "actual_north_km": y_pos[lead][i, 0], "actual_east_km": y_pos[lead][i, 1],
                                          "residual_north_km": train_track_res[i, 0],
                                          "residual_east_km": train_track_res[i, 1]})
        if lead == HORIZONS[0]:
            all_track_target_rows = track_target_rows
        else:
            all_track_target_rows.extend(track_target_rows)
    pd.DataFrame(all_track_target_rows).to_csv(OUT / "phase3_track_residual_targets.csv", index=False)

    for lead in HORIZONS:
        for fold_no, (fit_idx, hold_idx) in enumerate(folds, 1):
            fit_groups, hold_groups = groups[fit_idx], groups[hold_idx]
            assert not set(fit_groups) & set(hold_groups)
            # Position baseline residuals are deterministic and use no fitted labels.
            tr_res = residual_target(y_pos[lead], cv_ne[lead])
            # Ridge baseline fit on outer-fold fitting storms; predict outer OOF storms.
            wind_base_hold = fit_predict_ridge(xbase[fit_idx], y_wind[lead][fit_idx], xbase[hold_idx])
            # Nested ridge OOF targets inside outer fit storms, preventing outer-holdout inputs from affecting residual labels.
            ridge_inner, inner_provenance = ridge_oof_predictions(xbase, y_wind[lead], groups, fit_idx, 3)
            wind_res_fit = residual_target(y_wind[lead][fit_idx], ridge_inner)
            for local, global_idx in enumerate(fit_idx):
                if np.isfinite(ridge_inner[local]):
                    assert items[global_idx]["storm_id"] not in inner_provenance[int(global_idx)].split(";")
            for target_name, yfit_all, baseline_hold, actual_all, is_track in (
                ("track", tr_res, cv_ne[lead][hold_idx], y_pos[lead], True),
                ("wind", wind_res_fit, wind_base_hold, y_wind[lead], False),
            ):
                if is_track:
                    for comp, comp_name in enumerate(("north", "east")):
                        pred_by_candidate = {}
                        for kind in CANDIDATES:
                            pred_set = _fit_predict_candidate(kind, x[fit_idx], yfit_all[fit_idx, comp], fit_groups,
                                                              x[hold_idx], hold_groups)
                            for k, pred in pred_set.items():
                                pred_by_candidate[(kind, k, comp)] = pred
                        if comp == 0:
                            track_candidate = {(kind, k): np.zeros((len(hold_idx), 2)) for kind, k, _ in pred_by_candidate}
                        for (kind, k, c), pred in pred_by_candidate.items():
                            track_candidate[(kind, k)][:, c] = pred
                    for (kind, k), correction in track_candidate.items():
                        forecast0 = cv_ne[lead][hold_idx]
                        for alpha in ALPHAS:
                            final_ne = alpha_blend(forecast0, correction, alpha)
                            err = _track_errors(final_ne, y_pos[lead][hold_idx], [items[i] for i in hold_idx])
                            for j, idx in enumerate(hold_idx):
                                oof_rows.append({"sequence_id": items[idx]["sequence_id"], "storm_id": items[idx]["storm_id"],
                                                 "fold": fold_no, "target": "track", "candidate": kind,
                                                 "k": k, "horizon_hours": lead, "alpha": alpha,
                                                 "baseline_north_km": forecast0[j, 0], "baseline_east_km": forecast0[j, 1],
                                                 "actual_north_km": y_pos[lead][idx, 0], "actual_east_km": y_pos[lead][idx, 1],
                                                 "residual_pred_north_km": correction[j, 0], "residual_pred_east_km": correction[j, 1],
                                                 "final_north_km": final_ne[j, 0], "final_east_km": final_ne[j, 1],
                                                 "track_error_km": err[j], "wind_error_kt": np.nan})
                else:
                    # Wind residual labels are local to the outer fitting subset;
                    # track residuals are available in the full training index.
                    yfit_local = yfit_all if len(yfit_all) == len(fit_idx) else yfit_all[fit_idx]
                    valid_fit = np.isfinite(yfit_local)
                    for kind in CANDIDATES:
                        pred_set = _fit_predict_candidate(kind, x[fit_idx][valid_fit], yfit_local[valid_fit],
                                                          fit_groups[valid_fit], x[hold_idx], hold_groups)
                        for k, correction in pred_set.items():
                            for alpha in ALPHAS:
                                final = alpha_blend(baseline_hold, correction, alpha)
                                err = final - actual_all[hold_idx]
                                for j, idx in enumerate(hold_idx):
                                    oof_rows.append({"sequence_id": items[idx]["sequence_id"], "storm_id": items[idx]["storm_id"],
                                                     "fold": fold_no, "target": "wind", "candidate": kind,
                                                     "k": k, "horizon_hours": lead, "alpha": alpha,
                                                     "baseline_wind_kt": baseline_hold[j], "actual_wind_kt": actual_all[idx],
                                                     "residual_pred_wind_kt": correction[j], "final_wind_kt": final[j],
                                                     "track_error_km": np.nan, "wind_error_kt": err[j]})

    oof = pd.DataFrame(oof_rows)
    oof.to_csv(OUT / "phase3_oof_predictions.csv", index=False)
    pd.DataFrame(ridge_oof_rows).to_csv(OUT / "phase3_ridge_oof_predictions.csv", index=False)
    pd.DataFrame(residual_rows).to_csv(OUT / "phase3_residual_distributions.csv", index=False)

    # Descriptive, training-only association screen; it is not used to select features.
    from scipy.stats import spearmanr
    assoc = []
    for lead in HORIZONS:
        residual_map = {"track_north_km": y_pos[lead][:, 0] - cv_ne[lead][:, 0],
                        "track_east_km": y_pos[lead][:, 1] - cv_ne[lead][:, 1],
                        "wind_kt": global_ridge_resid[lead]}
        for target, residual in residual_map.items():
            for col, feature in enumerate(feature_names):
                ok = np.isfinite(x[:, col]) & np.isfinite(residual)
                if ok.sum() < 10 or np.nanstd(x[ok, col]) == 0 or np.nanstd(residual[ok]) == 0:
                    pearson, spearman = np.nan, np.nan
                else:
                    pearson = float(np.corrcoef(x[ok, col], residual[ok])[0, 1])
                    spearman = float(spearmanr(x[ok, col], residual[ok]).statistic)
                assoc.append({"horizon_hours": lead, "residual": target, "feature": feature,
                              "n": int(ok.sum()), "pearson_r": pearson, "spearman_r": spearman,
                              "interpretation": "descriptive association only; not causal or used for feature selection"})
    pd.DataFrame(assoc).to_csv(OUT / "phase3_feature_associations.csv", index=False)

    # Aggregate all folds and retain storm-specific scores for the selected setting later.
    metrics = []
    alpha_rows = []
    for (target, lead, kind, k, alpha), g in oof.groupby(["target", "horizon_hours", "candidate", "k", "alpha"], dropna=False):
        if target == "track":
            m = metric_summary(g.track_error_km.to_numpy(), "track")
        else:
            m = metric_summary(g.wind_error_kt.to_numpy(), "wind")
        row = {"target": target, "horizon_hours": int(lead), "candidate": kind,
               "k": None if pd.isna(k) else int(k), "alpha": float(alpha), **m}
        metrics.append(row)
        alpha_rows.append(row.copy())
    mdf = pd.DataFrame(metrics)
    mdf.to_csv(OUT / "phase3_oof_metrics.csv", index=False)
    pd.DataFrame(alpha_rows).to_csv(OUT / "phase3_alpha_cv.csv", index=False)
    mdf[mdf.candidate == "analogue"].to_csv(OUT / "phase3_analogue_cv.csv", index=False)
    per = []
    for (target, lead, kind, k, alpha, storm), g in oof.groupby(["target", "horizon_hours", "candidate", "k", "alpha", "storm_id"], dropna=False):
        m = metric_summary(g.track_error_km.to_numpy() if target == "track" else g.wind_error_kt.to_numpy(), target)
        per.append({"target": target, "horizon_hours": int(lead), "candidate": kind,
                    "k": None if pd.isna(k) else int(k), "alpha": float(alpha), "storm_id": storm, **m})
    pd.DataFrame(per).to_csv(OUT / "phase3_oof_per_storm.csv", index=False)
    return mdf, oof, global_ridge_oof, global_ridge_resid


def _select_config(metrics):
    chosen = []
    for target in ("track", "wind"):
        for lead in HORIZONS:
            subset = metrics[(metrics.target == target) & (metrics.horizon_hours == lead)].copy()
            metric = "mean" if target == "track" else "mae"
            # Alpha zero is a baseline row repeated for each candidate; deterministic tie-breaking prefers it.
            subset = subset.sort_values([metric, "alpha", "candidate", "k"], na_position="first")
            r = subset.iloc[0]
            chosen.append({"target": target, "horizon_hours": lead, "candidate": r.candidate,
                           "k": None if pd.isna(r.k) else int(r.k), "alpha": float(r.alpha),
                           "selection_metric": metric, "internal_cv_metric": float(r[metric])})
    return chosen


def _write_uncertainty(oof: pd.DataFrame, selected: list[dict]):
    rows = []
    for config in selected:
        target, lead = config["target"], config["horizon_hours"]
        g = oof[(oof.target == target) & (oof.horizon_hours == lead) &
                (oof.candidate == config["candidate"]) & (oof.alpha == config["alpha"])]
        if config.get("k") is not None:
            g = g[g.k == config["k"]]
        errors = np.abs(g.track_error_km.to_numpy(float)) if target == "track" else np.abs(g.wind_error_kt.to_numpy(float))
        errors = errors[np.isfinite(errors)]
        for q in (50, 80, 90):
            radius = float(np.percentile(errors, q)) if len(errors) else np.nan
            rows.append({"target": target, "horizon_hours": lead, "oof_n": int(len(errors)),
                         "error_quantile_percent": q, "empirical_radius_or_abs_error": radius,
                         "coverage_on_same_oof_errors": float(np.mean(errors <= radius)) if len(errors) else np.nan,
                         "meaning": "descriptive quantile of grouped-OOF errors; coverage measured on same OOF rows, not independent calibration"})
    pd.DataFrame(rows).to_csv(OUT / "phase3_uncertainty_oof.csv", index=False)


def _confirmation(train_ds, x_train, xbase_train, items_train, names, y_pos, y_wind, cv_ne,
                  global_ridge_resid, config):
    # Confirmation consumes the serialized freeze only; this stage has no selection code.
    with FROZEN.open() as f:
        config = json.load(f)
    # This is the first Phase-3 read of confirmation-validation partition data.
    val_ds = CycloneSequenceDataset(ROOT, split="validation")
    from cycloneai.phase3 import build_training_matrix
    x_val, xbase_val, _, val_items, y_pos_val, y_wind_val, cv_ne_val = build_training_matrix(val_ds)
    # Full-nine-training-storm ridge baseline for validation wind.
    rows = []
    for lead in HORIZONS:
        base_wind_val = fit_predict_ridge(xbase_train, y_wind[lead], xbase_val)
        for target in ("track", "wind"):
            c = next(x for x in config["selected"] if x["target"] == target and x["horizon_hours"] == lead)
            kind, k, alpha = c["candidate"], c["k"], c["alpha"]
            if target == "track":
                y_res = residual_target(y_pos[lead], cv_ne[lead])
                correction = np.zeros((len(val_items), 2))
                for comp in range(2):
                    model = fit_residual_model(kind, x_train, y_res[:, comp], _groups(items_train), k=k or 5)
                    correction[:, comp] = predict_residual(model, x_val)
                final_ne = alpha_blend(cv_ne_val[lead], correction, alpha)
                err = score_track(final_ne, y_pos_val[lead], val_items)
                for i, item in enumerate(val_items):
                    plat0, plon0 = phase3.reconstruct_from_ne(item["anchor_latitude"], item["anchor_longitude"], *cv_ne_val[lead][i])
                    plat1, plon1 = phase3.reconstruct_from_ne(item["anchor_latitude"], item["anchor_longitude"], *final_ne[i])
                    rows.append({"storm_id": item["storm_id"], "storm_name": item["storm_name"],
                                 "sequence_id": item["sequence_id"], "anchor_time": item["anchor_time"],
                                 "target": target, "model": "frozen_phase3",
                                 "horizon_hours": lead, "alpha": alpha, "candidate": kind,
                                 "baseline_north_km": cv_ne_val[lead][i, 0], "baseline_east_km": cv_ne_val[lead][i, 1],
                                 "correction_north_km": correction[i, 0], "correction_east_km": correction[i, 1],
                                 "actual_north_km": y_pos_val[lead][i, 0], "actual_east_km": y_pos_val[lead][i, 1],
                                 "baseline_latitude": plat0, "baseline_longitude": plon0,
                                 "final_latitude": plat1, "final_longitude": plon1,
                                 "actual_future_latitude": item["target_lat"][lead],
                                 "actual_future_longitude": item["target_lon"][lead],
                                 "recent_track_history_json": json.dumps(np.asarray(item["track"]).tolist()),
                                 "track_error_km": err[i], "wind_error_kt": np.nan})
            else:
                y_res = global_ridge_resid[lead]
                model = fit_residual_model(kind, x_train, y_res, _groups(items_train), k=k or 5)
                correction = predict_residual(model, x_val)
                final_wind = alpha_blend(base_wind_val, correction, alpha)
                err = final_wind - y_wind_val[lead]
                for i, item in enumerate(val_items):
                    rows.append({"storm_id": item["storm_id"], "storm_name": item["storm_name"],
                                 "sequence_id": item["sequence_id"], "anchor_time": item["anchor_time"],
                                 "target": target, "model": "frozen_phase3",
                                 "horizon_hours": lead, "alpha": alpha, "candidate": kind,
                                 "baseline_wind_kt": base_wind_val[i], "correction_wind_kt": correction[i],
                                 "actual_wind_kt": y_wind_val[lead][i], "track_error_km": np.nan,
                                 "wind_error_kt": err[i]})
        # Add selected baseline predictions for transparent comparisons.
        err_cv = score_track(cv_ne_val[lead], y_pos_val[lead], val_items)
        err_wind = base_wind_val - y_wind_val[lead]
        for i, item in enumerate(val_items):
            plat, plon = phase3.reconstruct_from_ne(item["anchor_latitude"], item["anchor_longitude"], *cv_ne_val[lead][i])
            rows.append({"storm_id": item["storm_id"], "storm_name": item["storm_name"], "sequence_id": item["sequence_id"],
                         "anchor_time": item["anchor_time"], "target": "track", "model": "constant_velocity", "horizon_hours": lead,
                         "track_error_km": err_cv[i], "wind_error_kt": np.nan,
                         "baseline_north_km": cv_ne_val[lead][i, 0], "baseline_east_km": cv_ne_val[lead][i, 1],
                         "baseline_latitude": plat, "baseline_longitude": plon,
                         "actual_future_latitude": item["target_lat"][lead], "actual_future_longitude": item["target_lon"][lead],
                         "recent_track_history_json": json.dumps(np.asarray(item["track"]).tolist())})
            rows.append({"storm_id": item["storm_id"], "storm_name": item["storm_name"], "sequence_id": item["sequence_id"],
                         "target": "wind", "model": "full_train_ridge", "horizon_hours": lead,
                         "track_error_km": np.nan, "wind_error_kt": err_wind[i], "baseline_wind_kt": base_wind_val[i],
                         "actual_wind_kt": y_wind_val[lead][i]})
    pred = pd.DataFrame(rows)
    pred.to_csv(VAL_PRED, index=False)
    aggregate, per = [], []
    for (target, model, lead), g in pred.groupby(["target", "model", "horizon_hours"]):
        values = g.track_error_km.to_numpy() if target == "track" else g.wind_error_kt.to_numpy()
        aggregate.append({"target": target, "model": model, "horizon_hours": lead,
                          "evaluation": "confirmation validation results", **metric_summary(values, target)})
        for (storm, name), sg in g.groupby(["storm_id", "storm_name"]):
            vals = sg.track_error_km.to_numpy() if target == "track" else sg.wind_error_kt.to_numpy()
            per.append({"target": target, "model": model, "horizon_hours": lead, "storm_id": storm,
                        "storm_name": name, **metric_summary(vals, target)})
    agg = pd.DataFrame(aggregate)
    # Phase-2 direct model results are existing confirmation-set references, not re-fit candidates.
    phase2 = pd.read_csv(OUT / "ablation.csv")
    phase2_per = pd.read_csv(OUT / "ablation_per_storm.csv")
    for target, col, metric in (("track", "track_mean_km", "mean"), ("wind", "wind_mae_kt", "mae")):
        direct = phase2[phase2.model.isin(["track", "track_env", "track_sat", "full"])]
        for lead in HORIZONS:
            subset = direct[direct.horizon_hours == lead].sort_values(col)
            best = subset.iloc[0]
            ref = {"target": target, "model": f"best_phase2_direct_{best.model}", "horizon_hours": lead,
                   "evaluation": "previously observed confirmation-validation reference"}
            if target == "track":
                ref.update({"n": int(best.position_n), "mean": float(best.track_mean_km),
                            "median": float(best.track_median_km), "p75": float(best.track_p75_km),
                            "p90": float(best.track_p90_km), "rmse": float(best.track_rmse_km)})
            else:
                ref.update({"n": int(best.wind_n), "mae": float(best.wind_mae_kt), "rmse": float(best.wind_rmse_kt)})
            aggregate.append(ref)
            old_per = phase2_per[(phase2_per.model == best.model) & (phase2_per.horizon_hours == lead)]
            for _, storm_row in old_per.iterrows():
                if target == "track":
                    per.append({"target": target, "model": f"best_phase2_direct_{best.model}",
                                "horizon_hours": lead, "storm_id": storm_row.storm_id,
                                "storm_name": storm_row.storm_name, "n": int(storm_row.position_n),
                                "mean": float(storm_row.track_mean_km), "median": np.nan,
                                "p75": np.nan, "p90": np.nan, "rmse": np.nan,
                                "note": "previously observed phase-2 per-storm reference; percentile/RMSE detail not stored per storm"})
                else:
                    per.append({"target": target, "model": f"best_phase2_direct_{best.model}",
                                "horizon_hours": lead, "storm_id": storm_row.storm_id,
                                "storm_name": storm_row.storm_name, "n": int(storm_row.wind_n),
                                "mae": float(storm_row.wind_mae_kt), "rmse": np.nan,
                                "note": "previously observed phase-2 per-storm reference; RMSE not stored per storm"})
    agg = pd.DataFrame(aggregate)
    agg.to_csv(OUT / "phase3_validation_metrics.csv", index=False)
    pd.DataFrame(per).to_csv(OUT / "phase3_validation_per_storm.csv", index=False)
    _failure_cases(pred)
    return pred, agg, pd.DataFrame(per)


def _failure_cases(pred):
    track = pred[pred.target == "track"].copy()
    base = track[track.model == "constant_velocity"].set_index(["sequence_id", "horizon_hours"])
    corrected = track[track.model == "frozen_phase3"].set_index(["sequence_id", "horizon_hours"])
    joined = base.join(corrected, lsuffix="_base", rsuffix="_corrected", how="inner")
    joined["improvement_km"] = joined.track_error_km_base - joined.track_error_km_corrected
    keep = []
    for lead, g in joined.groupby(level="horizon_hours"):
        base_err = g.track_error_km_base
        thresholds = base_err.quantile([0.25, 0.9])
        groups = {
            "baseline_worked_well": g[base_err <= thresholds.loc[0.25]].nsmallest(5, "track_error_km_base"),
            "baseline_failed_badly": g[base_err >= thresholds.loc[0.9]].nlargest(5, "track_error_km_base"),
            "correction_helped": g[g.improvement_km >= 20].nlargest(5, "improvement_km"),
            "correction_hurt": g[g.improvement_km <= -20].nsmallest(5, "improvement_km"),
        }
        for category, selected in groups.items():
            for (_, horizon), row in selected.iterrows():
                sequence_id = row.name[0]
                keep.append({"case_type": category, "sequence_id": sequence_id,
                             "storm_id": row.storm_id_corrected, "storm_name": row.storm_name_corrected,
                             "anchor_time": row.anchor_time_corrected, "horizon_hours": int(horizon),
                             "recent_track_history_json": row.recent_track_history_json_corrected,
                             "baseline_latitude": row.baseline_latitude_corrected,
                             "baseline_longitude": row.baseline_longitude_corrected,
                             "correction_north_km": row.correction_north_km_corrected,
                             "correction_east_km": row.correction_east_km_corrected,
                             "final_latitude": row.final_latitude_corrected,
                             "final_longitude": row.final_longitude_corrected,
                             "actual_future_latitude": row.actual_future_latitude_corrected,
                             "actual_future_longitude": row.actual_future_longitude_corrected,
                             "baseline_error_km": row.track_error_km_base,
                             "corrected_error_km": row.track_error_km_corrected,
                             "improvement_km": row.improvement_km,
                             "analysis": "descriptive confirmation-validation case; not used to retune Phase 3"})
    pd.DataFrame(keep).drop_duplicates(["case_type", "sequence_id", "horizon_hours"]).to_csv(
        OUT / "phase3_failure_cases.csv", index=False)


def _training_oof_residuals(xbase, items, y_wind):
    groups = _groups(items)
    residuals = {}
    for lead in HORIZONS:
        pred, _ = ridge_oof_predictions(xbase, y_wind[lead], groups, np.arange(len(items)), 3)
        residuals[lead] = residual_target(y_wind[lead], pred)
    return residuals


def _write_train_associations(x, feature_names, y_pos, cv_ne, wind_residuals):
    """Training-only descriptive associations; output is never consumed by selection."""
    from scipy.stats import spearmanr
    rows = []
    for lead in HORIZONS:
        track_res = residual_target(y_pos[lead], cv_ne[lead])
        residual_map = {"track_north_km": track_res[:, 0],
                        "track_east_km": track_res[:, 1],
                        "wind_kt": wind_residuals[lead]}
        for target, residual in residual_map.items():
            for col, name in enumerate(feature_names):
                ok = np.isfinite(x[:, col]) & np.isfinite(residual)
                if ok.sum() < 10 or np.std(x[ok, col]) == 0 or np.std(residual[ok]) == 0:
                    pearson, spearman = np.nan, np.nan
                else:
                    pearson = float(np.corrcoef(x[ok, col], residual[ok])[0, 1])
                    spearman = float(spearmanr(x[ok, col], residual[ok]).statistic)
                rows.append({"horizon_hours": lead, "residual": target, "feature": name,
                             "n": int(ok.sum()), "pearson_r": pearson, "spearman_r": spearman,
                             "interpretation": "training-only descriptive association; not causal and not used for feature selection"})
    pd.DataFrame(rows).to_csv(OUT / "phase3_feature_associations.csv", index=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cv-only", action="store_true", help="run training-storm CV and freeze; do not load confirmation validation")
    parser.add_argument("--confirm-only", action="store_true", help="evaluate the existing frozen configuration once")
    args = parser.parse_args()
    if args.cv_only and args.confirm_only:
        parser.error("choose only one mode")
    OUT.mkdir(parents=True, exist_ok=True)
    if VAL_PRED.exists():
        raise FileExistsError("Confirmation output already exists; refusing a second confirmation run.")
    if args.confirm_only and not FROZEN.exists():
        raise FileNotFoundError("No frozen Phase-3 configuration exists; run --cv-only first.")
    if not args.confirm_only and FROZEN.exists():
        raise FileExistsError("Phase-3 configuration is already frozen; refusing to rerun/retune CV.")
    train_ds, data = _load_training()
    x, xbase, feature_names, items, y_pos, y_wind, cv_ne = data
    if args.confirm_only:
        with FROZEN.open() as f:
            config = json.load(f)
        global_ridge_resid = _training_oof_residuals(xbase, items, y_wind)
        _write_train_associations(x, feature_names, y_pos, cv_ne, global_ridge_resid)
        _write_uncertainty(pd.read_csv(OUT / "phase3_oof_predictions.csv"), config["selected"])
    else:
        folds = grouped_folds(_groups(items), 3)
        metrics, oof, global_ridge_oof, global_ridge_resid = run_cv(x, xbase, items, y_pos, y_wind, cv_ne, feature_names)
        selected = _select_config(metrics)
        _write_uncertainty(oof, selected)
        config = {
            "protocol": "grouped CV within 9 training-development storms; one-time confirmation on SIDR/HUDHUD/MEGH",
            "confirmation_split_loaded_after_freeze": True,
            "former_holdout_status": "compromised; not accessed by this Phase-3 run",
            "folds": 3, "group_unit": "storm_id", "horizons_hours": list(HORIZONS),
            "alpha_grid": list(ALPHAS), "candidate_set": list(CANDIDATES),
            "feature_count": int(x.shape[1]), "ridge_baseline_alpha": 5.0,
            "selected": selected,
            "gating": "not used",
            "neural_residual": "not included: nine development storms and no Phase-2 neural advantage",
            "uncertainty": "empirical horizon-specific training OOF error radii; descriptive, not probabilistic confidence",
            "selection_warning": "small candidate set; CV winner selection has some optimism; confirmation is only three storms"
        }
        with FROZEN.open("x") as f:
            json.dump(config, f, indent=2)
            f.write("\n")
        if args.cv_only:
            print("Training-storm grouped CV finished and phase3_frozen_config.json was written. Confirmation validation was not loaded.")
            print(metrics.to_string(index=False))
            return

    # Confirmation begins only after immutable configuration exists.
    with FROZEN.open() as f:
        config = json.load(f)
    pred, val_metrics, val_per = _confirmation(train_ds, x, xbase, items, feature_names, y_pos, y_wind,
                                                cv_ne, global_ridge_resid, config)
    print("CYCLONEAI PHASE 3 — CORRECTED EVALUATION REPORT")
    print("\nFROZEN CONFIGURATION")
    print(json.dumps(config["selected"], indent=2))
    if not args.confirm_only:
        print("\nTRAINING-CV METRICS")
        print(metrics.to_string(index=False))
    print("\nCONFIRMATION VALIDATION RESULTS — one-time, no retuning")
    print(val_metrics.to_string(index=False))
    print("\nPER-STORM CONFIRMATION")
    print(val_per.to_string(index=False))


if __name__ == "__main__":
    main()
