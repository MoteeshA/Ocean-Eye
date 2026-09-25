# CycloneAI presenter scripts

Use **HUDHUD** for Historical Replay. It is a confirmation-validation storm, so frame it as a research demonstration, not independent final-test evidence. The user interface starts on Earth Explorer and the replay forecast uses the existing motion-based track and ridge intensity methods.

## A. 90-second version

| Time | Presenter clicks | Say | Safe claim | Do not say |
|---|---|---|---|---|
| 0:00–0:12 | On Earth Explorer, click **HUDHUD · 2014** or **EXPLORE ARCHIVE** and select HUDHUD. | “CycloneAI brings historical North Indian Ocean cyclone data into one replay.” | The archive contains 15 cyclones from 2007–2015. | “Live storm tracking.” |
| 0:12–0:30 | Show the satellite overlay and observed track. | “This is a real, dated NOAA HURSAT observation aligned to the historical track.” | HURSAT image and track times are shown in replay context. | “This is a current satellite image.” |
| 0:30–0:52 | Point to +6/+12/+24 rows and historical error range. | “Track uses constant-velocity motion; wind uses ridge. The shaded range summarizes training grouped out-of-fold errors.” | Methods and historical errors are documented; ranges are descriptive. | “Confidence interval” or “guaranteed accuracy.” |
| 0:52–1:12 | Click **3D STRUCTURE**, rotate, then return to map. | “This is satellite-derived relative IR structure, not physical height.” | Relative IR visualization from HURSAT. | “Cloud height.” |
| 1:12–1:30 | Click **REVEAL ACTUAL PATH**, then **RESET DEMO**. | “Truth is fetched only when revealed. Experiments are reported separately; simpler methods held up better overall.” | Explicit forecast-vs-actual comparison for this historical anchor. | “Operational forecast.” |

## B. 3-minute version (default)

| Time | Presenter clicks | Say | Safe claim | Do not say |
|---|---|---|---|---|
| 0:00–0:20 | Start at Earth Explorer; select HUDHUD. Let fly-to finish. | “This system focuses on historical North Indian Ocean cyclones. The globe is geographic context; the selected event is historical.” | HUDHUD is available as a confirmation replay. | “This globe shows live cyclone positions.” |
| 0:20–0:45 | Point to date, channel, HURSAT source and observed path. | “We aligned IBTrACS best track with NOAA HURSAT imagery and environmental context while preserving source times and grids.” | 848 aligned observations; 758 complete four-frame sequences across 15 storms. | “All sources are simultaneous or equally resolved.” |
| 0:45–1:15 | Explain current state and +6/+12/+24 forecast. | “Track continues observed motion; intensity uses the training-fitted ridge model. We chose these simple references because neural variants did not reliably outperform them.” | The methods are backed by these experiments. | “The most advanced AI model won.” |
| 1:15–1:35 | Point at uncertainty text. | “These historical error ranges summarize training-storm out-of-fold errors. They are not calibrated confidence guarantees.” | Descriptive OOF historical error ranges. | “80% confidence.” |
| 1:35–1:55 | Move the observed timeline one step; toggle IR/WV if useful. | “The timeline selects indexed historical observations. Satellite imagery remains distinct from the forecast line.” | Replay is indexed to observed anchors. | “Playback is a live feed.” |
| 1:55–2:15 | Expand **SIMILAR HISTORICAL CASES**. | “These are nearest historical analogues from training storms, with their observed subsequent evolution; they are context, not causal proof.” | Descriptive analogues. | “These analogues determine the forecast.” |
| 2:15–2:35 | Open **3D STRUCTURE**, rotate briefly, return to map. | “The surface encodes relative infrared structure. Its vertical axis is not cloud altitude.” | Satellite-derived relative IR structure. | “3D cloud heights.” |
| 2:35–2:50 | Click **REVEAL ACTUAL PATH**, compare leads. | “Actual future data load only after this request; now we can compare this forecast with what followed.” | Anchor-specific observed outcomes. | “This comparison is a broad skill estimate.” |
| 2:50–3:00 | Open **EVIDENCE**; point to method summary and proxy research. | “The whole-storm studies favored constant velocity for track and ridge for intensity. Eye-proxy results were mixed across storms and remain research-only.” | Phase 5B evaluated an ARCHER-derived proxy. | “68.3% accurate cyclone eye detection.” |

## C. 5-minute version

Follow the 3-minute script, then add:

| Time | Presenter clicks | Say | Safe claim | Do not say |
|---|---|---|---|---|
| 3:00–3:35 | Open **DATA**. | “The dataset covers Bay of Bengal and Arabian Sea storms from 2007–2015. Splits keep whole cyclones together, preventing frames from one storm leaking across train and validation.” | 15 storms; 848 aligned observations; 758 complete sequences; whole-storm partitioning. | “Thousands of independent storms.” |
| 3:35–4:10 | In **EVIDENCE**, show baseline, neural, residual sections. | “Neural models did not reliably beat baselines. Residual gains were small and inconsistent by storm. We kept the method supported by the results.” | Negative and mixed results are disclosed. | “The neural model improved the forecast.” |
| 4:10–4:35 | Point to Pattern Classification Research. | “The model reproduces a training-only ARCHER-derived proxy; it does not have independent physical-eye labels. One confirmation across three storms does not establish storm-general stability.” | Dev 170 scenes; development pooled balanced accuracy .668; confirmation balanced accuracy .683. | “68.3% eye-detection accuracy.” |
| 4:35–4:55 | Switch to **NEAR-REAL-TIME**; show provider times/status. If a current official fix is present, select it and switch between **STORM-CENTERED** and **REGIONAL CONTEXT**. | “This separate mode reads current public provider data. When the approved MOSDAC source is available, INSAT-3DS TIR1 provides calibrated brightness temperature; NASA VIIRS is the visual fallback. OISST is a daily analysis; GFS is model guidance. Official RSMC guidance remains separate from CycloneAI.” | MOSDAC product-LUT 2D IR monitoring, GIBS visual-only fallback, OISST grid, GFS guidance. | “Live CycloneAI forecast” or “INSAT cloud-top height.” |
| 4:55–5:00 | Click **HISTORICAL REPLAY**, then **RESET DEMO**. | “Historical Replay is the evaluated research experience; NRT is an experimental observation integration.” | Mode separation is explicit. | “Operational readiness.” |

## Network and recovery

The historical data and Earth texture are local, but Historical Replay also needs the local API. MapLibre uses a remote OpenFreeMap style and external tiles. If network tiles are unavailable, use the local Earth Explorer for geographic orientation and explain the dependency; do not imply the map is offline-capable. NASA GIBS, OISST, GFS, and current IMD/RSMC bulletins require internet for refresh; provider caches preserve successful products within their documented age limits. See [demo readiness](demo_readiness.md) and the [NRT live pipeline report](nrt_live_pipeline.md).
