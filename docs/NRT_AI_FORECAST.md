# NRT AI forecast contract

## What is implemented

The backend has two distinct position-only research candidates. The original frozen Ridge is `cyclora-position-ridge-track-only` / `cyclora-position-ridge-v1-research`; it is only called by the shadow-validation pipeline. The separate global IBTrACS model is `cyclora-global-track-ml` / `ibtracs-global-track-v1`; when its official-input gate passes, it produces +6/+12/+24 AI points and a constant-velocity comparison. Both are `SHADOW_VALIDATION`, not operational guidance.

The frozen Ridge candidate uses four validated official IMD/RSMC positions at approximately −18/−12/−6/0 hours and predicts position only; it does not use satellite imagery, SST, GFS, official forecast points, wind or pressure. The global IBTrACS track model also requires four validated official fixes at that cadence and can use reported wind/pressure when available; it does not use satellite, SST, GFS or official forecast points. For both models the current system must be fresh, the latest fix no older than 30 minutes at issue, timestamps causal, and fix cadence within tolerance. Both emit track positions only at +6/+12/+24 hours.

The Ridge and global-model issuance records use append-only SQLite at `data/nrt_cache/shadow_validation.sqlite3`, with input hashes/provenance, frozen issue values, named baseline positions and later matched-fix verification. Read APIs are `/api/shadow/status`, `/api/shadow/models`, `/api/shadow/eligible`, `/api/shadow/forecasts` and `/api/shadow/metrics`. The NRT systems route returns the current global-model path only for a persisted, eligible issuance matching the selected system and source-fix time. Browser-side forecast generation is not part of the contract.

On the 2026-09-29 17:26 UTC smoke check, the official feed had one current fix. That is below the four-fix model input gate, so no global track issuance was eligible. A model can be inferred by the standalone research endpoint with user-supplied fixes, but live eligibility remains data-dependent. The local cache may contain other previously issued records; check `/api/shadow/status` for current counts rather than assuming a fixed snapshot.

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
| Center position | Ridge and global IBTrACS candidates: +6h, +12h, +24h |
| +48h / +72h | Not implemented / not validated |
| Wind or intensity | Not supported |
| Probability / calibrated uncertainty | Not supported |
| Operational warning | Never; IMD/RSMC remains the official source |

Official current fix, observed history, official RSMC forecast, and CycloraAI experimental track must have distinct labels/styles. The research path starts at the exact source fix used for initialization. The UI must show model version, initialization/source time, input-gate/data quality and experimental disclaimer when an issued forecast exists.

## Verification loop

For each frozen issued forecast, the service records source snapshots, checksums, model/schema version, issue time, horizons and contemporaneous persistence/constant-velocity baseline positions. Later matching validated official fixes are compared within the configured time tolerance; great-circle Haversine error is saved per horizon. With no prospective observations, metrics stay empty and no performance conclusion is shown. Model versions remain separate and records are append-only.

## Not yet established

There is no evidenced production NRT model, a live-calibrated intensity forecast, calibrated probability cone, +48/+72 prediction, verified cyclone pattern classifier, or statistically useful prospective skill result. The separate historical +6/+12/+24 intensity estimate has validation on only three storms; it is displayed only when its strict input requirements pass and must retain that limitation. Current data compatibility does not support reusing HURSAT/NCEP neural weights on INSAT/GFS NRT inputs. Any additional feature needs a source-compatible dataset, independently grouped evaluation, versioned artifact and prospective verification before display as validated.
