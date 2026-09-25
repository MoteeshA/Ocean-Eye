# CYCLONEAI CURRENT CYCLONE PROVIDER REPORT

**Phase:** Current Cyclone Discovery + Live Fix Provider  
**Project:** CycloneAI (`/Users/amoteesh/Desktop/SIH`)  
**Scope:** Official current system fixes only. Historical datasets/models and NRT CycloneAI forecasting remain untouched.

## 1. Sources investigated

- **IMD / RSMC New Delhi** public home, Tropical Weather Outlook, Special Tropical Weather Outlook, National Bulletin, RSMC Bulletin, and Cyclone Warning Division product descriptions. The official pages state the responsible region and describe the bulletins’ current location, intensity, past movement, and cadence: [RSMC bulletins and products](https://rsmcnewdelhi.imd.gov.in/bulletins-products.php), [Cyclone Warning Division products](https://rsmcnewdelhi.imd.gov.in/bulletins-products-cwd.php), [RSMC responsibility](https://rsmcnewdelhi.imd.gov.in/activities-of-rsmc-new-delhi.php).
- **NOAA/NHC CurrentStorms JSON**: public structured feed exists, but covers the Atlantic and eastern/central Pacific operational domain, not the North Indian Ocean. [NHC product examples and live data](https://www.nhc.noaa.gov/productexamples/).
- **JTWC**: public operational warnings and ATCF-related products are a possible secondary source, but its warning product is not a suitable comprehensive feed for weak IMD disturbance categories. It is not used as a fallback or merged into this provider.
- **NASA GIBS**: already used for rendered VIIRS true-colour satellite imagery. It is not a cyclone-fix feed and imagery is never used to infer centers.
- **NOAA NCEI OISST and NOAA GFS/NOMADS**: already used for environmental fields, not storm fixes. Neither is treated as an official position/intensity feed.
- **MOSDAC** was not assumed or used. No account-protected service was bypassed.

## 2. RSMC/IMD public-access findings

The earlier conclusion that IMD necessarily requires an account was too broad. The IMD structured API may require registration, but the public RSMC site directly links public PDF outlooks and bulletins. The official product descriptions say the Tropical Weather Outlook is issued daily; a Special Outlook is issued when a depression lies over the North Indian Ocean; and the text describes current position/intensity and past movement. CWD says depression/deep-depression bulletins are issued from scheduled observations and cyclone bulletins every three hours. The live public PDFs were retrievable without an account. Access is by ordinary public website links; this implementation does not call private endpoints or bypass controls.

## 3. Selected provider

**India Meteorological Department / RSMC New Delhi public bulletins.** The selected record can come from Tropical Weather Outlook, Special Tropical Weather Outlook, RSMC Bulletin, or National Bulletin PDFs directly linked from the official home page.

## 4. Why it was selected

RSMC New Delhi has the regional responsibility for the Bay of Bengal and Arabian Sea and publishes location/intensity products for disturbances below named-cyclone strength. This makes it a better primary source for the requested NIO coverage than an agency whose operational JSON is limited to another basin. The source also publishes public products sufficient to provide a defensible current fix without substituting historical data.

## 5. Provider format

The official page is HTML with links to PDF bulletins; the bulletins contain structured narrative headings, current fix language, and (depending on product/stage) a forecast table. PDFs are extracted using `pypdf`. Public link discovery only follows relevant current bulletin links hosted on the official RSMC domain. This is a text-bulletin parser, not a structured API. PDF layout/text extraction can change and remains a monitored risk.

## 6. Parsing and normalization

Only official `SUB:`/`SUBJECT:` system sections are considered. A fix requires a recognized official classification, parseable position, parseable observation time, valid numeric/domain coordinates, and official source URL. Forecast rows are not turned into fixes. Table wind is accepted only from a row with the same reported coordinates. Missing or ambiguous values remain `null`. Cross-product duplicates are merged only when classification, observation time, and near-identical location match; the more complete official fix is retained and absent values can be filled from the matching bulletin.

## 7. CurrentStormFix contract

The endpoint returns a provider envelope and a `storms` array. Each validated storm object carries `id`, `provider`, `provider_id`, optional `name`, verbatim `classification`, normalized `category`, `basin`, `observation_time`, `latitude`, `longitude`, optional `max_wind` (range/gust/unit/averaging period), optional `pressure_hpa`, optional `movement`, `source_url`, `bulletin_time`, `retrieval_time`, `age_seconds`, `status`, and `source_status`. No unavailable measurement is invented.

## 8. Classification handling

Source wording is preserved, including LOW PRESSURE AREA, WELL MARKED LOW PRESSURE AREA, DEPRESSION, DEEP DEPRESSION, and cyclonic-storm categories. A separate broad UI category is `MONITORED_DISTURBANCE`, `TROPICAL_DEPRESSION`, or `TROPICAL_CYCLONE`. This does not rewrite the source classification or call every cloud mass a cyclone.

## 9. Staleness handling

Freshness is based on the **observation fix time**, not retrieval time: `CURRENT` through 6 hours, `AGING` after 6 through 12 hours, and `STALE` after 12 hours. Future-dated fixes beyond a small tolerance are rejected. Stale cached fixes are withheld from `storms` and exposed only as last-known metadata; they cannot generate current markers.

## 10. Cache behavior

A successful bulletin result is cached for 15 minutes. The app limits discovery to a small number of current products. Cache payloads record bulletin time, retrieval time, source URL, and cache state. On provider failure, previously cached storms are removed from the current `storms` list and the response is marked stale/unavailable. Manual refresh follows the same cache path unless explicitly forced by the provider/test operation.

## 11. API endpoint

`GET /api/nrt/storms` returns `{ provider, status, storms, source_url, bulletin_time, retrieved_at, cache_status, ... }`. The older `/api/nrt/cyclones` route remains as a backward-compatible alias and adds a `cyclones` array. A verified zero is represented as `AVAILABLE` with an empty array; transport/parser failure is `PROVIDER_UNAVAILABLE`; stale cached data is explicitly `STALE`.

## 12. Globe integration

Validated current fixes are read dynamically from the provider response and supplied to the NRT globe/map. No marker is added when the `storms` array is empty. Markers use source classification and broad category; intensity is not visually exaggerated. Historical replay storms are never passed into this list.

## 13. Current-system interaction

Selecting a returned fix opens the current-system inspector and flies the map to its reported coordinates. The inspector shows classification, basin, coordinates, observation time, wind and its convention when reported, pressure and movement only when supplied, and official source. Clicking the globe marker uses only provider-returned values. Returning to the NRT overview retains the separate zero/unavailable/stale state.

## 14. Observed-track support

No multi-fix recent observed track is currently exposed. The parser returns the latest reported fix per current system. Forecast-table positions are deliberately excluded from observed tracks and current markers. Future observed-track support would need a separate parser contract that identifies multiple past observed positions reliably.

## 15. Official forecast support

Follow-up work confirms the public PDFs contain a clearly headed, machine-extractable `Forecast track and intensity are given in the following table` section. Its rows are now parsed separately as `official_forecast` entries nested under their associated current fix. Only valid future coordinates inside the NIO domain, within seven days of the observation, and with an explicit classification are accepted. The table's current/observed row is excluded. Each point retains valid time, classification, source URL, bulletin issue time, and reported wind range/gust with the IMD three-minute convention. Malformed or out-of-domain rows are ignored. The NRT map draws this as a dashed blue official RSMC layer and the selected-system panel labels the values **OFFICIAL RSMC FORECAST · NOT CYCLONEAI**. CycloneAI forecasting remains **NOT YET AVAILABLE FOR NRT**; the historical model is never called.

## 16. Current live provider result

One forced live refresh of official public RSMC products completed successfully at **2026-09-24 23:46:57 UTC** (2026-09-25 05:16:57 India Standard Time). Result: **HTTP 200 for provider page/PDF retrieval; API status `AVAILABLE`; fresh source fetch, not cache**. Latest selected bulletin issue time was **2026-09-24 21:00 UTC**; its observed fix time was **2026-09-24 18:00 UTC**. Overlapping RSMC and National Bulletins described one fix and were deduplicated to **1 current system**:

- **DEEP DEPRESSION**, Bay of Bengal; 19.7°N, 82.7°E; 50–60 km/h, gusting 70 km/h; 3-minute sustained-wind convention; central pressure 992 hPa; movement north-northwestwards at 12 km/h. No name was assigned in the parsed subject.
- Source: [official Special Tropical Weather Outlook PDF](https://rsmcnewdelhi.imd.gov.in/uploads/archive/2/2_dac88f_Special_Tropical_Weather_Outlook_based_on_1800_UTC_of_24.09.2026.pdf). The exact fix also appeared in the official [National Bulletin](https://rsmcnewdelhi.imd.gov.in/uploads/archive/1/1_ca5e17_18.National_Bulletin_No.18-24Sept2026_2330IST.pdf).

The fix remains 19.7°N, 82.7°E, classified DEEP DEPRESSION, with 50–60 km/h sustained wind, 70 km/h gust, 992 hPa central pressure, and north-northwestward movement at 12 km/h. The parser also extracted three future official RSMC points from the same live bulletin:

- **25 Sep 06:00 UTC:** 20.8°N, 82.8°E; Depression; 45–55 km/h, gust 65 km/h.
- **25 Sep 18:00 UTC:** 22.0°N, 82.1°E; Depression; 35–45 km/h, gust 55 km/h.
- **26 Sep 06:00 UTC:** 23.3°N, 81.8°E; Well Marked Low Pressure Area; 25–35 km/h, gust 45 km/h.

The exact bulletin is the official [Special Tropical Weather Outlook PDF](https://rsmcnewdelhi.imd.gov.in/uploads/archive/2/2_dac88f_Special_Tropical_Weather_Outlook_based_on_1800_UTC_of_24.09.2026.pdf). The endpoint returned HTTP 200 with the same fix and three guidance points from its fresh cache. Wind stays in source units and preserves the IMD convention; it is not silently converted to another agency’s averaging period. During this follow-up the old port-8000 process returned 404 for `/api/nrt/storms`; it was restarted from the project virtual environment/current source, and the endpoint now returns HTTP 200 with this validated fix and guidance.

## 17. Tests

- Backend provider/parser/API tests: **19 passed** as part of the full backend run.
- Frontend tests: **31 passed**.
- Frontend production build: passed; Vite emitted its existing large-chunk advisory for Three.js/MapLibre.
- Added archived official bulletin fixtures: explicit zero-system outlook, Deep Depression, and named Severe Cyclonic Storm DANA; malformed-coordinate rejection, missing fields, freshness, caching, provider failure, future-only forecast-table parsing, out-of-domain rejection, and 0..N parser coverage are tested. Multi-system coverage is a test-only composition of source-derived sections; no verified single official multi-system bulletin fixture was located during this phase.

## 18. Historical regression

The complete Python suite passed: **71 tests**, including historical API, replay cut-off, model integrity, partition/leakage protections, phase protocol, Phase 5B proxy tests, and official-table cases. The frontend suite passed **31 tests**, including NRT state separation and RSMC guidance labeling. No historical dataset, trained model, historical endpoint, or forecasting result was altered.

## 19. Known limitations

- Official PDFs are semi-structured text; provider formatting changes can cause safe rejection and an unavailable state.
- IMD routine outlook cadence is daily in normal weather; special/outlook and cyclone warning cadence depends on the system stage. “Current” freshness does not mean instantaneous.
- Weak-system support depends on the official bulletin naming and publishing a parseable system section.
- The live fixture/result can change as the bulletin updates; coordinates above are only the cited bulletin’s fix.
- No multi-fix recent observed track is exposed; the source parser currently returns the latest observed fix. Forecast guidance is displayed only when the official PDF table parses safely.
- CycloneAI NRT forecast and NRT numerical-IR 3D remain unavailable pending separate validation and data readiness.
- NOAA/NHC JSON is basin-limited; JTWC was not adopted as an NIO weak-system substitute.
- NRT source fields have not been validated as historical-model inputs.

## 20. Exact files changed

- `cycloneai/api/imd.py` — public IMD/RSMC discovery, PDF parsing, validation, merge/deduplication, cache and freshness behavior.
- `cycloneai/api/nrt.py` — current cyclone provider registration and provider identity.
- `cycloneai/api/app.py` — `/api/nrt/storms` and backward-compatible `/api/nrt/cyclones` routes.
- `requirements.txt` — `pypdf` dependency for official PDF text extraction.
- `frontend/src/App.tsx` — current provider state loading and refresh wiring.
- `frontend/src/components/EarthExplorer.tsx` — dynamic classification-aware validated fixes, status integration, and forecast-point type.
- `frontend/src/components/NearRealTimeView.tsx` — NRT fix map markers, selection, inspector and status states.
- `tests/fixtures/imd/imd_no_system_2025.txt` — official explicit zero-system fixture.
- `tests/fixtures/imd/imd_deep_depression_2024.txt` — official Deep Depression fixture.
- `tests/fixtures/imd/imd_named_cyclone_dana_2024.txt` — official named-storm fixture.
- `tests/test_imd_public_provider.py` — bulletin parser/cache/freshness/provider tests.
- `tests/test_nrt_api.py` — API contract tests.
- `frontend/src/components/NearRealTimeView.test.tsx` — NRT current-fix UI tests, map mock support, and separate RSMC guidance label.
- `frontend/src/components/NearRealTimeView.tsx` — distinct official RSMC forecast line, markers, legend, and selected-system detail.
- `frontend/src/styles.css` — official forecast panel styling.
- `tests/test_imd_public_provider.py` — forecast-table tests and safe-domain checks.
- `docs/dynamic-earth-nrt/CYCLONEAI_CURRENT_CYCLONE_PROVIDER_REPORT.md` — updated live result, follow-up implementation, verification, and limitations.
- `docs/nrt_sources.md` and `docs/dynamic-earth-nrt/PHASE_REPORT.md` — corrected prior IMD access statement and linked current provider report.

**Phase complete. No NRT CycloneAI forecasting has been started.**
