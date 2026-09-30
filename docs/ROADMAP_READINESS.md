# Ocean-Eye roadmap readiness

**Checked:** 2026-09-29 against the repository and the supplied upgrade notes.

This is an implementation/readiness audit, not a promise of forecast accuracy. “Implemented” means code/artifacts exist; it does not imply the model is suitable for warnings. External datasets, credentials, compute and independent scientific validation cannot be replaced by frontend work or plausible-looking synthetic values.

## Forecast and data foundations

| Requested capability | Current state | What is needed to finish responsibly |
|---|---|---|
| Global cyclone training | **Implemented for track history:** global IBTrACS model trained from thousands of storms; +6/+12/+24 hindcast and constant-velocity comparison are recorded. | Reproducible independent benchmark; prospective live cases and review. Retrospective metrics are not live skill. |
| Rich atmospheric fields / ERA5 | **Not implemented.** Current global model uses track history (and available reported wind/pressure), not atmospheric cubes. | Authorized CDS access, a reproducible downloader, spatial/time-aligned data inventory, storage/compute budget, missingness/units checks and leakage-safe storm-grouped evaluation. |
| HURSAT temporal imagery | **Historical research exists:** project has HURSAT-based CNN/GRU experiments and a small North Indian Ocean cohort. | Expand globally and quantify image/channel/time coverage; rebuild splits and evaluate independently before using in NRT. |
| Unified global multimodal dataset | **Partial.** Track artifacts are global; HURSAT/environmental fusion data is not a matching global NRT-compatible cube. | Versioned schemas and compatible satellite, ocean and atmospheric samples; explicit instrument, cadence, units and availability timestamps. |
| Longer +48/+72/+120 forecasts | **Not supported by current track artifacts.** | Train/test targets at each lead, storm-held-out baselines and verified skill. Current serving output must stay +6/+12/+24. |
| GraphCast/Pangu/FourCastNet adapters and center extraction | **Not implemented.** | Supported model runtime/weights, hardware, license/access review, input fields and a validated TC center extraction algorithm. These are not available merely by adding an API wrapper. |
| Formal Model Arena / consensus | **Partial:** global track output is compared to same-issue constant velocity and persistence; historical model comparisons exist. | Common causal inputs, versions, matching initialization times, per-storm metrics and predeclared consensus rules. Do not blend official guidance and research output without clear labels. |
| Probabilistic ensemble and calibrated uncertainty | **Not implemented for live forecasts.** | Defined ensemble/residual method, independent coverage and sharpness evaluation, calibration by lead/basin and enough prospective cases. |

## Additional hazards and research

| Requested capability | Current state | What is needed to finish responsibly |
|---|---|---|
| Rapid intensification | **Partial research only:** historical intensity models exist; no qualified NRT RI probability. | A well-defined RI label, global examples, class-imbalance handling, storm-grouped PR-AUC/Brier/reliability evidence and compatible live predictors. |
| Storm size / RMW / wind radii | **Not implemented as a forecast product.** | Trusted size labels, quality audit by basin/time, trained model and validation against independent observations. |
| Rainfall forecast | **Not implemented.** | Time-aligned precipitation targets, topography/moisture/track inputs and spatial verification. GFS precipitation may be shown only as model guidance unless separately evaluated. |
| Storm surge | **Not implemented.** | Hydrodynamic model or verified provider data, bathymetry/coastline/exposure datasets and jurisdiction-specific validation. |
| Impact engine | **Partial:** deterministic district proximity/context exists; no validated impact probabilities. | Population/infrastructure exposure plus hazard-specific calibrated models and local validation. Proximity alone is not impact risk. |
| Satellite center/structure classification | **Experimental candidate screening exists**, but is not a validated center detector or official fix. | Independent labels, retrieval-time-compatible imagery and validation by sensor/basin. |
| Historical analogue search | **Existing similarity/explanation features provide a starting point; embedding retrieval is not established.** | Versioned embeddings, storm-level retrieval evaluation and evidence that analogs add value over simple baselines. |
| Cyclone knowledge graph | **Not implemented.** | Curated entities/source contracts, provenance and update/contradiction rules. |
| Research copilot | **Partial:** evidence summaries/explanations exist; unrestricted research agent behavior is not a forecasting model. | Retrieval evaluation, source attribution, bounded tool contracts and tests against unsupported statements. |
| Out-of-distribution detection | **Not implemented.** | Define distribution-shift targets and alert policy, build basin/sensor/time-shift evaluation, and measure false alarm/miss rates. |
| MLOps / prospective verification | **Foundation implemented:** model manifests, source provenance, append-only forecast records, baseline outputs and later verification in shadow validation. | Operational monitoring, migrations/retention policy, alerting, reproducible retraining and enough live verified cases. Current live skill remains unestablished. |
| TCBench-like benchmark | **Partial:** historical storm-grouped evaluation and NRT baselines/protocols exist. | Unified dataset versioning, benchmark runner, per-storm/per-basin results and leakage/reproducibility checks for every model family. |
| Frontend / Earth view | **Implemented product foundation** with historical replay, NRT, source/status displays, maps and research panels. | Continue interaction/performance/accessibility QA; never imply future satellite frames exist during forecast replay. |

## Verified current behavior

- Backend: `./.venv/bin/pytest -q` — 116 passed.
- Frontend: `npm --prefix frontend test -- --run` — 77 passed.
- Frontend production build: `npm --prefix frontend run build` — passed (Vite emits a large-chunk advisory for map/3D dependencies).
- Live smoke check: API and frontend served locally; current official source had one fresh fix, so NRT global-model issuance correctly returned no path and explained the four-fix requirement. This is expected gate behavior, not a broken forecast.

See [MODEL_CAPABILITY_AUDIT.md](MODEL_CAPABILITY_AUDIT.md), [nrt_validation_status.md](nrt_validation_status.md) and [NRT_AI_FORECAST.md](NRT_AI_FORECAST.md) for the evidence and model limitations. Do not promote research/shadow output to operational warning guidance based on these tests.
