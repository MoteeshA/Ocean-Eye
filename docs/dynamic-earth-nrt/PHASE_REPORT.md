# CYCLONEAI DYNAMIC EARTH / NRT REPORT

**Scope:** Dynamic Earth Explorer and NRT interface correction. No model training or scientific dataset changes were made.

## 1. Historical vs NRT architecture

Historical Replay remains the validated archive workflow and continues to use its existing replay API, forecast, uncertainty, truth reveal, timeline, HURSAT structure, and analogues. NRT remains an isolated provider view using NASA GIBS, NOAA OISST, and NOAA GFS data. NRT mode does not call the historical forecast path.

## 2. Earth Explorer changes

The explorer now has separate **Historical Archive** and **Near-Real-Time Monitor** modes. In NRT mode the Earth is a North Indian Ocean monitoring entry point, independent of archived storm locations. It can be rotated and zoomed with no cyclone markers present. Regional copy names the North Indian Ocean, Arabian Sea, Bay of Bengal, India, Sri Lanka, Bangladesh, and Myanmar.

## 3. Historical archive behavior

The existing API-provided replay examples (HUDHUD 2014, SIDR 2007, and MEGH 2015) remain labeled as historical and continue into the existing fly-to/replay workflow. They are never passed to the NRT marker layer. Project metadata distinguishes the 15-cyclone historical dataset from the currently exposed replay examples.

## 4. NRT monitoring region

The NRT map is centered on the North Indian Ocean at a regional zoom level. It displays the provider's dated environmental picture rather than assigning a current cyclone center from cloud appearance. The visual Earth view stays useful without a storm fix and offers an **Explore Current Conditions** route to the NRT map.

## 5. Dynamic current-storm architecture

The client reads `/api/nrt/cyclones` in NRT mode and refreshes it on entry, manually, and every 15 minutes. The typed current-storm interface includes ID, name, fix timestamp, coordinates, wind in knots, pressure in hPa, basin, source, and validation status. The map accepts any number of records, filters for `source_status: VALIDATED` and finite coordinates, and uses distinct timestamp-aware current markers with a subtle pulse. Selecting one flies to it and opens a current-system inspector.

## 6. Zero-storm behavior

The original Dynamic Earth phase left `/api/nrt/cyclones` at `ACCOUNT_REQUIRED`. The follow-on Current Cyclone Discovery phase established that public IMD/RSMC bulletin PDFs are available without an account and implemented a conservative live-fix provider. See the [Current Cyclone Provider Report](CYCLONEAI_CURRENT_CYCLONE_PROVIDER_REPORT.md) for the live result and current endpoint contract.

## 7. Satellite integration

The NASA GIBS / VIIRS Suomi-NPP corrected-reflectance true-colour layer loaded successfully. At QA time its product date was **2026-09-24**, its retrieval time **2026-09-24 21:45 UTC**, and the cached image age was about 22 hours. The product note explains that this is a daily composite, not a per-pixel overpass time, and swath gaps can occur. It is shown as rendered visual imagery only; it is not sampled as numerical data or presented as calibrated IR.

## 8. SST integration

NOAA NCEI OISST v2.1 AVHRR loaded as a numerical grid. The observed analysis date was **2026-09-23**, marked preliminary, with a separate retrieval/cache time. SST is not fed into the historical forecasting model.

## 9. GFS environmental layers

NOAA GFS/NOMADS returned a numerical 0.25° subset for 850 hPa wind components, 200 hPa wind components, and mean sea-level pressure. The displayed wind-speed layers use the magnitude of the returned u/v components. At QA time the displayed cycle was **2026-09-24 12 UTC**, forecast hour **006**, valid **2026-09-24 18 UTC**, with cached status. UI copy identifies GFS as model guidance, not observation/reanalysis and not CycloneAI output.

## 10. Regional inspection

