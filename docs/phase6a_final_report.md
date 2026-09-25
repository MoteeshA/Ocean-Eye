# CYCLONEAI PHASE 6A REPORT

Phase 6A integrates the existing historical research system and the separate experimental NRT observation layer into a coherent presenter journey. Phase 5C was not started. No forecasting model was retrained and no scientific dataset or Phase 5A/5B target was changed.

## Final user journey

Earth Explorer opens with **CYCLONEAI — Tropical Cyclone Intelligence & Visualization**, clear **Historical Replay / Near-Real-Time** modes and a HUDHUD quick start. The globe texture is geographic context; overlaid historical tracks come from replay best-track observations, while the stylized cyclone-cloud vortices are CGI visual markers rather than satellite imagery. Selecting HUDHUD flies to Cyclone Focus, then the presenter can show the HURSAT product/date, observed history, +6/+12/+24 forecast, descriptive historical error range, timeline, analogues, relative IR structure and separate Reveal Actual comparison. Evidence and Data views can be opened without losing the replay. **RESET DEMO** returns to Historical Replay / Earth Explorer, with HUDHUD available, actual hidden and panels closed.

## Historical demo

HUDHUD loads successfully from the real HURSAT historical replay API. The forecast is constant-velocity track and ridge wind. Track and intensity now each display the empirical training grouped-OOF 80th-percentile **historical error range** with a note that it is descriptive, not a confidence guarantee. Timeline, 2D/3D switch, satellite switching, analogues and explicit Reveal Actual remain intact. The 3D caveat reads “Relative visualization · not physical cloud height.”

## NRT demo

Mode separation is preserved. A live in-app walkthrough returned NASA GIBS VIIRS true-colour product dated 2026-09-24, NOAA OISST analysis dated 2026-09-23 (cached/preliminary), NOAA GFS cycle/forecast/valid-time guidance, provider statuses and IMD `ACCOUNT REQUIRED`. Forecast explicitly reads **“Forecast unavailable pending NRT validation”**. 3D reads **“3D IR structure unavailable without validated numerical NRT IR.”** Product requests now run independently in parallel and show a loading state; one slow/failing provider does not hold the other product requests. GIBS remains clearly labeled as rendered visualization.

The walkthrough initially discovered that the already-running port-8000 server was an outdated process returning 404 for `/api/nrt/*`. It was restarted from the current project source. The local API now serves the documented endpoints; the project source already contained their implementations. The UI shows status for only NASA GIBS, NOAA OISST and NOAA GFS. It states that there is no validated current cyclone center/track; the API separately reports IMD access as account-required.

## Scientific wording audit

- “Live” is not used for the delayed GIBS composite; the Earth page explicitly says **NOT LIVE**. NRT shows its product date, retrieval time, age and cache state.
- Forecast uncertainty is called historical error range, not confidence.
- 3D is relative satellite-derived IR structure, not cloud height.
- No AI eye detector or current pattern classification is shown.
- NRT guidance is separate from forecast; no NRT CycloneAI forecast is implied.
- GFS is called model guidance and not an observation/reanalysis.

## Pattern research presentation

Evaluation contains a dedicated research panel: ARCHER-derived eye-signal proxy; 170 non-ambiguous development scenes (56 eye-proxy, 114 low-eye-signal); selected IR statistics + regularized logistic regression; development pooled balanced accuracy 0.668; single confirmation balanced accuracy 0.683. It states storm-to-storm variation, proxy—not independent physical-eye ground truth—and **not integrated into the main analysis interface**. The Phase 5B model remains an artifact only.

## Evaluation story

The Evidence view leads with the experiment-backed selection: constant velocity remained strongest overall for track; ridge remained strongest for intensity; neural models did not reliably beat baselines; residual gains did not generalize consistently. Phase 5B is reported as proxy research with limited storm stability. Existing per-lead confirmation and development tables remain available. The compromised former test is omitted, and the view says no independent blinded final test is available.

