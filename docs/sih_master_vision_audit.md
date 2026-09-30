# Ocean-Eye SIH Master Vision — Current-State Audit

**Audit date:** 2026-09-28
**Repository:** `/Users/amoteesh/Desktop/SIH`
**Baseline:** `37129bc` (`Document Ocean-Eye release acceptance`)

This audit records what is already implemented before the Master Vision additions. It is a scope guard; it does not certify operational weather use.

## 1. Current feature inventory

| Area | Existing capability | Decision |
|---|---|---|
| Earth entry | Three.js interactive Earth, historical/NRT modes, archived/current/candidate marker distinction, drag/zoom/fly-to, reduced-motion handling | Preserve; connect to the new overview |
| Historical research replay | SIDR, HUDHUD, MEGH research cases; observed-time replay, satellite channels, track/intensity research forecasts, actual reveal, relative IR surface | Preserve; link to it |
| Historical catalog / Time Machine | Global IBTrACS v04r01 search, filters, pagination, storm detail, per-fix replay, URL restoration, sharing | Preserve; derive catalog status from its metadata endpoint |
| Historical comparison | Two/three storm observed-track comparisons, documented haversine/duration/wind semantics, shareable selection | Preserve; palette deep link uses existing route/query |
| Historical similarity | Eligible current official fix to nearby archived observations; deterministic, versioned, explicitly not prediction | Preserve; keep command contextual |
| NRT / Pulse | North Indian Ocean IMD/RSMC system evidence, stale last-known state, provider/cache/source times, NASA/NOAA/MOSDAC layers when available, Pulse summary, observed fixes and official forecast separated | Preserve; Mission Control must consume this state, not create another polling pipeline |
| Explain This Cyclone | Typed evidence allowlist, optional OpenAI server-side Responses API, grounding checks, deterministic fallback, stale-language protection | Preserve; improve configured/unconfigured/transient status and presentation |
| Sharing / advisory | Deterministic source-labelled cards and link/share fallbacks; official IMD advisory path | Preserve; expose only valid contextual commands |
| Research evidence | Baselines, neural and residual experiments, frozen evaluation artifacts, limitations and proxy experiment documentation | Preserve; indicate availability from actual app/API status |

## 2. Current architecture inventory

- **Frontend:** React 19, TypeScript, Vite. Root application state in `frontend/src/App.tsx`; landing Earth and marker surface in `frontend/src/components/EarthExplorer.tsx`; NRT map/workspace in `NearRealTimeView.tsx`; catalog, comparison, similarity, sharing, explanation and 3D surfaces are existing components.
- **Geospatial/visual:** Three.js globe and measured-relative-IR visualization; MapLibre 2D maps and raster overlays; CSS design system/motion in `frontend/src/styles.css` and supporting styles.
- **Backend:** FastAPI under `cycloneai/api`; existing `/api/health`, `/api/methodology`, `/api/evaluation`, `/api/catalog/meta`, `/api/nrt/status`, `/api/nrt/systems`, `/api/explain`, and related routes.
- **Data:** reproducible Python data pipeline; local SQLite IBTrACS catalog; historical model/evaluation artifacts; NRT provider responses/caches excluded from Git.
- **Explain service:** `cycloneai/api/explanation.py` owns the optional provider call and deterministic fallback. `OPENAI_API_KEY` is read server-side; no key is exposed to the browser.
- **Lazy loading:** root uses React lazy/Suspense for maps, Earth, NRT, catalog and 3D views. The last production build still warns about MapLibre/Three vendor chunk sizes.

## 3. Current UI and motion inventory

- Dark ocean/graphite surfaces, mint/teal primary accent, amber official/stale cues, blue official-forecast cues, and compact monospaced source metadata.
- Animated globe entry, idle spin, drag/zoom/pinch, selected-marker fly-to and cyclone visual overlays; reduced-motion handling exists in Earth interaction.
- Historical timeline play/pause/step/seek and 3D motion controls already exist.
- Panels and dialogs already include open/close states; NRT left controls and right inspectors have collapse/drawer behavior.
- Existing page/panel entrances use a small set of fade/translate transitions. There is no unified Mission Control surface or global command palette.
- Accessibility and responsive work exists in selected surfaces, but the latest acceptance record is conditional: exact 390 px, 768 px and 1440 px coverage was not completed.

## 4. Scientific and data boundaries already represented

