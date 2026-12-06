"""Archive-backed insights for live storms: historical twins, season climatology and nearby shelters."""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from .catalog import connect


def _t(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(((lon2 - lon1 + 180) % 360) - 180)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(a)))


def _lon(v: float) -> float:
    return ((v + 180) % 360) - 180


def _position_at(points: list[dict[str, Any]], when: datetime) -> dict[str, float] | None:
    for a, b in zip(points, points[1:]):
        ta, tb = a["_t"], b["_t"]
        if ta <= when <= tb and tb - ta <= timedelta(hours=9):
            f = 0.0 if tb == ta else (when - ta) / (tb - ta)
            dl = ((b["longitude"] - a["longitude"] + 180) % 360) - 180
            return {"latitude": a["latitude"] + (b["latitude"] - a["latitude"]) * f,
                    "longitude": _lon(a["longitude"] + dl * f)}
    return None


def storm_twins(project_root: str | Path, storm: dict[str, Any], limit: int = 3) -> dict[str, Any]:
    """Past storms that were in the same place, season and state, and what they did next."""
    cur = storm["current"]
    now = _t(cur["time"])
    live = sorted([{**p, "_t": _t(p["time"])} for p in storm.get("track", []) if p.get("time")], key=lambda p: p["_t"])
    if not live or live[-1]["_t"] < now:
        live.append({"time": cur["time"], "latitude": cur["latitude"], "longitude": cur["longitude"], "wind_kt": cur.get("wind_kt"), "_t": now})
    prev = {h: _position_at(live, now - timedelta(hours=h)) for h in (12, 24)}
    lat0, lon0, wind0 = cur["latitude"], cur["longitude"], cur.get("wind_kt")
    doy = now.timetuple().tm_yday
    box = 5.0
    with connect(Path(project_root)) as con:
        lon_lo, lon_hi = _lon(lon0 - box), _lon(lon0 + box)
        lon_clause = "longitude BETWEEN ? AND ?" if lon_lo < lon_hi else "(longitude >= ? OR longitude <= ?)"
        rows = con.execute(f"SELECT sid, timestamp, latitude, longitude, wind_kt FROM track_points "
                           f"WHERE latitude BETWEEN ? AND ? AND {lon_clause}",
                           (lat0 - box, lat0 + box, lon_lo, lon_hi)).fetchall()
        best: dict[str, tuple[float, dict[str, Any]]] = {}
        for sid, ts, lat, lon, wind in rows:
            t = _t(ts)
            if t.hour % 6:
                continue
            gap = abs(t.timetuple().tm_yday - doy)
            gap = min(gap, 366 - gap)
            if gap > 50:
                continue
            d = _km(lat0, lon0, lat, lon)
            if d > 450:
                continue
            score = d / 150 + gap / 30
            if wind0 is not None and wind is not None:
                score += abs(wind0 - wind) / 20
            elif wind is None:
                score += 3.0
            if sid not in best or score < best[sid][0]:
                best[sid] = (score, {"sid": sid, "t": t, "lat": lat, "lon": lon, "wind": wind})
        shortlist = sorted(best.values(), key=lambda x: x[0])[:40]
        scored = []
        for base, c in shortlist:
            pts = [{"timestamp": r[0], "latitude": r[1], "longitude": r[2], "wind_kt": r[3], "_t": _t(r[0])}
                   for r in con.execute("SELECT timestamp, latitude, longitude, wind_kt FROM track_points WHERE sid=? ORDER BY timestamp", (c["sid"],))]
            motion = 0.0
            for h, live_p in prev.items():
                past = _position_at(pts, c["t"] - timedelta(hours=h))
                if live_p is None:
                    continue
                if past is None:
                    motion += 2.0
                    continue
                # Compare displacement vectors (where it came from), not absolute positions.
                dl = _km(live_p["latitude"], live_p["longitude"], lat0, lon0)
                dp = _km(past["latitude"], past["longitude"], c["lat"], c["lon"])
                vx_l = ((lon0 - live_p["longitude"] + 180) % 360 - 180) * math.cos(math.radians(lat0)) * 111.2
                vy_l = (lat0 - live_p["latitude"]) * 111.2
                vx_p = ((c["lon"] - past["longitude"] + 180) % 360 - 180) * math.cos(math.radians(c["lat"])) * 111.2
                vy_p = (c["lat"] - past["latitude"]) * 111.2
                motion += math.hypot(vx_l - vx_p, vy_l - vy_p) / max(120.0, (dl + dp) / 2 + 60)
            after = [p for p in pts if c["t"] <= p["_t"] <= c["t"] + timedelta(hours=120)]
            if len(after) < 3:
                continue
            scored.append((base + motion, c, pts, after))
        scored.sort(key=lambda x: x[0])
        twins = []
        for score, c, pts, after in scored[:limit]:
            meta = con.execute("SELECT name, season, peak_wind_kt FROM storms WHERE sid=?", (c["sid"],)).fetchone()
            winds = [p["wind_kt"] for p in after if p["wind_kt"] is not None]
            end = after[-1]
            dir_deg = (math.degrees(math.atan2(((end["longitude"] - c["lon"] + 180) % 360 - 180) * math.cos(math.radians(c["lat"])),
                                                end["latitude"] - c["lat"])) + 360) % 360
            compass = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int((dir_deg + 22.5) // 45) % 8]
            peak = max(winds) if winds else None
            twins.append({
                "storm_id": c["sid"], "name": (meta[0] or "Unnamed").title(), "season": meta[1],
                "match_time": c["t"].isoformat().replace("+00:00", "Z"), "match_wind_kt": c["wind"],
                "similarity": round(math.exp(-score / 4.0), 2),
                "next_peak_wind_kt": peak, "storm_peak_wind_kt": meta[2],
                "travel_km_5d": round(sum(_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"]) for a, b in zip(after, after[1:]))),
                "heading": compass, "lasted_hours": round((after[-1]["_t"] - c["t"]).total_seconds() / 3600),
                "outcome": ("strengthened" if peak is not None and c["wind"] is not None and peak >= c["wind"] + 15
                            else "weakened" if peak is not None and c["wind"] is not None and peak <= c["wind"] else "held steady"),
                "path_before": [[p["longitude"], p["latitude"]] for p in pts if c["t"] - timedelta(hours=48) <= p["_t"] < c["t"]],
                "path_after": [[p["longitude"], p["latitude"]] for p in after],
                "fix_index": next((i for i, p in enumerate(pts) if p["_t"] >= c["t"]), 0),
            })
    return {"storm_id": storm.get("id"), "twins": twins,
            "method": "IBTrACS points within ~450 km, ±50 days of the year and similar wind, ranked by how closely the previous 12–24 h of motion match."}


_clim_cache: dict[str, Any] = {}


def climatology(project_root: str | Path) -> dict[str, Any]:
    key = str(Path(project_root).resolve())
    if key in _clim_cache:
        return _clim_cache[key]
    with connect(Path(project_root)) as con:
        # Strength from the per-position winds (agency of record for each basin, e.g. IMD for the
        # North Indian Ocean). The storm-level "WMO peak" is missing for many storms, and a storm
        # counts for the Indian Ocean if it reached 34 kt while inside it (so cross-basin storms like
        # Bulbul 2019 count).
        seasons: dict[int, dict[str, Any]] = {}
        season_of = dict(con.execute("SELECT sid, season FROM storms"))
        peak: dict[str, float] = {}
        ni_peak: dict[str, float] = {}
        wind_seen: dict[int, set[str]] = {}
        for sid, basin, wind in con.execute("SELECT sid, basin, wind_kt FROM track_points WHERE wind_kt IS NOT NULL"):
            peak[sid] = max(peak.get(sid, 0.0), wind)
            yr = season_of.get(sid)
            if yr is not None:
                wind_seen.setdefault(yr, set()).add("NI" if basin == "NI" else "world")
            if basin == "NI":
                ni_peak[sid] = max(ni_peak.get(sid, 0.0), wind)
        for sid, season in season_of.items():
            s = seasons.setdefault(season, {"storms": 0, "cyclones": 0, "major": 0, "NI": 0, "NI_cyclones": 0})
            p = peak.get(sid)
            if p is not None and p >= 34:
                s["storms"] += 1
                s["cyclones"] += p >= 64
                s["major"] += p >= 96
            q = ni_peak.get(sid)
            if q is not None and q >= 34:
                s["NI"] += 1
                s["NI_cyclones"] += q >= 64
        for season, s in seasons.items():
            seen = wind_seen.get(season, set())
            s["has_wind_data"] = bool(seen)
            s["ni_has_wind_data"] = "NI" in seen
            if "NI" not in seen:
                s["NI"] = s["NI_cyclones"] = None
        grid: dict[tuple[int, int], int] = {}
        months = [0] * 12
        ni_months = [0] * 12
        first = {}
        for sid, ts, lat, lon, wind, basin in con.execute(
                "SELECT sid, timestamp, latitude, longitude, wind_kt, basin FROM track_points WHERE wind_kt >= 34 ORDER BY sid, timestamp"):
            if sid in first:
                continue
            first[sid] = 1
            gy, gx = int(math.floor(lat / 5)), int(math.floor(_lon(lon) / 5))
            grid[(gy, gx)] = grid.get((gy, gx), 0) + 1
            m = int(ts[5:7]) - 1
            months[m] += 1
            if basin == "NI":
                ni_months[m] += 1
    years = sorted(seasons)
    with connect(Path(project_root)) as con:
        last_fix = con.execute("SELECT max(timestamp) FROM track_points").fetchone()[0] or ""
    for y in years:
        # The newest season is partial until the archive runs to the end of that year.
        seasons[y]["partial"] = bool(last_fix) and y >= int(last_fix[:4]) and last_fix[5:10] < "12-31"
    world_years = [y for y in years if not seasons[y]["partial"] and seasons[y]["has_wind_data"]]
    ni_years = [y for y in years if not seasons[y]["partial"] and seasons[y]["ni_has_wind_data"]]
    avg = {k: round(sum(seasons[y][k] for y in world_years) / len(world_years), 1) for k in ("storms", "cyclones", "major")} if world_years else {}
    if ni_years:
        avg.update({k: round(sum(seasons[y][k] for y in ni_years) / len(ni_years), 1) for k in ("NI", "NI_cyclones")})
    out = {"seasons": [{"season": y, **seasons[y]} for y in years], "average": avg,
           "genesis": [{"lat": gy * 5 + 2.5, "lon": gx * 5 + 2.5, "count": n} for (gy, gx), n in grid.items()],
           "months": months, "ni_months": ni_months,
           "note": ("Named-storm strength (34 kt+) by season from the per-position winds in IBTrACS main tracks "
                    "(IMD 3-minute winds for the North Indian Ocean). Seasons without wind reports are left out "
                    "of averages. Genesis = first 34 kt fix, on a 5° grid.")}
    _clim_cache[key] = out
    return out


_shelter_cache: dict[tuple[float, float], tuple[float, dict[str, Any]]] = {}
OVERPASS_MIRRORS = ("https://overpass-api.de/api/interpreter",)


def shelters(lat: float, lon: float, radius_km: float = 25) -> dict[str, Any]:
    """Cyclone shelters, emergency assembly points and hospitals near a place, from OpenStreetMap."""
    key = (round(lat, 2), round(lon, 2))
    hit = _shelter_cache.get(key)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    r = int(radius_km * 1000)
    query = f"""[out:json][timeout:10];
(
  nwr(around:{r},{lat},{lon})["name"~"[Cc]yclone|[Ff]lood [Ss]helter"];
  nwr(around:{r},{lat},{lon})["emergency"="assembly_point"];
  nwr(around:{r},{lat},{lon})["amenity"="shelter"]["shelter_type"~"emergency|evacuation"];
  nwr(around:{r},{lat},{lon})["social_facility"="shelter"];
  nwr(around:{r},{lat},{lon})["amenity"="hospital"];
);
out center 120;"""
    res = None
    for url in OVERPASS_MIRRORS:
        try:
            res = requests.post(url, data={"data": query}, timeout=12, headers={"User-Agent": "Ocean-Eye/1.0 (cyclone research demo)"})
            res.raise_for_status()
            res.json()
            break
        except (requests.RequestException, ValueError):
            res = None
    if res is None:
        out = _nominatim_shelters(lat, lon, radius_km)
        _shelter_cache[key] = (time.time(), out)
        return out
    items = []
    for el in res.json().get("elements", []):
        tags = el.get("tags", {})
        plat = el.get("lat") or el.get("center", {}).get("lat")
        plon = el.get("lon") or el.get("center", {}).get("lon")
        if plat is None or plon is None:
            continue
        name = tags.get("name") or tags.get("name:en")
        low = (name or "").lower()
        kind = ("Cyclone shelter" if "cyclone" in low or "flood shelter" in low or tags.get("social_facility") == "shelter"
                or tags.get("shelter_type") in ("emergency", "evacuation") else
                "Assembly point" if tags.get("emergency") == "assembly_point" else "Hospital")
        items.append({"name": name or kind, "kind": kind, "latitude": plat, "longitude": plon,
                      "distance_km": round(_km(lat, lon, plat, plon), 1)})
    order = {"Cyclone shelter": 0, "Assembly point": 1, "Hospital": 2}
    items.sort(key=lambda x: (x["distance_km"] > 15, order[x["kind"]], x["distance_km"]))
    out = {"latitude": lat, "longitude": lon, "radius_km": radius_km, "places": items[:25],
           "counts": {k: sum(1 for i in items if i["kind"] == k) for k in order},
           "source": "© OpenStreetMap contributors via Overpass API", "note": "Coverage depends on OpenStreetMap mapping; confirm with local authorities."}
    _shelter_cache[key] = (time.time(), out)
    return out


def _nominatim_shelters(lat: float, lon: float, radius_km: float) -> dict[str, Any]:
    """Fallback when every Overpass server is busy: OpenStreetMap's Nominatim search (1 request/second policy)."""
    d = radius_km / 111.0
    items = []
    for i, (q, kind) in enumerate((("cyclone shelter", "Cyclone shelter"), ("shelter", "Cyclone shelter"), ("hospital", "Hospital"))):
        if i:
            time.sleep(1.05)
        res = requests.get("https://nominatim.openstreetmap.org/search",
                           params={"q": q, "format": "jsonv2", "limit": 25, "bounded": 1,
                                   "viewbox": f"{lon - d},{lat + d},{lon + d},{lat - d}"},
                           headers={"User-Agent": "Ocean-Eye/1.0 (cyclone research demo)"}, timeout=20)
        res.raise_for_status()
        for el in res.json():
            plat, plon = float(el["lat"]), float(el["lon"])
            if any(abs(plat - x["latitude"]) < 1e-5 and abs(plon - x["longitude"]) < 1e-5 for x in items):
                continue
            items.append({"name": el.get("name") or kind, "kind": kind, "latitude": plat, "longitude": plon,
                          "distance_km": round(_km(lat, lon, plat, plon), 1)})
    order = {"Cyclone shelter": 0, "Assembly point": 1, "Hospital": 2}
    items = [x for x in items if x["distance_km"] <= radius_km * 1.2]
    items.sort(key=lambda x: (x["distance_km"] > 15, order[x["kind"]], x["distance_km"]))
    return {"latitude": lat, "longitude": lon, "radius_km": radius_km, "places": items[:25],
            "counts": {k: sum(1 for i in items if i["kind"] == k) for k in order},
            "source": "© OpenStreetMap contributors via Nominatim",
            "note": "Coverage depends on OpenStreetMap mapping; confirm shelters with local authorities."}
