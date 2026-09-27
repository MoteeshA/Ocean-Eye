# CycloraAI — Final Release Readiness & Acceptance Pass

**Review date:** 2026-09-28  
**Reviewed baseline:** `c75a603` (`Add North Indian Ocean Cyclone Pulse`)  
**Purpose:** document the final acceptance pass for the current research build. This is not an operational weather-service certification.

## Acceptance summary

The historical research workflow and the separate NRT observation monitor pass the checks recorded below. The project is suitable for a research/demo release with the limitations in this document and the README kept visible. **Responsive release acceptance is incomplete:** this pass did not obtain verified browser screenshots at the requested exact 390 px, 768 px, and 1440 px viewport widths. A manual comparison-page inspection at approximately 652 px showed stacked controls, readable metrics, and no visible page-wide horizontal overflow, but that does not substitute for the three target sizes.

No data, model, backend, or frontend behavior was changed for this documentation-only pass. The only changes are the README domain/limitation clarifications and this report.

## Automated validation

| Check | Result | Evidence |
|---|---|---|
| Frontend unit/component suite | **PASS** | `npm test -- --reporter=dot`: 14 files, 73 tests passed |
| Backend suite | **PASS** | `PYTHONPATH=. .venv/bin/pytest -q`: 100 passed; 16 dependency/runtime warnings (urllib3 LibreSSL and matplotlib/NumPy compatibility warnings) |
| Dataset audit | **PASS** | `PYTHONPATH=. .venv/bin/python scripts/validate/validate_dataset.py`: 15 storms, 848 samples, 758 complete sequences, 151 raw manifest files, 2,185 HURSAT alignment rows; whole-storm groups 9/3/3 |
| Frontend production build | **PASS WITH BUNDLE WARNING** | `npm run build` completed. MapLibre bundle is 1,022.84 kB (276.09 kB gzip); Three.js bundle is 736.85 kB (186.77 kB gzip). Vite reports the large chunk. |
| Whitespace/diff validation | **PASS** | `git diff --check` clean before this report was added; rerun before commit. |

MapLibre, Three.js, and the major application routes are already split into lazy chunks. The current warning is concentrated in the map and 3D vendor libraries. Further reduction needs a deliberate worker/vendor-loading change and browser-level verification; it was not folded into a release-doc pass.

## Manual product acceptance

| Area | Result | Observed behavior and limits |
|---|---|---|
| NRT freshness and stale semantics | **PASS, one live local snapshot** | NRT showed a stale IMD/RSMC last-known fix and explicitly labeled it `STALE · NOT A LIVE POSITION`; satellite age/cache labels remained separate. The example snapshot is time-bound and is not evidence of current conditions after this review. |
| No-active / unavailable / checking semantics | **AUTOMATED COVERAGE** | Cyclone Pulse view-model and component tests cover current, stale, cached, no-active, unavailable, checking, experimental exclusion, and unknown age. The manual pass did not force each provider failure fixture in the UI. |
| Historical catalog | **PASS** | Loaded 4,786 matching IBTrACS records with pagination and the archive/research-domain notice. Count is from the reviewed local database and may vary with catalog data. |
| Historical comparison | **PASS, 2- and 3-storm paths** | Added FANI and HUDHUD, inspected metrics/methodology, added cross-basin ALLEN as a third case, removed it, and reloaded the two-storm URL. Same-basin and cross-basin table values rendered; the page described its metric provenance and caveats. |
| Comparison layout | **PARTIAL** | Manually inspected at approximately 652 CSS px. Selector cards stacked; map and table remained readable with no visible page-wide horizontal overflow. This was not a 390 px handset test. |
| 3D / camera fallback audit | **PASS, code-path review** | `?? 0` occurrences found in camera-centering props only, not in meteorological display values or API-derived observations. One is guarded by existence of the selected structure/replay; zero is a renderer centering default, not a synthetic cyclone fix. |
| Exact responsive widths 390 / 768 / 1440 px | **NOT VERIFIED** | No captured/verified browser run at these exact sizes was available in this pass. Do not claim responsive acceptance for them from the 652 px inspection or from existing 3D reports, which concern different screens. |

