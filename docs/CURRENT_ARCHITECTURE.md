# CycloraAI current architecture audit

**Audit date:** 2026-09-29
**Repository:** `https://github.com/MoteeshA/Cyclora.git`
**Scope:** inspection of the existing checkout and documented experiments; this file does not promote any model or represent an operational readiness assessment.

For the detailed model/input/evaluation audit, see [MODEL_CAPABILITY_AUDIT.md](MODEL_CAPABILITY_AUDIT.md), [MODEL_EVALUATION.md](MODEL_EVALUATION.md), [TRACK_FORECASTING.md](TRACK_FORECASTING.md), and [NRT_AI_FORECAST.md](NRT_AI_FORECAST.md).

## Executive summary

CycloraAI is an existing research application with two distinct workflows: historical replay and a near-real-time (NRT) observation monitor. The historical path includes a source-preserving dataset pipeline, simple forecasting baselines, trained neural forecasting experiments, residual-model studies, historical replay APIs, saved evaluation evidence, and a Three.js/MapLibre frontend. The NRT path independently fetches current provider products, parses official IMD/RSMC reports, screens numerical INSAT imagery for experimental candidates, and records a position-only model in a prospective shadow-validation ledger.

The repository does **not** currently contain a validated production cyclone forecaster. Historical models have not established enough generalization skill for operational use. The NRT shadow model has a strict four-fix gate and only supports +6/+12/+24 hour track positions. It has not produced a sufficiently sized prospective record for a reliable live skill conclusion. It has no live intensity head, no validated live uncertainty cone, and no independent current-center AI model. These are data/model readiness gaps, not merely missing frontend controls.

## What is present and where it lives

| Area | Main files | Current responsibility |
|---|---|---|
| Application shell and mode selection | `frontend/src/App.tsx` | Historical and NRT app state, API calls, view routing, historical replay/evaluation workspaces, command palette, Mission Control |
| Historical map and replay | `frontend/src/components/StormMap.tsx`, `frontend/src/components/StructureView.tsx` | Historical observed track, retrospective forecast display, satellite/environment overlays, 2D/relative-IR structure |
| NRT map and source panels | `frontend/src/components/NearRealTimeView.tsx`, `frontend/src/components/NrtCycloneFocus.tsx`, `frontend/src/components/NrtStructureView.tsx` | Current/last-known official fixes, parsed observed paths, optional official forecasts, satellite/environment context, candidate display, track replay, relative-IR structure |
| Globe and markers | `frontend/src/components/EarthExplorer.tsx`, `frontend/src/components/CatalogGlobe.tsx` | 3D Earth, historical/current/stale/candidate marker domains, marker selection and focus animations |
| Research forecast lab | `frontend/src/components/ExperimentalForecastLab.tsx` | Model manifest, live input eligibility, persisted prospective forecasts, baseline comparison, verification counts and metrics |
| Historical API and prediction assembly | `cycloneai/api/service.py` (`ReplayService`) | Validation-only historical replay; uses a query dataset with targets excluded, training-only fits, and saved descriptive OOF uncertainty |
| NRT provider adapters | `cycloneai/api/nrt.py` | MOSDAC/INSAT, NASA GIBS, NOAA OISST, NOAA GFS, and official cyclone provider retrieval/cache/status |
| NRT candidate screen | `cycloneai/nrt/candidate_detection.py`, `cycloneai/api/app.py` | Numerical INSAT brightness-temperature screen, frame linking, and separate official match checks; output remains candidate evidence, not a confirmed cyclone or forecast |
| Prospective shadow model and ledger | `cycloneai/shadow_lab.py` | Official-fix eligibility, frozen position-history Ridge inference, baseline snapshots, immutable SQLite records, later verification, metrics |
| Historical data and model code | `cycloneai/data.py`, `cycloneai/features.py`, `cycloneai/baselines.py`, `cycloneai/training.py`, `cycloneai/phase3.py`, `cycloneai/models/forecast.py` | Source-aligned sequence dataset, preprocessing, baselines, seeded GRU/CNN encoder variants, residual-model experiments and evaluation |
| Tests | `tests/`, `frontend/src/**/*.test.*` | API/provider contracts, model/data protocol integrity, map logic, and UI behavior |
| Documentation/evidence | `docs/`, `artifacts/evaluation/`, `artifacts/pattern_classification/` | Source contracts, scientific protocols, reports, metrics, plots, frozen configs and experiment outcomes |

