# Implementation and functional evidence — 2026-09-30

## Delivered

- Trained and integrated track ensemble v2: three storm-bootstrap regressors per lead at +6/+12/+24/+48/+72 hours. Separate chronological training, calibration and evaluation storm groups. Artifact checksum checked during inference; ensemble member positions, spread and feature-domain flags returned.
- IMD 3-minute intensity model connected to uploaded-fix forecasting with an explicit wind-convention selector. Existing model has 181 training and 37 evaluation storms; live skill remains unestablished.
- Trained six-class NOAA ADT scene classifier on 223 scenes from nine storms. Validation uses 80 scenes from three different storms: accuracy 48.75%, balanced accuracy 35.62%, macro F1 0.326. Displayed as low validation skill. Algorithm labels are distinct from expert morphology labels.
- Exact-byte archive provenance for supported NetCDF uploads. Incompatible classifier inputs retain numerical analysis. Classifier selection ignores superseded requests.
- Expert-label consensus isolated by storm to avoid cross-storm annotation leakage.
- Durable email queue, deduplication, expiry, bounded retries and conservative handling of uncertain SMTP acceptance. Background worker runs while the server runs, even with the browser closed. One configuration test was accepted by Gmail SMTP; inbox receipt was not independently verified. No credentials are tracked.
- Future forecast steps keep the latest observed IR explicitly labeled; they do not request nonexistent future satellite observations.
- Mission Control lists artifact-backed readiness and unmet requirements.

## Track evaluation

| Lead | Evaluation storms | Model mean storm error (km) | Constant velocity (km) |
|---|---:|---:|---:|
| 6 h | 560 | 36.5 | 37.6 |
| 12 h | 553 | 80.6 | 85.3 |
| 24 h | 535 | 184.7 | 202.5 |
| 48 h | 500 | 427.0 | 496.2 |
| 72 h | 436 | 657.6 | 811.5 |

These are temporal retrospective evaluations, not a project-wide untouched final test. Previous model versions used this catalog. Targets are conditional on a later reported position. Calibration is based on storm-maximum residuals; live uncertainty coverage has not been established.

## Checks

- Backend: 155 passing tests, including real model inference, chronology/domain checks, email queue and archive provenance.
- Frontend: 91 passing tests.
- Production TypeScript/Vite build passes. Vite reports a large bundle warning.
- Browser: Mission Control readiness renders; Satellite Lab returns five track leads and three wind leads using synthetic test fixes, and the archive classifier renders a CDO result. These checks confirm integration, not predictive correctness.
- Restarted local server; readiness and notification endpoints return successfully. Email status READY, collector enabled and no poll error. The current official feed is STALE, so no live alerts or new live forecasts were fabricated.

## Remaining scientific requirements

- Independent expert seven-class morphology labels and held-out evaluation; validated INSAT/general-upload transfer.
- Better scene-classification skill and more minority-class examples.
- Prospective live verification of track, intensity and uncertainty.
- Time-aligned satellite/atmospheric training data and a fitted multimodal forecast model.
- A trained, evaluated future IR evolution model. Moving or recoloring a fixed observed image is not a predicted cloud sequence.
- Hazard-specific rainfall, surface wind, surge and impact data/models; district proximity alone is not hazard prediction.

These requirements remain visible in the app. The release is not certified operational warning guidance.
