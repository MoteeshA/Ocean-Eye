# CycloneAI Phase 3: corrected residual forecasting

## Protocol and reason for residual learning

Phase 2 found that constant velocity was the strongest track reference and fixed-alpha tabular ridge was the strongest wind reference. Phase 3 tested whether small, conservative models could correct those baselines. The nine training-development storms were evaluated with deterministic three-fold `GroupKFold` by storm. Every eligible training ridge prediction used to construct an intensity residual excludes that sample's storm. When fitting a residual learner inside an outer fold, ridge residual targets were cross-fitted again using only the outer fitting storms. The outer OOF storm was excluded from ridge and residual fitting.

The configuration at `artifacts/evaluation/phase3_frozen_config.json` was written before loading the confirmation-validation partition. It was not changed after validation. The confirmation run is one-time; `--confirm-only` refuses to run after its predictions file exists.

## Features and fixed candidate set

Features use the four input times only. Track motion summaries encode north/east interval displacement, speed, unit heading vectors, heading dot/cross changes, speed changes, acceleration, and wind/pressure tendencies. Existing phase-2 history and environmental summaries are retained. IRWIN and IRWVP have per-frame mean, standard deviation, p10/p50/p90, fraction below 235 K, means within 200 km / 200–600 km / beyond 600 km, inner-minus-outer contrast, and north/south and east/west half-plane differences. Consecutive changes are included for mean and cold-cloud fraction. Distances use great-circle distance to each frame's indexed center. The fixed 235 K cut is descriptive; it is not converted to cloud height. VSCHN is excluded from the core residual features because visible availability depends on daylight. Features are not selected using validation outcomes.

Pre-registered candidates were fixed residual ridge (L2 alpha 10), fixed HistGradientBoosting (50 iterations, learning rate .05, seven leaves, minimum leaf size 20, L2 5), and inverse-distance analogues with k=5 or 15. Each received the same alpha grid {0, .25, .5, .75, 1}; alpha zero reproduces the physical/ridge baseline. Model, k, and alpha selection used training-storm OOF mean Haversine error for track and MAE for wind. The candidate set was intentionally small. No residual neural model or gate was used: only nine development storms were available and Phase 2 did not show a neural advantage. `scikit-learn==1.6.1` and `scipy==1.13.1` are pinned in requirements.

## Training-storm residual diagnostics

Position residual is actual local displacement minus constant-velocity displacement. The local east/north conversion uses Earth radius 6371.0088 km, wrapped longitude difference, and mean-latitude cosine; the inverse uses that same mean latitude. Final track errors are Haversine distances between reconstructed forecasts and actual coordinates. Wind residual is observed wind minus storm-excluded OOF ridge prediction. All distributions below are training-development OOF/deterministic residuals; per-storm rows are in `phase3_residual_distributions.csv`.

| Residual target | Horizon | Mean | Median | Std | p10 | p25 | p75 | p90 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Track north (km) | +6 h | 0.78 | 0.00 | 28.36 | -36.14 | -16.68 | 17.79 | 35.03 |
| Track east (km) | +6 h | 2.53 | 3.27 | 29.76 | -33.48 | -15.12 | 18.41 | 37.26 |
| Wind (kt) | +6 h | 1.53 | 1.57 | 7.37 | -7.10 | -3.21 | 6.71 | 10.14 |
| Track north (km) | +12 h | 1.03 | 0.00 | 56.71 | -71.83 | -35.58 | 31.13 | 68.94 |
| Track east (km) | +12 h | 6.36 | 6.59 | 58.98 | -71.18 | -26.25 | 42.95 | 78.59 |
| Wind (kt) | +12 h | 3.04 | 2.81 | 13.23 | -12.09 | -6.03 | 12.15 | 18.92 |
| Track north (km) | +24 h | 0.58 | -2.22 | 123.72 | -137.88 | -80.06 | 70.05 | 155.67 |
| Track east (km) | +24 h | 20.60 | 23.11 | 131.36 | -153.47 | -63.12 | 107.48 | 186.24 |
| Wind (kt) | +24 h | 0.70 | -0.98 | 21.55 | -23.04 | -13.89 | 13.19 | 30.55 |

Training-only feature/residual associations are in `phase3_feature_associations.csv`. They were generated descriptively after the freeze and did not feed feature selection. Some motion and IR summary associations appear, but correlations do not establish causality and overlapping sequence windows limit effective independent sample size.

## Grouped-CV results and frozen choices

There are 426, 408, and 372 valid training targets at +6/+12/+24 h respectively. Each row is OOF by storm. The three-fold OOF predictions, metrics, per-storm metrics, fold membership, ridge provenance, and alpha sweep are persisted under `artifacts/evaluation/`.

| Track model | +6 h mean km | +12 h mean km | +24 h mean km |
|---|---:|---:|---:|
| Constant velocity OOF | 34.79 | 70.17 | 158.03 |
| Frozen residual boosting, alpha=.5 | 33.77 | 68.94 | 154.76 |

| Wind model | +6 h MAE kt | +12 h MAE kt | +24 h MAE kt |
|---|---:|---:|---:|
| OOF ridge | 5.89 | 10.59 | 16.59 |
| Frozen analogue residual, k=5, alpha=.25/.25/0 | 5.60 | 10.10 | 16.59 |

