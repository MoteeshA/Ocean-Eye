> Current update: [2026-09-30 implementation and checks](GAP_CLOSURE_2026-09-30.md). Earlier figures below describe prior versions.

# Near-real-time validation status

## Current browser/API smoke check — 2026-09-29 17:26 UTC

- `/api/nrt/status` returned the official IMD/RSMC feed as `AVAILABLE`, with one current fix from the 2026-09-29 15:00 UTC bulletin. This fails the global model's four-fix history gate, so the current UI correctly shows `WAITING · 1/4 FIXES` and no AI path. It must not substitute older fixes rejected by the freshness window.
- NOAA OISST status was `AVAILABLE` with preliminary `2026-09-28` analysis. NOAA GFS was `AVAILABLE` (29 Sep 06Z cycle, f006, valid 12Z), still labeled model guidance.
- MOSDAC/INSAT-3DS reported a cached verified TIR1 frame observed at 13:00 UTC, retrieved at 14:00 UTC, and stale by the 17:26 UTC check. The NRT map used the cached frame and showed its source time/age. NASA GIBS was stale and remains a fallback.
- The NRT MapLibre worker is now bundled/configured in `NearRealTimeView`. The rebuilt local page rendered the map and cached IR in a browser smoke check, with no new map worker failure after the rebuild.
- The standalone `/api/nrt/insat/latest?view=regional` numerical response did not finish within a 30-second curl timeout. The map's bounded cached-image route did respond. Numerical IR download/decoding latency needs further profiling.

This is a single live integration smoke check, not model skill validation or a promise that provider freshness will remain the same.

## Historical Replay

**Evaluated research system.** Historical Replay remains the existing validation-only system using HURSAT, IBTrACS, OISST and NCEP/NCAR. Its forecasts, descriptive uncertainty, analogues, timeline, HURSAT 3D, explicit Reveal Actual and evaluation are kept on their original routes. No model retraining or dataset changes were made.

## Near-Real-Time

**Experimental observational integration; not validated for operational forecasting.** NRT observations do not feed the historical multimodal GRU. A separate global IBTrACS position model can run on eligible official fixes through a research-only NRT path; it does not consume current satellite, SST, or GFS fields and has no established prospective live skill.

| Component | Classification | Status |
|---|---|---|
| NASA GIBS VIIRS true-colour | VISUAL ONLY, UNVALIDATED | Implemented as a daily rendered map overlay; source product date and retrieval time exposed |
| NOAA OISST v2.1 | NUMERICAL, UNVALIDATED for forecast use | Implemented as a separate daily SST grid and map overlay; preliminary status qualified |
| NOAA GFS | MODEL GUIDANCE | NUMERICAL fields implemented for a separate NIO subset; not NCEP/NCAR and not validated as historical-model input |
| Himawari HSD | NUMERICAL, EXPERIMENTAL | Not decoded; NRT structure disabled |
| MOSDAC / INSAT-3DS TIR1 | NUMERICAL, product-LUT calibrated; validated for 2D monitoring | Account-backed catalogue/download succeeded. Actual HDF5 calibration lookup table, native 2D geolocation, fill values, North Indian Ocean crop, and physical range were checked. Rendered overlay is available; not connected to the historical model |
| IMD / RSMC public bulletins | OFFICIAL PUBLIC FIXES, UNVALIDATED for forecasting | Conservative PDF parser returns only official observed fixes; status and source provenance exposed |
| Ocean-Eye NRT track forecast | GATED RESEARCH OUTPUT | Separate global IBTrACS track model returns +6/+12/+24 positions only when four approximately six-hourly official fixes pass input checks. A constant-velocity comparator is shown alongside it. Live skill is accumulating/not established; no operational warning or consensus forecast is issued. |
| NRT 3D structure | EXPERIMENTAL DISPLAY, available with validated INSAT IR | Separate endpoint applies the existing relative convection-index formula to calibrated TIR1 and exposes native curvilinear coordinates. Mesh uses those per-pixel coordinates, omits invalid/discontinuous cells and decimates for display only. It does not claim physical cloud height or forecast skill |

The historical forecasting methods have not been tested or validated on any NRT source. This page does not imply operational readiness. MOSDAC does not change the historical data/model pipeline.

## MOSDAC / INSAT-3DS live product validation — 2026-09-25

