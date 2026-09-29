# Model evaluation evidence

## Dataset partitions

The historical cohort has 15 storms (9 train, 3 confirmation validation, 3 former test), 848 aligned observations and 758 complete sequence windows. The former test group has prior exposure and is not a blinded final test. Training/selection uses storm-level grouping; windows from one cyclone are not treated as independent storm cases.

## Track metrics

Source: `artifacts/evaluation/storm_loso/aggregate.csv`. The LOSO script leaves one complete storm out per fold, fits preprocessing/model only on the other storms, reduces overlapping windows within each storm, then summarizes across storms.

| Method | +6h mean km | +12h mean km | +24h mean km |
|---|---:|---:|---:|
| Position persistence | 77.21 | 152.11 | 298.00 |
| Constant velocity | 34.26 | 68.00 | 150.55 |
| Position-history Ridge | 33.10 | 64.54 | 144.86 |
| Ridge with track only | 32.53 | 63.65 | 142.77 |
| Ridge with full multimodal features | 35.80 | 72.97 | 177.82 |

All LOSO means cover 15 storms. This is retrospective exploratory evidence, not an unbiased final test or prospective verification. Ridge position history is only slightly below constant velocity on the aggregate; multimodal features do not automatically improve track error.

## Neural confirmation evidence

Source: `artifacts/evaluation/ablation.csv` and `artifacts/evaluation/phase3_validation_metrics.csv`. The confirmation group contains 3 storms (SIDR, HUDHUD, MEGH). Mean position errors in km:

| Model | +6h | +12h | +24h |
|---|---:|---:|---:|
| Constant velocity | 34.19 | 67.97 | 141.06 |
| GRU track | 35.33 | 71.22 | 153.35 |
| GRU track + environment | 41.50 | 82.23 | 166.18 |
| CNN+GRU track + satellite | 36.47 | 72.65 | 144.94 |
| Full track/environment/satellite fusion | 42.42 | 84.95 | 163.07 |
| Frozen Phase-3 residual model | 33.37 | 67.34 | 143.79 |

The neural track model does not beat constant velocity on these aggregate validation horizons. The residual model is marginally lower at +6/+12 and higher at +24. This is not enough evidence to select any model for operational use.

## Intensity and uncertainty

Historical neural/frozen phase-3 experiments have wind MAE on the 3-storm confirmation set: constant wind persistence 6.28 / 11.89 / 22.11 kt and phase-3 model 6.00 / 10.49 / 17.13 kt at +6/+12/+24. The NRT Ridge artifact does not output wind; source averaging/reporting conventions also differ. These historical errors do not justify NRT intensity estimates.

The Phase-3 OOF uncertainty file contains empirical residual/error radii, explicitly descriptive. There is no confirmed independent coverage calibration for NRT; do not call these confidence intervals or display a live cone.

## Reproduction and test commands

Training/evaluation commands are documented in [MODEL_CAPABILITY_AUDIT.md](MODEL_CAPABILITY_AUDIT.md). This continuation turn inspected stored outputs and did not retrain or rewrite model artifacts. Targeted checks run for this turn are listed in the task report; test outcomes should not be confused with scientific model validation.
