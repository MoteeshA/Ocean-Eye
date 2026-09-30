> Current update: [2026-09-30 implementation and checks](GAP_CLOSURE_2026-09-30.md). Earlier figures below describe prior versions.

# Global IBTrACS track model

`cyclora-global-track-ml` (`ibtracs-global-track-v1`) is a trained multi-output histogram gradient-boosting model for cyclone center positions at +6, +12, and +24 hours. It learns east/north displacement from the latest center, three prior approximately six-hourly fixes, latitude, wind, and pressure when reported. Its historical source is NOAA/NCEI IBTrACS v04r01, 1980–2025. It does not use satellite imagery or GFS fields.

## Training and held-out evaluation

Train storm groups are separated from the held-out storm groups using a stable SHA-256 storm-ID bucket before fitting. All points from one storm stay in one group. The generated manifest is `artifacts/global_track/ibtracs-global-track-v1-metrics.json`; the model artifact is `models/global_track/ibtracs-global-track-v1.joblib`.

The first global held-out results, averaged over storm means, are:

| Lead | AI mean of storm-mean error | Constant-velocity mean of storm-mean error | Held-out storms |
|---|---:|---:|---:|
| +6 h | 30.48 km | 29.58 km | 928 |
| +12 h | 70.51 km | 71.76 km | 928 |
| +24 h | 171.75 km | 184.81 km | 928 |

For the held-out North Indian basin subset, the model scored 31.55 / 66.43 / 144.96 km versus constant velocity at 32.64 / 71.92 / 164.46 km for +6 / +12 / +24 hours (1,826 matched forecast windows). These are retrospective, correlated windows grouped by held-out storm, not independent live trials. They support using this model for track-position prediction research, but do not establish prospective or operational skill.

## NRT serving contract

`/api/nrt/systems` runs inference only for a current official system with four validated, time-ordered positions at approximately six-hour cadence, a latest fix no older than 30 minutes, and causal retrieval timestamps. Output is track-only. The line is anchored at the exact input fix and carries its model version, input time, source freshness and persisted forecast ID. If fewer than four usable fixes exist or the current fix is stale, no AI route is drawn. Issued points, source inputs and constant-velocity/persistence baselines are stored in the append-only shadow ledger so later official fixes can verify them.

NRT inference does not turn this model into an operational warning product. Live NRT skill has not yet been established. The global track artifact does not predict intensity, landfall, calibrated probabilities, or +48/+72-hour positions. A separate track-history intensity model may be returned by the NRT route when eligible, but its historical validation is limited to three storms and live skill is not established. The official IMD/RSMC forecast remains separately sourced.

When this model forecast is available, the response also includes a constant-velocity path from the last observed motion and the historic storm-held-out mean-error comparison for both methods at each supported lead. The NRT map distinguishes the AI path (amber) from the baseline (violet). These values describe the retrospective holdout and do not determine which path will be more accurate for the active storm; Ocean-Eye does not blend them into a consensus forecast.

Rebuild the artifact and metrics with:

```bash
PYTHONPATH=. .venv/bin/python scripts/ml/train_global_track_model.py
```
