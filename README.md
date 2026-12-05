# Ocean-Eye

**A research system for historical tropical-cyclone replay, multi-source satellite analysis, and carefully evaluated forecast experiments in the North Indian Ocean.**

Ocean-Eye combines a reproducible historical dataset pipeline, baseline and neural forecasting studies, interactive Earth/map views, and a separate experimental near-real-time (NRT) observation monitor. It uses machine learning in research experiments, but the selected historical forecast display is built around transparent physical/statistical baselines. The project does **not** provide operational forecasts, warnings, or validated live AI predictions.

> **Data-time boundary:** Screenshots on this page are illustrative application captures made on 3 October 2026, not current weather conditions. The NRT capture shows a stale last-known position. Historical replay, provider observations, and research forecasts are separate domains. Read each panel's source and time labels before interpreting a value.

Watch the [Ocean-Eye demo intro](docs/presentation/Ocean-Eye-intro.mp4) before the walkthrough.

<p align="center">
  <img src="docs/presentation/screenshots/01-earth-explorer.png" alt="Ocean-Eye Earth Explorer with historical cyclone markers" width="90%">
</p>

<p align="center"><em>Earth Explorer: historical archive markers and paths are historical records. The globe and stylized cyclone clouds are visual context, not live satellite observations.</em></p>

<p align="center">
  <img src="docs/presentation/screenshots/04-near-real-time.png" alt="Ocean-Eye near-real-time monitor showing a satellite layer and a stale last-known fix" width="90%">
</p>

<p align="center"><em>NRT is a distinct observational view. Imagery, official bulletins, and model guidance keep their own source and freshness labels; NRT inputs are not passed into the historical forecasting models.</em></p>

<p align="center">
  <img src="docs/presentation/screenshots/07-historical-replay.png" alt="Ocean-Eye historical replay of a MEGH cyclone satellite scene" width="90%">
</p>

<p align="center"><em>Historical replay: a dated archive scene and track from a past cyclone, shown for retrospective analysis.</em></p>

## Live cyclone tracker (worldwide)

Open **Live cyclones** from the globe (or `http://127.0.0.1:5173/?live`) to see every active tropical cyclone on Earth, refreshed every 10 minutes:

- **Sources:** JTWC warnings (West Pacific, North Indian Ocean, Southern Hemisphere) and NOAA NHC advisories (Atlantic, East/Central Pacific). Position, intensity, movement, past track, 5-day official forecast and 34/50/64-kt wind radii are copied from the agency product, never altered.
- **Live satellite:** hourly geostationary infrared (Himawari-9, GOES-East, GOES-West) and the daily NOAA-20 true-colour mosaic from NASA GIBS.
- **Ocean-Eye AI track:** the global IBTrACS track ensemble runs on the storm's last four six-hourly agency fixes and is drawn next to the official forecast, with the distance between them at each lead. It is research output, not a forecast to act on.
- **Storm panel:** category, gusts, 24-hour intensity change with a rapid-intensification flag, lifetime and distance travelled, an intensity chart, the forecast table and links to the agency products.
- **Ask about this storm:** the local chat receives agency-derived facts (movement, trend, forecast) so answers stay accurate.

API: `GET /api/live/cyclones`, `GET /api/live/cyclones/{id}`, `GET /api/live/imagery`. If a source fails, its last good storms are kept and marked `STALE_CACHE`.

## What uses AI/ML?

Yes. Ocean-Eye contains trained GRU/CNN multimodal forecasting experiments, a residual-forecast experiment, and a small satellite-image eye-signal proxy classifier. The evaluations found that the neural forecast models did **not** consistently outperform simpler baselines. The classifier predicts a proxy derived from ARCHER metadata, not independently verified physical eye presence. These research models are not presented as live cyclone detection or operational prediction.

## Model results

Results below are from a small three-storm confirmation set (SIDR, HUDHUD, and MEGH). The former test partition was accessed accidentally in an earlier phase, so it is not a sealed independent test set. These numbers are exploratory and do not establish operational skill.

![Historical forecast validation metrics comparing baselines and neural model variants](docs/figures/readme-forecast-metrics.png)

