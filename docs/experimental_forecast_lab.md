# AI Forecast & Verification and Prospective Shadow Validation

**Product boundary:** IMD/RSMC remains the official cyclone observation and forecast source. CycloraAI operational forecast status remains **WITHHELD**. Every CycloraAI result described here is **EXPERIMENTAL / RESEARCH — NOT OPERATIONAL GUIDANCE** and is not for warning or safety decisions.

## Current trained inference models

The global IBTrACS track model is `cyclora-global-track-ml` / `ibtracs-global-track-v1`. With four fresh, validated IMD/RSMC fixes at approximately six-hour cadence, it issues +6/+12/+24 position estimates and persists issue-time inputs and constant-velocity/persistence comparisons.

The trained New Delhi intensity model is `cyclora-imd-3min-intensity` / `ibtracs-newdelhi-3min-hgb-v1`. It uses only four official positions and 3-minute sustained winds whose semantics match its New Delhi IBTrACS training subset. At live inference, an official wind range is represented by its midpoint. Its +6/+12/+24 wind estimates are persisted in the same append-only forecast record and may be verified against later time-matched 3-minute official reports. The complete evidence and limits are in [IMD_INTENSITY_MODEL.md](IMD_INTENSITY_MODEL.md).

These are real trained models and real inference when input gates pass. They are still prospective research outputs: the current source history can have only one stale fix, and none has established live operational skill. Stale or incomplete data must produce no AI path. Keep official IMD/RSMC guidance as the only warning authority.

## Pre-implementation audit

The historical training cohort contains 15 North Indian Ocean storms (9 train, 3 confirmation, 3 former holdout), 848 aligned observations and 758 complete four-frame sequences. The former holdout was previously accessed, so it is not blinded or an independent final test. Existing experiment artifacts include seeded PyTorch GRU variants (`track`, `track_env`, `track_sat`, `full`, seeds 17/42/73), train-only preprocessing, tabular ridge and physical persistence/constant-velocity baselines. The existing HURSAT feature builder combines four six-hour track observations with wind/pressure and compact per-frame OISST, NCEP/NCAR and HURSAT proxy summaries. Existing neural variants did not consistently beat simple baselines; none is approved for live use.

This phase added a deterministic outer leave-one-storm-out (LOSO) study. Each of 15 folds holds one entire storm out; median imputation and standardization plus fixed-alpha ridge fits use only the other 14 storms. The primary unit for headline summaries is the cyclone: overlapping sequence errors are first averaged within storm, then each of the 15 storms receives equal weight. The evaluation is retrospective and exploratory: prior development exposed all split groups and the model family was selected after seeing historical evidence. It is not an untouched final test, prospective skill, or operational validation.

| Model / baseline | +6 h mean track error (km) | +12 h | +24 h | Interpretation |
|---|---:|---:|---:|---|
| Constant velocity | 34.26 | 68.00 | 150.55 | Physical reference, same held-out storms |
| Position-history ridge | 33.10 | 64.54 | 144.86 | Slightly lower retrospective mean; not enough to establish live skill |

Each LOSO horizon has 15 held-out storms. The frozen candidate is a modest position-only ridge, not a neural model. It is trained once on the existing nine-storm train partition (444 complete sequences), uses four past center positions, fixed alpha 5.0 and train-only median/mean/scale arrays. Its artifact is `models/shadow/cyclora-position-ridge-v1-research.json`; its SHA-256 and feature/schema versions are included in that file and the model registry. Do not retrain or replace this version within its prospective series. A replacement requires a new version and separate scorecard.

### Historical-to-NRT compatibility audit

