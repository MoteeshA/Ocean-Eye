# CYCLONEAI APPLICATION SHELL REDESIGN REPORT

## HEADER

Replaced the crowded action row with a single compact application header: CycloneAI identity and Earth Explorer navigation on the left; Historical / Near Real-Time mode switch and About / Data / Evidence sections on the right. Removed the Experimental badge, Globe and Layers actions, and decorative North Indian Ocean status text from the workspace header. A small API dot and Presentation Mode control remain.

## LEFT TOOLBAR

Storm selection, HURSAT IR/WV/VIS channels, map basemap style, satellite display style and opacity, observed/forecast/error-range overlays, Reset Demo, and the 2D/3D switch now live in one left rail. 3D mode replaces the 2D-specific controls with vertical emphasis, camera presets, motion, and scientific/immersive style controls. The rail can collapse to an icon-width strip.

## MAIN WORKSPACE

The map and 3D renderer occupy a dedicated center canvas bounded by the application header, sidebars, and timeline. Map zoom controls and the actual visualization remain on the canvas; explanatory panels and controls live in the surrounding workspace. No forecast/science/map data behavior was changed.

## RIGHT INSPECTOR

Consolidated the storm name, observation time, center coordinates, wind, pressure, movement, forecast leads, historical error ranges, methods, Reveal Actual, similar historical cases, and observation details into one right inspector. Removed the duplicate current-state card from the forecast panel. The inspector can collapse; at tablet widths it becomes a slide-over drawer.

## TIMELINE

The historical timeline is now a full-width application footer with its own 90 px region, observation range, playback controls, current timestamp, and available frame offsets. It stays visible in Presentation Mode.

## EARTH EXPLORER INTEGRATION

Earth Explorer uses the same near-black / mint palette, compact header height, and sans-serif navigation language. Its Historical / Near Real-Time selector sits at the header line; the Earth hero remains the main canvas. Selecting a historical storm transitions into the Cyclone Workspace, and the workspace offers a clearly named Earth Explorer return action.

## 2D / 3D INTEGRATION

2D Map and 3D Structure are now view choices in the left tool rail. Switching views retains the selected storm and timestamp. Both views retain the same header, rail, inspector, and timeline. 3D-specific controls replace the 2D controls in place, and forecast information remains available in the inspector. The prior floating 3D observation annotation was removed from the canvas; source and Kelvin details are available from Observation Details.

## PRESENTATION MODE

Added a Presentation Mode toggle in the header. It hides the primary header and left tool rail, expands the visualization, keeps the inspector and timeline available (including Reveal Actual), and exits with Escape. This is an in-app layout mode and does not call browser fullscreen.

## RESPONSIVE BEHAVIOR

- **1920×1080:** 220 px left rail, 1380 px central canvas, 320 px inspector, 64 px header, 90 px timeline.
- **1440×900:** same sidebar widths; 900 px central canvas, about 70% of the usable workspace width.
- **1366×768:** left rail defaults collapsed to 64 px; the inspector is 320 px and the canvas receives 982 px.
- **At tablet widths (≤1100 px):** left rail defaults collapsed, inspector defaults closed and opens as a slide-over drawer, and the timeline remains available.

Both sidebars have controls to collapse and reopen them. With both closed, the visualization expands between the header and timeline.

## REMOVED UI CLUTTER

Removed the floating Storm Archive / anchor-time card, duplicate floating cyclone HUD, floating Observation Info and satellite legend cards, map-level 2D/3D switch, top-level Layers action, and persistent map key card. Replaced the duplicated current-state panel with one storm summary in the inspector. Reduced panel borders and rounded-card treatments in the workspace shell.

## FUNCTIONALITY REGRESSION

Historical replay, HUDHUD / SIDR / MEGH selection, timeline scrubbing and playback, IR/WV/VIS selection, satellite opacity and display styles, basemap styles, observed/forecast/error overlays, 2D/3D, actual-path reveal/hide, analogues, Evidence, Data, About, Reset Demo, and Near Real-Time navigation remain available. Forecast values and all scientific/data behavior remain unchanged.

`npm run build` passed. `npm test -- --run` passed: 3 test files, 17 tests. Vite still reports its existing large MapLibre and Three.js chunks above the 500 kB advisory threshold; the production build completes successfully.

## VISUAL QA

Opened the running application on HUDHUD at 11 Oct 2014, 06:00 UTC. Inspected the required 1920×1080, 1440×900, and 1366×768 layouts. Confirmed the 1366 layout starts with the left rail collapsed; the 2D and 3D modes share the same shell; the 3D forecast inspector is present; and Presentation Mode hides the header, retains the timeline and Reveal Actual, and exits on Escape. At 1024 px and below, the implementation uses the collapsed rail and inspector drawer rules.

## SCREENSHOTS

- [HUDHUD workspace · 1920×1080](screenshots/hudhud-1920x1080.png)
- [HUDHUD workspace · 1440×900](screenshots/hudhud-1440x900.png)
- [HUDHUD workspace · 1366×768](screenshots/hudhud-1366x768.png)
- [HUDHUD 3D structure in the same shell · 1440×900](screenshots/hudhud-3d-1440x900.png)

Then stopped after completing the application shell redesign.
