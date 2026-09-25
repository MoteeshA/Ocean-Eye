# NRT 3D and Current-System Analysis Report

**Status:** implemented and verified in the local CycloneAI application  
**Scope:** NRT-only presentation and analysis. Historical datasets, training, model weights, and historical forecast routes were not changed.

## What changed

### 3D INSAT TIR1 view

- Rebuilt the scene around the selected official center with a 920 km radial crop, source-validity mask, feathered edge, and display-only smoothing. Source values, native curvilinear latitude/longitude, masks, observation times, and provider metadata remain available; they are not resampled or rewritten.
- Removed the square ocean grid/terrain footprint. The scene uses a restrained ocean reference and nested translucent IR layers. Warmer values remain near the reference surface; progressively colder values receive more visual relief. Brightness temperature colors use a fixed 180–340 K ramp.
- The unitless visual relief index is `clip((310 K − TIR1 BT) / 100 K, 0, 1)`. It is a contrast/display encoding only; it is not physical cloud height, a meteorological retrieval, a forecast feature, or evidence of an eye. Pixel inspection reports the original source TIR1 value, geolocation, index, and observation time.
- Scientific and Immersive display modes, Top/Oblique/Low/Orbit camera presets, mouse orbit/pan/zoom, reset camera, optional environmental flow, and collapsible system details are available.
- Camera auto-orbit changes only the camera. The cloud field is stationary until a different real frame is selected.

### Real observations and motion

- The sequence API returns cached, verified MOSDAC granules without waiting on a live catalogue request or download. NRT source refresh continues through the existing provider polling path, and freshness is shown separately in the NRT status panel. The selected granule’s actual source timestamp is always displayed.
- The current cache supplied four real TIR1 observations at **2026-09-25 10:00, 10:30, 11:00, and 11:30 UTC** (30-minute spacing; 216,100 valid pixels per frame). Previous/Play/Next/timeline switch among these discrete observations. No synthetic intermediate meteorology is generated.
- The sequence is a cached recent window, not the cyclone’s complete lifetime. If fewer than two verified frames are cached, playback is disabled and the UI says so.
- The optional overlay draws separate **GFS 850 hPa environmental wind guidance** arrows from U/V components and labels the model valid time. These are not observed cyclone winds.

### NRT Cyclone Focus and Analyze Path

The official current system opens a dedicated focus workspace with Observation, Satellite, Environment, Official Track, and Experimental Analysis sections, plus direct 2D/3D switching. Satellite, observed fixes, official forecast, experimental candidates, and GFS flow have independent visibility controls. Returning from 3D preserves the selected system and source frame.

Analyze Path reports great-circle displacement, time between official fixes, derived translation speed/direction, and intensity trend only when multiple official wind reports with compatible units exist. Missing official values are shown as **NOT REPORTED**. Environmental context shows OISST/GFS values with their source/model times; vector shear is calculated from the difference between the reported 850 and 200 hPa wind vectors. It does not convert satellite colors into measurements.

When real TIR1 frames are available, Analyze Path summarizes each frame’s valid-pixel count, minimum BT, and fraction below the explicitly stated 235 K threshold. This is a descriptive pixel statistic, not cyclone classification, eye detection, or retrieved cloud height. Official RSMC future points remain separate from the observed track and from CycloneAI research output.

The historical forecasting model is not run on NRT inputs. The NRT forecast remains **WITHHELD — NOT VALIDATED**. The experimental section is marked research output and not operational guidance.

## Live interaction QA

Tested against the locally available official system: **Depression**, IMD/RSMC New Delhi, current fix **21.30°N 82.30°E at 2026-09-25 06:00 UTC**, bulletin time **09:00 UTC**.

- Parsed observed fixes: **2** — 24 Sep 18:00 UTC at 19.70°N 82.70°E (Deep Depression; official report gives 50–60 km/h and 992 hPa), then the current 25 Sep 06:00 UTC fix. Current wind and pressure are **NOT REPORTED** in that parsed fix.
- Official forecast points: **2** — 25 Sep 12:00 UTC at 22.10°N 82.20°E (Depression; 35–45 km/h), and 26 Sep 00:00 UTC at 23.70°N 82.00°E (Well Marked Low Pressure Area; 25–35 km/h). Both are labelled official RSMC guidance, not CycloneAI predictions.
- Verified MOSDAC INSAT frames: **4**, listed above.
- Confirmed in the running browser: selecting the official system, opening Analyze Current System, selecting an observed fix, showing the separately dashed official forecast, opening Analyze Path, showing derived track/environment analysis, entering 3D, stepping to a previous real satellite frame, switching on environmental flow, and enabling camera-only auto-orbit.
- Layout was visually checked in the browser at **1920×1080**, **1440×900**, and **1366×768**. 3D controls and the observation timeline remained accessible at 1440×900 and 1366×768. At 1920×1080 the development hot reload reset the view to 2D during one capture; the 3D view was reopened and checked afterward. Screenshots were inspected in the live browser QA session; the current browser tooling did not export those captures as project PNG files.

## Automated validation

- Backend: `86` unittest cases passed.
- Frontend: `34` Vitest cases passed.
- Production frontend build: passed. Vite reports existing large map/Three.js bundle chunks (>500 kB); build completes successfully.

## Limitations

- INSAT cadence and availability are provider-controlled. Cached observations can be stale, and a sequence is not guaranteed to contain a newly arrived granule; source timestamp/age must be checked.
- The 3D rendering remains a display transformation of two-dimensional TIR1 brightness temperatures. INSAT TIR1 alone does not supply retrieved physical cloud-top heights. No eye or cyclone circulation is manufactured when it is not present in the measured image.
- Recent IMD history is limited to fixes parsed from available bulletins. It is not a reconstructed full lifetime track.
- Official current wind/pressure are missing in the current bulletin parse; the UI preserves those as not reported rather than inferring them.
- CycloneAI has no validated NRT forecast in this workflow.
