# Ocean-Eye model capability audit

**Audit date:** 2026-09-30
**Repository state:** local `main` checkout; see current intensity-model evidence in `docs/IMD_INTENSITY_MODEL.md`.
**Evidence inspected:** source in `cycloneai/`, frozen JSON under `models/`, evaluation CSV/JSON under `artifacts/`, processed split metadata, and the existing scientific protocol docs.

## Findings at a glance

Ocean-Eye currently has several kinds of research models, not one universal operational AI:

1. **Neural historical experiments:** PyTorch GRU/CNN fusion variants in `cycloneai/models/forecast.py`, with saved seeded checkpoints. They estimate future track displacement and wind at +6, +12 and +24 hours from historical four-time-step samples. They are evaluated on three confirmation storms and did not establish a consistent advantage over simple references.
2. **Retrospective classical comparisons:** storm-grouped Ridge candidates in `scripts/ml/run_storm_loso.py`, including a position-history-only Ridge and feature ablations. These retrospective LOSO results are exploratory because previous project development exposed all split groups.
3. **Frozen NRT shadow candidate:** `cyclora-position-ridge-track-only`, version `cyclora-position-ridge-v1-research`, implemented in `cycloneai/shadow_lab.py` and `models/shadow/cyclora-position-ridge-v1-research.json`. It predicts position displacement only, from four recent official track positions. It is permitted only in prospective shadow evaluation, not operational guidance.
4. **Global track model:** `cyclora-global-track-ml`, version `ibtracs-global-track-v1`, trained from global IBTrACS storm histories. It predicts +6/+12/+24 positions and is now wired to a separate freshness-gated, append-only NRT shadow issuance/verification path. It has retrospective storm-held-out metrics but no established prospective NRT skill.
5. **IMD-compatible intensity model:** `cyclora-imd-intensity`, trained on New Delhi 3-minute IBTrACS winds, is wired into gated NRT shadow issuance and prospective matched-wind scoring. It only issues after four valid, approximately six-hourly fixes; it does not currently clear a conservative multi-split promotion bar. See `docs/IMD_INTENSITY_MODEL.md`.
6. **Experimental pattern/eye proxy:** grouped image/feature classification artifacts exist, but the project’s own data inventory says a project taxonomy is not assigned. This is not a validated cyclone-stage classifier or center detector.

## Dataset and observations

- **Cohort:** 15 North Indian Ocean cyclones from 2007–2015; Bay of Bengal and Arabian Sea.
- **Aligned observations:** 848; **complete four-frame sequences:** 758.
- **Whole-storm split:** 9 training storms, 3 confirmation-validation storms, 3 former test storms. The former test group was accessed in an earlier project run and is compromised as a blinded final holdout. Confirmation consists of SIDR, HUDHUD and MEGH only.
- **Track/labels:** IBTrACS positions, wind and pressure references. Prepared targets at +6/+12/+24 contain future latitude, longitude and wind where available; target masks preserve missing values.
- **Satellite:** NOAA HURSAT-B1 IRWIN, IRWVP and visible channel products, aligned at historical observation times. Satellite availability is not identical across every frame; validity masks are retained.
- **Ocean/environment:** NOAA OISST v2.1 daily SST and NCEP/NCAR Reanalysis 1 wind/sea-level-pressure fields.
- **NRT:** official IMD/RSMC parsed bulletins, MOSDAC INSAT-3DS TIR1 when available, NOAA OISST, NASA GIBS rendered visual imagery and NOAA GFS model guidance. These do not form the historical neural model’s input schema: instrument, cadence, semantics and preprocessing differ. GFS is forecast guidance, not NCEP/NCAR reanalysis.

## Model contracts

