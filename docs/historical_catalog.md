# Multi-basin historical catalog

## Scope and separation

This is an **archived observed-track browser** built from NOAA/NCEI IBTrACS. It is separate from the 15-storm North Indian Ocean CycloraAI research dataset and from the IMD/MOSDAC near-real-time provider pipeline. A catalog storm receives no CycloraAI research forecast. Recent rows in this archive do not establish current cyclone activity.

## Source audit (accessed 27 September 2026)

- Provider: NOAA National Centers for Environmental Information (NCEI).
- Dataset: International Best Track Archive for Climate Stewardship (IBTrACS), version **v04r01**, DOI [10.25921/82ty-9e16](https://doi.org/10.25921/82ty-9e16).
- Download: official [`since1980` CSV](https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.since1980.list.v04r01.csv). Source SHA-256 for this build: `22a86fb7fa91f6f6bb33a0f55f2fab40b5fe8ebfc7c99e57fb360e751f5519e2`.
- Source time: the NCEI directory listed the file modified on 24 September 2026. The source is revised periodically; this catalog is a fixed historical snapshot, not a live feed.
- Coverage in the ingested main tracks: seasons **1980–2025**; North Atlantic, Eastern/Central Pacific, Western Pacific, North Indian, South Indian, South Pacific, and South Atlantic. The source has primary basin codes `NA`, `EP`, `WP`, `NI`, `SI`, `SP`, `SA`. Australian areas are represented as subbasins within southern basins, not as a separate primary basin.
- Access/terms: NCEI states [full and open data access](https://www.ncei.noaa.gov/products/international-best-track-archive), based on its contributor agreements and WMO Resolution 40. Its registration form is voluntary. We distribute a compressed normalized catalog with attribution, not the full raw CSV. Review contributor terms before any commercial redistribution beyond this research/education project.
- Citation: Gahtan et al. (2024), *IBTrACS Project, Version 4r01*, NOAA/NCEI, DOI above, accessed 27 September 2026; and Knapp et al. (2010), *BAMS* 91, 363–376, DOI [10.1175/2009BAMS2755.1](https://doi.org/10.1175/2009BAMS2755.1). NCEI requests both for written work with a bibliography.

Source details and caveats: [IBTrACS product page](https://www.ncei.noaa.gov/products/international-best-track-archive), [v04r01 column documentation](https://www.ncei.noaa.gov/sites/default/files/2025-09/IBTrACS_v04r01_column_documentation.pdf).

## Normalization policy

1. Only `TRACK_TYPE=main` records are ingested. Spurs and provisional variants are excluded. This avoids treating provisional reports or alternative spurs as stable archive tracks.
2. `SID` is the stable storm identifier. The first valid timestamp establishes the primary basin; the storm detail retains all basin codes traversed. Seasons and names come from the source. Unnamed entries remain unnamed.
3. Position uses source `LAT`/`LON`. Time uses `ISO_TIME` in UTC. No positions, times, wind, or pressure values are interpolated.
4. Displayed wind uses **only `WMO_WIND`** and pressure uses **only `WMO_PRES`**. We do not mix an agency-column maximum into a universal intensity. `WMO_AGENCY` is retained per point. The [NCEI column definitions](https://www.ncei.noaa.gov/sites/default/files/2025-09/IBTrACS_v04r01_column_documentation.pdf) say no adjustment is made across differing wind averaging periods; the catalog therefore carries the period when known (for example 1, 3, or 10 minutes) and does not portray peak wind as a globally comparable category.
5. `NATURE` is the IBTrACS combined storm-type code, not a regional cyclone category. It is displayed as source nature (`DS`, `TS`, `ET`, `SS`, `MX`); `NR` becomes unavailable. No Saffir-Simpson category is manufactured across basins.
6. Blank or sentinel meteorological values become `null`, never zero. Summary peak/minimum are computed only from available WMO values. A missing value is shown as *Not available*.
7. Some pre-1950 storm matching caveats documented by NCEI are outside this since-1980 subset. Recent main tracks may still be revised by NCEI; snapshots should be rebuilt and reviewed when the source updates.

## Rebuild and storage

The repository contains `data/catalog/ibtracs_v04r01.sqlite.gz`, a compressed normalized read-only SQLite snapshot. On first API use it is integrity-checked and extracted to an ignored local SQLite file. The raw 144 MB CSV is ignored by Git.

```bash
mkdir -p data/raw/catalog
curl -fL --retry 3 -o data/raw/catalog/ibtracs.since1980.list.v04r01.csv \
  https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.since1980.list.v04r01.csv
shasum -a 256 data/raw/catalog/ibtracs.since1980.list.v04r01.csv
python3 scripts/catalog/build_ibtracs_catalog.py
gzip -n -9 -c data/catalog/ibtracs_v04r01.sqlite > data/catalog/ibtracs_v04r01.sqlite.gz
```

Inspect the ingest report and source hash before committing a refreshed archive. The parser checks required columns, counts malformed/excluded rows, and never touches research-model files. A schema change fails ingestion instead of silently reinterpreting measurements.

Current snapshot: **4,786 storms**, **300,227 observed points**, **1,100 unnamed storms**. Counts by primary basin: WP 1,392; EP 939; SI 793; NA 741; SP 497; NI 421; SA 3. WMO wind is unavailable at 182,227 points; WMO pressure at 173,497 points. These gaps are a property of the source and normalization rule.

## API

- `GET /api/catalog/meta` — scope and basin counts.
- `GET /api/catalog/storms?q=FANI&season=2019&basin=NI&page=1&page_size=25` — paginated summaries only.
- `GET /api/catalog/storms/{SID}` — one storm's full observed track and point-level provenance.

These routes are isolated from the existing `/api/storms`, `/api/replay`, and `/api/nrt` routes.

## Phase 2 geographic acceptance

The catalog MapLibre view wraps source 0–360° longitude for display and splits a line at the ±180° boundary, then fits the camera around the short local longitude span with adjacent world copies. A real `PENI` 1980 South Pacific track (`1980001S13173`) crosses from 179.9° to 180.7° in the source. Browser inspection confirmed its path stays near Fiji and does not draw a world-spanning segment. Phase 3 adds a separate Three.js catalog globe for one selected storm; its short-arc sphere geometry is tested independently from the research globe.

Browser spot checks on 27 September 2026 included FANI (North Indian), ALLEN (North Atlantic), CARMEN (Western Pacific), and PENI (South Pacific and dateline). PENI's early observation displayed “Wind Not available · Pressure Not available”; CARMEN's final observation also has both unavailable. These represent missing source measurements, not zero values.

## Phase 3 historical observation Time Machine

Selecting a catalog storm opens replay at its first recorded IBTrACS fix. Play, pause, restart, previous, next, speed, and timeline seek use a single observation index. The timestamp and all inspector values always come from that selected source row. The playback interval is a presentation cadence; the actual recorded UTC timestamp is shown at every step, and gaps between source observations may vary. Seeking pauses playback. Changing storms resets the state and cleans the prior timer. The URL `?catalog=<SID>&fix=<zero-based observation index>` restores a selected storm and fix on reload using replacement history entries.

The default 2D MapLibre and optional 3D Three.js views reveal the observed track progressively. A separate *Show full archived track* toggle exposes the remaining archived path. Visual marker motion between consecutive fixes uses shortest-longitude interpolation across the dateline. The Three.js line is subdivided along the short spherical arc, with a camera focus on the selected storm. The globe can still be rotated and zoomed manually. Reduced-motion settings skip smooth marker movement while retaining all observed fixes and controls. The 2D map and 3D globe render only the selected track, not the full archive.

**CycloraAI Historical Observation Replay reconstructs the archived sequence of IBTrACS observations. Smooth movement between recorded positions is a visualization technique and does not represent additional meteorological observations or a forecast.** Wind and pressure are never interpolated; absent values remain *Not available*. This catalog experience contains no CycloraAI research forecast or NRT state. The 15-storm research replay and its evaluation remain separate.

## Historical cyclone comparison

The catalog comparison view selects at most three storms from the same NOAA/NCEI IBTrACS v04r01 archive. Search uses the paginated summary endpoint; full track observations are requested only after a storm is selected. Comparison links use `?compare=<SID1>,<SID2>[,<SID3>]` and restore selected records from the catalog API.

For each storm, deterministic metrics describe the available archived rows: first/last valid archived timestamps, elapsed duration between those endpoints, count of source observation rows, summed haversine distance between consecutive valid positions (mean Earth radius 6,371.0088 km, shortest longitude arc across the dateline), maximum available WMO wind, and minimum available WMO pressure. Missing measurements remain unavailable. The displayed wind values retain their original WMO/source values without cross-basin averaging-period conversion. There is no ranking, winner, severity/impact inference, forecast, or AI-generated comparison. Observed archive duration is not claimed to equal a storm's full physical lifetime.

Map lines use distinct labels, color, and solid/dashed/dotted patterns. Dateline-crossing segments are split for rendering, while distance uses wrapped longitude differences. The comparison view carries basin/source metadata and an explicit caveat that cross-basin wind semantics may differ. Methodology version is shown in the table and explained in the in-app methodology panel.
