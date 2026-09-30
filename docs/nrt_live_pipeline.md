# CycloneAI Near-Real-Time live monitoring pipeline

**State:** public provider integration and observation explorer; experimental, not an operational warning service. Authenticated MOSDAC INSAT-3DS TIR1 retrieval and single-product calibration/geolocation checks passed.  
**Scope boundary:** Historical Replay, HURSAT/IBTrACS data, partitions, Phase 1–6A results, and historical models are unchanged.

## Flow

`NASA GIBS + NOAA OISST + NOAA GFS + IMD/RSMC public bulletins → isolated NRT provider adapters → data/nrt_cache → /api/nrt/systems and product routes → NRT Earth Explorer / cyclone focus`.

MOSDAC/INSAT-3DS `3SIMG_L1B_STD` is the preferred NRT satellite layer when the approved account is configured. NASA GIBS is retained as a rendered visual fallback. MOSDAC product calibration and native 2D geolocation are decoded from the HDF5 product; latest retrieval is exposed as a bounded image for the map, with numerical values available separately.

NRT adapters do not call `ReplayService`, read the historical model inputs, or write into `data/raw`/`data/interim`. `/api/nrt/systems` exposes validated fresh official fixes and provider metadata. `/api/nrt/storms` remains for compatibility.

## Providers and refresh/cache policy

| Provider | Data/UI use | Refresh and cache | Important limitation |
|---|---|---|---|
| IMD / RSMC New Delhi | Official observed center fixes, classification, reported movement/wind/pressure, and separately parsed official future forecast points | Browser checks on NRT entry and every 15 minutes; provider cache 15 minutes. Up to 12 directly linked current/archive PDFs are persisted in `data/nrt_cache/imd_raw/` with SHA-256 and path attached to each parsed fix. | Public PDF products, not a stable machine-readable API. Archive issue history is linked only for same-basin reports within 12 hours and a plausible 80 km/h motion bound, or matching official forecast verification. The association is for observation replay, not a storm-identity guarantee. Missing fields stay null. |
| NASA EOSDIS GIBS, Suomi-NPP VIIRS Corrected Reflectance True Color NRT | Rendered satellite visual context. Requests newest WMS-advertised product date. Supports North Indian Ocean regional bounds and selected-storm-centered bounds. | Metadata/image reuse for 1 hour per geographic view; product cache is kept under `data/nrt_cache/`. Browser refresh check every 15 minutes. | Daily rendered RGB visualization; date is product date, not pixel acquisition time or calibrated IR. Coverage gaps/clouds remain. |
| NOAA/NCEI OISST v2.1 AVHRR | Daily numerical SST analysis, native cells and masks; nearest grid value shown for selected storm or map click | Latest available among recent four days; downloaded NetCDF reused from isolated cache; UI checks every 15 minutes while focus is open. | Daily analysis, often preliminary and lagged; not instantaneous SST and not historical-model input. |
| NOAA/NCEP GFS via NOMADS | Numerical 850/200 hPa U/V and mean sea-level pressure; wind magnitude is display-derived from U/V | Latest plausible 6-hour cycle, forecast hour 6; one-hour local reuse, recent-cycle fallback retained and labeled. UI checks every 15 minutes. | GFS forecast/model guidance, not an observation or NCEP/NCAR reanalysis; not validated as input to the historical model. |
| NOAA public Himawari-9 S3 mirror / JMA HSD | Investigated as an account-free numerical geostationary IR candidate | No product ingestion enabled. Provider health marks it experimental. | HSD segmentation, decoding, calibration, geolocation, and quality control are not verified in the Python 3.9 runtime. NRT numerical IR and 3D remain disabled. |
| MOSDAC / INSAT-3DS Imager | `3SIMG_L1B_STD` full-disk HDF5 numerical channels; product docs describe native per-pixel geolocation and IR/WV brightness-temperature LUTs. | Catalogue/date/bounding-box search and authenticated downloads; actual product `3SIMG_25SEP2026_0830_L1B_STD_V01R00.h5` retrieved from the local account. Cache reuse is 15 minutes; explicit refresh can query again. | TIR1 product-LUT Kelvin and geolocation decoded for one current granule: 3,018,389 valid NIO pixels, 241.75–340 K, 2D map overlay and separate numerical API. NRT 3D applies the historical relative-index formula while preserving native curvilinear coordinates; mesh decimation is display-only. Single-granule validation; no historical-model inference. |

