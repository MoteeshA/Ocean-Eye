# Phase 3 pre-registered candidate set

This file is written before any Phase-3 model comparison. All selection uses three-fold deterministic GroupKFold by storm ID over the nine training-development storms. The fixed ridge alpha is 5 for the phase-2 tabular baseline.

## Inputs

All candidates use fixed, causal features from the four input frames only: existing tabular track/environment inputs, explicit vector motion/curvature features, and compact IRWIN/IRWVP summaries. VSCHN is excluded from the core model because it is daylight dependent. No future data enter features. No feature selection is performed against confirmation-validation targets.

Satellite summaries use decoded finite IR brightness-temperature pixels. For each frame and channel, record mean, standard deviation, p10, p50, p90, fraction below 235 K, means within 200 km, 200–600 km, and beyond 600 km great-circle distance from the indexed storm center, inner-minus-outer mean, and north-minus-south and east-minus-west half-plane mean differences. Empty regions yield missing values. Temporal changes are successive-frame differences. 235 K is a fixed descriptive cold-cloud threshold, not a cloud-height conversion or storm classification threshold.

Motion features encode each six-hour interval's east/north displacement, speed, unit heading vector, successive heading dot/cross products, speed change, and east/north acceleration. Heading remains vector-valued; no discontinuous angle is used.

## Candidates and fixed settings

For each target and horizon:

1. **Residual ridge:** train-only median imputation/standardization and fixed L2 alpha 10; fit one output per residual component.
2. **Residual HistGradientBoosting:** fixed `max_iter=50`, `learning_rate=0.05`, `max_leaf_nodes=7`, `min_samples_leaf=20`, and `l2_regularization=5`; native missing-value handling; one output per residual component. scikit-learn is pinned to 1.6.1.
3. **Analogue residual:** z-score inputs with fitting-storm statistics; inverse-distance weighted average of residuals from fitting-storm examples only; pre-specified k in {5, 15}; exact zero distances receive equal weights.

For all three candidates, evaluate the pre-specified global shrinkage grid alpha ∈ {0, .25, .5, .75, 1}. Track has east/north residual outputs; intensity has wind residual. Alpha is selected separately by horizon and target using training grouped-CV aggregate Haversine mean (track) or MAE (wind). Ties choose the smaller alpha, then candidate name alphabetically. No gate or neural residual model is included: only nine development storms are available, and phase 2 did not establish a neural advantage. This is a deliberately bounded experiment, not a broad search.

Intensity residual labels are created from storm-excluded ridge OOF predictions. For an outer CV evaluation storm, ridge residual targets for fitting the correction model are cross-fitted again within the outer fitting storms; the outer storm is excluded from that inner ridge and correction fit. Analogue candidates follow the same fitting-storm boundary.
