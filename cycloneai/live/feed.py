"""Global live tropical-cyclone feed.

Combines the public JTWC and NOAA NHC warning products into one normalized list
of active storms. Each storm carries the agency's current fix, past track and
official forecast, plus Ocean-Eye's research AI track (the global IBTrACS track
ensemble) run on the agency's own six-hourly fixes.

Official agency values are never altered. The AI track is labelled research
output and is shown next to the official forecast, never in place of it.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

from . import parsers
from .parsers import iso

LOG = logging.getLogger(__name__)
USER_AGENT = "Ocean-Eye/1.0 (tropical-cyclone research viewer)"
JTWC_RSS = "https://www.metoc.navy.mil/jtwc/rss/jtwc.rss"
JTWC_PRODUCT = "https://www.metoc.navy.mil/jtwc/products/{product}.tcw"
JTWC_TEXT = "https://www.metoc.navy.mil/jtwc/products/{product}web.txt"
JTWC_GRAPHIC = "https://www.metoc.navy.mil/jtwc/products/{product}.gif"
NHC_CURRENT = "https://www.nhc.noaa.gov/CurrentStorms.json"
NHC_BEST = "https://ftp.nhc.noaa.gov/atcf/btk/b{storm}.dat"
NHC_FORECAST = "https://ftp.nhc.noaa.gov/atcf/fst/{storm}.fst"
CACHE_SECONDS = 600
FRESH_HOURS = 12
STALE_HOURS = 24

Fetcher = Callable[[str], str]


def _default_fetch(url: str) -> str:
    with httpx.Client(timeout=httpx.Timeout(25.0, connect=8.0), follow_redirects=True,
                      headers={"User-Agent": USER_AGENT}) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.text


def _parse_time(value: str | None) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def great_circle_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians((lon2 - lon1 + 180) % 360 - 180)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))


# --------------------------------------------------------------------------- derived fields

def category(wind_kt: Optional[int], basin_code: str) -> dict[str, Any]:
    """Saffir-Simpson category from a one-minute wind, with the basin's common term."""
    term = ("Typhoon" if basin_code == "W" else
            "Hurricane" if basin_code in {"AL", "EP", "CP", "E", "C"} else "Cyclone")
    if wind_kt is None:
        return {"code": "UNK", "label": "Intensity not reported", "rank": -1, "term": term}
    bands = [(137, "C5", "Category 5", 5), (113, "C4", "Category 4", 4), (96, "C3", "Category 3", 3),
             (83, "C2", "Category 2", 2), (64, "C1", "Category 1", 1), (34, "TS", "Tropical Storm", 0)]
    for threshold, code, label, rank in bands:
        if wind_kt >= threshold:
            if rank >= 1:
                label = f"{label} {term.lower()}" if term != "Cyclone" else f"{label} cyclone"
            if wind_kt >= 130 and basin_code == "W":
                label = f"{label} · super typhoon"
            return {"code": code, "label": label, "rank": rank, "term": term,
                    "scale": "Saffir-Simpson on 1-minute sustained wind"}
    return {"code": "TD", "label": "Tropical Depression", "rank": -1, "term": term,
            "scale": "Saffir-Simpson on 1-minute sustained wind"}


def _freshness(observed: Optional[datetime], now: datetime) -> dict[str, Any]:
    if observed is None:
        return {"status": "UNKNOWN", "age_hours": None}
    age = (now - observed).total_seconds() / 3600
    status = "FRESH" if age <= FRESH_HOURS else "AGING" if age <= STALE_HOURS else "STALE"
    return {"status": status, "age_hours": round(age, 1)}


