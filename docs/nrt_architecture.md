# Phase 4C2-B near-real-time architecture

Near-real-time products use the independent `cycloneai.api.nrt` provider layer and `/api/nrt/*` routes. This code does not import `ReplayService`, and it never writes into the historical `data/raw/` or `data/interim/` trees. Runtime provider cache is isolated at `data/nrt_cache/`.

Each product response identifies provider/product, source, observation, analysis or valid time, retrieval time, units, processing level, coverage, latency when computable, cache status and validation status. Daily OISST returns an analysis date and no fabricated instant observation time. Source failures return a 503 for product endpoints; provider-health endpoints report per-provider state. The satellite adapter retains and labels its last successful cached image on refresh failure. The UI identifies cached imagery and shows its original product date.

## Providers

Phase 8 audited additional operational basins. NHC's `CurrentStorms.json` is account-free and structured, but its own JSON reference labels the product experimental and NOAA/NWS does not guarantee timely delivery; the NHC GIS RSS/KML products are also experimental. JMA's public CAP/Atom feed is explicitly not intended for operational use, while other audited RSMC/TCWC feeds did not clear a stable machine-access and redistribution-terms gate. No new cyclone-fix provider was integrated. See [the live provider audit](live_provider_matrix.md).

- NASA GIBS WMS `VIIRS_SNPP_CorrectedReflectance_TrueColor_v2_NRT`: account-free rendered daily true-colour visualization over a North Indian Ocean bounding box. GIBS time dimension is a product date; it is not a per-pixel acquisition time. `VISUAL_ONLY`.
- NOAA/NCEI OISST v2.1 AVHRR: daily gridded numerical SST, subset at request time and stored as downloaded NetCDF only in `data/nrt_cache/`. Preliminary/recent status is explicitly qualified. It is not fed into the historical model.
- NOAA GFS: public NOMADS subset with GRIB2 decode returns 850/200 hPa wind components and mean sea-level pressure for the same cycle, with cycle/forecast/valid times and grid. Wind speed is derived from returned u/v components for map display. This is model guidance, not an observation or NCEP/NCAR reanalysis.
- IMD / RSMC New Delhi: account-free parser for relevant PDF bulletins linked from the official public home page. It preserves source classification and only returns validated observed fixes. Parsing failure is unavailable; no historical marker fallback.
- NOAA public Himawari-9 bucket: account-free segmented HSD access was verified. `EXPERIMENTAL`; this Python 3.9 runtime has no verified HSD segment decoder/calibration/geolocation/quality pipeline, so no numerical IR or 3D structure is exposed.
- MOSDAC / INSAT-3DS: account-backed `3SIMG_L1B_STD` download is working. One current TIR1 granule passed product-LUT Kelvin, channel inversion, fill-value, native geolocation and physical range checks. It feeds only the independent NRT brightness-temperature map/API.

The operational Ocean-Eye forecast remains **WITHHELD**. The NRT focus view does not call the historical prediction model. AI Forecast & Verification can issue frozen global track and New Delhi 3-minute intensity research forecasts when validated official fixes pass freshness, identity, cadence, wind-convention, and history gates; blocked attempts show the reason, and no prospective metrics are fabricated. Later validated official observations are required for prospective verification. Retrospective intensity evaluation does not establish prospective skill or support official guidance. See [AI Forecast & Verification](experimental_forecast_lab.md) and [IMD intensity model](IMD_INTENSITY_MODEL.md).

Experimental NRT relative 3D IR is available from calibrated INSAT TIR1 brightness temperatures and native curvilinear geolocation when a suitable granule can be retrieved. Its relative-index relief is not physical cloud height. Rendered satellite RGB, including NASA GIBS, is never converted into physical cloud height or numerical IR.

## Failure behavior

Source calls use finite connect/read timeouts. Provider failures are independent. GIBS uses the last successful image cache when a refresh fails and reports `CACHED — LAST SUCCESSFUL OBSERVATION`; if there is no successful cache, the source is unavailable. SST downloads and GFS GRIB subsets are reused from dedicated caches. Cache age and source product time are separate fields.

## Historical isolation

Historical Replay continues to use its existing validation-only `ReplayService`, model features, forecast, uncertainty, analogues, truth reveal and HURSAT structure. The NRT UI is a separate component and does not call historical replay endpoints while active. No historical dataset, trained model or evaluation artifact is changed by the NRT providers.

## Dynamic Earth and regional inspection

The Earth Explorer reads `/api/nrt/systems`; `/api/nrt/storms` and `/api/nrt/cyclones` remain compatibility routes. It accepts current fixes only when `source_status` is `VALIDATED`, freshness is not `STALE`, and coordinates are finite. The current IMD adapter parses public linked bulletins and can return 0..N source fixes. `AVAILABLE` with no systems means the official parsed product confirms no qualifying current system; provider failure and stale data are separate states. Feed entries preserve classification, optional wind/unit/averaging convention, pressure, movement, source links, bulletin time, retrieval time, age, and path/hash for the cached source PDF. The system list refreshes on NRT entry and every 15 minutes, with a 15-minute provider cache. Operational cyclone-fix coverage remains North Indian Ocean IMD/RSMC New Delhi; Phase 8 did not add a second operational basin.

Regional map clicks sample the nearest valid OISST and GFS grid cells from the returned numerical arrays. Wind speed is the magnitude of the matching 850/200 hPa u/v components. GIBS pixels are not queried or converted into numerical values. Selecting a verified current center requests a storm-centered GIBS visualization, with a regional-context toggle. The inspector reports each source and analysis/valid time alongside the grid result. Multi-issue observed track history is not yet assembled; no narrative/interpolated positions are drawn.

See [the NRT live pipeline report](nrt_live_pipeline.md) for refresh intervals, endpoint details, provenance, and the current validation boundary.
