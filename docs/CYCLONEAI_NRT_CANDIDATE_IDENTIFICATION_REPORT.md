# CYCLONEAI NRT CANDIDATE IDENTIFICATION REPORT

**Status: EXPERIMENTAL — not validated for operational cyclone identification.**

## Scope and result

Implemented an explainable candidate screen over calibrated numerical MOSDAC / SAC-ISRO INSAT-3DS TIR1 brightness temperature and native per-pixel geolocation. Historical HURSAT replay and the historical forecast model remain separate. No forecasting model was run, changed, or retrained.

At the live endpoint smoke check, the local cache contained three real INSAT-3DS `3SIMG_L1B_STD` observations at **2026-09-25 08:30, 09:00, and 09:30 UTC**, 30 minutes apart. The scene arrays passed the existing product LUT and native geolocation checks. The candidate screen returned **NO CANDIDATE** in each of these frames. The latest frame was 46 minutes old at the check, within the 2-hour candidate freshness limit. No current candidate marker should appear for this scene.

The endpoint and UI return **UNKNOWN / INSUFFICIENT DATA** if no numerical frames can be analyzed or the newest observation is older than two hours. A fresh analyzed field with no components meeting the screen returns **NO CANDIDATE**. Candidate markers are shown only for fresh observations. An official match can be attached only from an available, validated official fix that passes the fixed space/time match.

## Detector

Module: `cycloneai/nrt/candidate_detection.py`  
Method version: `scc-screen-0.1.0`

This is a cold-cloud organization screen, not a tropical-cyclone classifier. It runs on numeric Kelvin arrays, never rendered imagery. The North Indian Ocean analysis window is latitude −5° to 32° and longitude 35° to 105°.

The fixed, hand-set screen segments adjacent pixels at 250 K, then requires a nested 235 K cold core. Components must cover approximately 12,000 km² with at least 2,000 km² of cold core. Approximate cell area is calculated from neighboring native geolocation points. The organization score combines capped area, cold-core fraction, a pixel-boundary compactness proxy, eight-sector coverage, and a cold-core centroid concentricity proxy. The score is a bounded ranking aid and **not a cyclone probability**. Thresholds and weights were not fitted to the validation set.

The method does not establish ocean-only pixels with a land mask. It restricts the basin and avoids introducing an unverified coastline dependency. It does not retrieve cloud height, surface winds, pressure, or a warm eye. It does not identify spiral rotation direction. These are limitations, not implied properties of the output.

## Multi-frame analysis

The endpoint analyzes up to four already cached, verified real granules in timestamp order. It does not interpolate frames or download several additional full-disk files solely for this analysis. Current cache sequence cadence was 30 minutes. Candidates in adjacent observations are linked by nearest center within 350 km and a two-hour maximum time gap, one-to-one per frame. The response includes only tracks present in the latest frame, their observed centers/times, persistence count, and displacement rate. A one-frame system is explicitly labeled lower reliability.

This cap limits local decode work; when fewer than four verified cached observations exist, the response reports only those available. Frame images use the same MOSDAC numerical granule rendered for display, with exact observation timestamps; play/pause/previous/next and scrub controls switch only between real observations.

## Environmental context

OISST and GFS are displayed as separate contextual fields around a selected candidate when those existing provider products are available. They are not inputs to the candidate score or hard filters in this version. Daily analysed SST can support broad thermal context but not prove a cyclone. GFS 850/200 hPa winds, shear derived from them, and MSLP are model guidance rather than observed cyclone truth. No environmental field is used to promote a candidate to official status.

## Official verification

Candidate analysis and official fixes remain separate. A candidate is marked `OFFICIAL CYCLONE — CANDIDATE MATCHED` only when a fresh feed has an explicitly validated fix classified `TROPICAL_CYCLONE` no more than **250 km** and **3 hours** from its observed candidate center/time. A matching authoritative fix of another classification is labeled `OFFICIAL FIX — CANDIDATE MATCHED`. Stale, unavailable, unvalidated, or unmatched fixes do not confirm a candidate. The official record itself is preserved in the response; no identity, intensity, pressure, wind, or track is inferred by the candidate detector.

