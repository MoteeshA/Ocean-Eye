> Current update: [2026-09-30 implementation and checks](GAP_CLOSURE_2026-09-30.md). Earlier figures below describe prior versions.

# Ocean-Eye Release Acceptance

**Review date:** 30 September 2026
**Scope:** current SIH research/demo build; this is not operational meteorological certification.

## Result

Ocean-Eye is ready for a live research demonstration with the boundaries below. The historical replay, archive, NRT observation monitor, and the new navigation/overview surfaces build and pass the recorded automated checks. The documented frontend remains a research/demo product; it does not issue operational Ocean-Eye forecasts or warnings.

## Changes completed in this pass

- Added Mission Control as a read-only summary of existing NRT, provider, archive, and explanation-service status. It routes to existing workspaces and does not start a duplicate provider polling path.
- Added the Cmd+K / Ctrl+K command palette, keyboard search/selection, focus restoration, Escape handling, a mobile entry point, and contextual commands that remain hidden until the right selected record exists.
- Updated the optional AI explanation state to distinguish a missing key from a temporary provider failure. The deterministic fallback is presented as an Evidence Summary, and retry is shown only when the configured provider can be retried.
- Fixed an NRT map remount loop caused by allocating a new candidate list on each panel render. A browser check now loads the basemap and satellite layer with a stale/last-known fix visibly distinguished.
- Added a timeout fallback for a basemap service failure. After 12 seconds without a usable map, the user sees a retry action and a note that validated source information remains in the side panels.
- Corrected the visible Ocean-Eye wordmark spelling on the main, globe, and NRT headers.
- Captured new application screenshots for the guide and README.
- Added the local Ollama forecast chat with a deterministic evidence fallback and strict structured context. Missing optional measurements are removed from the local-model payload so they are not verbalized as observations.
- Revalidated Satellite Lab uploads, cached calibrated INSAT analysis, +6/+12/+24 track and intensity inference, and private preview delivery against the running API.
- Revalidated historical playback in the browser: HUDHUD advanced one observed anchor at a time and paused without a page error.
- Made the numerical INSAT endpoint cache-first so a verified frame returns immediately while a stale cache refresh is scheduled separately; the live endpoint sweep no longer waits for a MOSDAC catalogue request.
- Fixed NetCDF upload time handling so timezone-naive timestamps embedded by satellite products are interpreted as UTC while manually entered timestamps still require an explicit timezone.
- Simplified Satellite Lab to four pipeline states, added chronological source trace and temporal eye-proxy context, and made upload replay restart from frame one, advance every 2.2 seconds, stop at the last frame, and pause on manual stepping.
- Added a Desktop upload sample pack with three review PNGs and three calibrated HURSAT NetCDF frames for repeatable browser testing.

## Validation

| Check | Result | Evidence |
|---|---|---|
| Frontend unit/component suite | **PASS** | `cd frontend && npm test -- --reporter=dot`: 19 files, 83 tests passed. |
| Backend suite | **PASS** | `PYTHONPATH=. .venv/bin/pytest -q`: 125 passed; 16 existing dependency/runtime warnings (LibreSSL/urllib3, matplotlib/pyparsing, and NumPy ABI warning). |
| Dataset integrity audit | **PASS** | `PYTHONPATH=. .venv/bin/python scripts/validate/validate_dataset.py`: 15 cyclones, 848 aligned samples, 758 complete sequences, 151 raw manifest files, 2,185 HURSAT alignment rows, whole-storm groups 9/3/3. No dataset was changed. |
| Production build | **PASS WITH KNOWN CHUNK WARNING** | `cd frontend && npm run build`; React routes remain lazy loaded. MapLibre is 1,022.84 kB (276.09 kB gzip); Three.js is 736.85 kB (186.77 kB gzip). |
| NRT map, live tiles available | **PASS** | Chromium at 1440×960: map canvas present, loading state cleared, visible source satellite raster and stale marker, no page exceptions. Candidate state no longer causes repeated map/style rebuilds on unrelated renders. |
| NRT map, tile service blocked and recovered | **PASS** | Chromium blocked the OpenFreeMap style: after the timeout the map displayed “Basemap unavailable” and retained source/system panels. After restoring the route and clicking **RETRY MAP**, the map canvas loaded and the fallback closed. |
| Responsive page overflow | **PASS for sampled surfaces** | Chromium at 390, 768, and 1440 CSS px: Earth Explorer, Mission Control, NRT, catalog, comparison, and command palette had no document-wide horizontal overflow. NRT header/map fit the viewport at each width. |
| Keyboard and contextual command behavior | **PASS** | Component tests cover filtered Enter action, Escape close, selected-context gating; browser test opened the palette with Ctrl+K. Context-specific Explain/Share/Similarity/Advisory entries are shown only for a selected eligible record. |
| API health / explanations / local chat | **PASS** | A 68-request live sweep returned HTTP 200 for every historical, NRT, provider, upload, model, explanation and chat route. `/api/chat` returned a grounded response from local Ollama `qwen2.5:1.5b`. |
| Intelligence upload and model APIs | **PASS** | Browser and API tests uploaded review PNG and calibrated NetCDF samples; private previews returned 200; calibrated analysis preserved dimensions, Kelvin units and source times; four eligible fixes produced +6/+12/+24 track and intensity research outputs. |
| NRT cache latency | **PASS** | `/api/nrt/insat/latest` returned the verified numerical cache in 1.2 s during the live sweep; repeated candidate detection returned in milliseconds after its first cached computation. MOSDAC refresh remains guarded and asynchronous when due. |
| Historical replay and presentation captures | **PASS** | Captures were made from the local app; HUDHUD replay shows the satellite field, track and forecast overlay after map tiles load. Share capture shows the share card, not a duplicate modal. |
| Presentation package | **PASS** | 14-page rendered PDF and editable DOCX; includes actual UI screenshots, project pitches, timed demo script, training/evaluation, source and architecture explanation, AI boundaries, judge Q&A, fallback and verified-number sheets. Every rendered page was inspected. |
| Reduced motion | **PASS BY IMPLEMENTATION REVIEW** | The app disables Earth auto-orbit/motion when reduced motion is requested and includes reduced-motion CSS rules for global and feature-level animation. |
| Whitespace validation | **PASS** | `git diff --check` completed after code and documentation updates. |
| Secrets and repository state | **PASS FOR TRACKED FILES** | `.env` is ignored and not tracked; a tracked-file secret scan found no credentials. Uncommitted project changes remain for review/publishing. |

