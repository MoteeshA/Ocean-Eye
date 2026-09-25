# CYCLONEAI 3D STRUCTURE REDESIGN REPORT

## WHY THE OLD VIEW LOOKED LIKE TERRAIN

The old renderer mapped a unitless IR-derived field directly to exaggerated vertical relief, preserving pixel-scale noise and a hard-edged raster footprint. This made sharp peaks and a slab dominate the scene. The redesign keeps the display broad and shallow, smooths only the display field, and fades the valid-data boundary.

## NEW IR → RELATIVE STRUCTURE TRANSFORM

The backend transform is unchanged: `clip((280 K − IRWIN BT) / 80 K, 0, 1)`. This is an existing unitless relative index, not a cloud-top height estimate. It drives low-relief geometry and the BT color field; the geometry is multiplied by the selected emphasis and display-only edge taper. The existing raw IR grid, validity mask, forecast values, models, replay, NRT, and 2D map remain untouched.

The geometry spans 12 world units horizontally. Its maximum display relief amplitudes are 0.14, 0.29, and 0.48 world units for SUBTLE, STANDARD, and ENHANCED respectively. No conversion to kilometers or other physical altitude is made.

## SMOOTHING

The geometry uses a display-only, separable Gaussian smoothing pass on the existing relative index: σ = 2 source-grid pixels, radius = ceil(3σ) = 6 pixels, with normalized weights. At array edges the kernel is truncated and re-normalized. Invalid/missing source cells are omitted from the weighted average and remain invalid; the source grids are not filled or changed. Hover inspection reads the unsmoothed BT and relative index.

## VERTICAL EMPHASIS

The default is STANDARD (0.29 world units maximum). SUBTLE (0.14) and ENHANCED (0.48) are labeled as visual emphasis choices, not altitude levels. Relief remains subordinate to the 12-unit horizontal footprint.

## BOUNDARY TREATMENT

Triangles are emitted only when their vertices are valid in both the index and raw-BT grids. A valid-data distance field drives a smoothstep taper over 36 source pixels; a second smooth radial display falloff suppresses the rectangular frame. These opacity/relief adjustments affect presentation only. No source coverage is synthesized, and the central observation is not cropped.

## SCIENTIFIC STYLE

Uses the shared measured geometry and a scene-scaled brightness-temperature palette: colder valid IR is brighter cyan-white and warmer IR is darker/subdued. The UI gives the actual valid-scene minimum and maximum in Kelvin and the scene mean. The ramp endpoints are explicitly scene-scaled, not fixed meteorological thresholds.

## IMMERSIVE STYLE

Uses the same IR values, smoothing, geometry, center, and temperature palette. A restrained translucent main surface and two low-opacity shells offset by 0.035 and 0.070 world units create a layered presentation. The shells are copies of the same measured field, not retrieved atmospheric volume or generated cloud texture. Materials use roughness 0.92, zero metalness, and no added bloom.

## DISPLAY MOTION

An optional DISPLAY MOTION switch gently oscillates the existing immersive shell layers vertically (maximum ±0.035 world units) and changes their opacity and the main surface opacity at a slow, low-amplitude rate. It does not translate or rotate the storm, alter source pixels, or add bands/texture. In scientific style the same switch only produces a slight surface-opacity pulse. The control is off by default when the operating system requests reduced motion. This is presentation animation, not observed cloud motion or a time-evolving forecast.

## CAMERA

PERSPECTIVE is the default, with camera position (0, 10.5, 14), approximately 37° above the horizontal plane. TOP and LOW presets are available. Orbit, zoom, and pan remain enabled. The North arrow and latitude/longitude reference grid provide orientation.

## CENTER MARKER

The ring uses the existing replay `current_state` latitude/longitude, projected onto the displayed surface when it is within the observation bounds. The panel says STORM CENTER and shows coordinates. It does not infer or label an eye.

## HOVER INSPECTION

Hover reports grid latitude/longitude, raw unsmoothed IRWIN brightness temperature in K, the original stored relative structure index, and observation timestamp. It does not report altitude. This readout is sourced from the existing raw grid and index, not the smoothed display geometry.

## 2D → 3D CONTINUITY

The 3D view receives the same selected storm, structure frame, timestamp, and replay center already selected in historical replay. The panel shows the NOAA HURSAT-B1 v06 source and IRWIN channel. The existing 2D map/replay flow is unchanged; entering structure mode presents that observation as relative 3D relief.

## PERFORMANCE

The mesh uses the existing 229×229 class source grid, indexed triangles, and a two-pass linear-time-per-pixel Gaussian filter. Invalid triangles are omitted. Geometry is memoized per selected structure and display options; materials and geometries are disposed when replaced. No higher-resolution dataset or backend processing was added.

Verification: `npm run build` passed and `npm test -- --run` passed (3 test files, 17 tests). Vite reports existing large MapLibre/Three.js chunks over 500 kB; build completed successfully.

## HUDHUD VISUAL QA

Scene: HUDHUD, 11 Oct 2014, 06:00 UTC, NOAA HURSAT-B1 v06 IRWIN. Display stats shown by the app: 185.1 K cold end, 313.6 K warm end, 256.1 K scene mean. Standard immersive perspective and TOP scientific were inspected at 1440×900. The result reads as a broad, shallow measured cloud-field pattern rather than a mountain range; the actual IR organization is visible in top view. The source footprint is softened, though the finite HURSAT coverage and gridded source remain perceptible. No before screenshot was present in the current project evidence folder, so this is a code-and-scene comparison against the prior terrain-like behavior described in the brief rather than a pixel-diff comparison.

## SECOND-STORM VISUAL QA

SIDR, 14 Nov 2007, 00:00 UTC, NOAA HURSAT-B1 v06 IRWIN was opened through historical replay and viewed in the default standard immersive perspective. The center, timestamp, source, camera defaults, and broad low-relief form rendered for this independent storm scene. Its cloud field differs from HUDHUD, and no HUDHUD-specific geometry or spiral was added. This confirms the display path generalizes, but it does not establish meteorological forecast skill.

## SCIENTIFIC LIMITATIONS

This is a satellite-derived relative IR structure visualization, not a reconstruction of the cyclone's physical three-dimensional atmosphere. Brightness temperature does not provide physical cloud-top altitude here. The displayed relief is unitless and relative; layered shells are a rendering device derived from the same field. A center marker does not establish an eye, eyewall, convection category, rainfall rate, or wind structure. The finite HURSAT footprint and source-grid resolution constrain detail; edge fading cannot extend geographic coverage. Immersive styling must not be interpreted as a volumetric atmospheric retrieval.

## SCREENSHOTS

- HUDHUD default perspective, standard immersive: [hudhud-perspective-1440x900.png](screenshots/hudhud-perspective-1440x900.png)
- HUDHUD top view, standard scientific: [hudhud-top-scientific-1440x900.png](screenshots/hudhud-top-scientific-1440x900.png)
- SIDR default perspective, standard immersive: [sidr-perspective-1440x900.png](screenshots/sidr-perspective-1440x900.png)
