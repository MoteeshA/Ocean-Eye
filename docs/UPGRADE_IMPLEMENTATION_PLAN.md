# Ocean-Eye upgrade plan based on the current repository

**Prepared:** 2026-09-29
**Companion audits:** [CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md), [MODEL_CAPABILITY_AUDIT.md](MODEL_CAPABILITY_AUDIT.md), [MODEL_EVALUATION.md](MODEL_EVALUATION.md)

This plan translates the pasted upgrade request into repository-sized work. It preserves existing functionality and keeps official products, historical research, NRT observations and Ocean-Eye research output separate. Passing a UI acceptance item does not mean a model is validated.

## Non-negotiable evidence gates

- Never create frontend-only forecast coordinates, synthetic observations, invented metrics, or confidence values.
- Do not convert the historical validation replay into a live forecaster by changing labels.
- Keep the existing `cyclora-position-ridge-v1-research` artifact frozen and in `SHADOW_VALIDATION`; do not retrain it inside this prospective series.
- Do not claim the exposed former test split is a new blind test.
- Do not serve +48/+72, AI intensity, AI classification, or a calibrated uncertainty cone until an artifact with those outputs is trained, evaluated, versioned and independently supported.
- A single official NRT fix can be displayed as a point; an observed path requires at least two distinct valid-time fixes. An AI path requires an eligible forecast record.
- NRT Satellite imagery should remain switchable. The current UI task requests a dark default map without the opaque blue IR image.

## Work phases

| Phase | Deliverable | Existing insertion points | Gate / evidence |
|---|---|---|---|
| 1. Repository/model audit | Completed architecture inventory, model capability and evidence audit, current behavior, gaps and insertion points | `docs/CURRENT_ARCHITECTURE.md`, `docs/MODEL_CAPABILITY_AUDIT.md`, `docs/MODEL_EVALUATION.md` | Findings are traced to source/artifacts; prompt aspirations are not treated as existing functionality |
| 2. Scope and model decision | Completed evidence-based model selection: keep position Ridge in shadow only; do not retrain/promote | `docs/MODEL_SELECTION.md`, `docs/TRACK_FORECASTING.md`, `docs/NRT_AI_FORECAST.md` | Dataset size, source compatibility, horizon support and held-out-storm outcomes drive selection; no architecture selected by novelty |
| 3. Close immediate NRT path/UI gap | Dark map default; visible official observed-path count/reason; clear legend for current fix, actual history, official RSMC forecast and research AI output; optional imagery; unsupported +48/+72 labeled | `NearRealTimeView.tsx`, `styles.css`, `NrtMap` | A one-fix feed displays no invented observed line; no AI line without backend forecast; optional imagery control still works |
| 4. Verify current historical replay contract | Document/API tests proving replay queries exclude targets and later observations; make initialization, horizon and actual reveal explicit | `ReplayService`, `/api/replay`, `/api/forecast`, `StormMap`, `App.tsx` | Tests use an anchor and assert no future input reaches forecast features; actual track stays a separate reveal |
| 5. Model comparison audit | Recompute comparable metrics only from existing frozen artifacts; reconcile README/report tables and identify the best *research* method | `artifacts/evaluation`, `scripts/ml`, `docs/phase2_experiment.md`, `docs/phase3_residual_forecasting.md` | Same storm groups, same target masks and Haversine metric; show per-storm spread; no claim of production fitness |
| 6. Historical forecast simulation expansion | Add +48/+72 only if there are supported labels and trained outputs; otherwise show unavailable for that horizon | `data.py`, training/forecast code, `ReplayService`, API and replay UI | Causal split, whole-storm holdout, baselines, per-horizon errors and reproducibility. Current saved replay supports only +6/+12/+24 |
| 7. Detection/classification/intensity research | Define target/source contracts and assess labels; train only tasks with enough independent examples | `pattern_taxonomy.md`, `pattern_classification_protocol.md`, `candidate_detection.py`, training scripts | Satellite image candidate score is not an official cyclone fix; ARCHER proxy is not physical eye truth; NRT domain shift needs separate validation |
| 8. Multimodal compatibility research | Study a versioned NRT-compatible feature schema; compare current historical inputs with MOSDAC/GIBS, OISST and GFS semantics | `features.py`, `phase3.py`, `nrt.py`, model manifests | Instrument, cadence, units, retrieval time, missingness and forecast-vs-observation semantics must be compatible. Do not silently map GFS to reanalysis or rendered GIBS pixels to HURSAT tensors |
| 9. Probabilistic forecast research | Train/compare a defined probabilistic or residual distribution and evaluate calibration/coverage by whole storm | `phase3.py`, evaluation scripts and artifacts | Independent/grouped coverage and sharpness evidence; current OOF 80th percentile ranges are descriptive and cannot become NRT confidence cones |
| 10. New shadow version (only after phases 7–9) | Versioned artifact, frozen feature contract, source/retrieval provenance, issue gate, baseline snapshots and immutable forecast/verification rows | `shadow_lab.py`, SQLite schema, `/api/shadow/*` | New model ID/version; prospective evaluation starts separately. Never mutate existing v1 shadow records |
| 11. NRT integration expansion | Expose supported horizons and later verification in API, map, right panel and evidence dashboard | `app.py`, `shadow_lab.py`, `NearRealTimeView.tsx`, `ExperimentalForecastLab.tsx` | API is backend-originated; no browser-generated AI track; official and Ocean-Eye lines have distinct sources/styles/status |
| 12. Documentation/release review | README, model-selection, training, NRT, uncertainty, validation and limitations documents reflect measured behavior | `README.md`, `docs/` | Every number has a reproducible artifact; unknown remains explicitly unavailable |

## Model-selection decision

The evidence-based decision is documented in [MODEL_SELECTION.md](MODEL_SELECTION.md): retain the simple baselines for comparison, keep the small position-only Ridge as a shadow candidate, and do not select a production model. The neural multimodal models did not consistently beat simple baselines. The cohort has 15 storms, the former holdout has prior exposure, and confirmation has three storms. No production selection is justified.

## Concrete near-term implementation checklist

1. Immediate UI changes are in the working tree: preserve dark default and optional imagery; show track domains, the “needs 2+ fixes” message, and +48/+72 not-yet-validated.
2. Focused NRT component tests, frontend build, targeted shadow eligibility/causality/verification and NRT API tests passed during this continuation.
3. Before describing live provider freshness in a demo, inspect current cached/provider state through the existing endpoints; freshness is time-sensitive.
4. Add historical replay causal tests before extending model inference; do not expand horizons without training labels/evaluations.
5. Do not retrain against the exposed former test group as if it were untouched.

## Release acceptance boundary

The UI can be made clearer immediately. New operational forecast, AI center, intensity, structure class, +48/+72 estimates, and uncertainty cone are **not acceptance items for a release** until all corresponding data, artifact, inference, provenance, prospective verification, and uncertainty-validation gates have real evidence. The honest current NRT state may be “waiting for enough official fixes”; this is preferable to an AI-looking but unsupported path.