The best transparent track baseline was constant velocity: mean position error **34.19 / 67.97 / 141.06 km** at +6 / +12 / +24 hours. Tabular ridge had the lowest wind MAE: **6.02 / 10.20 / 17.13 kt**. The full multimodal GRU averaged **42.42 / 84.95 / 163.07 km** and **6.65 / 10.35 / 17.83 kt** at those horizons. It did not beat the selected simple baselines consistently, so the neural model is not used as the authoritative forecast.

![Training and validation loss curves for the full multimodal GRU across three seeds](docs/figures/readme-training-curves.png)

Training setup: four input frames at t−18, t−12, t−6, and t; prediction leads +6, +12, and +24 hours; three seeds (17, 42, 73); AdamW (learning rate 0.001, weight decay 0.001), batch size 32, gradient clipping, up to 100 epochs, validation early stopping (patience 12). The full multimodal model has 30,093 trainable parameters. Normalization is fit on training storms only. See [the Phase 2 experiment report](docs/phase2_experiment.md) for architecture and ablations and [the evaluation protocol](docs/evaluation_protocol.md) for partition history.

### Separate eye-signal proxy experiment

![Frozen confirmation results by storm for the ARCHER-derived eye-signal proxy](docs/figures/readme-proxy-confirmation.png)

The frozen image-statistics logistic model reached balanced accuracy 0.683 over 67 confirmation frames from three storms. This is prediction of an **ARCHER-derived proxy label**, not independent physical-eye truth or an operational classifier. The storm-level spread is material; HUDHUD and MEGH results were notably weaker than SIDR. Full protocol, counts, and failure analysis: [Phase 5B report](docs/phase5b_eye_signal_classifier.md).

## Project capabilities

- **Historical replay:** browse SIDR (2007), HUDHUD (2014), and MEGH (2015), inspect observed tracks, replay available anchors, compare baseline guidance, and reveal actual future observations as a clearly separated retrospective view.
- **Historical archive comparison:** compare two or three IBTrACS storms with reproducible observed-track metrics, dateline-safe maps, source-preserved measurements, and shareable comparison URLs. The feature does not rank storm danger or generate forecasts; see [catalog methodology](docs/historical_catalog.md).
- **Historical similarity:** for an eligible validated current fix, find up to five nearby archived observations using a documented, versioned metric. Matches are research context—not analog forecasts, probabilities, or recommendations; see [similarity methodology](docs/historical_similarity.md).
- **Source-preserving dataset:** 15 North Indian Ocean cyclones, 848 aligned observations, and 758 complete four-frame sequence windows. Satellite and environmental products retain their native grids and source timestamps.
- **Satellite analysis:** NOAA HURSAT-B1 IR, water-vapour, and visible channels; NOAA OISST sea-surface temperature; NCEP/NCAR reanalysis environmental fields.
- **NRT observation monitor:** official IMD/RSMC bulletins and fixes, NASA GIBS rendered visual imagery, NOAA OISST, NOAA GFS model guidance, and a separate MOSDAC INSAT-3DS TIR1 brightness-temperature layer when configured and available.
- **Global track AI:** three whole-storm bootstrap models per lead predict +6 / +12 / +24 / +48 / +72 hour positions from four six-hourly fixes. Training ends in 2015, calibration uses 2016–2019, and evaluation uses 2020 onward. All five leads beat constant velocity on evaluation storm-mean error, but live skill is unestablished. See [current model evidence](docs/GAP_CLOSURE_2026-09-30.md).
- **North Indian Ocean Cyclone Pulse:** a compact view of validated fresh IMD/RSMC fixes, separately labeled stale last-known observations, source freshness, and retrieval times. It reuses the existing NRT feed and refresh interval; experimental satellite candidates, forecasts, historical records, and GFS are excluded from the active-system count. See [Cyclone Pulse scope](docs/cyclone_pulse.md).
- **Mission Control:** a read-only overview assembled from existing NRT, provider, archive, and explanation-service state. Its workspace links open the existing detailed views; it does not create another provider polling path. Forecast availability follows source freshness and model input requirements; the readiness panel reports installed artifacts and unmet requirements.
- **Command palette:** use **Cmd+K** on macOS or **Ctrl+K** elsewhere to navigate to workspaces and run selected-context actions. Explain, share, historical similarity, and official-advisory commands only appear when a compatible selection is available.
- **3D visualization:** historical and NRT relative-IR structures are display-derived. They are not physical cloud-top height retrievals. The globe's stylized CGI storms are illustrative and must not be confused with measured imagery.
- **Scientific provenance:** freshness, analysis/valid/observation times, provider, missingness, quality flags, and source-vs-display distinctions are kept explicit.
- **Evidence-bounded explanations:** an optional server-side AI summary can explain selected historical observations, research output, validated official fixes, or a separate official forecast point. If an AI provider is not configured or temporarily unavailable, the deterministic result is presented as an **Evidence Summary**, with the AI service state shown separately. It does not generate warnings or live Ocean-Eye forecasts; see [AI explanation safeguards](docs/ai_explanation.md).
- **Local forecast chat:** every explanation panel includes a short evidence-bounded conversation about the selected observation or forecast. It uses the local Ollama `qwen2.5:1.5b` model by default, sends no chat content to a cloud service, labels local-model and deterministic responses separately, and falls back to a source-derived answer if Ollama is unavailable. See [local forecast chat](docs/local_forecast_chat.md).