## Historical exploratory check

Script: `scripts/validate_nrt_candidates_hursat.py`  
Full per-storm output: `artifacts/nrt_candidate_hursat_exploratory.json`

This fixed screen was checked on **661 HURSAT-B1 IRWIN scenes from 12 whole storms** in the existing training and confirmation-validation groups. All three storms in the confirmation group were kept together. The compromised former-test storms were excluded. No thresholds were tuned on these scenes. Best-track centers and intensity bins come from the existing aligned observations.

| Set | Storms | Scenes | At least one component | Nearest center within 250 km | Within 500 km |
|---|---:|---:|---:|---:|---:|
| Training storms | 9 | 498 | 98.2% | 68.1% | 97.4% |
| Confirmation validation storms | 3 | 163 | 100% | 81.0% | 96.9% |
| Combined exploratory | 12 | 661 | 98.6% | 71.3% | 97.3% |

Combined median nearest-candidate distance was 178 km. Nine scenes had no candidate within the required component screen. **493 of 661 scenes had multiple components**, a substantial over-segmentation signal. Rates by best-track intensity are recorded in the JSON artifact; hit rate within 250 km ranged from 58.5% for scenes at or below 33 kt to 100% above 95 kt, with small storm/sample counts and no uncertainty claims.

These HURSAT scenes are storm-centered positive scenes from older geostationary sensors. They are not negative-system samples and are not the same sensor/product as current INSAT-3DS. Thus the false-positive rate on non-cyclone scenes is **not measurable** here, and the proxy results do not validate INSAT performance. The component multiplicity shows why the screen remains experimental despite frequently finding a component near known storm centers.

## User interface and API

- `GET /api/nrt/candidates`: experimental state, observed frame metadata/cadence, current candidates, observed candidate-center histories, environmental-context limitations, official match results, and withheld forecast state.
- `GET /api/nrt/insat/image?key=...`: rendered view of a cached numerical TIR1 granule; detector does not consume this image.
- `GET /api/nrt/insat/structure?center_lat=...&center_lon=...`: existing MOSDAC relative-IR structure view, centered on the selected candidate.
- Existing `/api/nrt/satellite/latest?view=focus&center_lat=...&center_lon=...`, `/api/nrt/sst/latest`, and `/api/nrt/environment/latest` support the cyclone-centered 2D context.

Fresh candidates appear with a distinct orange marker and observed center path on the NRT Earth and regional maps. Selecting a marker opens the candidate-centered NRT view and the real INSAT frame timeline. The 3D view uses actual TIR1 brightness temperatures and is labeled **INSAT-3DS RELATIVE IR STRUCTURE / DISPLAY-DERIVED RELIEF / NOT PHYSICAL CLOUD HEIGHT**. Official markers retain their separate styling and data source.

The current live scene correctly shows no candidate marker because none of the three frames passed the fixed screen. The interface continues to show its INSAT observation and provider state. The forecast remains **WITHHELD — NRT FORECAST MODEL NOT VALIDATED**.

## Tests and performance

- Four detector/API contract tests passed initially; an additional real-frame temporal-link test was added and is included in the final test run.
- Frontend TypeScript/Vite production build passed. Vite reported its existing large bundle warning for MapLibre and Three.js.
- Live-cache API smoke: HTTP 200, 3 frames, cadence 30 minutes, 0 qualifying components in each frame, 0 candidates, approximately 3.9 seconds end-to-end with the official feed mocked to isolate numerical analysis. Normal request time also depends on the official feed and whether a MOSDAC catalogue refresh is due.
- The smoke check used cached full-disk HDF5 files (roughly 467–473 MB each). Decoding several uncached products can require substantial disk, memory, and network; the endpoint only analyzes up to four granules already present in the cache and lets the existing latest-product path perform its scheduled refresh.

## Decision

**EXPERIMENTAL.** HURSAT retrospective checks are descriptive, show frequent extra components, and do not validate current INSAT-3DS identification. Independent non-cyclone scenes and storm-grouped historical INSAT scenes are unavailable here. Do not call this operational cyclone detection and do not enable the NRT forecast model.
