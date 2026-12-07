"""FastAPI application for the CycloneAI Phase 4A historical replay backend."""
from __future__ import annotations

import re

from pathlib import Path
from typing import Optional, Any
import copy
import time
import asyncio
import requests
import logging
import os
from contextlib import asynccontextmanager

import pandas as pd
from fastapi import BackgroundTasks, FastAPI, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse

from .service import ReplayService
from .nrt import (CycloneTrackProvider, EnvironmentProvider, SSTProvider,
                  SatelliteProvider, MosdacProvider, iso, utc_now, overall_status, provider_inventory)
from .imd import IMDPublicBulletinProvider
from .himawari_ir import HimawariIR
from cycloneai.live.feed import LiveCycloneFeed
from cycloneai.live.facts import storm_facts
from cycloneai.live.imagery import current_layers as current_imagery_layers
from .insights import climatology as catalog_climatology, shelters as nearby_shelters, storm_twins
from .hindcast import benchmark as hindcast_benchmark, hindcast as catalog_hindcast
from .people_at_risk import (hospitals as zone_hospitals, landward_line, live_points as impact_live_points,
                             people_at_risk, track_points as impact_track_points)
from cycloneai.models.ir_intensity import estimate as ir_intensity_estimate, load as load_ir_intensity
from cycloneai.models.steering import forecast as steering_forecast, load as load_steering
from .storm_surge import ACCURACY as SURGE_ACCURACY, storm_surge
from cycloneai.models.intensity import forecast as strength_forecast, load as load_strength
from .catalog import catalog_meta, list_storms as list_catalog_storms, storm_detail as catalog_storm_detail
from .similarity import provider_similarity
from datetime import datetime, timezone
from cycloneai.nrt.candidate_detection import detect_frame, link_frames, match_official
from cycloneai.shadow_lab import (assess_eligibility as shadow_eligibility,
    initialize as initialize_shadow_lab, issue_shadow_forecast, lab_status,
    list_forecasts as shadow_forecasts, model_manifest as shadow_models,
    process_official_feed, prospective_metrics as shadow_metrics)
from cycloneai.models.global_track import forecast as global_track_forecast, MODEL_ID as GLOBAL_TRACK_MODEL_ID
from cycloneai.models.live_intensity import forecast as live_intensity_forecast
from cycloneai.impact import district_track_proximity
from cycloneai import notifications
from cycloneai.api.intelligence import analyze_numeric_frame, normalize_time, read_netcdf
from cycloneai.api.pattern_classifier import (classify_hursat_sample, get_morphology_model_status,
                                               list_hursat_samples)
from pydantic import BaseModel
import base64, zlib, numpy as np
import threading
from .explanation import (EXPLANATION_PROMPT_VERSION, EXPLANATION_SCHEMA_VERSION,
                          ExplanationContext, explain as explain_context,
                          explanation_provider_status)
from .forecast_chat import (CHAT_PROMPT_VERSION, ForecastChatRequest,
                            chat as forecast_chat, chat_provider_status)

class TrackForecastRequest(BaseModel):
    fixes: list[dict[str, Any]]

class ClickedOfficialAlertRequest(BaseModel):
    system_id: str
    resend: bool = False