def _intensity_trend(track: list[dict[str, Any]], current: dict[str, Any]) -> dict[str, Any]:
    now = _parse_time(current.get("time"))
    wind = current.get("wind_kt")
    if now is None or wind is None:
        return {"change_24h_kt": None, "trend": "UNKNOWN", "rapid_intensification": False}
    target = now - timedelta(hours=24)
    past = [p for p in track if p.get("wind_kt") is not None and abs((_parse_time(p["time"]) - target).total_seconds()) <= 3 * 3600]
    if not past:
        return {"change_24h_kt": None, "trend": "UNKNOWN", "rapid_intensification": False}
    change = wind - past[0]["wind_kt"]
    trend = "INTENSIFYING" if change >= 10 else "WEAKENING" if change <= -10 else "STEADY"
    # NHC's rapid-intensification definition: >= 30 kt in 24 h.
    return {"change_24h_kt": change, "trend": trend, "rapid_intensification": change >= 30}


def _six_hourly_fixes(track: list[dict[str, Any]], current: dict[str, Any]) -> list[dict[str, Any]]:
    """Agency fixes at synoptic six-hour times ending at the current fix."""
    points: dict[str, dict[str, Any]] = {}
    for p in [*track, current]:
        stamp = _parse_time(p.get("time"))
        if stamp is None or stamp.hour % 6 or stamp.minute:
            continue
        points[iso(stamp)] = {"observation_time": iso(stamp), "latitude": p["latitude"],
                              "longitude": p["longitude"], "wind_kt": p.get("wind_kt"),
                              "pressure_hpa": p.get("pressure_hpa")}
    ordered = [points[k] for k in sorted(points)]
    chain: list[dict[str, Any]] = []
    for point in reversed(ordered):
        if chain:
            gap = (_parse_time(chain[-1]["observation_time"]) - _parse_time(point["observation_time"])).total_seconds() / 3600
            if gap != 6:
                break
        chain.append(point)
        if len(chain) == 4:
            break
    return list(reversed(chain))


def _ai_track(storm: dict[str, Any], project_root: Path) -> dict[str, Any]:
    from cycloneai.models.global_track import forecast as global_track_forecast
    fixes = _six_hourly_fixes(storm["track"], storm["current"])
    if len(fixes) < 4:
        return {"status": "WAITING", "reason": f"Needs four consecutive six-hourly agency fixes; {len(fixes)} available.",
                "input_fix_count": len(fixes)}
    if fixes[-1]["observation_time"] != storm["current"]["time"]:
        return {"status": "WAITING", "reason": "The latest agency fix is not at a synoptic six-hour time yet.",
                "input_fix_count": len(fixes)}
    try:
        result = global_track_forecast(fixes, project_root)
    except (ValueError, FileNotFoundError, KeyError) as exc:
        return {"status": "UNAVAILABLE", "reason": str(exc), "input_fix_count": len(fixes)}
    official = {p["tau_hours"]: p for p in storm["forecast"]}
    points = []
    for item in result["horizons"]:
        lead = item["horizon_hours"]
        match = official.get(lead)
        points.append({
            "tau_hours": lead, "valid_time": item["valid_time"],
            "latitude": round(item["predicted_latitude"], 2), "longitude": round(item["predicted_longitude"], 2),
            "p80_radius_km": item["uncertainty"]["p80_radius_km"],
            "ensemble_spread_km": round(item["ensemble_spread_km"], 1),
            "retrospective_median_error_km": item.get("retrospective_median_error_km"),
            "distance_from_official_km": round(great_circle_km(item["predicted_latitude"], item["predicted_longitude"],
                                                               match["latitude"], match["longitude"]), 0) if match else None,
        })
    baseline = [{"tau_hours": p["horizon_hours"], "valid_time": p["valid_time"],
                 "latitude": round(p["predicted_latitude"], 2), "longitude": round(p["predicted_longitude"], 2)}
                for p in result.get("constant_velocity_horizons", [])]
    return {"status": "AVAILABLE", "model_id": result["model_id"], "model_version": result["model_version"],
            "input_fix_count": len(fixes), "input_fixes": fixes, "points": points, "baseline": baseline,
            "input_domain": result["input_domain"]["status"], "comparison": result["model_comparison"],
            "label": "Ocean-Eye research AI track · not an official forecast"}


