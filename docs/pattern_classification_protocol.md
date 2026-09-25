# Phase 5A — Proposed pattern-classification protocol

## Status

Phase 5A did not train a classifier. `pattern_labels_proposed.csv` is a training-only *audit artifact* for an ARCHER eye-signature proxy, not an approved target for an operational or general-purpose pattern classifier. Phase 5B later completed a narrowly scoped, storm-grouped proxy-reproduction experiment. Results and limitations are in [the Phase 5B report](phase5b_eye_signal_classifier.md); the classifier remains a research artifact, not a current-storm classification.

## Label semantics and ambiguity

Rule version `archer_eye_proxy_v1` reads the current observation’s ARCHER metrics only:

- `EYE_PRESENT_PROXY`: `eye_prob > 5%` and `eye_comp > 0.95`.
- `NO_EYE_SIGNAL_PROXY`: `eye_prob <= 5%` and `eye_comp <= 0.90`.
- `AMBIGUOUS`: missing/sentinel metric, disagreement, or intermediate completeness.

The positive threshold was reported as the best ARCHER/Cyclone Center threshold comparison in a global HURSAT study; the project’s conservative low/low negative proxy is not separately validated. These labels describe evidence under that algorithm and rule, not authoritative eye presence/absence. Preserve both continuous input metrics and the `label_reason`. `AMBIGUOUS` rows must remain in an audit denominator but be excluded from supervised fitting; never coerce them to the negative class.

For multiclass human annotation, first register definitions for eye, CDO, curved band, shear, embedded center, central cold cover, and other/uncertain. A minimum proposed protocol is three independently trained annotators, randomized blinded images, a written decision guide, preserved per-annotator votes, inter-rater agreement (e.g. Fleiss’ kappa), and adjudication only under a preregistered rule. Do not use visual review to silently revise algorithmic labels.

## Allowed inputs

For a future image-only structural-pattern task, only information available at the labeled timestamp may be an input:

- calibrated/quality-masked HURSAT IRWIN and IRWVP, plus VSCHN when daylight and valid;
- native coordinate arrays and valid-pixel masks, with preprocessing documented;
- a single scene at the label time unless a sequence task is separately specified and every frame is at or before the anchor.

All geometry, channel scaling, masks, satellite selection, and crop rules must be frozen before grouped evaluation. Missing visible/night scenes remain missing, not black imagery. Do not interpolate channels or use the target-generating ARCHER algorithm outputs as model inputs when reporting prediction of ARCHER-derived classes.

## Prohibited or task-dependent inputs

| Field | For ARCHER eye-proxy target | For independently annotated morphology | For intensity-category target |
|---|---|---|---|
| `eye_prob`, `eye_comp` | Prohibited: these define the label | Exclude from the primary image-only benchmark; optional secondary comparison only | Not a label source |
| ARCHER ring/combination scores, `eye_conf`, `rad_eye`, `rad_eyewall`, `bt_eye`, `bt_eyewall` | Prohibited: direct label lineage/near-deterministic proxy information | Exclude from image-only benchmark to avoid label-source shortcuts | Not target inputs if deriving category from wind |
| `hursat_odt84` | Prohibited: related eye/eyewall IR intensity estimate; do not present as independent structural recognition | Exclude from the image-only benchmark | Prohibited if target is derived from ODT/ADT intensity |
| Current best-track wind/pressure or source grade | Do not use in the image-only eye task; not the ARCHER label source but a potentially strong shortcut | Exclude from the primary satellite-only morphology task | Prohibited: directly defines/reveals the intensity target |
| Future wind, pressure, track, images or sequence frames | Prohibited | Prohibited | Prohibited |
| Validation / former-test class distribution during model selection | Prohibited | Prohibited | Prohibited |

For an intensity-category task, choose one consistent IBTrACS agency/source and its averaging convention before labeling. Never mix the local 3-minute New Delhi and USA wind sources without a scientifically documented conversion/target definition. Keep intensity categories separate from cloud-pattern classes.

## Storm-grouped evaluation

Cyclone frames are temporally autocorrelated, and adjacent observations, reused scenes and shared storm characteristics are not independent. A random frame split is forbidden.

For any later classifier:

1. Use only the nine development/training storms for feature and model choices. Use leave-one-storm-out or preregistered grouped folds, keeping every frame from a storm within one fold. State how folds handle storms with no positive eye-proxy examples.
2. Do not use frames as independent replicates when computing confidence intervals. Report per-storm metrics and storm-level resampling/intervals; show class support per storm.
3. Freeze label rule, input channels, preprocessing, model, hyperparameters and metrics before a single confirmation evaluation on the three validation storms. Validation is not a tuning set. The former test partition is compromised and is prohibited for any model/feature/threshold selection or confirmation claim.
4. If no independent classification holdout can be protected, report grouped cross-validation as development-only and obtain a new external storm set before claiming generalization.

Primary reporting should include confusion matrix, per-class precision/recall, macro-F1, balanced accuracy and Matthews correlation coefficient, with per-storm breakdown and class support. If calibrated scores are produced, report calibration (e.g. Brier score) separately. Do not rely on overall accuracy under class imbalance. Human annotation should report inter-annotator agreement and uncertainty before classifier performance.

## Leakage and time rules

- The proposed eye target uses metrics computed from the same HURSAT scene. An image-only model would therefore learn to approximate an ARCHER proxy, not independently establish physical eye truth.
- Objective Dvorak `odt84` is an intensity estimate tied to IR eye/eyewall temperatures, not an independent morphology label. It cannot serve as both input and evidence of structure.
- A target based on current wind is an intensity target. Current wind in its model inputs is direct target leakage. Conversely, using wind to define eye/structure classes would conflate intensity with morphology.
- No future information may define a label for time `t`. A lifecycle/tendency task must use a fixed past-only history window and only past observations; its target semantics must be preregistered.

## Phase 5A outcome / Phase 5B entry condition

The candidate threshold artifact is reproducible and testable, but class coverage remains inadequate for a validated pattern target: only 170/498 training rows receive a non-ambiguous state, 56 are eye-positive, eye positives are concentrated in CHAPALA, and LAILA has no positive examples. Phase 5B selected the IR statistics baseline by grouped development balanced accuracy and performed its single frozen validation confirmation. Results vary by storm and proxy labels are not physical-eye ground truth. Any broader classifier requires independent human annotation with blinded, storm-level evaluation; do not interpret the proxy experiment as operational detection.
