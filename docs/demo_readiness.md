# Phase 6A demo readiness and network checklist

## Offline matrix

| Feature | Works offline? | Conditions / fallback |
|---|---|---|
| Local frontend shell | Yes after dependencies are installed and server is running. | `npm run dev` serves the local Vite bundle. |
| Earth Explorer | Yes after page load. | Earth texture is bundled locally. It shows geographic context only; markers still need local API responses. |
| Historical storm list, timeline, forecast, analogues, HURSAT and structure | Yes if the local API and project data are available. | Python environment, model artifacts and dataset files are local. Start API before frontend. |
| Detailed MapLibre basemap | No. | OpenFreeMap style and OpenStreetMap tiles use network. If they fail, return to the local globe for geography; do not present a blank map as a data failure or invent tiles. |
| NASA GIBS / OISST / GFS refresh | No. | NRT calls require provider network. Backend caches can serve the last successful product where implemented. Source time, retrieval time, and cache/stale status remain visible. |
| Operational CycloraAI NRT forecast | Withheld. | The historical model is not used for live inference. The AI Forecast & Verification view can issue global track and IMD 3-minute wind research forecasts only when fresh official fixes pass strict input gates; otherwise it shows the concrete block reason. Retrospective wind skill is lead-dependent and live skill is unestablished. It is not official guidance. |
| NRT satellite / relative 3D IR | Available when a calibrated INSAT-3DS TIR1 frame is available. | The frame contains numerical brightness temperatures and native geolocation. The 3D relief is a relative display index, not retrieved cloud-top height. NASA GIBS remains rendered visual context and is not a numerical IR source. |
| Prospective shadow verification | Implemented; currently no eligible cases. | Needs fresh, linked official IMD/RSMC fixes at the required cadence and later observations. Empty metrics are real; no test data is fabricated. |

No offline map tiles are bundled or redistributed. The Earth texture is bundled with the frontend, with source documented in `docs/demo_architecture.md`. Attribution is retained for MapLibre/OpenStreetMap when the basemap loads.

## Pre-demo start

1. Start the API from the project root: `.venv/bin/python -m uvicorn cycloneai.api.app:app --host 127.0.0.1 --port 8000`.
2. Start the frontend in another terminal: `cd frontend && npm run dev -- --host 127.0.0.1`.
3. Open the printed Vite URL. Vite may use 5174/5175 if 5173 is already occupied.
4. Confirm API Connected, select HUDHUD, confirm HURSAT loads, and test +6/+12/+24, structure, analogues and the explicit reveal.
5. Reset the demo and confirm Historical Replay and Earth Explorer are selected.
6. If network is unreliable, verify MapLibre style tiles beforehand. The local globe and historical data stay local, but a first-time frontend font fetch may also need internet; browser font fallback is acceptable.
7. Only open NRT when network is available. Review each product's time and cache status before describing it as latest. Show the provider stale/available state and official fix age; if the official-track gate fails, AI Forecast & Verification must remain empty and explain why. Keep official RSMC forecasts separate from CycloraAI research output.
8. For AI Forecast & Verification, confirm the frozen track/intensity model version, artifact checksum, baseline and input gates are visible. Confirm wind inputs use New Delhi 3-minute conventions only, and that empty prospective cases/metrics are shown honestly when no eligible current sequence or verification exists.

## Performance checks

No persistent benchmark telemetry is collected. During QA, check first load and mode switching, ensure the globe responds smoothly to drag/fly-to, verify satellite switching and timeline changes do not freeze controls, and confirm 3D loads only when requested. The 3D module and map package remain lazy-loaded. In this Phase 6A run, the first cold HUDHUD replay request took 38.3 seconds while saved historical/training matrices initialized. Open HUDHUD once before presenting; subsequent calls reuse the in-process service cache. These checks are interactive observations, not a quantified performance guarantee.