### Domain and scientific claim audit

- **Historical replay/archive:** IBTrACS/HURSAT-based retrospective records and evaluated research outputs. The current 15-storm study and 9/3/3 whole-storm grouping are small; confirmation cases have prior test-partition exposure disclosed in the README. The existing historical methods are not operationally validated.
- **NRT/current-system feed:** validated IMD/RSMC fixes remain the authority for reported system location/classification. Parsed recent fixes are not guaranteed to be a storm's complete lifetime history. A last-known stale fix must not be described as current.
- **Satellite imagery:** NASA GIBS and MOSDAC/INSAT views are source-bounded visual/temperature products with their own observation and retrieval times. A candidate screen is experimental; image texture alone is not an official cyclone fix. Calibrated brightness temperature and relative 3D relief are not retrieved cloud-top height.
- **Environmental context:** NOAA OISST is daily analysis; NOAA GFS is forecast/model guidance at model-valid time. Nearest-grid values and unavailable cells remain distinct from observations; GFS is not a cyclone track.
- **Forecasts and analogues:** official RSMC forecast points are labeled as provider guidance, not CycloraAI output. CycloraAI live forecast inference remains withheld. Historical similarity returns archived contextual matches, not predicted future evolution, probability, risk ranking, or advice.
- **AI/ML:** the project includes trained research experiments and an ARCHER-derived proxy classifier. README metrics and protocol caveats remain explicit; they do not constitute live operational prediction.
- **Safety and licensing:** provider attribution/terms remain in force. The application is not an alerting or safety authority; users should consult official IMD/RSMC guidance.

## README, screenshots, and repository contents

- README describes the historical, NRT, AI/ML, similarity, comparison, data, and 3D-display boundaries. This pass adds a compact three-domain map and notes that screenshots are dated illustrative captures, not live conditions.
- Existing README screenshots were not regenerated. The NRT screenshot is an older point-in-time capture and must not be shown as the current feed state.
- The 84.94-second local demo at `docs/media/cycloraai-demo.mp4` is ignored/untracked, not included in the release repository. It was sampled at 0, 20, 40, 60, and 80 seconds; the first sampled frame is black, the satellite-source scene and chart/proxy scenes appear, and chart/proxy content is visibly clipped at the edges in sampled frames around 40 and 60 seconds. The clip duration is 84.936 seconds, not 87.2 seconds. It was reviewed only; it was not regenerated or committed.
- Suggested demo edit before public presentation: replace the opening black lead-in; reframe the metrics and proxy-chart scenes so titles, axes, and labels stay within the canvas; include a short current/stale freshness example, Cyclone Pulse, historical replay/catalog, and similarity as separate flows; end with the withheld-live-forecast and proxy-label caveats. Do not label stale footage as live.
- Repository excludes local MOSDAC credentials, caches, and raw datasets. No local credentials or cached source responses were added by this pass.

## Build/release limitations to carry forward

1. Complete and capture manual layout checks at exact 390 px, 768 px, and 1440 px widths, including NRT panels, Pulse, replay timeline, catalog, comparison map/table, and any open/closed drawers.
2. Re-edit the demo only if desired; the checked local clip is short of 87.2 seconds and has framing issues in sampled chart scenes. The clip is not tracked by Git.
3. Consider a separately scoped MapLibre worker/vendor chunk optimization after measuring first-load cost and verifying map loading, workers, and offline/error behavior in a production browser.
4. Keep screenshots and any future screen recording timestamped/captioned as illustrative snapshots unless they are captured from a verifiably current feed.

## Sign-off

**Conditional research/demo readiness.** Automated data, frontend, backend, and build checks pass, and the inspected historical/NRT flows preserve their source and time domains. The release is not fully accepted for responsive layout until the exact viewport checks above are captured. Nothing in this report validates CycloraAI as an operational forecast or warning system.
