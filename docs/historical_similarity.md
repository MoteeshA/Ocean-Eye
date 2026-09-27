# Historical Observation Similarity

## Purpose and safety boundary

This is an exploratory retrieval feature. It compares one recent, validated IMD/RSMC observation to individual archived IBTrACS v04r01 observation points. It does not estimate the current cyclone's future path, intensity, landfall, or impacts. Results are not forecasts and must not be used for safety decisions.

The endpoint accepts a provider system ID, then independently obtains the official provider response and constructs the live input from that response. It never accepts user-supplied coordinates as a validated live cyclone. The search runs only when that ID is still present in a validated, non-stale official NIO observation (up to the existing 12-hour official-feed freshness limit). Stale observations, experimental satellite candidates, missing active systems, and provider failures return an unavailable state with no analogs.

## Evidence and matching rules

- Candidate data: only `track_points` in the independent NOAA/NCEI IBTrACS v04r01 catalog; research/evaluation cases are not a privileged candidate pool.
- Basin: current Bay of Bengal, Arabian Sea, or North Indian Ocean systems map to the catalog's `NI` basin. Both the archived storm's primary basin and the individual archived observation must be `NI`.
- Unit of matching: one archived observation point. At most one best point is retained per historical storm.
- Position: great-circle haversine distance with mean Earth radius 6,371.0088 km and shortest-arc longitude wrapping.
- Season: cyclic day-of-year distance; Dec 31 and Jan 1 are adjacent. Leap day maps to Feb 28 to keep a 365-day calendar.
- Eligibility (methodology v1): position distance at most 350 km and cyclic seasonal difference at most 21 days. The result list is capped at five storms.
- Ordering: deterministic lexicographic order by position distance, seasonal difference, archived timestamp, then storm ID. No opaque composite score or probability is presented.
- Wind: used only when the current provider and matched IBTrACS point both identify 3-minute sustained winds. IMD km/h ranges are converted with 1 km/h = 0.539956803 kt; the reported range is compared with the archived value as a range. Other averaging periods remain unavailable for matching. Wind does not control eligibility or result ordering.
- Heading: optional. It is derived from the latest and immediately preceding validated official fixes, and from the matched archived point and a preceding valid archived observation. Future historical points and official forecast points are never read for heading or matching.
- Pressure and missing values: pressure is displayed only when available and is not a v1 match feature. Missing wind, pressure, or heading remain null and never become zero.

## Threshold selection analysis

An offline deterministic analysis used 100 systematic representative reference observations (the middle valid observation from sampled storms) drawn from the 421 IBTrACS storms whose primary and point basin are both NI. The analysis compared each reference to other storms' historical points using wrapped haversine distance and cyclic season difference, excluding the reference storm itself.

| Maximum distance | Seasonal window | Median eligible archived points | Median unique eligible storms | References with at least one match |
|---:|---:|---:|---:|---:|
| 250 km | 14 days | 88 | 12 | 98/100 |
| 350 km | 21 days | 245 | 22 | 100/100 |
| 500 km | 30 days | 582 | 43 | 100/100 |
| 500 km | 45 days | 825 | 60 | 100/100 |
| 750 km | 45 days | 1,470 | 82 | 100/100 |

Methodology v1 uses 350 km / 21 days as the narrower tested pair that still found an eligible historical observation for all 100 reference cases. These coverage counts describe this archive sample only; they are not a performance guarantee for live observations. The top-five cap limits the returned evidence, not the eligibility threshold.

In the searchable primary-NI pool, 14,460 observation points were present in the sampled database snapshot. Of those, 6,615 had non-null wind and explicit `3-minute` averaging metadata. Wind is therefore supplementary and cannot be required for a match.

## Backend and provenance

`GET /api/catalog/similarity/current?system_id=...` loads trusted IMD/RSMC state server-side, then queries the SQLite catalog using basin and broad geographic bounds before calculating exact metrics. The API returns only the top five, with current observation source/time/position, archived source/time/position, match evidence, methodology version, query duration, and the required non-forecast disclaimer. Its input is not a model forecast and does not invoke the AI explanation service.

The user can open the selected result through the existing Time Machine URL form `?catalog=<SID>&fix=<index>`. The result map keeps the current official fix separate from the historical path and matched point. No line joins the current system to a historical cyclone.

## Limitations

- A close position and seasonal date are descriptive resemblance only; the interface does not say that a current cyclone will repeat a historical evolution.
- IBTrACS and IMD wind conventions can differ. Wind enters only when both sources explicitly specify 3-minute averaging; even then the displayed comparison retains a range and is not a universal intensity ranking.
- Observation spacing, agency practices, and missing data vary across historical records.
- Results are same-basin only and do not provide an impact, warning, hazard, or risk estimate.
- The map background is geographic context; the textual evidence is authoritative for the comparison.
