# CycloraAI product demo narration

Narration in the demo uses the macOS `Aman` Indian-English voice. ElevenLabs was not available in the render environment.

1. Welcome to CycloraAI, a research system for exploring tropical cyclones in the North Indian Ocean.
2. Start on Earth Explorer, then open a historical case. The globe gives geographic context; its stylized cyclone markers are illustrative, not live satellite observations.
3. Historical analysis aligns HURSAT infrared, water-vapour and visible imagery with IBTrACS tracks, daily sea-surface temperature and coarse environmental fields. Native source grids and timestamps are preserved.
4. The project does use machine learning. We compare GRU models against constant-velocity track guidance and tabular ridge intensity baselines. On three confirmation storms, the neural models did not consistently improve on those simpler references.
5. The multimodal experiments use four six-hourly input frames, training-only normalization, AdamW, and validation early stopping across three seeds. Their training curves are diagnostic; they do not prove generalization.
6. A separate image classifier predicts a narrow ARCHER-derived eye-signal proxy. It is not an independent physical eye detector, and the results vary between storms.
7. Near-real-time monitoring is a separate provider pipeline. Official bulletins, satellite imagery and model guidance retain their own source and timestamps. CycloraAI does not currently provide a validated live forecast.
8. CycloraAI is a research and visualization project. Explore the data, inspect the evidence, and treat every forecast result within its stated limits.
