# Phase 5B — Satellite eye-signal proxy classification

## Claim scope

This experiment asks whether IR imagery (and, in a fixed ablation, water-vapour imagery) contains signal that predicts the **training-only ARCHER-derived proxy** from Phase 5A. This is proxy reproduction, not independent physical eye detection, the full Dvorak taxonomy, operational cyclone classification, or a validated warning capability.

## Target provenance and support

Target source: `data/metadata/pattern_labels_proposed.csv`, rule `archer_eye_proxy_v1`; the rule and its thresholds are frozen. Supervised classes are `EYE_PRESENT_PROXY` and `NO_EYE_SIGNAL_PROXY`. All `AMBIGUOUS` rows are excluded. The experimental model does not receive ARCHER metrics, ODT, track intensity/pressure, label fields or any future field.

The starting development support is 56 eye-present proxies and 114 low-eye-signal proxies (170 total) from nine storms. CHAPALA contributes 30/56 positives; LAILA has none. All supervised scenes have WV paths; only 80 are daytime by the approximate UTC+longitude/15 proxy (28 positive, 52 negative), so visible is not included.

## Inputs and preprocessing

The primary image input is IRWIN; the secondary ablation adds IRWVP. HURSAT source-grid pixels are retained. Variable-sized crops are centered in a fixed 229×229 zero-padded canvas based on the existing ±8° / approximately 0.07° crop definition; no resampling, resizing, or cropping is performed. Missing/out-of-range pixels use explicit validity masks; for CNNs each channel is paired with its mask. Missing pixels do not contribute to normalization or image statistics. Accepted brightness-temperature values are 150–350 K. The statistics baseline uses valid-pixel fractions, global moments/quantiles, radial-ring temperature means and adjacent-pixel gradient summaries; no ARCHER-derived measures are used.

CNN channel means and standard deviations and statistics-feature imputation/scaling are fit inside each training fold only. The final experimental model is refit using the nine development storms only. Visible reflectance is omitted because the labeled daytime subset is small and uneven; nighttime VSCHN is not presented as valid visible imagery.

## Models and fixed selection rule

Four fixed candidates are compared without an architecture search:

1. IR-only image-statistics features + median imputation + standardized, class-weighted regularized logistic regression (`C=1`).
2. IR+WV image-statistics ablation with the same estimator.
3. Compact IR-only CNN (8/16/24 convolution channels, global-average pooling; approximately 5k parameters) with masked pixels and class-weighted BCE.
4. Same compact CNN with IR+WV input.

No frame duplication is used. Logistic regression uses balanced class weights; CNN positive weight is negative/positive support calculated within each training fold. The CNN has fixed 25 epochs, AdamW, learning rate 0.001, weight decay 0.01 and batch size 32. Scores use the fixed 0.5 decision threshold and are **uncalibrated model scores**, not confidence.

Model selection is by highest mean per-storm balanced accuracy over two-class leave-one-storm-out development folds. Candidates within 0.01 are resolved by lower across-storm standard deviation, then fewer parameters, then fixed candidate order. Single-class held-out folds have undefined balanced accuracy/ROC-AUC and are explicitly excluded from the primary mean; their class-specific counts and defined metrics remain reported. The former-test partition is not consumed.

## Evaluation/reporting policy

OOF metrics include balanced accuracy, precision, sensitivity/recall, specificity, F1, ROC-AUC, PR-AUC (average precision), confusion matrix and descriptive Brier score. Metrics are shown both pooled and per storm; pooled frame metrics do not replace the storm-level primary criterion. Failure analysis is post hoc and cannot modify labels or model selection. CHAPALA’s held-out fold and the macro result with/without its storm contribution are reported explicitly.

IR versus IR+WV is compared with identical storm folds. A small metric difference is not treated as useful WV signal without consistent per-storm evidence. Validation labels, if confirmed, are generated only after development selection is frozen by applying the exact Phase-5A function and thresholds. Confirmation has a minimum support rule of 10 examples per class spread across at least two storms per class; otherwise it is skipped. Validation results cannot change the model/rule. Confirmation is one-shot; the script writes a start marker before reading validation rows.

## Leakage controls

Prohibited inputs: eye probability/completeness; ARCHER ring/combination/center/eye variables; `odt84`; current wind/pressure; future imagery/track/intensity; and label fields. The statistics are computed only from the allowed image arrays and masks. Storms, not frames, define all CV folds. Preprocessing is learned only on the fold’s training storms.

## Results

### Development selection

The selected candidate is `stats_ir`: the IR-only image-statistics logistic baseline. Its leave-one-storm-out mean balanced accuracy was **0.610** (SD **0.105**) across eight two-class held-out storms; LAILA contained only negative proxies, so balanced accuracy and ROC-AUC are undefined for that fold. Selection is frozen in `artifacts/pattern_classification/frozen_selection.json`.