Clicking the NRT map opens a regional inspector with clicked coordinates and the nearest valid numerical SST, 850 hPa wind, 200 hPa wind, and MSLP grid values, with source and analysis/valid times. It does not derive values from satellite-image colours. A verified click at **14.06°N, 83.09°E** returned **29.8 °C OISST**, **17.9 m/s 850 hPa wind**, **3.4 m/s 200 hPa wind**, and **1004.8 hPa MSLP**. The inspector identifies those as nearest-grid-cell samples, not interpolated values.

## 11. Data freshness

Source times remain separate: GIBS product date and retrieval time, OISST daily analysis date and ingestion time, and GFS model cycle, forecast hour, valid time, and ingestion/cache state. Cached/stale states are retained in the UI instead of being presented as fresh real-time observations.

## 12. Future active-cyclone fly-to

The front end reads the existing cyclone feed and automatically constructs markers only from validated records, with a distinct current style and source/fix-time tooltip. The selected-current-system panel is present and reports unavailable measurements as unavailable. The follow-on current-fix provider returns only official bulletin-derived fixes; no active marker is fabricated. See the [Current Cyclone Provider Report](CYCLONEAI_CURRENT_CYCLONE_PROVIDER_REPORT.md).

## 13. Forecast availability

NRT explicitly displays **CYCLONEAI FORECAST — NOT YET AVAILABLE FOR NRT**. Historical models are not run on GIBS, OISST, or GFS inputs. No NRT +6/+12/+24 forecast or uncertainty is shown.

## 14. 3D availability

NRT 3D structure is unavailable. GIBS true-colour imagery is not converted into calibrated IR or physical cloud structure. Historical 3D remains available only from the existing HURSAT IR workflow.

### MOSDAC / INSAT-3DS continuation (2026-09-25)

A later continuation configured the user's approved MOSDAC account and retrieved a current `3SIMG_L1B_STD` product. TIR1 Kelvin values and native curvilinear geolocation passed implementation-level checks. A separate INSAT relative-IR 3D view now uses that geolocation; this does not modify the earlier phase snapshot above, enable forecasting, or change Historical Replay.

## 15. Historical regression results

Frontend regression tests passed for the historical archive selection and focus flows, satellite channel, forecast, timeline, reveal-actual action, 3D structure, and analogue/evidence routes. The NRT changes do not remove or reroute those historical features.

## 16. Responsive visual QA

The live interface was visually inspected at **1920×1080**, **1440×900**, and **1366×768**. At all three sizes, the NRT map, no-validated-fix state, source panel, and unavailable forecast/3D disclosures remained visible. Map clicking was also exercised at 1366×768 and returned numerical values with the correct provider times.

## 17. Known limitations

- The follow-on public IMD/RSMC bulletin provider and its limitations are documented in the [Current Cyclone Provider Report](CYCLONEAI_CURRENT_CYCLONE_PROVIDER_REPORT.md).
- GIBS VIIRS true colour is rendered visual data with cloud/swath gaps and a daily product date, not calibrated IR.
- OISST is a daily analysis and the returned date was preliminary at QA time.
- GFS is cached model guidance and has a forecast-valid time distinct from its model cycle and ingestion time.
- Regional inspection uses nearest available valid grid cells without spatial interpolation.
- There is no scientifically validated NRT CycloneAI forecast or NRT numerical IR/3D pathway yet.

## 18. Screenshots

- [NRT map — 1920×1080](screenshots/nrt-map-1920x1080.png)
- [NRT map — 1440×900](screenshots/nrt-map-1440x900.png)
- [NRT map — 1366×768](screenshots/nrt-map-1366x768.png)

## Verification

- `npm test -- --reporter=dot` — **25 tests passed**.
- `npm run build` — passed; Vite reported the existing large-bundle advisory for Three.js/MapLibre chunks.
- Live provider routes were checked; GIBS, OISST, and GFS were available from cache, and IMD cyclone-track status remained account-required.