### Keep the three time domains separate

| Domain | What it shows | What it does not mean |
|---|---|---|
| Historical replay and archive | NOAA/IBTrACS tracks, HURSAT scenes, and retrospective research output for archived storms | A live storm or an operational forecast |
| Near-real-time monitor and Cyclone Pulse | Source-attributed satellite context, validated IMD/RSMC fixes, source freshness, and separately labeled official guidance | That a cached/stale point is current, that imagery alone confirms a cyclone, or that GFS is an observation |
| Research forecast and historical similarity | Experimental model comparisons and archived states selected by a documented metric | Validated live AI guidance, future evolution of a matched storm, or a warning |

For the SIH live-demo walkthrough, training explanation, architecture, pitches, judge Q&A, fallback plan, and verified project numbers, see the [Ocean-Eye SIH Presentation & Demo Guide](docs/presentation/Ocean-Eye_SIH_Presentation_and_Demo_Guide.pdf) and its [editable Word version](docs/presentation/Ocean-Eye_SIH_Presentation_and_Demo_Guide.docx). For release scope and acceptance evidence, see [release acceptance](docs/release_acceptance.md).

## Data and scientific scope

The historical archive is built from NOAA/NCEI best tracks (IBTrACS), NOAA HURSAT-B1 v06, NOAA OISST v2.1 AVHRR, and NOAA/PSL NCEP/NCAR Reanalysis 1. The current study includes 15 storms from 2007–2015 over the Bay of Bengal and Arabian Sea. Whole storms define train/development/confirmation groups (9/3/3); the 3 confirmation storms are not enough for broad generalization claims.

The NRT monitor is **not the historical multimodal training pipeline running live**. NASA GIBS imagery is rendered visual context. GFS values are model guidance, not observations. MOSDAC INSAT-3DS TIR1 is a separate calibrated brightness-temperature product for monitoring; it does not feed the historical multimodal model. A separate global IBTrACS track model can issue a gated +6/+12/+24 research path when four eligible official fixes are available; a constant-velocity baseline is shown alongside it. Prospective live skill is not established, and these outputs are not operational warnings. Official IMD/RSMC fixes or forecast guidance remain provider products and are not generated by Ocean-Eye.

Historical 3D IR uses measured HURSAT brightness-temperature fields with a relative convection/IR display index. The relief is not a retrieved physical cloud height, and it does not identify an eye or eyewall. See [visualization definitions](docs/visualization_science.md), [NRT pipeline](docs/nrt_live_pipeline.md), and [NRT validation status](docs/nrt_validation_status.md).

## Quick start

### 1. Build the historical dataset

Python 3.12–3.14 is recommended (the pinned packages install as prebuilt wheels). The public historical data pipeline does not require a MOSDAC account. NOAA source files are downloaded locally and are intentionally not committed to GitHub.

```bash
git clone https://github.com/MoteeshA/Ocean-Eye.git
cd Ocean-Eye
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt

python scripts/download/download_ibtracs.py
python scripts/inspect/inspect_ibtracs.py
python scripts/download/download_noaa_data.py
python scripts/download/download_noaa_environment.py
python scripts/preprocess/build_noaa_dataset.py
python scripts/validate/validate_dataset.py
```

Raw data, generated crop grids, processed split files, NRT caches, credentials, and local logs are excluded from Git. Re-running the downloads can take time and requires network access.