| Research feature | Historical source | NRT source currently present | Units compatible? | Timing compatible? | Reliably available? |
|---|---|---|---|---|---|
| Four past center positions | IBTrACS-aligned best-track fixes; sequence offsets −18, −12, −6, 0 h | Validated official IMD/RSMC bulletin fixes, with limited linked recent history | Degrees are compatible; provider/analysis semantics differ and have no transfer calibration | Only if all four real fixes align at six-hour cadence within ±30 min and were retrieved by issue time | **No, not routinely.** The NRT adapter currently preserves only the reports it can link; current examples have fewer than four |
| Wind inputs used by historical `track` model | IBTrACS wind in kt; source averaging semantics vary | IMD bulletin reports often use 3-minute sustained km/h, or omit wind | **No** without a documented conversion and per-source semantic check | Discrete bulletin times, not guaranteed to align with HURSAT sequence anchors | Incomplete; excluded from this frozen position-only model |
| Pressure inputs used by historical `track` model | IBTrACS pressure in hPa, frequently missing | IMD may report central pressure; many bulletins omit it | Unit can match, missingness and reporting process do not | Not reliably aligned to historical six-hour feature sequence | Incomplete; excluded from the frozen model |
| Satellite IR / WV / visible | NOAA HURSAT-B1 IRWIN/IRWVP/VSCHN matched to historical best-track anchors | MOSDAC/SAC-ISRO INSAT-3DS TIR1 calibrated brightness temperature; NASA GIBS may provide rendered imagery | TIR1 temperature has physical K values, but instrument/channel/calibration differ; GIBS rendered imagery is not a numerical HURSAT tensor | INSAT granules are roughly 30 min; GIBS is a daily rendered product | Satellite display is available intermittently; not compatible with this model and not used |
| SST | NOAA OISST v2.1 daily AVHRR, native historical grid | NOAA OISST v2.1 daily analysis | Product family/units match, but latest analysis can be preliminary/lagged and grid snapshot may differ | Daily, not an instantaneous issue-time field | Context product available subject to source/cache status; not used by this model |
| Environmental fields | NCEP/NCAR reanalysis summaries, including 850/200 hPa winds and MSLP | NOAA GFS model-cycle fields through NOMADS | **No:** reanalysis observation-like history vs forecast guidance | GFS initialization, valid and retrieved times differ; only runs available by issue can be considered | Often available as model guidance, not equivalent historical features; not used |
| Official observation / verification | IBTrACS best-track position and intensity targets | Parsed official IMD/RSMC observed fixes; bulletins preserve source/retrieval time and explicit forecasts separately | Center coordinates align dimensionally; intensity semantics are not assumed compatible | Observation valid time is separate from source retrieval time | Current official fixes may be available; retrospective archive matching and full history remain incomplete |

The position-history Ridge schema intentionally excludes satellite, SST, GFS, wind and pressure. The separate global IBTrACS track model may use available history wind/pressure features, and the New Delhi intensity model consumes only explicitly compatible 3-minute sustained winds. Neither model uses INSAT imagery, SST, GFS or official future forecast points as AI inputs. Four real official positions must still exist; no interpolation, stale feed, candidate screen, official future forecast point, environmental grid field, or later retrieval can satisfy that requirement.

## Model manifest and readiness

`cyclora-position-ridge-track-only` / `cyclora-position-ridge-v1-research` is registered with methodology version `storm-loso-ridge-alpha5-position-history-v1`, feature schema `official-track-four-fixes-six-hour-v1`, train storms, training date/sequence count, fixed preprocessing, supported +6/+12/+24 h horizons, SHA-256 and retrospective evaluation summary. Its state is `SHADOW_VALIDATION`, meaning it is registered for this prospective experiment only. It does not mean validated live skill or operational approval. It has no wind output. The only serving features are four center positions; the satellite, SST and GFS layers remain context and are not model input.

## Issue-time gate and causal record

The existing `/api/nrt/systems` refresh invokes the lab after the official IMD/RSMC adapter has returned. The attempt is idempotent for the same stable linked-system ID, source fix and model version. Issuance requires an `AVAILABLE` official feed, a `CURRENT` system, four validated official fixes, each source retrieval no later than the actual model issue time, the latest valid time no more than 30 minutes old, no future-valid observations, and three six-hour intervals within ±30 minutes. The parser now gives linked IMD reports a stable track identity derived from their earliest parsed fix. Candidate-screen output is a separate API and cannot call this path.

For every attempt that fails the gate the API returns the concrete reason. At the latest check, the official IMD/RSMC cache is `STALE`, the latest validated fix is 35 hours old, and no validated current system is available. This blocks issuance; there are **zero prospective forecasts** and no fake pending count. The frozen model is not run on unverified, stale, or partial inputs.