## Scientific and domain boundaries

- The historical archive is global IBTrACS; the training study is a separate 15-storm North Indian Ocean cohort from 2007–2015, with 848 aligned observations and 758 complete four-frame sequences.
- The forecast confirmation includes three storms. A former holdout was previously accessed; there is no independent blinded final test. Neural models did not reliably outperform the selected simple baselines.
- Historical replay and its experimental forecasts are not operational guidance. Ocean-Eye's live forecast remains **WITHHELD**.
- Current cyclone positions and official forecasts belong to IMD/RSMC. A stale point is last-known context, not current. Provider failure does not establish that no cyclone is active.
- Satellite frames, SST analysis, GFS model guidance, bulletin observations, and cache/retrieval times remain separate products with source labels.
- Similarity is descriptive archive context, not prediction. AI explanation and local Ollama chat only summarize supplied evidence; deterministic Evidence Summary works when a provider is unavailable. Neither is a warning.
- 3D IR structure is a relative display derived from satellite brightness temperature; it is not physical cloud-top altitude.
- The repository defines a six-class cyclone morphology annotation protocol, but it has no expert-labelled six-class training set. The UI therefore reports the validated narrow eye-signal proxy and temporal context only; it does not fabricate CDO, curved-band, shear, embedded-center or other-class predictions.

## Performance and operating notes

The application continues to lazy-load Earth, map, catalog, NRT, and 3D routes. The vendor warning is concentrated in MapLibre and Three.js; reducing it further would require changing worker/vendor chunking and separately rechecking map rendering, worker loading, and failure behavior. It was not worth introducing that risk in this finishing pass.

Historical replay needs the local API. Detailed map tiles need an internet connection to OpenFreeMap/OSM. NRT refresh depends on its public/provider sources and may show cached or stale data. If the basemap is unavailable, use the textual source and observation panels or return to Earth Explorer; do not claim offline tile coverage.

## Screenshots and presentation package

Final app screenshots are stored under `docs/presentation/screenshots/`. They are application captures made during the 28 September 2026 review; timestamps in the NRT image describe the cached source data shown in that capture and are not a current-weather claim. The editable guide and PDF are `docs/presentation/Ocean-Eye_SIH_Presentation_and_Demo_Guide.docx` and `.pdf`; the architecture visual is alongside them. No demo video was created or included.

## Remaining future work

- Prospective, independent validation on additional cyclones before any live Ocean-Eye forecast is enabled.
- Better validated and broader storm cohorts, with a new untouched confirmation set.
- Additional authoritative live basins and warning feeds only after data, latency, and licensing review.
- Deployment reliability, expert review, and alert governance before any operational use.

## Final status

**Research/demo release accepted for the recorded scope.** The current build, tests, dataset audit, visible map recovery/retry, sampled responsive surfaces, and presentation package pass. The bundle warning remains disclosed. No release check here grants operational forecast or warning status.
