# CycloraAI model selection decision

**Decision date:** 2026-09-29

## Decision

Do not select a production/operational forecast model from the current evidence. Keep the existing small position-history Ridge artifact as a **shadow-validation research candidate only**. Keep constant velocity and persistence as explicit comparators. Retain historical GRU/CNN/fusion artifacts as research experiments; do not route them to NRT.

## Why this is the smallest defensible choice

- The historical cohort is only 15 storms, with a 9/3/3 whole-storm train/confirmation/former-test split. The former test has prior exposure, and the confirmation set contains three storms.
- On those three confirmation storms, GRU track mean errors are 35.33 / 71.22 / 153.35 km and constant velocity is 34.19 / 67.97 / 141.06 km at +6/+12/+24 hours. The neural track model does not beat the simple baseline in this aggregate.
- In the 15-storm retrospective LOSO summary, position-history Ridge is 33.10 / 64.54 / 144.86 km versus constant velocity at 34.26 / 68.00 / 150.55 km. The difference is modest and the results are exploratory, not a blind final test.
- The NRT Ridge has a narrow source-compatible input contract: four recent official position fixes. Its existing gate, artifact checksum, provenance and shadow verification are preferable to adapting historical images/reanalysis to semantically different INSAT/GFS products without evidence.
- The NRT artifact supports only position at +6/+12/+24. It emits no intensity or calibrated uncertainty. These omissions remain explicit.

## Rejected choices for operational use

- **GRU/CNN multimodal:** not selected because validation evidence is small and inconsistent, and historical channels/inputs do not match current NRT sources and cadence.
- **Phase-3 residual correction:** modest and storm-dependent confirmation changes; +24h error is slightly above constant velocity in the saved confirmation aggregate.
- **New Transformer or larger deep model:** not justified for 15 storms; no evidence that model capacity addresses the data/transfer limitations.
- **NRT intensity, +48/+72 or uncertainty cone:** no corresponding compatible, independently supported artifact and verification evidence.

## Reconsideration gate

Revisit only with additional independent North Indian Ocean storms, source/time-compatible inputs, storm-grouped comparisons against the same baselines, per-storm skill and failure analysis, a separate prospective NRT series, and calibrated uncertainty evaluated for coverage. Any replacement must use a new model ID/version and must not rewrite the existing shadow ledger.