def _finish(storm: dict[str, Any], now: datetime, project_root: Optional[Path]) -> dict[str, Any]:
    current = storm["current"]
    basin_code = storm["basin"]["code"]
    winds = [p["wind_kt"] for p in storm["track"] if p.get("wind_kt") is not None]
    if current.get("wind_kt") is not None:
        winds.append(current["wind_kt"])
    first = _parse_time(storm["track"][0]["time"]) if storm["track"] else _parse_time(current["time"])
    distance = 0.0
    for a, b in zip(storm["track"], storm["track"][1:]):
        distance += great_circle_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
    storm.update(
        category=category(current.get("wind_kt"), basin_code),
        peak_wind_kt=max(winds) if winds else None,
        intensity=_intensity_trend(storm["track"], current),
        freshness=_freshness(_parse_time(current.get("time")), now),
        age_hours=round((now - first).total_seconds() / 3600, 1) if first else None,
        track_distance_km=round(distance),
        forecast_peak_wind_kt=max([p["wind_kt"] for p in storm["forecast"] if p.get("wind_kt") is not None], default=None),
    )
    storm["ai_track"] = _ai_track(storm, project_root) if project_root else {"status": "DISABLED"}
    return storm


# --------------------------------------------------------------------------- sources

def collect_jtwc(fetch: Fetcher) -> list[dict[str, Any]]:
    warnings = parsers.parse_jtwc_rss(fetch(JTWC_RSS))

    def one(warning: dict[str, Any]) -> Optional[dict[str, Any]]:
        try:
            parsed = parsers.parse_jtwc_tcw(fetch(JTWC_PRODUCT.format(product=warning["product"])))
        except Exception as exc:  # one bad product must not hide other storms
            LOG.warning("JTWC product %s failed: %s", warning["product"], exc)
            return None
        product = warning["product"]
        return {
            "id": f"jtwc-{parsed['code'].lower()}-{parsed['base_time'][:4]}",
            "agency": {"code": "JTWC", "name": "Joint Typhoon Warning Center",
                       "url": "https://www.metoc.navy.mil/jtwc/jtwc.html"},
            "atcf_id": product, "code": parsed["code"], "name": parsed["name"],
            "basin": parsers.jtwc_basin(parsed["code"], product),
            "warning_number": parsed["warning_number"] or warning["warning_number"],
            "final_warning": warning["final_warning"],
            "issued": warning["issued_day_time"],
            "current": parsed["current"], "track": parsed["track"], "forecast": parsed["forecast"],
            "wind_averaging": parsed["wind_averaging"],
            "links": {"warning_text": JTWC_TEXT.format(product=product),
                      "warning_graphic": JTWC_GRAPHIC.format(product=product),
                      "satellite_image": warning["satellite_image_url"]},
        }

    with ThreadPoolExecutor(max_workers=6) as pool:
        return [s for s in pool.map(one, warnings) if s]


def collect_nhc(fetch: Fetcher) -> list[dict[str, Any]]:
    storms = parsers.parse_nhc_current(json.loads(fetch(NHC_CURRENT)))

    def one(item: dict[str, Any]) -> dict[str, Any]:
        sid = item["atcf_id"]
        try:
            track = parsers.parse_nhc_best_track(fetch(NHC_BEST.format(storm=sid)))
        except Exception as exc:
            LOG.warning("NHC best track %s failed: %s", sid, exc)
            track = []
        try:
            forecast = [p for p in parsers.parse_nhc_forecast(fetch(NHC_FORECAST.format(storm=sid))) if p["tau_hours"] > 0]
        except Exception as exc:
            LOG.warning("NHC forecast %s failed: %s", sid, exc)
            forecast = []
        current_time = item["time"]
        stamp = _parse_time(current_time)
        current = {"time": iso(stamp) if stamp else current_time, "latitude": item["latitude"], "longitude": item["longitude"],
                   "wind_kt": item["wind_kt"], "gust_kt": None, "pressure_hpa": item["pressure_hpa"],
                   "movement_dir_deg": item["movement_dir_deg"], "movement_speed_kt": item["movement_speed_kt"],
                   "wind_radii_nm": {}}
        return {
            "id": f"nhc-{sid}",
            "agency": {"code": "NHC", "name": "NOAA National Hurricane Center", "url": "https://www.nhc.noaa.gov/"},
            "atcf_id": sid, "code": sid.upper(), "name": item["name"], "basin": item["basin"],
            "classification": item["classification"], "warning_number": None, "final_warning": False,
            "issued": None, "current": current, "track": [p for p in track if p["time"] < current["time"]],
            "forecast": forecast, "wind_averaging": "1-minute sustained (NHC)",
            "links": {"warning_text": item["advisory_url"], "warning_graphic": item["graphics_url"], "satellite_image": None},
        }

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(one, storms))