- Authenticated catalogue search and download succeeded using the user-configured local account. The credential is held only in the ignored, owner-readable project `.env`; it is not returned by provider APIs.
- First product: `3SIMG_L1B_STD`, file `3SIMG_25SEP2026_0830_L1B_STD_V01R00.h5`, channel `IMG_TIR1`; observation `08:30Z`, retrieval `09:17:47Z`.
- Subsequent catalogue refresh selected the newer product `3SIMG_25SEP2026_0900_L1B_STD_V01R00.h5`, channel `IMG_TIR1`; observation `2026-09-25T09:00:00Z`, retrieval `2026-09-25T09:50:19Z` (50 min after the nominal scan time).
- HDF5 validation found the TIR1 channel, `IMG_TIR1_TEMP` temperature LUT, native 2D Latitude/Longitude arrays matching the channel shape, channel inversion metadata and fill value. The LUT is in Kelvin. Counts are inverted as specified by channel metadata and mapped through the product LUT; geolocation is scaled from native dataset attributes and bounded to the North Indian Ocean.
- The `08:30Z` NIO crop had 1,382 × 2,389 shape, 3,018,389 valid pixels and 241.75–340 K. The newer `09:00Z` crop has the same shape, 3,018,436 valid pixels and 243.46–340 K. No interpolation/resampling is performed in the numerical API. Brightness temperature is not retrieved cloud-top height.
- `/api/nrt/satellite/latest?view=regional` selected MOSDAC over NASA fallback. The newer product's rendered PNG route returned `image/png` (1,034,215 bytes). `/api/nrt/insat/latest?view=regional` returned its numerical grid and matching coordinates (HTTP 200, 12,487,802-byte JSON response).
- Refresh policy: reuse fresh cached metadata for 15 minutes; then recheck the catalogue. If the newest catalogue record is already cached, reuse that file instead of downloading the same large granule again. On refresh failure, retain the last verified INSAT product with its source time and cached/stale label; NASA GIBS is the fallback only if there is no usable INSAT cache. Source files remain in ignored NRT cache.
- The separate NRT 3D endpoint returned actual INSAT TIR1 values, structure index and 2D geolocation for the test spatial window around 18.5°N, 82.5°E (607 × 969, 547,963 valid pixels). That coordinate is only an API rendering smoke-check, not a cyclone fix or marker. The viewer adapts the relative-IR index to INSAT's native curvilinear geolocation; mesh decimation is display-only. It does not produce live forecast or historical model input.
- At the UI smoke check, IMD/RSMC latest fix status was `STALE`; the last successful check shown was 2026-09-24 23:46 UTC. No active systems were confirmed from this stale result, so the UI hides old markers and states that cyclone status is stale rather than asserting that there are no cyclones.

This confirms that the configured account can retrieve one current product and that its calibration/geolocation fields pass implementation-level checks. It is a single-granule validation, not a complete independent calibration validation or operational-quality certification.

## Current smoke check — 2026-09-25 09:03 UTC

- NASA GIBS live WMS request succeeded for `VIIRS_SNPP_CorrectedReflectance_TrueColor_v2_NRT`; advertised product date `2026-09-25`, retrieved `09:03:42Z`, full NIO bounds. This remains rendered RGB imagery, not calibrated IR.
- NOAA NCEI OISST returned the preliminary `2026-09-23` daily analysis; retrieved `09:03:42Z` from the existing isolated cache. It is not an instantaneous observation.
- NOAA/NCEP GFS decoded successfully: cycle `2026-09-25 00Z`, forecast hour 6, valid `06Z`; fields `u850`, `v850`, `u200`, `v200`, and MSLP.
- IMD/RSMC check at `09:03:38Z` encountered a parser/provider failure for the retrieved bulletin (`No valid fix parsed and the official product did not explicitly confirm zero systems`). Cached bulletin was `2026-09-24 21Z`, now stale. There are no validated active markers in this snapshot, but it is **not** a confirmed zero-cyclone report.
- MOSDAC inventory reports `CONFIGURATION_REQUIRED`, with `account_configured: false` in this workspace. The user's approval is acknowledged; the username/password have not been provided in local environment configuration. No authenticated request or download was attempted.

The official MOSDAC docs reviewed for this update: the [download API manual](https://mosdac.gov.in/downloadapi-manual), [INSAT-3DS operational products guide](https://www.mosdac.gov.in/docs/INSAT-3DS_Operational_Products_V1.pdf), and [INSAT-3D HDF5 format/calibration guide](https://www.mosdac.gov.in/docs/INSAT3D_Products.pdf). These confirm account-backed downloads, HDF5 numerical products and calibration/geolocation fields; they do not substitute for validating an actual product file from this account.

## Limited live smoke test

Tested 2026-09-24 16:01 UTC from this checkout (provider availability can change):

- NASA GIBS WMS succeeded. Product date `2026-09-24`; PNG response 1,823,340 bytes. The displayed age is measured from the product date, not a per-pixel overpass time.
- NOAA NCEI OISST succeeded. Analysis `2026-09-23`, marked preliminary, native NIO subset shape 220×580, with longitudes normalized and ordered from `−19.875°` to `124.875°`. Cached NetCDF was 1,540,297 bytes; current API JSON response was 159,783 bytes. Its API `observation_time` is null; freshness uses the analysis date.
- NOAA NOMADS GFS filter and GRIB2 decode succeeded. Cycle `2026-09-24 06Z`, forecast hour 6, valid `12Z`; 0.25° NIO subset shape 141×361, all 50,901 grid cells valid in the five wind-component/pressure arrays. Cached GRIB was 331,754 bytes. Decoded mean-sea-level pressure ranged 991.61–1023.39 hPa in this subset.
- The historical NRT smoke-test snapshot returned `ACCOUNT_REQUIRED` before the follow-on public-bulletin provider was implemented. The current live result is documented in [CYCLONEAI_CURRENT_CYCLONE_PROVIDER_REPORT](dynamic-earth-nrt/CYCLONEAI_CURRENT_CYCLONE_PROVIDER_REPORT.md).

Automated checks for this update: backend `unittest` **74 passed**; frontend Vitest **31 passed**; production TypeScript/Vite build **passed** (existing large-chunk advisory). Mocked tests remain the deterministic provider-contract checks; the live smoke test is not part of the test suite.