Official references: [MOSDAC Data Download API manual](https://mosdac.gov.in/downloadapi-manual), [INSAT-3DS operational products guide](https://www.mosdac.gov.in/docs/INSAT-3DS_Operational_Products_V1.pdf), [INSAT-3D product format](https://www.mosdac.gov.in/docs/INSAT3D_Products.pdf). The manual says catalogue searches are available without login, while downloads require account credentials. The format guide describes channel data, geolocation, calibration lookup tables, and a count-to-brightness-temperature conversion path. Those documents establish product structure, not that an account can retrieve a particular current granule.

Browser polls do not force every upstream provider request: provider cache windows bound traffic. **REFRESH SOURCES** rechecks the API and uses each adapter's cache policy. Provider inventory exposes status, last success, source time where relevant, and configured refresh interval. Failed feeds are independent; a failure in one source does not discard successful values from the others. Cached and stale source times are kept visible in the response/UI.

## Current-system registry and focus

The registry contains only non-stale fixes accepted by the conservative official bulletin parser. The NRT globe shows no historical demo storms. A current marker's label and tooltip use reported identity/classification/time; clicking it enters focus and flies to that center. With no validated fix, the globe says **NO CURRENT VALIDATED TROPICAL CYCLONE** only when the parsed official provider status supports that statement; provider failure is labeled unavailable, not zero.

The selected storm requests a separate NASA GIBS WMS image whose geographic bounding box is centered on the verified center and bounded to the North Indian Ocean. **REGIONAL CONTEXT** requests the wider region again. GIBS imagery remains a rendered visualization. OISST and GFS nearest-grid samples shown in focus preserve their analysis/valid time and source types. Official RSMC forecast points and observed fix are separate; the official line is labeled **OFFICIAL RSMC FORECAST · NOT CYCLONEAI**.

## Track, timeline, and forecast boundaries

The provider reads recent official archive PDFs as well as current bulletins, so a storm with multiple exact, timestamped official positions can show an observed path and step through its fixes in NRT. PDF line wraps are normalized for the official “lay centred at” fix parser. Outlook products without a numeric observed center do not get a guessed point; the latest exact fix remains explicitly age-labelled. No line is made from narrative motion, no interpolation is created, and official future forecast points remain separate from observed history. Archive linkage is deliberately bounded by basin, time, and plausible displacement and preserves the bulletin's own classification on each fix.

Ocean-Eye NRT track forecasting is an append-only **SHADOW VALIDATION** research flow, not operational guidance. While the API process is running, a server-side collector checks the official feed every 15 minutes even when no browser is connected; `/api/shadow/status` reports its last poll and status. The separate global IBTrACS model is issued only when a fresh current system has four validated official fixes at the required cadence and causal retrieval times. Its +6/+12/+24 positions and constant-velocity/persistence references are stored for later official-fix verification. It does not consume current satellite, SST or GFS data. The older frozen Ridge candidate is also retained in the shadow lab. Neither has established prospective live skill; official RSMC guidance remains separately sourced. Collection builds evidence when eligible storms occur; it cannot establish skill without enough real cases.

## Provenance and failure handling

Fixes preserve provider, source URL, bulletin time, observation time, retrieval time, age/freshness, and cached raw PDF path/hash. GIBS includes provider, WMS product, product date, retrieval time, display type, units, bounds, source URL, and cache status. OISST includes source URL, analysis date, ingestion time, units, provisional status, coordinates/masks, and processing notes. GFS includes source URL, model cycle, forecast hour, valid time, ingestion time, units, grid, and processing notes. The source status panel and focus cards expose the available provenance.

No valid cache means that source is unavailable; an expired cache is not silently presented as current. Current storm markers are filtered by official validation and freshness. If the current provider fails, its last known fixes are retained as `last_known_storms` in the API response but hidden from the current marker set.

## Live validation snapshot

Record live results in [NRT validation status](nrt_validation_status.md). Provider availability is time-dependent. A smoke test should report the query time, current fix source/time/coordinates (if any), GIBS product date and retrieval time, OISST analysis date/preliminary state, GFS cycle/forecast/valid time, and individual provider failures.

## Known limitations

- Official archive history is limited by what the public PDF archive exposes and by conservative cross-bulletin association; systems without multiple exact fixes have no observed path or step replay.
- NASA GIBS is daily rendered true colour, not a per-pixel timestamped or calibrated IR dataset.
- Account-free Himawari HSD data is a viable candidate, but no verified decoder is installed. MOSDAC provides calibrated brightness-temperature fields for NRT 2D monitoring and an experimental relative-IR 3D display using its native curvilinear geolocation.
- Official RSMC forecast guidance is not a CycloneAI forecast.
- The system is a research/demo monitoring integration, not an operational warning product. Global-track AI forecasts are omitted when freshness or four-fix history checks fail; a waiting state is expected in those cases.