## Data flow

### Historical inputs

The historical pipeline is built from NOAA/NCEI IBTrACS best-track references, NOAA HURSAT-B1 satellite channels, NOAA OISST v2.1, and NCEP/NCAR Reanalysis 1. The checked-in metadata reports 15 North Indian Ocean cyclones, 848 aligned observations, 758 complete four-frame sequence windows, and whole-storm train/validation/former-test groups of 9/3/3. Dataset files are under `data/raw/`, `data/interim/`, and `data/processed/`; scripts under `scripts/` download, inspect, preprocess and validate them.

`CycloneSequenceDataset` creates four-observation inputs at approximately −18, −12, −6 and 0 hours. Trained PyTorch variants are in `models/`; scripts and artifacts preserve experiment parameters, predictions and metrics. Training/evaluation includes persistence and constant-velocity references, tabular Ridge, GRU variants, satellite/environment ablations and Phase 3 residual candidates. Validation evidence and caveats are in `docs/phase2_experiment.md`, `docs/phase3_residual_forecasting.md`, and `docs/evaluation_protocol.md`.

Historical replay is intentionally restricted to the validation replay partition. `ReplayService` constructs input features without target columns, fits wind Ridge from training rows only, computes track using constant velocity, and adds OOF-derived empirical uncertainty descriptions. Those uncertainty values are descriptive training-fold statistics, not independently calibrated live prediction intervals. Forecast horizons supported by the historical replay service are +6/+12/+24 hours.

### NRT inputs and inference

The NRT provider adapters expose satellite products, numerical environmental layers, provider freshness, and official cyclone systems. `/api/nrt/systems` fetches/returns official IMD/RSMC state and invokes `process_official_feed` in `cycloneai/shadow_lab.py`; this is the prospective model issuance/verification trigger. Satellite candidate processing is separate and cannot satisfy the official model-input gate.

The registered `cyclora-position-ridge-v1-research` artifact is a frozen, position-only model trained on the historical train storms. It uses four validated official fixes at the required six-hour cadence. A current fix must be fresh; valid and retrieval times must satisfy the issue-time causal checks. Its +6/+12/+24 positions are persisted with input provenance and constant-velocity/persistence comparisons in `data/nrt_cache/shadow_validation.sqlite3`. Later official observations can verify the forecast using great-circle/Haversine distance. It does not consume INSAT/GIBS pixels, SST, GFS, wind or pressure, and does not predict intensity. The registered state is `SHADOW_VALIDATION`, not production approval.

The frontend consumes `GET /api/shadow/status`, `/models`, `/eligible`, `/forecasts`, and `/metrics`. When there is no eligible official history, the correct result is a waiting reason and no AI path. The UI must not invent an observed path from one fix or use historical replay forecasts as if they were NRT output.

## Existing API surface

Historical and shared: `/api/health`, `/api/storms`, `/api/storms/{id}`, `/timeline`, `/api/replay/{id}/{timestamp}`, `/api/forecast/{id}/{timestamp}`, `/api/actual/{id}/{timestamp}`, `/api/analogues/{id}/{timestamp}`, `/api/satellite/{id}/{timestamp}/{channel}`, `/api/storm-structure/{id}/{timestamp}`, `/api/methodology`, `/api/evaluation`, `/api/explain`, `/api/explain/status`, catalog and similarity routes.

NRT: `/api/nrt/status`, `/providers`, `/satellite/latest`, `/satellite/timeline`, `/satellite/image`, `/insat/latest`, `/insat/structure`, `/insat/sequence`, `/insat/image`, `/candidates`, `/sst/latest`, `/environment/latest`, `/storms`, `/systems`, `/cyclones`; plus the `/api/shadow/*` read endpoints described above.