Pooled out-of-fold results over 170 scenes (56 positive, 114 negative): accuracy **0.665**, balanced accuracy **0.668**, precision **0.494**, sensitivity **0.679**, specificity **0.658**, F1 **0.571**, ROC-AUC **0.694**, average precision **0.511**, and uncalibrated Brier score **0.214**. These pooled frame metrics are descriptive; the storm-level criterion is primary. Per-storm balanced accuracy was GONU **0.757**, NARGIS **0.500**, AILA **0.500**, PHET **0.657**, MADI **0.600**, ASHOBAA **0.592**, KOMEN **0.500**, and CHAPALA **0.776** (LAILA undefined). CHAPALA contains 30 of the 56 positive proxies. Including its fold raises the mean from **0.587** to **0.610**.

IR+WV did not improve development performance: the statistics model's mean storm balanced accuracy was **0.560** (−0.050 versus IR), pooled balanced accuracy **0.592** (−0.077), and ROC-AUC **0.640** versus **0.694**. The CNN candidates scored lower: mean storm balanced accuracy **0.568** for IR and **0.545** for IR+WV; their pooled balanced accuracies were **0.472** and **0.445**. Thus this small fixed experiment provides no evidence that WV helps this proxy task.

Post-hoc OOF failure review found **39 false positives** and **18 false negatives** at the fixed 0.5 threshold (57 errors among 170). False positives were especially common in MADI (12) and GONU (6); NARGIS and KOMEN produced no positive predictions, missing all six positive proxies across those storms. CHAPALA had 8 false negatives among 30 positives. The error table is `artifacts/pattern_classification/failure_cases.csv`; these diagnostics did not alter selection.

### Single frozen validation confirmation

The frozen Phase-5A rule produced **67** nonambiguous validation scenes: 31 `EYE_PRESENT_PROXY` and 36 `NO_EYE_SIGNAL_PROXY`, with each class represented in three storms. The single confirmation was therefore performed using the frozen `stats_ir` model and 0.5 threshold. Overall: accuracy **0.672**, balanced accuracy **0.683**, precision **0.605**, sensitivity **0.839**, specificity **0.528**, F1 **0.703**, ROC-AUC **0.792**, and average precision **0.745**. Confusion counts: TN 19, FP 17, FN 5, TP 26.

Validation performance was storm-dependent: SIDR balanced accuracy **0.847** (n=26), HUDHUD **0.625** (n=24), and MEGH **0.508** (n=17). This is one small confirmation over three storms; it is not evidence of robust generalization, and the score remains an uncalibrated proxy score. No model, threshold, label, or preprocessing changes were made after the confirmation. Machine-readable results are `artifacts/pattern_classification/validation_confirmation.json`, `validation_confirmation.csv`, and `validation_confirmation_per_storm.csv`.

The first confirmation invocation stopped before scoring because blank optional wind/pressure metadata could not be parsed. No validation predictions or metrics were produced by that preflight attempt. Blank post-hoc metadata handling was fixed, the failure was preserved in `validation_confirmation_preflight_error.json`, and then the single confirmation was completed. The model inputs do not include those metadata fields.

This report distinguishes the best development candidate from a reliable or physical-eye detector. The current product exposes this narrow proxy in historical replay, NRT observation and upload workflows; this is access to the research artifact, not an operational or broad morphology classifier.

## Limitations and next decision

The target is an algorithm-derived proxy from the same satellite scene; high model performance could show reproduction of ARCHER’s decision surface rather than independent eye identification. There are only nine development storms and 56 positive proxy samples, with strong CHAPALA dependence. One-class storm folds cannot supply all metrics. Results support only this narrow proxy experiment. Phase 5C UI integration requires a separate decision and evidence of stable storm-held-out behavior; it is not automatic.

## Verification and deliverables

The Phase 5B-specific leakage, partition, preprocessing, and undefined-metric tests are in `tests/test_phase5b_eye_proxy.py`. The saved research artifact is `models/cycloneai_EXPERIMENTAL_ARCHER_PROXY_stats_ir.joblib`; shared UI entry points in Historical Replay, NRT and the upload workspace expose it through `/api/classification/hursat/{sample_id}` for manifest-verified HURSAT-B1 IRWIN development/validation crops. Generic uploads and NRT INSAT frames are explicitly withheld from inference because sensor/domain transfer has not been evaluated; the UI instead offers archive-sample inference and clearly labels it as such. Former-test samples remain blocked. This product wiring does not change the experimental target, threshold or validation claim. `artifacts/pattern_classification/validation_confirmation_started.json` records that the one-shot confirmation ran. No Phase 5A label or observation table was modified.