## Offline / network readiness

- Local Earth texture, project data, models, FastAPI service and saved evidence work without external map tiles when the local servers are running.
- MapLibre historical and NRT basemaps use OpenFreeMap / OpenStreetMap network services; there is no offline tile bundle. On unavailable style load, the map now shows an explicit network fallback with selected cyclone, timestamp and coordinates; the presenter can return to Earth Explorer for local geographic context. Attribution is retained; tiles are not copied or repackaged.
- NASA GIBS, OISST and GFS need internet for refresh. Backend caches are used where implemented and cache/source freshness is identified. No fallback invents observations.
- NRT forecast and 3D IR stay unavailable.

## Performance

The first cold historical replay request after API restart took **38.3 seconds** in this walkthrough because the service lazily initializes its historical/training matrices. The UI displayed a loading state, then returned the complete replay; warm API calls reuse in-process data. Pre-demo checklist now requires starting the service and opening HUDHUD once before the presenter begins. Earth Explorer and focused replay use lazy-loaded visualization modules; NRT product requests are parallel. No quantified FPS benchmark is claimed. The build reports large MapLibre/Three.js chunks; they are lazy-separated and the warning did not prevent build or interaction.

## Projector QA

The app was visually and interactively reviewed in the available desktop browser viewport after the page was open. HUDHUD focus, forecast panel, timeline, HURSAT, Reveal Actual, 3D controls, Evaluation research panel and NRT provider cards were inspected. Added a 1366px+ type-size adjustment and a 1100px responsive header adjustment. Exact 1920×1080 and 1366×768 viewport emulation was not available through the connected in-app browser controls, so those two exact dimensions remain a manual check on the presentation machine.

## Reset demo

**RESET DEMO** returns to Historical Replay and Earth Explorer; closes actual/reveal, 3D, evidence/data/method and analogue panels; stops timeline playback; restores the HUDHUD selection as the default available replay. It does not recompute science data.

## Demo scripts and judge Q&A

- [`demo_script.md`](demo_script.md) contains 90-second, default 3-minute and 5-minute versions, with presenter actions, safe claims and statements to avoid.
- [`judge_questions.md`](judge_questions.md) answers the requested methodology, data, pattern, NRT, offline and operational questions.
- [`demo_readiness.md`](demo_readiness.md) provides start-up, warm-up and network checks.

## Tests

- Backend full suite: **60 passed** (`.venv/bin/python -m unittest discover -s tests -v`).
- Frontend suite: **16 passed** (`cd frontend && npm test`).
- Production frontend build passed (`cd frontend && npm run build`). It reports the known large MapLibre/Three.js chunk warning; interactive rendering remains lazy-loaded.
- Added UI coverage for reset behavior and cautious proxy research language.

## Known limitations

Only 15 historical cyclones from 2007–2015 are included, with 848 aligned observations and 758 complete four-frame sequences. Forecast confirmation is only three storms; there is no independent blinded final test. HURSAT, track and environmental products differ in cadence/resolution. NRT providers have not been validated as forecasting inputs. The cold first API replay request can take tens of seconds. Detailed basemaps require network. Exact projector dimensions still need checking on the presentation display.

## Final project status

README now separates evaluated historical research, experimental methods, visualization, NRT observational integration, and not-yet-validated operational/NRT forecasting. Phase 5B is research-only. No Phase 5C, new provider or ML experiment was started.

## Exact run commands

From `/Users/amoteesh/Desktop/SIH`:

```bash
.venv/bin/python -m uvicorn cycloneai.api.app:app --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd /Users/amoteesh/Desktop/SIH/frontend
npm run dev -- --host 127.0.0.1
```

Use the URL printed by Vite (normally `http://127.0.0.1:5173`; if occupied Vite selects the next available port). Before presenting, wait for HUDHUD replay to load once and use RESET DEMO.