The issue timestamp is when the service actually invokes the model, not a backdated bulletin time. It records source valid time separately from source retrieval/availability time. Inputs discovered now from a cached bulletin are conservatively treated as available at that cache retrieval timestamp; the system does not claim earlier possession. Model-valid time is issue time plus the supported horizon. GFS/SST/satellite data are explicitly absent from the snapshot.

## Storage and append-only semantics

SQLite lives at `data/nrt_cache/shadow_validation.sqlite3`, outside the historical dataset. Tables separate `model_registry`, `forecasts`, `forecast_horizons`, `input_provenance`, `baseline_outputs` and `verifications`. Database triggers prevent updating or deleting frozen forecast values, provenance, baselines and verification rows. Only a horizon's verification state and a forecast's derived overall lifecycle status can advance. Browser code has read-only endpoints; no endpoint can rewrite values.

Each forecast stores its feature/schema and model versions, official system/provider identity, issue time, source observation time, canonical input snapshot JSON and SHA-256, derived features, retrieval timestamps and source checksums. For each issue, CycloraAI, constant velocity (least-squares motion over the same four official fixes) and position persistence are recorded simultaneously. A unique constraint prevents duplicate issue for `(provider, system, source observation time, model version)`; restarting the API reopens the same persistent store.

## Verification and metrics policy

All +6/+12/+24 horizons start as `PENDING`. Verification uses only later validated current IMD/RSMC observations for the same stable linked system; it never uses GFS or experimental satellite candidates as truth. A unique observation within ±30 minutes of the forecast valid time is matched to the nearest valid time; exact matches are preferred. If more than one candidate is equally near, the horizon stays pending. A 30-minute tolerance accommodates official synoptic/report timestamp rounding and is stored alongside the actual observation time. Track error is great-circle Haversine distance in km using the project radius 6371.0088 km. If there is no valid match after a 24-hour grace period, the horizon becomes `UNVERIFIED` with no metric.

Track and wind are verified separately. Track verification scores great-circle position error against later validated IMD/RSMC observations. Wind verification is attempted only when both the stored intensity estimate and matched official fix include the compatible 3-minute convention; the official range is reduced to its midpoint, so its interval width is not scored. No compatible later wind remains explicitly unscored. Metrics are separated by model version and require enough prospective cases for a meaningful conclusion; no automatic promotion occurs.

## UI, API and operational boundaries

The app exposes AI Forecast & Verification from the NRT header, historical workbench, and command palette. It shows the separate IMD/RSMC guidance owner, actual input-gate reasons, frozen model manifests, persisted counts, track forecasts and baselines, wind estimates, pending/verified/unverified states, and version-isolated prospective scorecards. AI track and intensity estimates carry clear research and not-official guidance labels. If no forecast exists, the UI says why instead of drawing invented future points. Official tracks and forecasts stay separate from AI records.

Read-only APIs:

- `GET /api/shadow/status`
- `GET /api/shadow/models`
- `GET /api/shadow/eligible`
- `GET /api/shadow/forecasts`
- `GET /api/shadow/metrics`

The refresh path is the only production issuance/verification trigger. It reuses the existing 15-minute official feed refresh; no new polling loop is added. Restart safety is provided by SQLite. The official current feed continues to drive official map overlays, and CycloraAI output cannot be mistaken for the RSMC forecast.

## Limitations and continuation criteria

- No prospective forecast has been issued yet because current parsed NRT official history has fewer than four six-hourly validated fixes (or otherwise fails the time/freshness gate). This is a real input limitation, not a fake “running” demo.
- Historical LOSO includes previously exposed split groups and has modest mean differences; it is exploratory and may be optimistic.
- Position-only generalization from IBTrACS best-track fixes to IMD bulletins is not independently established. This is exactly what the shadow series must measure.
- INSAT imagery, SST and GFS are not silently adapted into these track/intensity models; intensity inference requires the matching New Delhi 3-minute wind convention.
- Exact long-term system linking depends on overlap of official forecast waypoints in the existing conservative parser. Unlinked reports remain separate; no identity is guessed.
- The Lab is not a warning system and no result automatically changes operational status.

A later version should be trained/frozen only after an explicit research review; its new version ID, artifact checksum, schema and scorecard must remain separate. Operational promotion requires a separate governance decision and independent prospective evidence, not this implementation alone.