The OOF improvements are modest and selection uses the same nine-storm OOF set, so some optimism is expected. Comparing each frozen correction against its same-candidate alpha-zero baseline, track correction improved/worsened per-storm mean error on 6/3 storms at +6 h, 6/3 at +12 h, and 4/5 at +24 h. Wind +6 improved on 4/9 storms and worsened on 5/9; +12 improved on 6/9 and worsened on 3/9. The +24 h wind correction was zero.

## One-time confirmation validation results

These are confirmation-validation results on SIDR, HUDHUD, and MEGH. No Phase-3 choice was changed after the frozen configuration was written.

| Track forecast | +6 h mean / median / p75 / p90 km | +12 h mean / median / p75 / p90 km | +24 h mean / median / p75 / p90 km |
|---|---|---|---|
| Constant velocity | 34.19 / 26.40 / 43.66 / 60.54 | 67.97 / 53.55 / 85.74 / 143.94 | 141.06 / 123.56 / 174.89 / 251.05 |
| Frozen Phase 3 | 33.37 / 26.09 / 45.34 / 58.56 | 67.34 / 54.08 / 81.31 / 128.74 | 143.79 / 129.07 / 170.80 / 283.88 |
| Best Phase-2 direct reference | 35.33 / 29.20 / 43.55 / 61.98 | 71.22 / 59.92 / 87.74 / 135.47 | 144.94 / 123.70 / 179.45 / 275.50 |

| Wind forecast | +6 h MAE / RMSE kt | +12 h MAE / RMSE kt | +24 h MAE / RMSE kt |
|---|---:|---:|---:|
| Full-nine-storm ridge | 6.02 / 8.43 | 10.20 / 13.26 | 17.13 / 20.81 |
| Frozen Phase 3 | 6.00 / 8.60 | 10.49 / 13.75 | 17.13 / 20.81 |
| Best Phase-2 direct reference | 6.65 / 8.67 | 10.35 / 13.61 | 17.04 / 21.00 |

Per-storm results are saved in `phase3_validation_per_storm.csv`. Track mean changes against constant velocity at +6 h were SIDR +2.77 km (worse), HUDHUD −2.18 km, MEGH −2.43 km; at +12 h SIDR +5.66 km, HUDHUD −2.88 km, MEGH −3.51 km; at +24 h SIDR +20.54 km, HUDHUD −2.53 km, MEGH −6.75 km. The aggregate +24 h result is worse because the SIDR degradation outweighs gains on the other two storms. For wind, +6 h MAE changes against ridge were −0.32 kt on SIDR, −0.02 on HUDHUD, and +0.27 on MEGH; +12 h worsened on all three; +24 h is unchanged because alpha is zero.

## Failure, uncertainty, and artifacts

`phase3_failure_cases.csv` records examples where the baseline was good/bad and where the correction helped/hurt, including storm, anchor time, recent track history, baseline forecast, correction, final forecast, actual position, and before/after errors. This is descriptive only. For example, the +24 h correction worsened errors by about 54–58 km for several SIDR/HUDHUD cases; the strongest listed help was a HUDHUD +12 h case improving by 22 km.

The OOF-only uncertainty file reports empirical 90th-percentile error radii/absolute wind errors of about 63.1 km/10.6 kt at +6 h, 134.1 km/20.1 kt at +12 h, and 278.6 km/34.3 kt at +24 h. The reported coverage is measured on the same OOF errors used to obtain each quantile, so it is descriptive and is not an independent calibration or a 90% confidence guarantee.

Plots: `residual_track_comparison.png`, `residual_intensity_comparison.png`, `baseline_vs_corrected_scatter.png`, and `track_error_distribution.png`. Plot axes begin at zero where applicable. `phase3_alpha_cv.csv` also contains the full pre-specified alpha grid. `phase3_analogue_cv.csv` isolates analogue candidates.

## Conclusion and limitations

1. Residual forecasting reduced the grouped-CV track mean at all three horizons by roughly 1–3 km, but the gain is small and selection optimism is possible.
2. That result reproduced on confirmation validation at +6 h and +12 h by less than 1 km, but not at +24 h, which worsened by 2.73 km.
3. Wind analogue residuals improved OOF MAE slightly at +6/+12 h. Confirmation showed a negligible +6 h MAE reduction with worse RMSE, worse +12 h MAE/RMSE, and no +24 h change.
4. Track gains were not stable across storms: SIDR worsened at every horizon while HUDHUD and MEGH improved. Wind gains also varied by storm.
5. Evidence is not strong enough to freeze residual corrections as the demo forecasting architecture. Keep constant velocity and ridge as authoritative forecasts; any correction should remain a clearly labeled experimental comparison.
6. Only nine development storms and three confirmation storms are available; samples overlap within storms; data are historical and source products differ in resolution/cadence. The original former holdout was compromised by prior accidental access. There is no independent blinded final test. New held-out cyclones are required before broader forecasting claims.

The Phase-3-specific protocol suite has 13 passing tests. The broader legacy integrity suite was not rerun because it reads all-storm split metadata containing the compromised former-holdout storm IDs; respecting the current protocol takes precedence. The scientific dataset was not rebuilt or modified. No frontend or independent test evaluation was performed.