| Model family | Inputs actually used | Outputs | Training/evaluation scope | Current status |
|---|---|---|---|---|
| GRU `track` | Four historical positions relative to anchor plus track wind/pressure feature history and missing indicators | East/north displacement and wind at +6/+12/+24 | Train partition, 9 storms; early stopping on 3 validation storms; 3 seeds | Historical research only |
| GRU `track_env` | `track` plus four-step summaries from historical SST/NCEP fields | Same 3 horizons × position/wind | Same train/validation protocol | Historical research only |
| CNN+GRU `track_sat` | `track` plus four HURSAT frames, three channels and valid-pixel masks | Same 3 horizons × position/wind | Same train/validation protocol | Historical research only |
| Fusion `full` | `track`, historical environment and HURSAT image sequences | Same 3 horizons × position/wind | Same train/validation protocol | Historical research only |
| LOSO Ridge family | Four prior sequence steps; variants add historic environmental or compact satellite summary features | Historical future displacement and, for some variants, wind | 15 outer leave-one-storm-out folds; preprocessing fit within training folds; exploratory retrospective results | Research comparison only |
| Frozen NRT Ridge v1 | Four official cyclone positions at −18, −12, −6 and 0 hours, converted to local tangent-plane position features | Position at +6/+12/+24; no wind | Fit on 9 training storms / 444 sequences; LOSO summary is retrospective, then separate gated prospective shadow validation | `SHADOW_VALIDATION`; not production |
| Global IBTrACS track v1 | Four official fixes plus available wind/pressure history at approximately six-hour cadence | Center positions at +6/+12/+24, constant-velocity comparator, retrospective comparison values | 3,616 training storms and 928 storm-held-out storms; 1980–2025 IBTrACS archive | `SHADOW_VALIDATION`; prospective NRT verification now wired, not operational |
| IMD intensity model | Four official fixes, midpoint of 3-minute sustained-wind range, cadence and motion history | Maximum sustained wind estimate at +6/+12/+24 kt, plus persistence comparator | 181/37 storm-group split and separate pre-2016/later-years split; New Delhi 3-minute IBTrACS | Trained shadow estimate; no lead clears conservative promotion bar; prospective skill unestablished |

The neural model returns a `[batch, 3, 3]` tensor: three horizons by east displacement (km), north displacement (km), and wind (kt), after stored train-only normalization. This is a deterministic point output, not a probability distribution. Track-only models do not use imagery even though the product has satellite data.

## Leakage and split review

The historical loader selects four observations at −18, −12, −6 and 0 hours and checks they are ordered and no later than the anchor. Future positions/winds are loaded as targets only. Neural training builds train and validation datasets separately; the training function explicitly asserts disjoint storm IDs and saves train/validation storm provenance. Phase-3 methods use storm-grouped folds and out-of-fold predictions; the LOSO script reconstructs preprocessing and Ridge fits within each held-out-storm fold.

These controls reduce leakage in the current experiments; they do not repair the former test group's prior exposure. The small overlapping-window sample size also means windows cannot be treated as independent storms. No confirmed leakage finding was observed in the inspected serving/training cutoff checks, but this is not a complete independent reproducibility audit of every historical artifact.

## Metrics and what they say

The strongest comparable position-only retrospective summary in `artifacts/evaluation/storm_loso/aggregate.csv` is mean per-storm track error:

| Method | +6 h km | +12 h km | +24 h km |
|---|---:|---:|---:|
| Persistence | 77.21 | 152.11 | 298.00 |
| Constant velocity | 34.26 | 68.00 | 150.55 |
| Position-history Ridge | 33.10 | 64.54 | 144.86 |

These are 15-storm retrospective LOSO means, **not prospective NRT skill and not an untouched final test**. The Ridge advantage over constant velocity is modest (about 1.17, 3.46 and 5.69 km in these respective mean summaries); the paired comparison varies by storm and is not evidence for operational promotion.

On the 3-storm confirmation set, phase-2 direct `track` GRU validation mean errors were 35.33 / 71.22 / 153.35 km at +6/+12/+24; constant velocity was 34.19 / 67.97 / 141.06 km. The neural track model did not beat that baseline on those aggregate horizons. The satellite `track_sat` had mean 36.47 / 72.65 / 144.94 km, while `full` had 42.42 / 84.95 / 163.07 km. Phase-3 frozen residual output was 33.37 / 67.34 / 143.79 km: slightly lower than constant velocity at +6/+12 but worse at +24. Three storms are too few to support a generalization or operational claim.