SOURCES: dict[str, Callable[[Fetcher], list[dict[str, Any]]]] = {"JTWC": collect_jtwc, "NHC": collect_nhc}


class LiveCycloneFeed:
    """Cached global feed; serves the last good result when a source fails."""

    def __init__(self, cache_dir: Path, project_root: Optional[Path] = None,
                 fetch: Fetcher = _default_fetch, ttl_seconds: int = CACHE_SECONDS):
        self.cache_dir = Path(cache_dir)
        self.project_root = project_root
        self.fetch = fetch
        self.ttl = ttl_seconds
        self._lock = threading.Lock()
        self._memory: Optional[dict[str, Any]] = None
        self._loaded_at = 0.0

    @property
    def cache_file(self) -> Path:
        return self.cache_dir / "live_global_feed.json"

    def _previous(self) -> Optional[dict[str, Any]]:
        if self._memory is not None:
            return self._memory
        try:
            return json.loads(self.cache_file.read_text())
        except (OSError, ValueError):
            return None

    def latest(self, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if not force and self._memory is not None and time.time() - self._loaded_at < self.ttl:
                return self._memory
            previous = self._previous()
            now = datetime.now(timezone.utc)
            storms: list[dict[str, Any]] = []
            sources = []
            for name, collect in SOURCES.items():
                try:
                    found = collect(self.fetch)
                    storms.extend(found)
                    sources.append({"agency": name, "status": "OK", "storm_count": len(found),
                                    "retrieved_at": iso(now), "error": None})
                except Exception as exc:
                    LOG.warning("Live source %s failed: %s", name, exc)
                    kept = [s for s in (previous or {}).get("storms", []) if s["agency"]["code"] == name]
                    storms.extend({**s, "from_cache": True} for s in kept)
                    old = next((s for s in (previous or {}).get("sources", []) if s["agency"] == name), {})
                    sources.append({"agency": name, "status": "STALE_CACHE" if kept else "ERROR",
                                    "storm_count": len(kept), "retrieved_at": old.get("retrieved_at"),
                                    "error": str(exc)[:200]})
            finished = []
            for storm in storms:
                try:
                    finished.append(_finish(storm, now, self.project_root))
                except Exception as exc:
                    LOG.warning("Could not finish storm %s: %s", storm.get("id"), exc)
            finished.sort(key=lambda s: (s["final_warning"], -(s["current"].get("wind_kt") or 0)))
            payload = {"generated_at": iso(now), "storms": finished, "sources": sources,
                       "storm_count": len(finished),
                       "note": "Official positions, intensities and forecasts are copied from the issuing agency. "
                               "The AI track is Ocean-Eye research output; follow the agency and national "
                               "meteorological service for warnings."}
            self._memory, self._loaded_at = payload, time.time()
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                tmp = self.cache_file.with_suffix(".tmp")
                tmp.write_text(json.dumps(payload))
                tmp.replace(self.cache_file)
            except OSError as exc:
                LOG.warning("Could not persist live feed cache: %s", exc)
            return payload

    def storm(self, storm_id: str) -> dict[str, Any]:
        for storm in self.latest()["storms"]:
            if storm["id"] == storm_id:
                return storm
        raise KeyError(f"No active storm {storm_id}")