def create_app(root: str | Path | None = None, service: ReplayService | None = None) -> FastAPI:
    project_root = Path(root) if root else Path(__file__).resolve().parents[2]
    nrt_cache = project_root / "data" / "nrt_cache"
    collector_interval = max(60, int(os.getenv("OCEAN_EYE_SHADOW_POLL_SECONDS", "900")))
    collector_default = "0" if root is not None else "1"
    collector_state: dict[str, Any] = {"enabled": os.getenv("OCEAN_EYE_SHADOW_COLLECTOR", collector_default).lower() not in {"0", "false", "no"},
                                      "last_poll_at": None, "last_status": "NOT_STARTED", "last_error": None}

    async def collect_shadow_evidence() -> None:
        """Poll official fixes in the server lifecycle so shadow verification
        continues when no browser tab is open. Issuance remains eligibility-gated.
        """
        while True:
            try:
                feed = await asyncio.to_thread(IMDPublicBulletinProvider(nrt_cache).latest)
                result = await asyncio.to_thread(process_official_feed,
                    nrt_cache / "shadow_validation.sqlite3", project_root, feed)
                # Email is sent only after an explicit user click in the NRT UI.
                # Keep the legacy queue dormant even if its old opt-in flag is set.
                collector_state.update(last_poll_at=iso(utc_now()), last_status=feed.get("status", "UNKNOWN"),
                                       last_error=None, last_issuance_count=len(result.get("global_track_issuance", [])))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logging.getLogger(__name__).exception("Ocean-Eye shadow collector poll failed")
                collector_state.update(last_poll_at=iso(utc_now()), last_status="ERROR", last_error=str(exc))
            await asyncio.sleep(collector_interval)

    @asynccontextmanager
    async def lifespan(_app):
        task = asyncio.create_task(collect_shadow_evidence()) if collector_state["enabled"] else None
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title="Ocean-Eye Historical Replay API", version="4.0.0",
                  description="Historical research/demo API. Not an operational warning system.")
    app.router.lifespan_context = lifespan
    app.state.service = service
    app.state.shadow_collector = collector_state
    mosdac_refresh_lock = threading.Lock()
    candidate_detection_lock = threading.Lock()
    candidate_detection_cache: dict[str, list[dict[str, Any]]] = {}
    candidate_response_cache: dict[str, Any] = {"expires_at": 0.0, "payload": None}
    def get_service():
        if app.state.service is None:
            try:
                app.state.service = ReplayService(project_root)
            except FileNotFoundError as exc:
                # A fresh clone has no processed historical dataset (it is not in Git).
                raise HTTPException(status_code=503, detail=(
                    "Historical replay data is not built yet. Run the dataset steps in the README "
                    "(scripts/download/* then scripts/preprocess/build_noaa_dataset.py) to enable "
                    "SIDR, HUDHUD and MEGH replay. Live cyclones and the archive catalog work without it.")) from exc
        return app.state.service
    def call(fn, *args):
        try:
            return fn(*args)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/readiness")
    def model_readiness():
        from cycloneai.readiness import readiness
        return readiness(project_root)

    @app.get("/api/health")
    def health():
        # Report whether the historical replay dataset is present so the UI can
        # skip replay requests instead of logging a 503 for each one.
        try:
            get_service()
            historical = {"ready": True, "detail": None}
        except HTTPException as exc:
            historical = {"ready": False, "detail": exc.detail}
        return {"status": "ok", "service": "Ocean-Eye Historical Replay", "mode": "historical_research_demo",
                "operational": False, "historical": historical}

    @app.get("/api/classification/adt/status")
    def adt_status():
        from cycloneai.adt_scene import model_status
        return model_status(project_root)

    @app.get("/api/notifications/status")
    def notification_status():
        return {**notifications.status(nrt_cache / "notifications.sqlite3"), "collector": collector_state}

    @app.post("/api/notifications/send-alert")
    def send_clicked_official_alert(request: ClickedOfficialAlertRequest):
        feed = IMDPublicBulletinProvider(nrt_cache).latest()
        result = notifications.send_clicked_official_alert(
            nrt_cache / "notifications.sqlite3", feed, request.system_id, resend=request.resend)
        return {**result, "recipient_count": notifications.status(nrt_cache / "notifications.sqlite3")["recipient_count"]}

    @app.get("/api/storms")
    def storms(): return get_service().list_storms()

    @app.get("/api/storms/{storm_id}")
    def storm(storm_id: str): return call(get_service().storm, storm_id)

    @app.get("/api/storms/{storm_id}/timeline")
    def timeline(storm_id: str): return call(get_service().storm, storm_id)["timeline"]

    @app.get("/api/replay/{storm_id}/{timestamp}")
    def replay(storm_id: str, timestamp: str): return call(get_service().replay, storm_id, timestamp)

    @app.get("/api/forecast/{storm_id}/{timestamp}")
    def forecast(storm_id: str, timestamp: str): return call(get_service().forecast, storm_id, timestamp)

    @app.get("/api/actual/{storm_id}/{timestamp}")
    def actual(storm_id: str, timestamp: str): return call(get_service().actual, storm_id, timestamp)

    @app.get("/api/analogues/{storm_id}/{timestamp}")
    def analogues(storm_id: str, timestamp: str):
        svc = get_service(); idx = call(svc._index, storm_id, timestamp)
        return {"storm_id": storm_id, "anchor_time": svc._normalize_time(timestamp), "cases": call(svc._analogues, idx)}

    @app.get("/api/satellite/{storm_id}/{timestamp}/{channel}")
    def satellite(storm_id: str, timestamp: str, channel: str):
        svc = get_service(); idx = call(svc._index, storm_id, timestamp)
        return call(svc.satellite, idx, svc._normalize_time(timestamp), channel)

    @app.get("/api/storm-structure/{storm_id}/{timestamp}")
    def structure(storm_id: str, timestamp: str):
        svc = get_service(); idx = call(svc._index, storm_id, timestamp)
        return call(svc.structure, idx, svc._normalize_time(timestamp))

    @app.get("/api/methodology")
    def methodology(): return get_service().methodology()

    @app.get("/api/evaluation")
    def evaluation(): return get_service().evaluation()

    @app.post("/api/explain")
    async def explain_cyclone(context: ExplanationContext):
        result, ai_generated, notice = await explain_context(context)
        return {
            "prompt_version": EXPLANATION_PROMPT_VERSION,
            "schema_version": EXPLANATION_SCHEMA_VERSION,
            "ai_generated": ai_generated,
            "explanation": result.model_dump(),
            "notice": notice,
        }

    @app.get("/api/explain/status")
    def explain_status():
        # Status inspection never makes a provider call or reveals credentials.
        return explanation_provider_status()

    @app.post("/api/chat")
    async def chat_about_forecast(request: ForecastChatRequest):
        facts = None
        if request.context.live_storm_id:
            try:
                facts = storm_facts(app.state.live_feed.storm(request.context.live_storm_id))["facts"]
            except KeyError:
                facts = None
        result = await forecast_chat(request, facts)
        return {"prompt_version": CHAT_PROMPT_VERSION, **result.model_dump()}

    @app.get("/api/chat/status")
    async def forecast_chat_status():
        # Check the configured local service and model so the chat UI can
        # explain whether it is ready or falling back to evidence-only answers.
        return await chat_provider_status()

    # Independent, archived IBTrACS browser. These routes never call ReplayService
    # and never use catalog records as live fixes or research-model inputs.
    @app.get("/api/catalog/meta")
    def historical_catalog_meta(): return catalog_meta(project_root)

    @app.get("/api/catalog/storms")
    def historical_catalog_storms(q: str = "", season: Optional[int] = None,
                                  basin: str = "", page: int = 1, page_size: int = 25):
        return list_catalog_storms(project_root, q, season, basin, page, page_size)

    @app.get("/api/catalog/storms/{sid}")
    def historical_catalog_storm(sid: str): return catalog_storm_detail(project_root, sid)

    @app.get("/api/catalog/hindcast/benchmark")
    def historical_hindcast_benchmark():
        """Pooled AI-vs-baseline track errors over landmark cyclones (computed once, then cached)."""
        return hindcast_benchmark(project_root)

    @app.get("/api/catalog/storms/{sid}/hindcast")
    def historical_catalog_hindcast(sid: str, index: Optional[int] = None):
        """Run the AI track model from one point of an archived storm and score it against what happened."""
        try:
            return catalog_hindcast(project_root, sid, index)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/classification/hursat/{sample_id}")
    def classify_historical_hursat_sample(sample_id: str):
        """Research-only eye-proxy inference on manifest-verified HURSAT crops."""
        try:
            return classify_hursat_sample(project_root, sample_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/classification/hursat")
    def list_classifiable_hursat_samples(limit: int = 100):
        try:
            return list_hursat_samples(project_root, limit)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/classification/morphology/status")
    def morphology_classifier_status():
        """Return availability of independent-label seven-class morphology AI."""
        return get_morphology_model_status(project_root)

    @app.get("/api/catalog/similarity/current")
    def historical_similarity_current(system_id: str):
        # The caller selects an ID from the trusted NRT feed; coordinates and
        # other claimed-live measurements are always constructed server-side.
        return provider_similarity(project_root, system_id, nrt_cache)

    # Near-real-time routes are isolated from ReplayService and data/raw.
    @app.get("/api/nrt/status")
    def nrt_status(): return overall_status(nrt_cache)

    @app.get("/api/nrt/providers")
    def nrt_providers(): return provider_inventory(nrt_cache)

    def nrt_satellite_bbox(view: str, center_lat: float | None, center_lon: float | None):
        if view == "regional":
            return (-20.0, -15.0, 125.0, 40.0)
        if view != "focus": raise HTTPException(status_code=422, detail="view must be focus or regional")
        if center_lat is None or center_lon is None:
            raise HTTPException(status_code=422, detail="focus view requires center_lat and center_lon")
        if not (-5.0 <= center_lat <= 32.0 and 35.0 <= center_lon <= 105.0):
            raise HTTPException(status_code=422, detail="center must be inside the North Indian Ocean coverage")
        half_lon, half_lat = 12.0, 8.0
        return tuple(round(v, 3) for v in (
            max(-20.0, center_lon-half_lon), max(-15.0, center_lat-half_lat),
            min(125.0, center_lon+half_lon), min(40.0, center_lat+half_lat)))

    @app.get("/api/nrt/satellite/latest")
    def nrt_satellite_latest(background_tasks: BackgroundTasks, view: str = "regional", center_lat: Optional[float] = None, center_lon: Optional[float] = None):
        try:
            bbox=nrt_satellite_bbox(view, center_lat, center_lon)
            provider=MosdacProvider(nrt_cache)
            cached=provider.cached_latest_ir_image(bbox)
            if cached is None:
                cached=provider.cached_latest_ir(bbox)
            if cached is not None:
                def refresh_mosdac():
                    if not mosdac_refresh_lock.acquire(blocking=False): return
                    try: MosdacProvider(nrt_cache).latest_ir(bbox=bbox)
                    except Exception: pass
                    finally: mosdac_refresh_lock.release()
                try:
                    retrieved=datetime.fromisoformat(str(cached.get("retrieval_time","")).replace("Z","+00:00"))
                    refresh_due=(utc_now()-retrieved).total_seconds()>=900
                except (TypeError,ValueError): refresh_due=True
                if refresh_due: background_tasks.add_task(refresh_mosdac)
                return {k:v for k,v in cached.items() if k not in ("data","latitude","longitude","product_attributes","processing_performed")}
            try:
                try: insat=provider.latest_ir(bbox=bbox)
                except Exception:
                    insat=provider.cached_latest_ir(bbox)
                    if insat is None: raise
                # The map consumes a bounded rendered image. Keep multi-megabyte
                # numerical grids on the explicit /insat/latest data endpoint.
                return {k:v for k,v in insat.items() if k not in ("data","latitude","longitude","product_attributes","processing_performed")}
            except Exception:
                fallback=SatelliteProvider(nrt_cache).latest(bbox=bbox)
                fallback["fallback_note"]="INSAT-3DS is unavailable and no verified cached product is usable; NASA GIBS rendered visualization is shown."
                return fallback
        except HTTPException: raise
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/satellite/timeline")
    def nrt_satellite_timeline():
        try:
            latest=SatelliteProvider(nrt_cache).latest()
            return {"provider":latest["provider"],"product":latest["product"],"latest_observation_time":latest["observation_time"],"available_periods":[latest["observation_time"]],"note":"GIBS WMS exposes a dated daily composite for this layer; per-granule timeline is not available from this endpoint."}
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/satellite/image")
    def nrt_satellite_image(key: str = "nio"):
        try:
            path=SatelliteProvider(nrt_cache).cached_image(key)
            return FileResponse(path, media_type="image/png", headers={"Cache-Control":"public, max-age=900"})
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/insat/latest")
    def nrt_insat_latest(background_tasks: BackgroundTasks, view: str = "regional", center_lat: Optional[float] = None, center_lon: Optional[float] = None):
        try:
            bbox = nrt_satellite_bbox(view, center_lat, center_lon)
            provider = MosdacProvider(nrt_cache)
            cached = provider.cached_latest_ir(bbox)
            if cached is not None:
                def refresh_mosdac():
                    if not mosdac_refresh_lock.acquire(blocking=False):
                        return
                    try:
                        MosdacProvider(nrt_cache).latest_ir(force=True, bbox=bbox)
                    except Exception:
                        # A failed refresh must not hide the last verified product.
                        pass
                    finally:
                        mosdac_refresh_lock.release()

                try:
                    retrieved = datetime.fromisoformat(str(cached.get("retrieval_time", "")).replace("Z", "+00:00"))
                    refresh_due = (utc_now() - retrieved).total_seconds() >= 900
                except (TypeError, ValueError):
                    refresh_due = True
                if refresh_due:
                    background_tasks.add_task(refresh_mosdac)
                return cached
            return provider.latest_ir(bbox=bbox)
        except HTTPException: raise
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/insat/at-time")
    def nrt_insat_at_time(observation_time: str, center_lat: float, center_lon: float):
        if not (-5.0 <= center_lat <= 32.0 and 35.0 <= center_lon <= 105.0):
            raise HTTPException(status_code=422, detail="center must be inside the North Indian Ocean coverage")
        try:
            frame=MosdacProvider(nrt_cache).latest_ir(
                bbox=nrt_satellite_bbox("focus",center_lat,center_lon),
                observation_time=observation_time)
            return {key:value for key,value in frame.items()
                    if key not in ("data","latitude","longitude","product_attributes","processing_performed")}
        except ValueError as exc: raise HTTPException(status_code=422,detail=str(exc)) from exc
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/insat/structure")
    def nrt_insat_structure(center_lat: float, center_lon: float):
        if not (-5.0 <= center_lat <= 32.0 and 35.0 <= center_lon <= 105.0):
            raise HTTPException(status_code=422, detail="center must be inside the North Indian Ocean coverage")
        try: return MosdacProvider(nrt_cache).latest_structure(center_lat,center_lon)
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/insat/sequence")
    def nrt_insat_sequence(center_lat: float, center_lon: float, limit: int = 4):
        if not (-5.0 <= center_lat <= 32.0 and 35.0 <= center_lon <= 105.0):
            raise HTTPException(status_code=422, detail="center must be inside the North Indian Ocean coverage")
        try: return MosdacProvider(nrt_cache).structure_sequence(center_lat,center_lon,limit)
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/insat/image")
    def nrt_insat_image(key: str):
        try:
            path=MosdacProvider(nrt_cache).rendered_image(key)
            return FileResponse(path,media_type="image/png",headers={"Cache-Control":"public, max-age=900"})
        except Exception as exc: raise HTTPException(status_code=404,detail=str(exc)) from exc

    @app.get("/api/nrt/ir/latest")
    def nrt_ir_latest():
        """Newest account-free Himawari Band 13 IR frame over the Indian Ocean (NASA GIBS)."""
        try: return HimawariIR(nrt_cache).latest()
        except Exception as exc: raise HTTPException(status_code=503, detail=f"Himawari IR unavailable: {exc}") from exc

    @app.get("/api/nrt/ir/image")
    def nrt_ir_image(time: str, style: str = "natural"):
        """Indian Ocean infrared picture; repainted (natural white cloud by default, like the Live map)."""
        from fastapi.responses import Response
        from cycloneai.api import ir_tiles
        try: png=HimawariIR(nrt_cache).region_png(time)
        except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc
        if style in ir_tiles.PALETTES:
            cached=nrt_cache/"ir_regions"/f"{re.sub(r'[^0-9TZ]', '', time)}_{style}.png"
            if cached.is_file(): png=cached.read_bytes()
            else:
                png=ir_tiles.repaint(png, style, 6)
                cached.parent.mkdir(parents=True, exist_ok=True); cached.write_bytes(png)
                for old in sorted(cached.parent.glob("*.png"), key=lambda q: q.stat().st_mtime)[:-60]: old.unlink(missing_ok=True)
        return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400, immutable"})

    @app.get("/api/nrt/ir/sequence")
    def nrt_ir_sequence(center_lat: float, center_lon: float, limit: int = 6, step_minutes: int = 60):
        try: return HimawariIR(nrt_cache).sequence(center_lat, center_lon, limit, max(10, step_minutes))
        except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc: raise HTTPException(status_code=503, detail=f"Himawari IR unavailable: {exc}") from exc

    @app.get("/api/nrt/ir/analysis")
    def nrt_ir_analysis(center_lat: float, center_lon: float):
        try: result = HimawariIR(nrt_cache).analysis(center_lat, center_lon)
        except ValueError as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc: raise HTTPException(status_code=503, detail=f"Himawari IR unavailable: {exc}") from exc
        # The cloud-reading model: wind estimated from the picture alone, for each recent frame.
        # Single pictures are noisy, so the headline is the average over the recent hourly frames
        # (forecasters smooth Dvorak estimates the same way).
        est = ir_intensity_estimate(project_root, result["latest"], center_lat)
        if est.get("status") == "OK":
            history = [{"time": h.get("time"), "wind_kt": e["wind_kt"]}
                       for h in result.get("history", [])
                       if (e := ir_intensity_estimate(project_root, h, center_lat)).get("status") == "OK"]
            if len(history) >= 2:
                mean = round(sum(x["wind_kt"] for x in history) / len(history))
                shift = mean - est["wind_kt"]
                est.update(latest_frame_kt=est["wind_kt"], wind_kt=mean,
                           range_kt=[max(15, est["range_kt"][0] + shift), est["range_kt"][1] + shift],
                           frames_averaged=len(history))
                from cycloneai.models.ir_intensity import category as ir_category
                est["category"] = ir_category(mean)
            est["history"] = history
        result["ai_intensity"] = est
        return result

    @app.get("/api/models/ir-intensity")
    def ir_intensity_report():
        bundle = load_ir_intensity(project_root)
        if bundle is None:
            raise HTTPException(status_code=404, detail="The cloud-reading model has not been trained yet")
        return bundle["report"]

    demo_dir = project_root / "demo_final" / "upload_samples" / "GONU_COMPLETE_DEMO"

    @app.get("/api/demo/gonu")
    def demo_gonu():
        """The bundled GONU (June 2007) demo: four calibrated IR frames plus four track fixes."""
        if not demo_dir.is_dir():
            raise HTTPException(status_code=404, detail="Demo pack not found")
        files = sorted(p.name for p in demo_dir.glob("*.nc"))
        track = (demo_dir / "TRACK_INPUT.txt").read_text().strip() if (demo_dir / "TRACK_INPUT.txt").is_file() else ""
        return {"name": "Cyclone Gonu · 4 June 2007 · Arabian Sea", "files": files, "track_input": track,
                "wind_averaging": "3-minute sustained (IMD convention)",
                "note": "HURSAT-B1 IRWIN archive crops and IBTrACS fixes. A functionality demo, not an accuracy test."}

    @app.get("/api/demo/gonu/{name}")
    def demo_gonu_file(name: str):
        path = (demo_dir / name).resolve()
        if path.parent != demo_dir.resolve() or path.suffix != ".nc" or not path.is_file():
            raise HTTPException(status_code=404, detail="Unknown demo file")
        return FileResponse(path, media_type="application/x-netcdf", filename=name)

    @app.get("/api/nrt/candidates")
    def nrt_candidates():
        """Experimental cold-cloud organization screen over verified numerical INSAT frames."""
        with candidate_detection_lock:
            cached_payload=candidate_response_cache["payload"]
            if cached_payload is not None and time.monotonic()<candidate_response_cache["expires_at"]:
                result=copy.deepcopy(cached_payload)
                result["analysis_cache_status"]="CACHED RESULT · VERIFIED FRAME SET"
                return result
        provider=MosdacProvider(nrt_cache)
        # Candidate analysis is a read of the verified local sequence. The
        # satellite endpoint owns provider refreshes in the background; doing a
        # network refresh here made this UI request block for up to a minute.
        refresh_error=None
        try: source_frames=provider.cached_sequence(bbox=(-20.0,-15.0,125.0,40.0),limit=4)
        except Exception as exc:
            raise HTTPException(status_code=503,detail=f"No verified numerical INSAT sequence is available: {exc}") from exc
        frames=[]
        for frame in source_frames:
            def unpack(item):
                shape=tuple(item["shape"])
                values=np.frombuffer(zlib.decompress(base64.b64decode(item["values"])),dtype="<f4").reshape(shape).copy()
                bits=np.frombuffer(base64.b64decode(item["valid_mask"]),dtype=np.uint8)
                valid=np.unpackbits(bits,bitorder="little")[:values.size].reshape(shape).astype(bool)
                values[~valid]=np.nan
                return values
            try:
                detection_key=f'{frame.get("identifier","")}|{frame.get("observation_time","")}'
                with candidate_detection_lock:
                    candidates=candidate_detection_cache.get(detection_key)
                if candidates is None:
                    bt,lat,lon=(unpack(frame[k]) for k in ("data","latitude","longitude"))
                    candidates=detect_frame(bt,lat,lon,frame["observation_time"])
                    with candidate_detection_lock:
                        candidate_detection_cache[detection_key]=candidates
                        while len(candidate_detection_cache)>16:
                            candidate_detection_cache.pop(next(iter(candidate_detection_cache)))
                frames.append({"observation_time":frame["observation_time"],"identifier":frame["identifier"],
                    "provider":frame["provider"],"product":frame["product"],"channel":"IMG_TIR1","units":"K",
                    "image_url":frame["image_url"],"cache_status":frame["cache_status"],"shape":frame["shape"],
                    "valid_pixels":frame["valid_pixels"],"candidate_component_count":len(candidates),"candidates":candidates})
            except Exception as exc:
                frames.append({"observation_time":frame["observation_time"],"identifier":frame["identifier"],
                    "provider":frame["provider"],"product":frame["product"],"channel":"IMG_TIR1","units":"K",
                    "image_url":frame["image_url"],"cache_status":frame["cache_status"],"analysis_error":str(exc),"candidates":[]})
        all_candidates=link_frames(frames)
        # An official classification remains owned by IMD/RSMC and requires a
        # fresh, validated fix within both fixed space/time tolerances.
        official_feed=IMDPublicBulletinProvider(nrt_cache).latest()
        fixes=official_feed.get("storms",[]) if official_feed.get("status")=="AVAILABLE" else []
        for candidate in all_candidates:
            candidate.update(match_official(candidate,fixes))
            candidate["environment_summary"]={"status":"SUPPORTING DATA NOT ATTACHED TO DETECTION",
                "oisst":"Daily analysed SST is contextual and is not a cyclone observation.",
                "gfs":"850/200 hPa winds and MSLP are model guidance, not observed cyclone truth.",
                "used_as_filter":False}
        analysed_frames=sum("analysis_error" not in frame for frame in frames)
        try:
            newest=datetime.fromisoformat(frames[-1]["observation_time"].replace("Z","+00:00")) if frames else None
            observation_age_seconds=max(0,int((datetime.now(timezone.utc)-newest).total_seconds())) if newest else None
        except (TypeError,ValueError): observation_age_seconds=None
        fresh=observation_age_seconds is not None and observation_age_seconds<=2*3600
        if not frames or analysed_frames==0 or not fresh:
            overall="UNKNOWN / INSUFFICIENT DATA"
        elif not all_candidates:
            overall="NO CANDIDATE"
        elif any(c["verification_status"]=="OFFICIAL CYCLONE — CANDIDATE MATCHED" for c in all_candidates):
            overall="OFFICIAL CYCLONE"
        else:
            overall="CANDIDATE DISTURBANCE"
        result={"status":overall,"detection_state":"EXPERIMENTAL / NOT OPERATIONAL CYCLONE DETECTION",
            "provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":"3SIMG_L1B_STD","channel":"IMG_TIR1",
            "units":"K","method_version":"scc-screen-0.1.0","observed_frame_count":len(frames),
            "analysed_frame_count":analysed_frames,"observation_age_seconds":observation_age_seconds,
            "cadence_minutes":[round((__import__('datetime').datetime.fromisoformat(frames[i]["observation_time"].replace("Z","+00:00"))-
                __import__('datetime').datetime.fromisoformat(frames[i-1]["observation_time"].replace("Z","+00:00"))).total_seconds()/60,1)
                for i in range(1,len(frames))],
            "frames":[{k:v for k,v in f.items() if k!="candidates"} for f in frames],
            "candidates":all_candidates,"official_source_status":official_feed.get("status"),
            "refresh_note":refresh_error,"forecast":{"status":"WITHHELD — NRT FORECAST MODEL NOT VALIDATED"},
            "analysis_cache_status":"FRESH ANALYSIS",
            "limits":["organization_score is not a cyclone probability","candidate identification is experimental and uses hand-set IR field screens",
                "lack of a candidate is not evidence that no cyclone exists","no storm name, intensity, pressure, wind, or forecast is inferred",
                "INSAT cloud-top IR does not directly measure surface circulation"]}
        with candidate_detection_lock:
            candidate_response_cache.update(expires_at=time.monotonic()+60.0,payload=copy.deepcopy(result))
        return result

    # User-provided research workspace. Uploads are private, local to this
    # installation, size-limited, and stored under the ignored NRT cache.
    @app.post("/api/intelligence/uploads")
    async def upload_satellite(file: UploadFile = File(...), observation_time: str = Form("")):
        import uuid
        from PIL import Image
        upload_dir = nrt_cache / "intelligence_uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(file.filename or "").suffix.lower()
        supported = {".nc", ".netcdf", ".h5", ".hdf5", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
        if suffix not in supported:
            raise HTTPException(status_code=415, detail="Use NetCDF, INSAT HDF5, PNG, JPEG, or TIFF.")
        safe_id = uuid.uuid4().hex
        raw_path = upload_dir / f"{safe_id}{suffix}"
        size = 0
        try:
            with raw_path.open("wb") as target:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > 128 * 1024 * 1024:
                        raise HTTPException(status_code=413, detail="Maximum satellite upload size is 128 MiB.")
                    target.write(chunk)
            stamp = normalize_time(observation_time) if observation_time else None
            if suffix in (".nc", ".netcdf"):
                field, lat, lon, data_name, embedded_time = read_netcdf(raw_path)
                if embedded_time:
                    stamp = normalize_time(embedded_time, assume_utc=True)
                elif observation_time:
                    stamp = normalize_time(observation_time)
                analysis = analyze_numeric_frame(field, lat, lon, stamp, file.filename or "upload.nc", f"NetCDF · {data_name}")
                from cycloneai.api.pattern_classifier import match_verified_upload
                matched = match_verified_upload(project_root, raw_path)
                if matched:
                    analysis["verified_sample_id"] = matched
                    try:
                        result = classify_hursat_sample(project_root, matched)
                    except (ValueError, FileNotFoundError) as exc:
                        # Numerical analysis remains useful when a verified file
                        # does not satisfy the classifier's stricter crop contract.
                        analysis["pipeline"]["pattern"] = {"status": "UNAVAILABLE", "reason": str(exc)}
                    else:
                        analysis["pattern_model"] = result["prediction"]
                        analysis["adt_scene"] = result["adt_scene"]
                        analysis["morphology"] = result["morphology"]
                        analysis["pipeline"]["pattern"] = result["prediction"]
                        analysis["source"] = result["source"]
                # Transparent calibrated-temperature quicklook; coordinates are
                # returned separately and the display never changes source data.
                values = np.clip((field - 180.0) / 160.0, 0, 1)
                display_values = np.nan_to_num(values, nan=0.0)
                rgba = np.zeros((*field.shape, 4), dtype=np.uint8)
                rgba[..., 0] = np.clip(255 * np.maximum(0, 2 * display_values - .35), 0, 255)
                rgba[..., 1] = np.clip(220 * np.sin(np.pi * display_values), 0, 255)
                rgba[..., 2] = np.clip(255 * (1 - display_values), 0, 255)
                rgba[..., 3] = np.where(np.isfinite(field), 235, 0).astype(np.uint8)
                preview = Image.fromarray(rgba); preview.thumbnail((900, 900)); preview.save(upload_dir / f"{safe_id}.png")
                analysis["image_url"] = f"/api/intelligence/uploads/{safe_id}/image"
            elif suffix in (".h5", ".hdf5"):
                try:
                    decoded = MosdacProvider.decode_ir(raw_path)
                    def unpack(item):
                        shape = tuple(item["shape"])
                        values = np.frombuffer(zlib.decompress(base64.b64decode(item["values"])), dtype="<f4").reshape(shape).copy()
                        bits = np.frombuffer(base64.b64decode(item["valid_mask"]), dtype=np.uint8)
                        valid = np.unpackbits(bits, bitorder="little")[:values.size].reshape(shape).astype(bool)
                        values[~valid] = np.nan
                        return values
                    field, lat, lon = (unpack(decoded[key]) for key in ("data", "latitude", "longitude"))
                    analysis = analyze_numeric_frame(field, lat, lon, stamp, file.filename or "INSAT HDF5", "INSAT-3DS TIR1 · LUT-calibrated")
                    analysis["source_quality"] = "LUT-decoded and geolocated by the existing INSAT product decoder"
                    values = np.clip((field - 180.0) / 160.0, 0, 1)
                    display_values = np.nan_to_num(values, nan=0.0)
                    rgba = np.zeros((*field.shape, 4), dtype=np.uint8)
                    rgba[..., 0] = np.clip(255 * np.maximum(0, 2 * display_values - .35), 0, 255)
                    rgba[..., 1] = np.clip(220 * np.sin(np.pi * display_values), 0, 255)
                    rgba[..., 2] = np.clip(255 * (1 - display_values), 0, 255)
                    rgba[..., 3] = np.where(np.isfinite(field), 235, 0).astype(np.uint8)
                    preview = Image.fromarray(rgba); preview.thumbnail((900, 900)); preview.save(upload_dir / f"{safe_id}.png")
                    analysis["image_url"] = f"/api/intelligence/uploads/{safe_id}/image"
                except (KeyError, ValueError, OSError) as exc:
                    raise HTTPException(status_code=422, detail=f"INSAT HDF5 could not be calibrated: {exc}") from exc
            else:
                # Ordinary RGB satellite screenshots have no calibrated Kelvin
                # data or geolocation unless the source itself provides them.
                with Image.open(raw_path) as img:
                    if img.width * img.height > 40_000_000:
                        raise ValueError("Image dimensions exceed the 40-megapixel safety limit.")
                    preview = img.convert("RGBA"); preview.thumbnail((1400, 1000)); preview.save(upload_dir / f"{safe_id}.png")
                analysis = {"filename": file.filename or "satellite image", "source": "User-provided image",
                    "observation_time": stamp, "units": "RGB display values (not calibrated IR)",
                    "image_url": f"/api/intelligence/uploads/{safe_id}/image", "valid_pixels": None,
                    "cloud_organization_screen": {"status": "NOT RUN", "reason": "Image has no calibrated brightness temperature or pixel geolocation."},
                    "pattern_model": {"status": "NOT RUN", "reason": "The research proxy only supports its fixed geolocated IR crop."},
                    "forecast": {"status": "NO FORECAST FROM AN RGB IMAGE", "track_model_requirement": "Upload four official positions through the track forecast form."},
                    "impact": {"status": "NOT COMPUTED", "reason": "A display image is not a wind/rain hazard field."},
                    "pipeline": {"detection": {"status": "NOT RUN · DISPLAY IMAGE ONLY"},
                        "pattern": {"status": "NOT RUN · CALIBRATED IR REQUIRED"},
                        "intensity": {"status": "NOT SUPPORTED FROM RGB"},
                        "track": {"status": "AWAITING TRACK INPUT", "requirement": "Four approximately six-hourly fixes."},
                        "uncertainty": {"status": "NOT AVAILABLE"},
                        "risk_impact": {"status": "WITHHELD · HAZARD FIELD REQUIRED"},
                        "explainability": {"available_evidence": ["image dimensions", "RGB display values"], "language_model": "not used"}},
                    "limits": ["RGB pixels are not calibrated infrared temperatures.", "An image alone cannot establish cyclone position, intensity, or forecast."]}
            analysis["analysis_id"] = safe_id
            analysis["file_size_bytes"] = size
            analysis["status"] = "ANALYZED"
            metadata_path = upload_dir / f"{safe_id}.json"
            metadata_path.write_text(__import__("json").dumps(analysis, allow_nan=False))
            return analysis
        except HTTPException:
            raw_path.unlink(missing_ok=True)
            (upload_dir / f"{safe_id}.png").unlink(missing_ok=True)
            raise
        except Exception as exc:
            raw_path.unlink(missing_ok=True)
            (upload_dir / f"{safe_id}.png").unlink(missing_ok=True)
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        finally:
            await file.close()

    @app.get("/api/intelligence/uploads")
    def list_satellite_uploads():
        import json
        upload_dir = nrt_cache / "intelligence_uploads"
        rows = []
        for path in upload_dir.glob("*.json"):
            try: rows.append(json.loads(path.read_text()))
            except (OSError, ValueError): continue
        return {"uploads": sorted(rows, key=lambda row: row.get("observation_time") or "")}

    @app.post("/api/intelligence/nrt/latest")
    def analyze_cached_nrt_frame():
        """Run the same analysis on the latest already-verified local INSAT frame."""
        import json, uuid
        from PIL import Image
        provider = MosdacProvider(nrt_cache)
        try: frame = provider.cached_latest_ir()
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc
        if frame is None:
            raise HTTPException(status_code=503, detail="No verified numerical INSAT frame is cached yet. Refresh NRT and try again.")
        def unpack(item):
            shape = tuple(item["shape"])
            values = np.frombuffer(zlib.decompress(base64.b64decode(item["values"])), dtype="<f4").reshape(shape).copy()
            bits = np.frombuffer(base64.b64decode(item["valid_mask"]), dtype=np.uint8)
            valid = np.unpackbits(bits, bitorder="little")[:values.size].reshape(shape).astype(bool)
            values[~valid] = np.nan
            return values
        field, lat, lon = (unpack(frame[key]) for key in ("data", "latitude", "longitude"))
        upload_id = uuid.uuid4().hex
        upload_dir = nrt_cache / "intelligence_uploads"; upload_dir.mkdir(parents=True, exist_ok=True)
        analysis = analyze_numeric_frame(field, lat, lon, normalize_time(frame.get("observation_time")),
            frame.get("identifier", "cached INSAT frame"), "MOSDAC / SAC-ISRO INSAT-3DS · verified cached TIR1")
        analysis["analysis_id"] = upload_id; analysis["status"] = "ANALYZED FROM CACHED NRT FRAME"
        analysis["cache_status"] = frame.get("cache_status"); analysis["source_age_seconds"] = frame.get("age_seconds")
        values = np.clip((field - 180.0) / 160.0, 0, 1)
        display_values = np.nan_to_num(values, nan=0.0)
        rgba = np.zeros((*field.shape, 4), dtype=np.uint8)
        rgba[..., 0] = np.clip(255 * np.maximum(0, 2 * display_values - .35), 0, 255)
        rgba[..., 1] = np.clip(220 * np.sin(np.pi * display_values), 0, 255)
        rgba[..., 2] = np.clip(255 * (1 - display_values), 0, 255)
        rgba[..., 3] = np.where(np.isfinite(field), 235, 0).astype(np.uint8)
        preview = Image.fromarray(rgba); preview.thumbnail((900, 900)); preview.save(upload_dir / f"{upload_id}.png")
        analysis["image_url"] = f"/api/intelligence/uploads/{upload_id}/image"
        (upload_dir / f"{upload_id}.json").write_text(json.dumps(analysis, allow_nan=False))
        return analysis

    @app.get("/api/intelligence/uploads/{upload_id}/image")
    def satellite_upload_image(upload_id: str):
        import re
        if not re.fullmatch(r"[a-f0-9]{32}", upload_id): raise HTTPException(status_code=404, detail="Upload not found")
        path = nrt_cache / "intelligence_uploads" / f"{upload_id}.png"
        if not path.is_file(): raise HTTPException(status_code=404, detail="This upload has no raster preview")
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.post("/api/intelligence/track-forecast")
    def intelligence_track_forecast(request: TrackForecastRequest):
        try:
            result=global_track_forecast(request.fixes, project_root)
            result["district_exposure"]=district_track_proximity(result,project_root)
            return result
        except (ValueError, OSError, KeyError) as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/intelligence/intensity-forecast")
    def intelligence_intensity_forecast(request: TrackForecastRequest):
        try:
            from cycloneai.models.imd_intensity import forecast as compatible_forecast
            return compatible_forecast(request.fixes, project_root)
        except (ValueError, OSError, KeyError) as exc: raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/nrt/sst/latest")
    def nrt_sst_latest():
        try: return SSTProvider(nrt_cache).latest()
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/environment/latest")
    def nrt_environment_latest():
        try: return EnvironmentProvider(nrt_cache).latest()
        except Exception as exc: raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/nrt/storms")
    def nrt_storms():
        return IMDPublicBulletinProvider(nrt_cache).latest()

    @app.get("/api/nrt/systems")
    def nrt_systems():
        feed = IMDPublicBulletinProvider(nrt_cache).latest()
        shadow_db=nrt_cache / "shadow_validation.sqlite3"
        shadow=process_official_feed(shadow_db,project_root,feed)
        ai_track_forecasts=[]
        for attempt in shadow.get("global_track_issuance", []):
            prediction=attempt.get("prediction")
            if prediction:
                prediction.update({"source_status":"CURRENT","source_url":feed.get("source_url")})
                prediction["district_exposure"]=district_track_proximity(prediction,project_root)
                ai_track_forecasts.append(prediction)
        active_system_ids={str(storm.get("system_id") or storm.get("id") or storm.get("provider_id") or storm.get("name") or storm.get("classification"))
            for storm in feed.get("storms",[])}
        live_shadow_forecasts=[row for row in shadow_forecasts(shadow_db)
            if str(row.get("system_id")) in active_system_ids and row.get("model_id") != GLOBAL_TRACK_MODEL_ID]
        live_shadow_forecasts.extend(ai_track_forecasts)
        return {"generated_at":iso(utc_now()), "source_retrieved_at":feed.get("retrieved_at"), "status":feed.get("status"),
                "source":feed.get("provider"), "source_url":feed.get("source_url"),
                "systems":feed.get("storms", []), "last_known_systems":feed.get("last_known_storms", []),
                "cache_status":feed.get("cache_status"), "note":feed.get("note"),
                "provider_error":feed.get("provider_error"),"shadow_validation":shadow,
                "shadow_forecasts":live_shadow_forecasts,"ai_track_forecasts":ai_track_forecasts}

    @app.get("/api/shadow/status")
    def shadow_status():
        feed=IMDPublicBulletinProvider(nrt_cache).latest()
        initialize_shadow_lab(nrt_cache / "shadow_validation.sqlite3",project_root)
        result = lab_status(nrt_cache / "shadow_validation.sqlite3",project_root,feed)
        result["collector"] = {**collector_state, "interval_seconds": collector_interval}
        return result

    @app.get("/api/shadow/models")
    def shadow_model_manifests():
        return {"models":shadow_models(nrt_cache / "shadow_validation.sqlite3",project_root)}

    @app.get("/api/shadow/eligible")
    def shadow_input_eligibility():
        feed=IMDPublicBulletinProvider(nrt_cache).latest()
        storms=feed.get("storms",[]) if feed.get("status")=="AVAILABLE" else []
        eligibility=shadow_eligibility(feed,storms[0] if storms else None)
        return {"feed_status":feed.get("status"),"source_retrieved_at":feed.get("retrieved_at"),
            "eligibility":eligibility,
            "systems":[{"system_id":storm.get("system_id") or storm.get("name") or storm.get("classification"),
                "eligibility":shadow_eligibility(feed,storm)} for storm in storms]}

    @app.get("/api/shadow/forecasts")
    def shadow_issued_forecasts():
        initialize_shadow_lab(nrt_cache / "shadow_validation.sqlite3",project_root)
        return {"forecasts":shadow_forecasts(nrt_cache / "shadow_validation.sqlite3")}

    @app.get("/api/shadow/metrics")
    def shadow_prospective_metrics():
        initialize_shadow_lab(nrt_cache / "shadow_validation.sqlite3",project_root)
        return shadow_metrics(nrt_cache / "shadow_validation.sqlite3")

    @app.get("/api/nrt/cyclones")
    def nrt_cyclones():
        """Backward-compatible alias for clients of the earlier NRT API."""
        result=IMDPublicBulletinProvider(nrt_cache).latest()
        return {**result,"cyclones":result.get("storms",[])}

    live_feed = LiveCycloneFeed(nrt_cache, project_root)
    app.state.live_feed = live_feed

    @app.get("/api/live/cyclones/{storm_id}/twins")
    def live_storm_twins(storm_id: str):
        """Past storms most like this live storm right now, and what they did next."""
        try:
            storm = live_feed.storm(storm_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown live storm") from exc
        return storm_twins(project_root, storm)

    @app.get("/api/live/cyclones/{storm_id}/impact")
    def live_storm_impact(storm_id: str):
        """People living inside the storm's forecast gale, storm-force and hurricane-force wind zones."""
        try:
            storm = live_feed.storm(storm_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown live storm") from exc
        return people_at_risk(project_root, impact_live_points(storm), label=storm.get("name") or storm_id)

    @app.get("/api/catalog/storms/{sid}/impact")
    def catalog_storm_impact(sid: str):
        try:
            storm = catalog_storm_detail(project_root, sid)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown storm") from exc
        return people_at_risk(project_root, impact_track_points(storm["track"]), label=storm.get("name") or sid)

    @app.get("/api/live/cyclones/{storm_id}/surge")
    def live_storm_surge(storm_id: str):
        """Rough peak storm surge along the coast from the official forecast track."""
        try:
            storm = live_feed.storm(storm_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown live storm") from exc
        return storm_surge(project_root, impact_live_points(storm), now=datetime.now(timezone.utc),
                           label=storm.get("name") or storm_id)

    @app.get("/api/catalog/storms/{sid}/surge")
    def catalog_storm_surge(sid: str):
        try:
            storm = catalog_storm_detail(project_root, sid)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown storm") from exc
        return storm_surge(project_root, impact_track_points(storm["track"]), label=storm.get("name") or sid)

    @app.get("/api/impact/hospitals")
    def impact_hospitals(storm_id: Optional[str] = None, sid: Optional[str] = None):
        """Hospitals near the land-crossing part of a live or archived track (OpenStreetMap; slow, cached)."""
        try:
            if storm_id:
                points = impact_live_points(live_feed.storm(storm_id))
            elif sid:
                points = impact_track_points(catalog_storm_detail(project_root, sid)["track"])
            else:
                raise HTTPException(status_code=422, detail="Give storm_id or sid")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown storm") from exc
        line = landward_line(points, project_root)
        try:
            return {**zone_hospitals(line, 80.0), "radius_km": 80, "near_land_points": len(line)}
        except (requests.RequestException, ValueError) as exc:
            raise HTTPException(status_code=503, detail="OpenStreetMap hospital search is unavailable right now") from exc

    @app.get("/api/live/cyclones/{storm_id}/steering")
    def live_storm_steering(storm_id: str):
        """Track forecast that adds the GFS steering winds to the track AI."""
        try:
            storm = live_feed.storm(storm_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown live storm") from exc
        fixes = (storm.get("ai_track") or {}).get("input_fixes") or []
        if len(fixes) < 4:
            return {"status": "INSUFFICIENT_TRACK", "reason": "Needs four six-hourly fixes."}
        return steering_forecast(project_root, fixes)

    @app.get("/api/live/cyclones/{storm_id}/strength")
    def live_storm_strength(storm_id: str):
        """Will it strengthen or weaken? Wind change over 24 and 48 hours from sea warmth, shear and land."""
        try:
            storm = live_feed.storm(storm_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown live storm") from exc
        return strength_forecast(project_root, storm)

    @app.get("/api/models/surge")
    def surge_report():
        return SURGE_ACCURACY

    @app.get("/api/models/strength")
    def strength_report():
        bundle = load_strength(project_root)
        if bundle is None:
            raise HTTPException(status_code=404, detail="The strength model has not been trained yet")
        return bundle["report"]

    @app.get("/api/models/steering")
    def steering_report():
        bundle = load_steering(project_root)
        if bundle is None:
            raise HTTPException(status_code=404, detail="The steering-wind model has not been trained yet")
        return bundle["report"]

    @app.get("/api/catalog/climatology")
    def historical_climatology():
        return catalog_climatology(project_root)

    @app.get("/api/places/shelters")
    def places_shelters(lat: float, lon: float, radius_km: float = 40):
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 1 <= radius_km <= 100):
            raise HTTPException(status_code=422, detail="Coordinates out of range")
        try:
            return nearby_shelters(lat, lon, radius_km)
        except requests.RequestException as exc:
            raise HTTPException(status_code=503, detail="OpenStreetMap shelter search is unavailable right now") from exc

    @app.get("/api/live/cyclones")
    def live_cyclones(refresh: bool = False):
        """All active tropical cyclones worldwide from JTWC and NOAA NHC."""
        return live_feed.latest(force=refresh)

    @app.get("/api/live/cyclones/{storm_id}")
    def live_cyclone(storm_id: str):
        return call(live_feed.storm, storm_id)

    @app.get("/api/live/ir-tile/{layer}/{time}/{z}/{y}/{x}.png")
    def live_ir_tile(layer: str, time: str, z: int, y: int, x: int, style: str = "natural"):
        """GIBS infrared tile repainted in Ocean-Eye's calm palette (see api/ir_tiles.py)."""
        from fastapi.responses import Response
        from cycloneai.api import ir_tiles
        if not ir_tiles.valid(layer, time, z, y, x):
            raise HTTPException(status_code=404, detail="Unknown infrared tile")
        try:
            data = ir_tiles.tile(nrt_cache, layer, time, z, y, x, style)
        except Exception:
            data = ir_tiles._empty_png()
            return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})
        return Response(data, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/api/live/imagery")
    def live_imagery():
        """Latest NASA GIBS satellite layers (geostationary IR and daily true colour)."""
        return current_imagery_layers()

    dist_dir = project_root / "frontend" / "dist"
    if dist_dir.exists():
        from fastapi.staticfiles import StaticFiles
        @app.middleware("http")
        async def refresh_frontend_entry(request, call_next):
            response = await call_next(request)
            if response.headers.get("content-type", "").startswith("text/html"):
                # The entry document references content-hashed chunks which
                # change on rebuild; never retain an obsolete entry document.
                response.headers["Cache-Control"] = "no-store"
            return response

        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()