### 2. Start the backend and frontend

In terminal 1, from the project root:

```bash
.venv/bin/python -m uvicorn cycloneai.api.app:app --host 127.0.0.1 --port 8000
```

In terminal 2:

```bash
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. The Vite development proxy sends `/api` calls to the local backend on port 8000. Historical API and NRT routes are documented in [docs/api.md](docs/api.md). Dataset-dependent views require the data-generation step above.

### Optional MOSDAC access

MOSDAC is an optional NRT source and is not needed for the historical dataset or baseline forecast. If you have authorized credentials, configure them only in the ignored local `.env` following [.env.example](.env.example). Never commit account credentials, tokens, or cached provider responses.

## Reproduce model studies

After building the dataset, run the baseline and neural studies with the project environment:

```bash
.venv/bin/python scripts/ml/run_baselines.py
.venv/bin/python scripts/ml/run_ablation.py
```

Phase 3's confirmation is intentionally one-shot and this checkout already has its frozen outputs. Read the protocol before running commands: [Phase 3 report](docs/phase3_residual_forecasting.md). Phase 5B development/confirmation is also protocol-guarded; see [Phase 5B report](docs/phase5b_eye_signal_classifier.md). Recreate the README charts from saved evaluation CSVs with:

```bash
.venv/bin/python scripts/analysis/build_readme_figures.py
```

## Repository guide

| Path | Contents |
|---|---|
| `cycloneai/` | Data loading, model code, inference, and API |
| `configs/` | Cyclone inventory, source and quality configuration |
| `scripts/` | Download, inspect, preprocess, validate, and experiment entry points |
| `models/` | Trained research checkpoints and experimental proxy artifact |
| `artifacts/evaluation/` | Saved validation tables and frozen experiment records |
| `data/metadata/` | Dataset indexes, inventories, audit reports, and label research |
| `frontend/` | React, TypeScript, MapLibre, and Three.js application |
| `docs/` | Scientific protocols, source documentation, API, demo, and design notes |
| `docs/figures/` | README charts and current application screenshots |

The README plots are generated from the checked-in evaluation CSVs by `scripts/analysis/build_readme_figures.py`. The repository excludes raw source datasets and local NRT caches; reproduce them with the steps above.

## Additional documentation

- [Evaluation protocol and partition caveats](docs/evaluation_protocol.md)
- [Phase 2 model experiment and full ablation metrics](docs/phase2_experiment.md)
- [Phase 3 residual forecasting](docs/phase3_residual_forecasting.md)
- [Dataset contract](docs/ml_data_contract.md)
- [Pattern taxonomy and label audit](docs/pattern_taxonomy.md) · [label audit](docs/pattern_label_audit.md) · [multiclass annotation, consensus, and storm-grouped training workflow](docs/pattern_morphology_pipeline.md)
- [NRT source inventory](docs/nrt_sources.md) · [NRT architecture](docs/nrt_architecture.md)
- [Local Ollama forecast chat](docs/local_forecast_chat.md) · [AI explanation safeguards](docs/ai_explanation.md)
- [Demo script](docs/demo_script.md) · [judge questions](docs/judge_questions.md)

## License and data attribution

No software license is currently declared in this repository. Source datasets and map/imagery providers retain their own terms and attribution requirements; consult the linked provider documentation before redistributing source data or derived products. OpenFreeMap/OpenStreetMap attribution is displayed in the application.
# Satellite Lab

Open **SATELLITE LAB** from the Earth Explorer globe or the Near Real-Time view to upload satellite frames, replay uploaded observations, inspect calibrated-IR organization evidence, and use the existing historical track models. Input contracts, local storage and forecast limits are documented in [docs/cyclone_intelligence_workspace.md](docs/cyclone_intelligence_workspace.md).

### Email and model update (2026-09-30)

Official-fix email alerts use a persistent SQLite queue and the server collector. Configure the `OCEAN_EYE_EMAIL_ALERTS`, SMTP and recipient fields from `.env.example` in an ignored local `.env`; Gmail requires an app password. The server must remain running. Stale fixes are excluded and the first successful poll establishes a baseline. `/api/notifications/status` exposes delivery status without credentials.

See [implementation, functional checks and remaining scientific gaps](docs/GAP_CLOSURE_2026-09-30.md).
