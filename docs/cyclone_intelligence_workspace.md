# Cyclone intelligence workspace

The **Satellite Lab** is reachable from the globe and the NRT observation view. It joins three distinct workflows:

1. **Satellite ingestion and replay.** Upload NetCDF with a two-dimensional Kelvin brightness-temperature field plus geolocation, native INSAT-3DS HDF5 recognized by the existing product LUT decoder, or a common RGB image for visual inspection. Uploads and derived previews are stored under the ignored `data/nrt_cache/intelligence_uploads/` directory on the API host. The workspace can also analyze the latest already-cached, verified NRT INSAT granule. Multiple timestamped frames can be stepped or played in time order.
2. **Image evidence.** Calibrated frames get a cold-cloud organization screen (connected components, area, cold-core fraction and organization score). The score is a threshold-based screen, not a cyclone probability. The saved `stats_ir` classifier can run only on its fixed 229×229 geolocated historical crop input; it reports the narrow ARCHER-derived eye-signal proxy, not storm stage, a physical eye diagnosis or intensity. Its 67-frame, three-storm confirmation had 0.683 balanced accuracy and is uncalibrated and storm-dependent.
3. **Track and historical forecast.** The global IBTrACS model accepts four approximately six-hourly positions and returns +6/+12/+24-hour track positions. Its retrospective pooled median track errors are displayed as context only, not as a calibrated uncertainty cone. In Historical mode, users can also choose a storm and anchor to inspect the existing historical replay forecast, its intensity output and grouped-CV error references.

## Inputs and API

- `POST /api/intelligence/uploads` accepts NetCDF, native INSAT HDF5, PNG, JPEG or TIFF (128 MiB upload limit; at most 40 megapixels for ordinary images).
- `GET /api/intelligence/uploads` lists saved analyses; `GET /api/intelligence/uploads/{id}/image` serves their local previews.
- `POST /api/intelligence/nrt/latest` analyzes an already cached verified numerical INSAT frame. It does not trigger a MOSDAC download.
- `POST /api/intelligence/track-forecast` accepts JSON with `fixes`, each containing `observation_time`, `latitude`, `longitude`, and optional `wind_kt` / `pressure_hpa`.

Install the new upload dependency with `pip install -r requirements.txt` before restarting the API. Uploaded source data remains local and is excluded from Git by the existing `data/nrt_cache/**` ignore rule.

## Deliberate output limits

This workspace does not issue operational warnings. It withholds upload-based intensity, calibrated probability cones, landfall and district impact unless suitable validated inputs/models are available. A satellite cloud-top image is not surface wind, rain or cyclone-center truth. RGB images stay visual-only. The optional Ollama narrative from the research proposal is not required for analysis and is not allowed to fill missing observations.
