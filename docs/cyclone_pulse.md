# Phase 9 — North Indian Ocean Cyclone Pulse

Cyclone Pulse is a compact summary of the existing validated IMD/RSMC New Delhi near-real-time system feed. It appears on the NRT Earth Explorer landing view and can be opened from the NRT workspace with the **Pulse** control. Both surfaces use the same pure TypeScript view model (`buildCyclonePulse`); it performs no network requests and introduces no polling timer.

## Evidence and count rules

- The source of truth is the existing `/api/nrt/systems` response and its current provider/cache state.
- An active system must have `source_status === VALIDATED`, finite coordinates, and provider freshness of `CURRENT` or `AGING`. The source's `AGING` label is retained; cached data alone does not make a fix current.
- A validated `STALE` fix is shown separately as **“STALE — Last-known official observation”** and is never included in the active count.
- `AVAILABLE` with no qualifying active fixes produces **“No validated active systems reported by the monitored official source.”**
- `PROVIDER_UNAVAILABLE` and `ACCOUNT_REQUIRED` produce **“Official NRT source temporarily unavailable”**, not a zero count. Previously successful retrieval and observation timestamps are retained in the summary when the browser cannot reach the endpoint.
- Satellite candidates, historical records, GFS output, and official forecast points are excluded from the count. Forecast points remain in their existing separate forecast display.

## Timestamps and selection

Observed time is taken from each provider fix. Successful retrieval time (`source_retrieved_at`) and application check time (`generated_at`) stay separate. The existing NRT refresh cadence remains 15 minutes. Clicking a system card selects that ID through the existing NRT selection callback, which reuses the existing map marker, system inspector, share/explain/advisory/similarity eligibility, and detail paths; Pulse creates no duplicate map markers or action implementations.

## Scope limits

This is a source-status and validated-fix summary, not a cyclone detection algorithm, severity score, new forecast, global cyclone statistic, or safety alert. INSAT candidate detections, historical replay storms, and model guidance do not contribute to Pulse state. Official provider data remain authoritative for their own reported position and classification.
