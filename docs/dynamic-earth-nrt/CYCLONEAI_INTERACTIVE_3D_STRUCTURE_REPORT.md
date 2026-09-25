# CYCLONEAI INTERACTIVE 3D STRUCTURE REPORT

## 1. Camera and orbit implementation

The HURSAT surface now uses Three.js `OrbitControls` with damping, left-drag orbit, wheel/pinch zoom, and pan. Zoom distance and polar-angle bounds keep the camera outside the surface and prevent an inverted view. Double-clicking the unobstructed canvas requests a smooth perspective reset.

## 2. Auto-orbit behavior

A slow camera orbit starts after 1.8 seconds idle. OrbitControls start events stop it immediately; after release it resumes after the same idle delay. The geographic surface itself is not rotated. The AUTO ORBIT control switches this behavior off and on. `prefers-reduced-motion` disables camera orbit and the optional display shimmer, including when the preference changes while the view is open.

## 3. Geographic orientation

The N/E/S/W compass reflects camera azimuth, while geographic data coordinates stay fixed. Source pixel hover continues to raycast against the displayed HURSAT mesh.

## 4. Default perspective

The initial view is PERSPECTIVE at 32° azimuth and 53° elevation. TOP, PERSPECTIVE, and LOW presets transition smoothly. RESET VIEW returns to the default perspective without fetching or rebuilding the source frame.

## 5. Lighting and depth improvements

The scene uses hemisphere, ambient, directional, and fill lighting, surface normals, perspective, fog, and a subdued reference plane. Immersive surface opacity and fill light were raised after visual QA showed that the first pass looked too dark. These are display choices; neither IR temperatures nor relative indices are changed. The HURSAT-derived height remains a relative display scale.

## 6. Real timestamp animation

PLAY advances through the existing observed historical anchors and loads each corresponding structure timestamp from the historical API. The 0.5×, 1×, and 2× setting changes the UI interval only. No synthetic meteorological observations or interpolated timestamps are created.

## 7. Frame-transition behavior

The Three.js scene stays mounted as source frames change, preserving the camera. The prior observed surface fades as the next loaded surface fades in; the display labels continue to identify the actual observation timestamp. Playback waits for the next structure load before advancing again. If a frame fails, the previous rendered frame is retained with an unavailable status rather than substituted data.

## 8. Playback controls

The existing observed-anchor timeline remains available. A speed selector offers 0.5×, 1×, and 2×. Playback state and camera state are independent.

## 9. Pixel inspection

Raycast hover reports source-grid latitude/longitude, raw IRWIN brightness temperature in kelvin, relative structure index, and the observation time. The readout uses the decoded source arrays and is not derived from the smoothed display surface.

## 10. Fullscreen behavior

FULLSCREEN requests browser fullscreen for the app shell. The 3D canvas fills the available area while the timeline, controls, source observation card, and scientific caveat remain visible. Browser escape exits native fullscreen. Fullscreen can be unavailable in embedded browsers that block the browser API.

## 11. Performance

Geometry is memoized per observed structure and not rebuilt per animation frame. Geometry/material resources are disposed on replacement/unmount, the 2D map is unmounted while 3D is active, and the canvas render loop stops when the browser tab is hidden. React Three Fiber renders continuously while visible to support OrbitControls and the optional subtle shader effect. Frame rate was not benchmarked against a 60 FPS threshold.

## 12. Scientific safeguards

No historical dataset, HURSAT measurement, storm coordinate, forecast, uncertainty field, model, or NRT provider was changed. The optional DISPLAY MOTION is explicitly described as illustrative shader presentation and not measured cloud-motion vectors. Vertical emphasis is labeled display scaling; persistent copy says the surface is not physical cloud height. Both SCIENTIFIC and IMMERSIVE use the same source values. The 3D mode does not fabricate cloud detail or rotate the storm data.

## 13. Tests

- Frontend: `npm test -- --reporter=dot` — 30 tests passed across 4 files.
- Backend: `.venv/bin/python -m unittest discover -s tests -v` — 69 tests passed.
- Production frontend build: `npm run build` — passed. Vite reports the existing large-chunk advisory; Three.js emits a CommonJS deprecation warning in the test runner.
- Added coverage for camera preset poses, 3D controls and settings, playback speeds, and keeping the camera state while observed frames load.

## 14. Visual QA

Opened the local HUDHUD replay with a real WebGL canvas using headless Chrome/SwiftShader and captured/inspected the 3D view at 1920×1080, 1440×900, and 1366×768. At each size the surface remains centered and dominant, the timeline stays in view, the forecast inspector is hidden in 3D, and the compact control row and source/caveat card fit. The reference grid, lit surface relief, center marker, and compass are visible. Controls sit below and to the left of the displayed surface in these captures. The software-rendered preview appears comparatively subdued; lighting and opacity were increased, but hardware/browser color output can differ.

The requested drag, pan, zoom, orbit-resume, pixel-hover, and fullscreen interactions were checked in implementation and covered where applicable by component/state tests, but were not exercised end-to-end with a physical mouse/touch device at all three sizes.

## 15. Files changed

- `frontend/src/components/StructureView.tsx`
- `frontend/src/components/StructureView.test.ts`
- `frontend/src/App.tsx`
- `frontend/src/App.test.tsx`
- `frontend/src/styles.css`

## 16. Known limitations

- HURSAT observations are discrete and may be several hours apart; the fade is only a visual transition between observations and conveys no intermediate physical state.
- The underlying relative index is not geometric altitude. No cloud-motion vectors are available from one HURSAT frame.
- Auto-orbit and orbit-control input have unit/state coverage but no full browser automation suite currently asserts real pointer gestures.
- Software WebGL was used for viewport captures; final color, frame rate, and touch behavior should be confirmed on the presentation machine.
