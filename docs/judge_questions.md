# CycloneAI judge questions

## What is unique here?

The project aligns satellite, best-track, SST and environmental data for North Indian Ocean cyclones, then presents a reproducible historical replay that keeps observation, forecast and revealed future separate. It also documents experiments where more complex models did not reliably beat simple baselines.

## Where is the AI?

The intensity baseline is a train-fitted ridge model. Small neural multimodal models and residual corrections were evaluated, but were not reliably better overall. The Phase 5B classifier is exposed in the replay inspector, NRT observation inspector and upload workspace as an ARCHER-derived eye-signal proxy. It is not an operational current-storm classifier, and cross-sensor NRT transfer is withheld.

## Why didn't you use the neural network?

On the available whole-storm evaluations, neural models did not reliably improve on the constant-velocity track or ridge intensity baselines. The prototype presents the simpler methods supported by the evidence.

## How accurate is it?

There is no single accuracy number for a forecasting system. The evaluation view reports track distance and wind MAE by lead and model. It uses three confirmation storms; there is no independent blinded final test because a former holdout was previously accessed and is now omitted. The Phase 5B value 0.683 is balanced accuracy for one proxy confirmation, not physical eye-detection accuracy.

## Is this live?

Historical Replay is not live. Near-Real-Time retrieves dated provider observations and model guidance, but it does not make a CycloneAI forecast. Freshness and source times are shown separately.

## Why HURSAT?

NOAA HURSAT-B1 provides historical, cyclone-centered satellite scenes with numerical IR and water-vapour channels suitable for source-grid-preserving study. These scenes support the retrospective period in this project.

## Why is MOSDAC not used for the current NRT IR display?

An authenticated MOSDAC download of a current INSAT-3DS L1B product has been validated for TIR1 product-LUT brightness temperatures and native per-pixel geolocation. Numerical IR monitoring is available in 2D and an experimental relative-IR 3D display uses those native curvilinear coordinates. The relief is not physical height. This does not certify operational accuracy or activate the historical model.

## What does the 3D storm mean? Is that actual cloud height?

It is a relative visualization derived from satellite IR brightness temperature. The vertical exaggeration is visual; it is not geometric cloud height or a measured atmospheric surface.

## How is uncertainty calculated?

The displayed historical error range comes from empirical training-storm grouped out-of-fold errors at each lead (80th percentile). It is descriptive, not a calibrated confidence interval or guarantee.

## What are historical analogues?

They are similar observed cyclone states selected from development/training storms using the saved feature distance. The interface shows what those storms subsequently did. They are descriptive context, not causal explanations or proof of the forecast.

## What is pattern classification?

The research experiment tests whether IR imagery can reproduce a narrowly defined ARCHER eye-signal proxy. The rule produces ambiguous rows, which are excluded. It is not a complete Dvorak taxonomy and does not use independent physical-eye ground truth.

## Where is pattern classification shown?

The proxy panel is available in Historical Replay, the NRT observation inspector and the satellite upload workspace. It only runs on manifest-verified HURSAT IR development/validation samples; it withholds NRT INSAT and arbitrary uploads because cross-sensor transfer is unvalidated. Storm-held-out performance varies substantially, and the target is an ARCHER-derived proxy, not a physical-eye diagnosis.

## Can this work operationally? What is needed for deployment?

Not yet. Operational use would require prospective independent evaluation on new cyclones, calibrated and monitored forecasts, validated current satellite inputs, robust provider service levels, alert governance, domain-expert review and formal operational approval. None is claimed here.

## What happens if internet fails?

The bundled Earth texture and local data files remain on disk, but the API must run locally and MapLibre depends on OpenFreeMap/OSM tile services. If external tiles fail, use Earth Explorer for geographic context and explain that the detailed replay basemap needs a network. NRT refresh needs network; the backend may serve cached last-successful products, labeled as cached/stale.

## What are the biggest limitations?

The dataset covers 15 cyclones from 2007–2015, only three confirmation storms, and no independent blinded final test. HURSAT and other sources have distinct resolution, cadence and center provenance. Phase 5B has small proxy support and storm dependence. NRT providers have not been validated as forecasting inputs.
