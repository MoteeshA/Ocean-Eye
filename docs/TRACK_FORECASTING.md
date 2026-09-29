# Track forecasting: current implementation and next valid step

## Current historical models

Historical windows contain four timestamped positions at −18, −12, −6 and 0 hours. Targets are future positions and available wind at +6, +12 and +24 hours. Track outputs are local displacement (east/north km), later converted to latitude/longitude for scoring and map presentation. The neural models are GRU encoders with optional environment and CNN+GRU satellite encoders. The smaller position-only Ridge uses only the prior track positions.

Track baselines are position persistence (keep the last location) and constant velocity (continue recent motion). In the checked-in storm-LOSO aggregate, mean per-storm errors for persistence / constant velocity / position Ridge are respectively 77.21 / 34.26 / 33.10 km at +6h, 152.11 / 68.00 / 64.54 km at +12h, and 298.00 / 150.55 / 144.86 km at +24h. The modest Ridge differences are retrospective, across storms already exposed during project development, and do not certify live skill.

## NRT shadow inference

The NRT candidate is `cyclora-position-ridge-track-only` version `cyclora-position-ridge-v1-research`. It needs four real, validated official fixes spaced about six hours apart, with the newest fresh and all retrievals available by model issue time. It converts those positions to the frozen feature schema, loads the checksum-verified artifact, and predicts +6/+12/+24 positions. No imagery or environmental fields enter this model. Outputs are stored with provenance and baseline positions for later verification.

The forecast origin must be the same official current position used as the model anchor. The UI may render a dashed experimental research track only from a persisted backend result for that exact system and source observation time. It must never interpolate a path from one point or construct forecast coordinates in the browser. Official observed history, official RSMC forecast and research AI output remain separate layers.

## Supported does not mean validated for operations

`+6`, `+12` and `+24` are the model's implemented horizon outputs. Historical comparison is exploratory, and prospective NRT evidence remains insufficient. +48 and +72 are not in this artifact or its evaluation. Wind/intensity output is disabled in the frozen NRT model. Error radii from training/OOF data are not calibrated live uncertainty. Keep the latter values unavailable and explicitly labeled until separate training and independent coverage evaluation exists.

## Requirements before a replacement or promotion

Use additional storm cases and whole-storm splits; preserve issue-time cutoffs; compare each lead against persistence and constant velocity; retain source/time provenance; verify each frozen prediction against later official positions; report per-storm results as well as aggregate metrics; and start every new artifact under a new model version. NRT-compatible satellite features require instrument/channel preprocessing and matched-time evidence before they are considered model inputs.
