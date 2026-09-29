# NRT AI forecast contract

## What is implemented

The backend has a versioned, checksum-checked, position-only Ridge candidate in `models/shadow/cyclora-position-ridge-v1-research.json`. It is called by `cycloneai/shadow_lab.py` only through the official-feed processing path. Model ID/version are `cyclora-position-ridge-track-only` / `cyclora-position-ridge-v1-research`; readiness is `SHADOW_VALIDATION`.

The serving inputs are four validated official IMD/RSMC position fixes at approximately −18/−12/−6/0 hours. The current system must be fresh and current; the latest fix must be no older than 30 minutes at issue; timestamps must be causal; and linked fixes must meet the cadence tolerance. Satellite imagery, SST, GFS, official forecast points, wind and pressure are not inputs. The model emits position only at +6/+12/+24 hours.

Issuance attempts and forecasts are persisted in append-only SQLite at `data/nrt_cache/shadow_validation.sqlite3`. Read APIs are `/api/shadow/status`, `/api/shadow/models`, `/api/shadow/eligible`, `/api/shadow/forecasts` and `/api/shadow/metrics`. The frontend displays the forecast only when there is an issued backend record matching the selected system and current source-fix timestamp. Browser-side forecast generation is not part of the contract.

The local cache inspected on 2026-09-29 contains **0 forecasts, 0 forecast horizons and 0 verifications**. Thus, although the backend inference and frontend rendering path exist, this checkout currently has no persisted NRT AI line to display and no prospective NRT skill score. This is a local cache snapshot, not a claim about other deployments.

## Honest states

- **READY / SHADOW TRACK:** a persisted eligible research forecast exists for the selected fix. This is not operational approval.
- **INSUFFICIENT_DATA:** fewer than four correctly spaced official fixes.
- **STALE:** official feed or current position fails freshness/status gate.
- **MODEL_UNAVAILABLE / ERROR:** artifact, service, or request cannot be used; show the service reason where available.
- **NOT_VALIDATED:** operational AI forecast status. Keep this distinct from whether research inference code is ready to run.

Do not issue outputs for stale or incomplete inputs. A missing forecast is the correct state when the gate fails.

## Supported horizons and fields

| Field | NRT shadow support |
|---|---|
| Center position | +6h, +12h, +24h |
| +48h / +72h | Not implemented / not validated |
| Wind or intensity | Not supported |
| Probability / calibrated uncertainty | Not supported |
| Operational warning | Never; IMD/RSMC remains the official source |

Official current fix, observed history, official RSMC forecast, and CycloraAI experimental track must have distinct labels/styles. The research path starts at the exact source fix used for initialization. The UI must show model version, initialization/source time, input-gate/data quality and experimental disclaimer when an issued forecast exists.

## Verification loop

For each frozen issued forecast, the service records source snapshots, checksums, model/schema version, issue time, horizons and contemporaneous persistence/constant-velocity baseline positions. Later matching validated official fixes are compared within the configured time tolerance; great-circle Haversine error is saved per horizon. With no prospective observations, metrics stay empty and no performance conclusion is shown. Model versions remain separate and records are append-only.

## Not yet established

There is no evidenced production NRT model, live intensity forecast, calibrated uncertainty cone, +48/+72 prediction, verified cyclone pattern classifier, or independent prospective skill result. Current data compatibility does not support reusing HURSAT/NCEP neural weights on INSAT/GFS NRT inputs. Any such feature needs a source-compatible dataset, independently grouped evaluation, versioned artifact and prospective verification before display as validated.
