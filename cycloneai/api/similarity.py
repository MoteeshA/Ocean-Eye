"""Deterministic, observation-level historical analog search.

This is an exploratory retrieval aid, never a forecast. Only validated, recent
IMD/RSMC observations are accepted as the live side; candidates are individual
IBTrACS v04r01 fixes from the same basin.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import math
import sqlite3
import time
from typing import Any

from fastapi import HTTPException

from .catalog import connect
from .imd import IMDPublicBulletinProvider

METHODOLOGY_VERSION = "1"
MAX_POSITION_KM = 350.0
MAX_SEASON_DAYS = 21.0
MAX_RESULTS = 5
EARTH_RADIUS_KM = 6371.0088
NRT_REFRESH_SECONDS = 12 * 60 * 60
KMH_TO_KT = 0.539956803


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rad = math.radians
    dlat = rad(lat2 - lat1)
    dlon = rad(((lon2 - lon1 + 540.0) % 360.0) - 180.0)
    a = math.sin(dlat / 2) ** 2 + math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, a)))


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(((lon2 - lon1 + 540.0) % 360.0) - 180.0)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _angular_difference(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def _season_day(dt: datetime) -> float:
    """Project each calendar date onto a 365-day circle (Feb 29 maps to Feb 28)."""
    month, day = dt.month, dt.day
    if month == 2 and day == 29:
        day = 28
    reference = datetime(2001, month, day, tzinfo=timezone.utc)
    return float(reference.timetuple().tm_yday)


def _season_delta(a: datetime, b: datetime) -> float:
    raw = abs(_season_day(a) - _season_day(b))
    return min(raw, 365.0 - raw)


def _wind_kt(storm: dict[str, Any]) -> tuple[float, float] | None:
    wind = storm.get("max_wind")
    if not isinstance(wind, dict) or "3-minute" not in str(wind.get("averaging_period", "")).lower():
        return None
    low, high = wind.get("minimum"), wind.get("maximum")
    if not isinstance(low, (int, float)) or not isinstance(high, (int, float)):
        return None
    unit = str(wind.get("unit", "")).lower()
    factor = KMH_TO_KT if unit in {"km/h", "kmh", "kph"} else 1.0 if unit in {"kt", "kts", "knots"} else None
    return (float(low) * factor, float(high) * factor) if factor is not None else None


def _wind_gap(range_kt: tuple[float, float] | None, historical_kt: float | None) -> float | None:
    if range_kt is None or historical_kt is None or not math.isfinite(historical_kt) or historical_kt < 0:
        return None
    low, high = range_kt
    return low - historical_kt if historical_kt < low else historical_kt - high if historical_kt > high else 0.0


def _recent_fixes(storm: dict[str, Any]) -> list[dict[str, Any]]:
    current = {
        "observation_time": storm.get("observation_time") or storm.get("timestamp"),
        "latitude": storm.get("latitude"), "longitude": storm.get("longitude"),
    }
    fixes = [*storm.get("recent_official_fixes", []), current]
    fixes = [fix for fix in fixes if _parse_time(fix.get("observation_time")) is not None
             and isinstance(fix.get("latitude"), (int, float)) and isinstance(fix.get("longitude"), (int, float))]
    return sorted(fixes, key=lambda fix: fix["observation_time"])


def _observed_heading(storm: dict[str, Any]) -> float | None:
    fixes = _recent_fixes(storm)
    if len(fixes) < 2:
        return None
    prior, current = fixes[-2], fixes[-1]
    if prior["observation_time"] >= current["observation_time"]:
        return None
    return _bearing_deg(float(prior["latitude"]), float(prior["longitude"]),
                        float(current["latitude"]), float(current["longitude"]))


def _historical_heading(con: sqlite3.Connection, sid: str, stamp: str) -> float | None:
    prior = con.execute(
        "SELECT timestamp,latitude,longitude FROM track_points WHERE sid=? AND timestamp<? "
        "AND latitude IS NOT NULL AND longitude IS NOT NULL ORDER BY timestamp DESC LIMIT 1",
        (sid, stamp),
    ).fetchone()
    current = con.execute(
        "SELECT latitude,longitude FROM track_points WHERE sid=? AND timestamp=?", (sid, stamp)
    ).fetchone()
    if prior is None or current is None or current["latitude"] is None or current["longitude"] is None:
        return None
    a, b = _parse_time(prior["timestamp"]), _parse_time(stamp)
    if a is None or b is None or b <= a:
        return None
    return _bearing_deg(float(prior["latitude"]), float(prior["longitude"]),
                        float(current["latitude"]), float(current["longitude"]))


def _status_result(state: str, reason: str, *, current: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"status": state, "reason": reason, "current": current, "results": [],
            "methodologyVersion": METHODOLOGY_VERSION,
            "disclaimer": "Historical similarity is not a forecast. Similar past observations do not mean the current cyclone will follow the same track, intensity evolution, or impacts."}


def find_similar_observations(root: Path, storm_id: str, provider: IMDPublicBulletinProvider,
                              now: datetime | None = None) -> dict[str, Any]:
    """Query only provider-validated observations; caller cannot supply coordinates."""
    feed = provider.latest()
    if feed.get("status") == "PROVIDER_UNAVAILABLE" or feed.get("cache_status") == "STALE_CACHE":
        return _status_result("UNAVAILABLE", "The official IMD/RSMC observation source is unavailable; historical similarity is not being run.")
    storm = next((item for item in feed.get("storms", []) if item.get("id") == storm_id), None)
    if storm is None:
        return _status_result("UNAVAILABLE", "This system is not present in the latest validated official observations. Refresh the current systems and try again.")
    observed = _parse_time(storm.get("observation_time"))
    current_time = now or datetime.now(timezone.utc)
    age = (current_time - observed).total_seconds() if observed else math.inf
    if (storm.get("source_status") != "VALIDATED" or observed is None or age < -300 or age > NRT_REFRESH_SECONDS
            or storm.get("status") == "STALE"):
        return _status_result("UNAVAILABLE", "Historical similarity is unavailable because the latest official cyclone observation is stale or not validated.")
    if not (math.isfinite(float(storm.get("latitude", math.nan))) and math.isfinite(float(storm.get("longitude", math.nan)))):
        return _status_result("UNAVAILABLE", "The validated official observation has no usable position.")
    basin_name = str(storm.get("basin", ""))
    if basin_name not in {"Bay of Bengal", "Arabian Sea", "North Indian Ocean"}:
        return _status_result("UNAVAILABLE", "This v1 search is limited to validated North Indian Ocean systems.")
    current = {"stormName": storm.get("name") or storm.get("classification"), "classification": storm.get("classification"),
               "basin": basin_name, "observationTime": storm["observation_time"],
               "latitude": float(storm["latitude"]), "longitude": float(storm["longitude"]),
               "wind": storm.get("max_wind"), "sourceAgency": "India Meteorological Department / RSMC New Delhi",
               "sourceUrl": storm.get("source_url"), "ageSeconds": int(max(0, age)), "freshness": storm.get("status")}
    current_heading = _observed_heading(storm)
    wind_range = _wind_kt(storm)
    # For a 350 km great-circle radius in the NIO latitudes, ±4° latitude and
    # ±8° longitude form a conservative SQL prefilter; exact distance follows.
    lat, lon = current["latitude"], current["longitude"]
    con = connect(root)
    query_start = time.perf_counter()
    try:
        rows = con.execute(
            "SELECT p.sid,p.timestamp,p.latitude,p.longitude,p.basin,p.wind_kt,p.pressure_hpa,"
            "p.reporting_agency,p.wind_averaging_period,s.name,s.season "
            "FROM track_points p JOIN storms s ON s.sid=p.sid "
            "WHERE p.basin='NI' AND s.basin='NI' AND p.latitude BETWEEN ? AND ? "
            "AND p.longitude BETWEEN ? AND ? AND p.latitude IS NOT NULL AND p.longitude IS NOT NULL",
            (lat - 4.0, lat + 4.0, lon - 8.0, lon + 8.0),
        ).fetchall()
        by_storm: dict[str, dict[str, Any]] = {}
        for row in rows:
            historical_time = _parse_time(row["timestamp"])
            if historical_time is None:
                continue
            season_delta = _season_delta(observed, historical_time)
            if season_delta > MAX_SEASON_DAYS:
                continue
            distance = _haversine_km(lat, lon, float(row["latitude"]), float(row["longitude"]))
            if distance > MAX_POSITION_KM:
                continue
            wind_period = str(row["wind_averaging_period"] or "").lower()
            comparable_wind = (float(row["wind_kt"]) if row["wind_kt"] is not None
                               and "3-minute" in wind_period else None)
            wind_difference = _wind_gap(wind_range, comparable_wind)
            result = {
                "historicalStormId": row["sid"], "historicalStormName": row["name"],
                "season": int(row["season"]), "basin": "North Indian Ocean",
                "matchedObservationIndex": None,
                "matchedObservationTime": row["timestamp"], "latitude": float(row["latitude"]),
                "longitude": float(row["longitude"]),
                "windKt": float(row["wind_kt"]) if row["wind_kt"] is not None else None,
                "pressureHpa": float(row["pressure_hpa"]) if row["pressure_hpa"] is not None else None,
                "reportingAgency": row["reporting_agency"], "windAveragingPeriod": row["wind_averaging_period"],
                "evidence": {"sameBasin": True, "positionDistanceKm": round(distance, 1),
                             "seasonalDifferenceDays": round(season_delta, 1),
                             "windDifferenceKt": None if wind_difference is None else round(wind_difference, 1),
                             "headingDifferenceDeg": None},
                "featuresUsed": ["same basin", "geographic position", "seasonal timing"],
                "methodologyVersion": METHODOLOGY_VERSION,
            }
            prior = by_storm.get(row["sid"])
            key = (distance, season_delta, row["timestamp"])
            if prior is None or key < prior["_order"]:
                result["_order"] = key
                by_storm[row["sid"]] = result
        results = sorted(by_storm.values(), key=lambda item: (*item["_order"], item["historicalStormId"]))[:MAX_RESULTS]
        for result in results:
            historical_heading = _historical_heading(con, result["historicalStormId"], result["matchedObservationTime"])
            heading_difference = (_angular_difference(current_heading, historical_heading)
                                  if current_heading is not None and historical_heading is not None else None)
            result["evidence"]["headingDifferenceDeg"] = None if heading_difference is None else round(heading_difference, 1)
            if heading_difference is not None:
                result["featuresUsed"].append("observed heading")
            result["matchedObservationIndex"] = con.execute(
                "SELECT COUNT(*)-1 FROM track_points WHERE sid=? AND timestamp<=?",
                (result["historicalStormId"], result["matchedObservationTime"]),
            ).fetchone()[0]
            result.pop("_order", None)
        elapsed_ms = round((time.perf_counter() - query_start) * 1000, 2)
    finally:
        con.close()
    return {"status": "AVAILABLE" if results else "NO_MATCHES", "reason": None if results else
            "No sufficiently comparable historical observations were found under the current methodology.",
            "current": current, "results": results, "queryDurationMs": elapsed_ms,
            "candidateRowsScanned": len(rows), "methodologyVersion": METHODOLOGY_VERSION,
            "thresholds": {"maximumPositionDistanceKm": MAX_POSITION_KM, "maximumSeasonalDifferenceDays": MAX_SEASON_DAYS,
                           "maximumResults": MAX_RESULTS},
            "disclaimer": "Historical similarity is not a forecast. Similar past observations do not mean the current cyclone will follow the same track, intensity evolution, or impacts."}


def provider_similarity(root: Path, storm_id: str, cache_dir: Path) -> dict[str, Any]:
    return find_similar_observations(root, storm_id, IMDPublicBulletinProvider(cache_dir))