## NRT inference readiness

NRT inference code exists for both the frozen position-only Ridge artifact and the separate global IBTrACS track artifact. The shadow lab demands four validated official fixes at approximately six-hour cadence (±30 minutes), checks retrieval/issue-time causality and latest-fix freshness, and persists global-model forecast points, input provenance, and same-issue constant-velocity/persistence references. Later official fixes are matched and scored in the same append-only ledger. Both track artifacts support +6/+12/+24 only. The global model may use reported track wind/pressure inputs; neither track model uses the NRT satellite layer, SST or GFS.

That is real model inference in a research shadow pipeline, but it is **not a validated production NRT forecast**. With stale/unavailable official feed or insufficient fixes, the gate returns a reason and does not issue a point. Existing shadow store is `data/nrt_cache/shadow_validation.sqlite3`; this cache is local/ignored data and may differ by machine. Do not cite its counts without rechecking it at the time of a demo.

## Answers to the requested audit questions

1. **Model exists?** Yes: seeded historical GRU/CNN fusion experiments, classical Ridge research comparisons, a frozen position-only Ridge shadow model, a global IBTrACS track model, a separate small-cohort track-history intensity model, and an experimental pattern proxy.
2. **Actual prediction?** Historical sequence models predict future track displacement and wind targets. The frozen NRT Ridge and global IBTrACS model predict track; a separately qualified intensity candidate can be returned when its input gate passes.
3. **Data?** Historical IBTrACS + HURSAT-B1 + OISST + NCEP/NCAR. NRT shadow Ridge uses only recent validated official positions.
4. **Dataset size?** 15 storms, 848 aligned observations, 758 complete historical sequence windows; 9/3/3 storm split.
5. **Supported horizons?** Training/evaluation and shadow artifact: +6/+12/+24 hours. No supported +48/+72 output is established.
6. **Validated horizons?** Historical exploratory/confirmation evidence exists at +6/+12/+24 but is not enough for operational validation. NRT prospective skill is not established; no confirmed NRT forecast/verification sample is demonstrated by the checked-in historical CSVs.
7. **NRT inference?** Yes, gated shadow inference and append-only verification code exists for the position-history Ridge and global IBTrACS model. It remains ineligible when fixes are missing/stale. Operational NRT AI is still withheld.
8. **AI track on NRT?** The UI draws a research line only when an eligible current-system issuance matches the selected source time. It remains absent while there is no eligible forecast. A single observation is only a point.
9. **Uncertainty?** No calibrated NRT uncertainty. Phase-3 OOF radii are descriptive and cannot be labeled as live confidence.
10. **Intensity?** A separate New Delhi 3-minute-compatible trained model now estimates +6/+12/+24 maximum sustained wind when the strict input gate passes. Retrospective validation is lead-dependent and insufficient for operational promotion; prospective live skill remains unestablished. It is not trained for one-minute wind conventions or other basins.

## Reproduction commands already defined in the repository

Run only in a controlled copy if regenerating artifacts; some scripts intentionally refuse to overwrite frozen/confirmation outputs.

```bash
.venv/bin/python scripts/ml/run_ablation.py --max-epochs 100 --patience 12 --batch-size 32 --seeds 17 42 73
.venv/bin/python scripts/ml/run_storm_loso.py
.venv/bin/python scripts/ml/run_phase3.py --cv-only
.venv/bin/python scripts/ml/run_phase3.py --confirm-only
```

The first command trains four model variants and writes checkpoints/validation artifacts. Phase-3 CV freezes a configuration, and confirmation is a separate one-time action. LOSO regenerates exploratory historical comparisons. The audit turn did not retrain or overwrite frozen artifacts.

## Scientific decision

Do not train a new high-capacity image model on the small North Indian Ocean cohort or add unsupported horizons to the NRT path. Current research capabilities include a frozen Ridge candidate and the separate global IBTrACS +6/+12/+24 track model, each behind strict input checks. Keep official IMD/RSMC guidance prominent and separate. Consider promotion only after more prospective cases, stable matched official histories, independent review of model skill, and calibration evidence.