The prospective shadow-validation database is SQLite and append-oriented. The IBTrACS catalog has its own SQLite file. There is no single application-wide database or generic production-inference service.

## What works versus what remains incomplete

### Implemented

- Historical data acquisition/preprocessing and a saved source/quality audit.
- Historical replay with source-time labels and historical forecast/actual separation.
- Baseline, neural, residual and proxy-classifier research artifacts with explicit evaluation caveats.
- Whole-storm evaluation procedures, saved predictions/metrics and Haversine track-error calculations.
- Separate current/stale official observations, official forecast display, environmental context and source freshness in NRT.
- Experimental numerical INSAT candidate screening, clearly separated from official fixes.
- Frozen shadow-only position Ridge inference with a strict causal/freshness/input gate, persisted provenance, baseline outputs and later verification.
- Tests and documentation for key data/API/model boundaries.

### Not established / incomplete

- No validated production NRT AI model and no evidence-based automatic promotion path.
- No NRT model for intensity estimation or cyclone-structure classification.
- The historical neural models have not consistently beaten simple baselines; the confirmation group is only three storms and a former test partition was exposed. No untouched independent test supports production claims.
- Current NRT position histories can fail the four-fix gate; a single official fix yields only a point, not an observed line.
- Live prospective sample size is insufficient for reliable skill or uncertainty calibration. Do not show a live error cone until a method is trained and coverage-validated on independent/appropriate cases.
- NRT shadow forecast supports only +6/+12/+24 positions; +48/+72, intensity, and uncertainty are not supported by the frozen artifact.
- Historical and NRT satellite products/instruments/cadences are not directly interchangeable as model tensors. GFS is model guidance, not observation or historical reanalysis.
- A current-center localization/detection model is not established. The INSAT candidate screen is heuristic/experimental; it is not a validated AI cyclone detector.
- No automated forecast-error dashboard or independent deployable production model package exists beyond the prospective shadow lab outputs.

## Where requested upgrades can be inserted

1. **Historical timestamp simulation:** extend `ReplayService` and `/api/forecast` only with a causal replay dataset/index that contains pre-anchor inputs and hides all post-anchor observations until the actual-track layer. Add explicit regression tests for future-data leakage.
2. **Additional model evaluation:** use the existing dataset contract, storm-level splits and Phase 3 protocol. Do not consume the compromised former test partition as a new unbiased holdout. New independent storm data is needed for a credible final test.
3. **NRT model inference:** any additional model needs a versioned artifact, frozen preprocessing/schema, source-compatible features, causal availability checks, API validation, immutable input/output records, prospective baselines, and a separate research/readiness state. The existing shadow ledger is the closest integration point.
4. **NRT path presentation:** observed official tracks belong to `NrtMap` and `nrtObservedFixes`; the shadow prediction line belongs to the `/api/shadow/forecasts` data flow and must remain visually distinct. A line cannot exist from a single observed fix.
5. **Uncertainty:** create only from a specified probabilistic or calibrated residual method with storm-grouped evaluation and independent coverage evaluation. Historical OOF error radii cannot be described as validated live confidence.
6. **Documentation:** update README and the relevant scientific protocol documents after a feature is implemented and its evidence is real.

## Current working-tree note

At audit time, branch `main` has uncommitted edits in `frontend/src/components/EarthExplorer.tsx`, `frontend/src/components/NearRealTimeView.tsx`, `frontend/src/components/NearRealTimeView.test.tsx`, and `frontend/src/styles.css`. They include an automatic globe startup spin/marker focus interaction and NRT forecast-panel/track UI work from the preceding request. The NRT view defaults to a dark basemap with satellite imagery optional, labels the official path/fix count and AI shadow status separately, explains when fewer than two fixes prevent a real observed line, and marks +48/+72 as not yet validated. The latest focused tests and frontend build pass; targeted backend shadow/Phase-3/NRT API tests pass. These changes remain uncommitted. Do not discard or overwrite them.