- Global archive records are historical IBTrACS; research training/evaluation uses a separate 15-storm 2007–2015 NIO cohort, 848 aligned observations and 758 complete four-frame sequences.
- Historical models are research outputs; neither the neural models nor the historical forecast methods are validated operational NRT forecasts.
- Official IMD/RSMC observations and their separately labelled official forecast guidance remain provider products.
- Satellite imagery, numerical environmental guidance, experimental candidate detections, stale cached fixes and historical observations retain separate provenance/time semantics.
- Ocean-Eye's own NRT forecast is withheld. Similarity is not forecasting. Three-dimensional IR relief is display-derived, not measured cloud-top height. AI explanation is language over supplied evidence, not meteorological evidence.
- No fake live fixes, warning levels, impact claims, probabilities, packet counters or fabricated source status may be introduced.

## 5. Missing or incomplete Master Vision items at baseline

1. **Mission Control:** one state-derived aggregation surface connected to existing NRT, Pulse, research, and catalog workspaces.
2. **Command palette:** Cmd/Ctrl+K, accessible keyboard operation, contextual actions only, and a visible mobile entry point.
3. **Explain service UX:** distinguish not configured from temporarily unavailable, present deterministic text as Evidence Summary, and allow a deliberate retry while retaining all safeguards.
4. **Exact responsive acceptance:** previously documented as incomplete; inspect actual surfaces at requested widths and record real pass/fail evidence.
5. **Cross-product finishing pass:** motion/reduced-motion, semantic color/state labels, accessibility, failure/empty states, and map/touch layout.
6. **Performance decision:** measure already-lazy-loaded route/vendor chunks; document any remaining MapLibre warning rather than making unsafe bundler changes.
7. **Final regression:** factual terminology, domain separation, runtime/provider errors, secrets, caches, clean tree and release acceptance.
8. **Final presentation package:** real application screenshots and a natural-language editable guide plus PDF covering the live demo flow, training/data, architecture, AI boundaries, pitches, Q&A, backup path, roadmap, verified numbers and recording checklist.

## 6. Implementation order

1. Finish responsive acceptance and fix only reproduced layout defects.
2. Build Mission Control as a read-only aggregation over current app/API state.
3. Build the command palette as navigation/actions over existing routes and context.
4. Harden Explain AI status and deterministic fallback UX without changing the trust boundary.
5. Review accessibility, design semantics, motion/reduced-motion and failure states across those new surfaces and existing major workflows.
6. Profile safe loading/performance opportunities; keep or document the vendor warning if further splitting is unsafe.
7. Run the requested release gate and update `docs/release_acceptance.md` with verified results.
8. Freeze implementation, capture final screenshots, then produce the editable SIH guide and its PDF.

## 7. Feature triage

### Implement now

- Mission Control, global command palette, explanation status/fallback refinement, verified responsive fixes, accessibility/failure-state corrections, and the final guide. These use existing sources or improve access to already-supported evidence.

### Future roadmap

- Additional official live basins after source/licensing and freshness validation; larger independently validated research cohorts; operational forecast validation; authoritative CAP only if a suitable official feed exists; deployment/scaling and institutional collaboration.

### Reject/defer

- New fake telemetry, cyclone scoring, impact/population estimates, generated warnings, speculative operational model output, extra animation-only meteorological effects, and any UI that implies NRT detection/forecast capability not in evidence.

## 8. Completion record — 28 September 2026

The baseline gaps above have been completed or explicitly validated in this pass:

- Mission Control aggregates existing status and links to existing workspaces; it does not start a second polling pipeline.
- Cmd/Ctrl+K palette, mobile entry point, keyboard selection, close/focus behavior, and selected-record actions are implemented and tested.
- Explain This Cyclone shows a deterministic Evidence Summary with service state separated; optional AI remains optional and evidence-bound.
- Responsive checks at 390, 768, and 1440 CSS px cover Earth Explorer, Mission Control and NRT in this pass; prior browser checks cover catalog, comparison and palette. No page-wide horizontal overflow was found on those samples.
- Map failure/retry was exercised in Chromium: after the basemap style was blocked, the fallback appeared; unblocking it and activating Retry Map restored the map canvas.
- The production frontend build, frontend suite (83 tests), backend suite (125 tests), dataset validator (15 storms, 848 aligned observations, 758 complete windows) and `git diff --check` pass. A 68-request live API sweep also passes. Known dependency warnings and large vendor chunks remain documented in `docs/release_acceptance.md`.
- Final screenshots were captured from the actual running app; the historical map was allowed to load fully, and the share image is the real share card.
- The editable 14-page SIH Presentation & Demo Guide and rendered PDF cover pitches, timed live demonstration, model training/results, source provenance, architecture, what is AI, judge Q&A, data-time boundaries, fallback behavior and verified numbers. Every rendered page was inspected.
- No demo video was created, rebuilt, edited or planned, per the current Master Vision scope.

## Scope note

The current Master Vision explicitly says **not to create, rebuild, edit, or plan a demo video**. The final deliverable is a live-demo presentation guide with real screenshots and narration. Video production is out of scope even if older planning notes mention it.
