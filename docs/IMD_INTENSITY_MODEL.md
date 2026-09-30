# New Delhi 3-minute intensity model

## Trained model and data contract

`cyclora-imd-3min-intensity` (`ibtracs-newdelhi-3min-hgb-v1`) is a fitted histogram-gradient-boosting model for maximum sustained wind. Training uses only IBTrACS v04r01 rows attributed to New Delhi with the catalog's `3-minute` wind-averaging label. Inputs are four approximately six-hourly positions and sustained-wind values, plus wind changes, location, and actual time gaps. It does not use IR, SST, GFS, pressure, official forecast points, or a language model.

At NRT inference, an IMD bulletin's sustained-wind range is converted to knots and represented by its midpoint. The model rejects inputs without an explicit 3-minute wind-averaging period. Four fresh official fixes are required by the shared NRT gate. A missing wind value at an earlier fix is imputed using training-only medians; the latest fix must include wind. Track forecasts remain independent from wind estimates.

The reproducible trainer is `scripts/ml/train_imd_intensity.py`. It writes the fitted estimators to `models/imd_intensity/ibtracs-newdelhi-3min-hgb-v1.joblib` and the versioned evaluation/checksum manifest to `artifacts/imd_intensity/ibtracs-newdelhi-3min-hgb-v1.json`.

## Evidence

The fixed storm-ID hash split uses 181 training storms (2,358 windows) and 37 held-out storms (440 windows). A separate temporal audit trains on 144 whole storms first reported before 2016 and evaluates on 74 later storms (1,144 windows). All scored forecasts use +6/+12/+24 h targets. The benchmark is wind persistence from the latest fix.

| Lead | Fixed-holdout model MAE | Fixed-holdout persistence MAE | Later-years model MAE | Later-years persistence MAE | Storm-weighted later-years gain |
|---|---:|---:|---:|---:|---:|
| +6 h | 3.652 kt | 3.689 kt | 3.859 kt | 3.601 kt | −0.506 kt (95% storm bootstrap: −0.815 to −0.184) |
| +12 h | 6.196 kt | 7.159 kt | 6.606 kt | 7.225 kt | −0.256 kt (95% storm bootstrap: −0.900 to +0.439) |
| +24 h | 10.890 kt | 14.409 kt | 12.301 kt | 14.301 kt | +0.489 kt (95% storm bootstrap: −0.735 to +1.764) |

These results justify running and prospectively monitoring the model; they do **not** demonstrate robust live skill. The later-years storm-weighted uncertainty interval spans zero at every lead. NRT model estimates are therefore recorded as research shadow outputs and scored only against later, time-matched, compatible IMD observations. The dashboard must not call these official guidance or validated warning products.

## Live verification

When the official track gate passes, each global-track forecast record freezes the companion intensity model version/checksum, exact IMD 3-minute range midpoints, issue/observation times, and +6/+12/+24 wind estimates. Later IMD fixes are compared only when their observation time is within the existing 30-minute match tolerance and they carry compatible 3-minute wind. The shadow scorecard reports prospective wind MAE and the number of compatible verifications. Missing compatible observations remain unscored.

## Limits

- No +48 h wind estimate is trained or issued.
- No calibrated wind interval, category transition, landfall, or warning is produced.
- The fixed holdout is retrospective, not a blinded operational evaluation; temporal validation still has storm-level uncertainty.
- The bulletin range midpoint loses the interval width and gust distinction.
- Forecast runs require four fresh official fixes; a one-fix or stale feed correctly produces no AI track path or intensity estimate.
- The image-based cold-cloud screen remains a candidate heuristic, not a trained cyclone detector. No expert-annotated INSAT center/mask set is present to train and validate such a detector.

This is a real trained, versioned inference model with real later-observation verification wiring. It is not an official cyclone warning service, and prospective skill remains unestablished.
