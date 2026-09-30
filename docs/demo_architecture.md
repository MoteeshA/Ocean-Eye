# CycloneAI Phase 4A backend architecture

The historical replay and inference backend serves the React, TypeScript, Vite application in `frontend/`.

## Data boundaries

- Replay anchors come only from `data/processed/validation/` (SIDR, HUDHUD, MEGH).
- Forecast-serving datasets use `CycloneSequenceDataset(..., include_targets=False)`. The sequence CSV is read without future target columns, and returned items have an empty `targets` mapping.
- Track forecasts use constant-velocity extrapolation from the four observed best-track positions. Intensity forecasts use the fixed alpha-5 tabular ridge model fit on nine training storms only.
- Analogue features and subsequent evolution come only from the training partition.
- OOF uncertainty uses the persisted training grouped-OOF baseline errors. Validation outcomes do not set the reported radius or interval.
- `/api/actual/...` is the sole service path that constructs a target-inclusive validation dataset. It loads truth only after the target-free forecast has been generated, then computes errors.
- The compromised former test partition is not loaded or exposed.

## Request flow

`GET /api/replay/{storm_id}/{timestamp}` returns observed history through the anchor, current state, four actual satellite observation times, forecast, uncertainty, and analogues. It includes no actual future values or forecast errors. A separate request to `GET /api/actual/...` provides the reveal payload.

The service is lazy: data matrices are initialized on first forecast/analogue request and retained in process memory. Satellite JSON responses compress float32 display values and bit-packed validity masks with zlib and base64; they preserve native coordinates and do not return NetCDF files. Products are cached by sample, timestamp, and channel.

The frontend defaults to the local Vite `/api` proxy. MapLibre uses OpenFreeMap's dark style with OpenStreetMap attribution. Satellite grids are decoded in the browser only for the selected channel and are rendered over the basemap using their returned coordinate extents. The 3D package and structure request are lazy-loaded only when selected; satellite and structure products use a small 20-item in-memory cache. Actual future remains a separate user-triggered request.

## Phase 4C1 geospatial journey

The application opens in **Earth Explorer**, a Three.js Earth sphere using a locally bundled Three.js planet-example texture, subtle atmospheric rim, stars, and orbit/zoom controls. This basemap texture supplies geography only and is never presented as historical storm imagery. There is no Cesium ion account, Google Maps key, or paid tile dependency. The only selectable storms are those returned by `GET /api/storms`; each globe marker is placed from the `current_state` of that storm's first indexed replay anchor. Those three marker coordinate requests are serialized, then selection triggers an eased 2.1-second globe rotation/zoom before **Cyclone Focus** opens.

Cyclone Focus mounts the existing Phase 4B MapLibre interface and preserves its data flows. The forecast line/lead markers and uncertainty regions reveal in three short stages after replay and HURSAT are ready. Timeline anchor changes keep the camera fitted to the selected storm rather than repeatedly jumping. **3D STRUCTURE** is a separate satellite-derived IR inspection mode and must not be confused with the introductory Earth globe. **BACK TO GLOBE** returns to the archive.

The HURSAT display raster uses a smooth alpha feather within twelve source-grid cells of the raster/missing-data edge and exposes a 0–100% opacity control (72% default). Feathering changes alpha compositing only: valid source samples, source values, masks, ranges, coordinates, timestamps, forecast inputs, and backend outputs remain unchanged. Actual future continues to load only on the explicit Reveal Actual action.

## Run

```bash
cd ~/Desktop/SIH
.venv/bin/python -m uvicorn cycloneai.api.app:app --host 127.0.0.1 --port 8000
```

Open `/docs` for the generated OpenAPI schema. This prototype is a historical research demonstration and is not an operational warning system.

In another terminal, run `cd frontend && npm install && npm run dev`, then open `http://127.0.0.1:5173`.

## Phase 6A final product boundaries

```text
HISTORICAL PIPELINE
IBTrACS ─┐
HURSAT ──┤
OISST ───┼→ Alignment → Historical analysis/forecast → API → Historical Replay UI
NCEP ────┘                         ├→ descriptive historical error range
                                  ├→ training-storm analogues
                                  ├→ HURSAT timeline / relative IR structure
                                  └→ explicit, separate Reveal Actual request

NEAR-REAL-TIME OBSERVATIONS
NASA GIBS ─┐
NOAA OISST ┼→ isolated NRT provider layer → /api/nrt/* → NRT observation UI
NOAA GFS ──┘                         ├→ provider freshness/status
                                    ├→ NRT observation UI / calibrated INSAT TIR1 relative IR
                                    └→ official IMD/RSMC fixes → isolated Experimental Forecast Lab
                                                              ├→ frozen position-only research forecast + baseline
                                                              └→ prospective verification only from later official fixes

RESEARCH (not product inputs)
Multimodal ablation · residual forecasting · ARCHER eye-proxy classification
```

NASA GIBS, current OISST and GFS are not historical-model training sources. GIBS is rendered imagery; it cannot supply calibrated numerical IR. Calibrated INSAT TIR1 brightness temperatures support a relative 3D display, not physical cloud-top height. GFS is model guidance. The operational Ocean-Eye NRT forecast remains withheld; the Experimental Forecast Lab is separate from operational guidance, accepts only eligible verified official fixes, and shows no points or metrics when none exist. Current fixes come only from validated official IMD/RSMC public bulletins; stale/unavailable states are explicit. The Phase 5B artifact remains outside the main analysis UI.

## Offline and network behavior

| Function | Offline behavior |
|---|---|
| Earth Explorer | Bundled Three.js texture; available without map tile services after frontend load. It is geography only. |
| Historical data / HURSAT / models | Data and model artifacts are local. The local FastAPI service must be running. |
| Historical map / satellite overlay / track layers | Needs MapLibre style and OpenFreeMap/OSM tile network. No offline basemap package is installed. Failure may leave detailed map context unavailable; return to Earth Explorer for geographic context. |
| Evaluation and dataset views | Saved evaluation files served by the local API. |
| NRT refresh | Requires network. GIBS retains its backend last-successful image; OISST/GFS use provider caches. Responses identify source time and cache/stale state. No cached data is shown as fresh. |
| Operational NRT forecast | Withheld. The separate track-only Experimental Forecast Lab is available for prospective research, but no prospective forecasts/metrics exist until valid cases accrue. |
| NRT 3D IR | Experimental relative-index view from calibrated MOSDAC INSAT-3DS TIR1, when a fresh or clearly marked cached granule is available. It is not physical cloud height. |

Do not package or mirror third-party map tiles for offline use without reviewing provider terms. Historical Earth texture attribution and MapLibre attribution are displayed/documented in the application. For a presentation without internet, verify the local API and frontend first and start with the globe if remote map tiles fail.
