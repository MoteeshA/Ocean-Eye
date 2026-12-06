"""People at risk: who lives inside a storm's gale, storm-force and hurricane-force wind zones.

The wind zones come from the storm's wind radii (34, 50 and 64 kt, given per
quadrant by JTWC and NHC in every advisory). Where an agency gives no radii,
as for archived IBTrACS tracks, they are estimated from the wind speed with a
simple climatological rule and the payload says so.

The track is stepped hourly; a town is "in" a zone if it is ever inside that
zone's radius in its quadrant. Population comes from the GeoNames town list
(places of 1,000 people or more, CC BY 4.0), so the count is of people in
listed towns and villages: it misses scattered rural homes and is a lower bound.
Hospitals are counted from OpenStreetMap (Overpass) in a separate, slower call.
"""
from __future__ import annotations

import base64
import csv
import gzip
import io
import math
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image

TOWNS = Path("data/places/geonames_cities1000.csv.gz")
ZONES = (("64", "Hurricane-force winds", "119+ km/h: roofs torn off, trees and power lines down"),
         ("50", "Storm-force winds", "93-118 km/h: weak buildings damaged, travel dangerous"),
         ("34", "Gale-force winds", "63-92 km/h: branches down, rough seas, power cuts"))
QUADS = ("ne", "se", "sw", "nw")
NM = 1.852

_towns: dict[str, Any] = {}
_lock = threading.Lock()


def towns(project_root: Path) -> dict[str, np.ndarray]:
    with _lock:
        if _towns:
            return _towns
        names, lat, lon, pop, cc = [], [], [], [], []
        with gzip.open(project_root / TOWNS, "rt", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                names.append(row["name"])
                lat.append(float(row["lat"]))
                lon.append(float(row["lon"]))
                pop.append(int(row["population"]))
                cc.append(row["country"])
        _towns.update(name=np.array(names, dtype=object), lat=np.array(lat), lon=np.array(lon),
                      pop=np.array(pop, dtype=np.int64), cc=np.array(cc, dtype=object))
        return _towns


def estimated_radii_nm(wind_kt: float | None) -> dict[str, dict[str, float]]:
    """Rough symmetric radii from the wind speed when the agency gives none."""
    w = float(wind_kt or 0)
    out: dict[str, dict[str, float]] = {}
    if w >= 34:
        r34 = min(200.0, 45.0 + 1.1 * (w - 34))
        out["34"] = {q: r34 for q in QUADS}
        if w >= 50:
            out["50"] = {q: max(15.0, 0.5 * r34) for q in QUADS}
        if w >= 64:
            out["64"] = {q: max(10.0, 0.28 * r34) for q in QUADS}
    return out


def _t(v: str) -> datetime:
    return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(timezone.utc)


def _radii(point: dict[str, Any]) -> tuple[dict[str, dict[str, float]], bool]:
    given = point.get("wind_radii_nm") or {}
    clean = {z: {q: float(v.get(q) or 0) for q in QUADS} for z, v in given.items() if isinstance(v, dict)}
    if any(max(v.values()) > 0 for v in clean.values()):
        return clean, False
    return estimated_radii_nm(point.get("wind_kt")), True


def _steps(points: list[dict[str, Any]], step_h: float = 1.0) -> list[dict[str, Any]]:
    """Interpolate positions, wind and radii hourly between track points."""
    out = []
    for a, b in zip(points, points[1:]):
        ta, tb = _t(a["time"]), _t(b["time"])
        hours = max(1e-6, (tb - ta).total_seconds() / 3600)
        ra, _ = _radii(a)
        rb, _ = _radii(b)
        n = max(1, int(round(hours / step_h)))
        dlon = ((b["longitude"] - a["longitude"] + 180) % 360) - 180
        for k in range(n):
            f = k / n
            radii = {}
            for z in ("34", "50", "64"):
                if z in ra or z in rb:
                    radii[z] = {q: (1 - f) * ra.get(z, {}).get(q, 0.0) + f * rb.get(z, {}).get(q, 0.0) for q in QUADS}
            out.append({"time": ta + (tb - ta) * f, "lat": a["latitude"] + (b["latitude"] - a["latitude"]) * f,
                        "lon": ((a["longitude"] + dlon * f + 180) % 360) - 180, "radii": radii,
                        "wind": (1 - f) * (a.get("wind_kt") or 0) + f * (b.get("wind_kt") or 0)})
    if points:
        last = points[-1]
        out.append({"time": _t(last["time"]), "lat": last["latitude"], "lon": last["longitude"],
                    "radii": _radii(last)[0], "wind": last.get("wind_kt") or 0})
    return out


def _quadrant_radius_km(radii: dict[str, float], dx: np.ndarray, dy: np.ndarray) -> np.ndarray:
    r = np.zeros_like(dx)
    r = np.where((dx >= 0) & (dy >= 0), radii["ne"], r)
    r = np.where((dx >= 0) & (dy < 0), radii["se"], r)
    r = np.where((dx < 0) & (dy < 0), radii["sw"], r)
    r = np.where((dx < 0) & (dy >= 0), radii["nw"], r)
    return r * NM


def swath(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return _steps(sorted(points, key=lambda p: p["time"]))


def zone_hits(steps: list[dict[str, Any]], lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Worst zone level (0 none, 1 gale, 2 storm, 3 hurricane-force) and first-gale step index per location."""
    level = np.zeros(lat.shape, dtype=np.int8)
    first = np.full(lat.shape, -1, dtype=np.int32)
    for i, s in enumerate(steps):
        if "34" not in s["radii"]:
            continue
        dx = (((lon - s["lon"] + 180) % 360) - 180) * 111.2 * math.cos(math.radians(s["lat"]))
        dy = (lat - s["lat"]) * 111.2
        d = np.hypot(dx, dy)
        for lv, z in ((1, "34"), (2, "50"), (3, "64")):
            if z not in s["radii"]:
                continue
            inside = d <= _quadrant_radius_km(s["radii"][z], dx, dy)
            if lv == 1:
                first = np.where(inside & (first < 0), i, first)
            level = np.where(inside, np.maximum(level, lv), level).astype(np.int8)
    return level, first


def _bbox(steps: list[dict[str, Any]], pad_deg: float = 4.5) -> tuple[float, float, float, float]:
    lats = [s["lat"] for s in steps]
    lons = [s["lon"] for s in steps]
    return min(lons) - pad_deg, min(lats) - pad_deg, max(lons) + pad_deg, max(lats) + pad_deg


def _overlay(steps: list[dict[str, Any]], bbox: tuple[float, float, float, float]) -> dict[str, Any] | None:
    """Transparent PNG of the three zones for the map (MapLibre image source)."""
    west, south, east, north = bbox
    if east - west > 120:
        return None
    res = 0.06
    w = min(900, max(40, int((east - west) / res)))
    h = min(900, max(40, int((north - south) / res)))
    lats = np.linspace(north, south, h)
    lons = np.linspace(west, east, w)
    lon_g, lat_g = np.meshgrid(lons, lats)
    level, _ = zone_hits(steps, lat_g.ravel(), lon_g.ravel())
    level = level.reshape(h, w)
    if not level.any():
        return None
    colours = {1: (255, 190, 85, 105), 2: (255, 120, 70, 145), 3: (255, 70, 90, 185)}
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    for lv, c in colours.items():
        rgba[level == lv] = c
    # Outline: pixels whose neighbour is in a lower zone get a solid edge so the zones read when zoomed out.
    pad = np.pad(level, 1, mode="constant")
    lower = np.zeros_like(level, dtype=bool)
    for dy, dx in ((0, 1), (2, 1), (1, 0), (1, 2)):
        lower |= pad[dy:dy + h, dx:dx + w] < level
    for lv, c in colours.items():
        rgba[(level == lv) & lower] = (*c[:3], 235)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG", optimize=True)
    return {"image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
            "coordinates": [[west, north], [east, north], [east, south], [west, south]]}


def _fmt_people(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1e6:.1f} million"
    if n >= 1000:
        return f"{n / 1000:,.0f} thousand"
    return f"{n:,}"


def people_at_risk(project_root: Path, points: list[dict[str, Any]], *, now: datetime | None = None,
                   label: str = "") -> dict[str, Any]:
    """Population inside each wind zone along a track (list of {time, latitude, longitude, wind_kt, wind_radii_nm?})."""
    points = [p for p in points if p.get("latitude") is not None and p.get("longitude") is not None and p.get("time")]
    if len(points) < 1:
        return {"status": "NO_TRACK"}
    estimated = any(_radii(p)[1] for p in points)
    steps = swath(points)
    if not any("34" in s["radii"] for s in steps):
        return {"status": "OK", "zones": [], "total_people": 0, "towns": [], "estimated_radii": estimated,
                "message": "Winds are below gale force along this track, so no wind zones to count."}
    T = towns(project_root)
    west, south, east, north = _bbox(steps)
    lon = T["lon"]
    in_lon = ((lon - west) % 360) <= ((east - west) % 360) if east - west < 360 else np.ones(lon.shape, bool)
    cand = np.where((T["lat"] >= south) & (T["lat"] <= north) & in_lon)[0]
    level, first = zone_hits(steps, T["lat"][cand], T["lon"][cand])
    hit = level > 0
    idx, lv, fs = cand[hit], level[hit], first[hit]
    zones = []
    for k, (code, name, effect) in enumerate(ZONES):
        need = 3 - k
        m = lv >= need
        exact = lv == need
        people = int(T["pop"][idx[m]].sum())
        zones.append({"code": code, "name": name, "effect": effect, "people": people, "people_text": _fmt_people(people),
                      "towns": int(m.sum()), "only_this_zone_people": int(T["pop"][idx[exact]].sum())})
    order = np.argsort(-T["pop"][idx])[:12]
    top = []
    ref = now or datetime.now(timezone.utc)
    for j in order:
        t_first = steps[int(fs[j])]["time"] if fs[j] >= 0 else None
        top.append({"name": str(T["name"][idx[j]]), "country": str(T["cc"][idx[j]]), "population": int(T["pop"][idx[j]]),
                    "latitude": float(T["lat"][idx[j]]), "longitude": float(T["lon"][idx[j]]),
                    "zone": ZONES[3 - int(lv[j])][1], "zone_code": ZONES[3 - int(lv[j])][0],
                    "first_gales": t_first.strftime("%Y-%m-%dT%H:%MZ") if t_first else None,
                    "hours_until_gales": round((t_first - ref).total_seconds() / 3600, 1) if t_first else None})
    countries: dict[str, int] = {}
    for j in range(len(idx)):
        countries[str(T["cc"][idx[j]])] = countries.get(str(T["cc"][idx[j]]), 0) + int(T["pop"][idx[j]])
    total = zones[-1]["people"]
    return {"status": "OK", "label": label, "total_people": total, "total_people_text": _fmt_people(total),
            "zones": zones, "towns": top,
            "countries": sorted(({"country": c, "people": p} for c, p in countries.items()), key=lambda r: -r["people"])[:6],
            "estimated_radii": estimated, "overlay": _overlay(steps, (west, south, east, north)),
            "track_window": [steps[0]["time"].strftime("%Y-%m-%dT%H:%MZ"), steps[-1]["time"].strftime("%Y-%m-%dT%H:%MZ")],
            "method": ("Towns and villages of 1,000+ people (GeoNames, CC BY 4.0) inside each wind zone at any hour "
                       "along the track. A lower bound: scattered rural homes are not listed."
                       + (" Wind radii estimated from wind speed where the agency gives none." if estimated else
                          " Wind radii from the agency advisory."))}


def live_points(storm: dict[str, Any]) -> list[dict[str, Any]]:
    cur = storm.get("current") or {}
    pts = []
    if cur.get("latitude") is not None:
        pts.append({"time": cur["time"], "latitude": cur["latitude"], "longitude": cur["longitude"],
                    "wind_kt": cur.get("wind_kt"), "wind_radii_nm": cur.get("wind_radii_nm")})
    for f in storm.get("forecast") or []:
        pts.append({"time": f["valid_time"], "latitude": f["latitude"], "longitude": f["longitude"],
                    "wind_kt": f.get("wind_kt"), "wind_radii_nm": f.get("wind_radii_nm")})
    return pts


def track_points(track: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"time": p["timestamp"], "latitude": p["latitude"], "longitude": p["longitude"],
             "wind_kt": p.get("windKt") if p.get("windKt") is not None else p.get("wind_kt")} for p in track]


# --- hospitals (OpenStreetMap) ---------------------------------------------------

_hosp_cache: dict[str, dict[str, Any]] = {}
OVERPASS = "https://overpass-api.de/api/interpreter"


def hospitals(lines: list[tuple[float, float]], radius_km: float) -> dict[str, Any]:
    """Hospitals within ``radius_km`` of a polyline (the land-crossing part of the track), cached 6 h."""
    if not lines:
        return {"status": "OK", "count": 0, "items": []}
    key = f"{radius_km:.0f}:" + ";".join(f"{a:.1f},{b:.1f}" for a, b in lines)
    hit = _hosp_cache.get(key)
    if hit and time.time() - hit["at"] < 6 * 3600:
        return hit["value"]
    poly = ",".join(f"{a:.3f},{b:.3f}" for a, b in lines)
    q = (f'[out:json][timeout:50];nwr["amenity"="hospital"](around:{int(radius_km * 1000)},{poly});'
         'out tags center 200;')
    r = requests.post(OVERPASS, data={"data": q}, timeout=60,
                      headers={"User-Agent": "Ocean-Eye/1.0 (cyclone research demo)"})
    r.raise_for_status()
    els = r.json().get("elements", [])
    items = []
    for e in els:
        c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        tags = e.get("tags") or {}
        if c.get("lat") is None:
            continue
        items.append({"name": tags.get("name:en") or tags.get("name") or "Hospital", "latitude": c["lat"],
                      "longitude": c["lon"], "beds": tags.get("beds")})
    value = {"status": "OK", "count": len(items), "capped": len(items) >= 200, "items": items[:60],
             "source": "OpenStreetMap contributors (Overpass API)"}
    _hosp_cache[key] = {"at": time.time(), "value": value}
    return value


def landward_line(points: list[dict[str, Any]], project_root: Path, reach_km: float = 150) -> list[tuple[float, float]]:
    """Hourly track positions that have towns within ``reach_km`` (a proxy for being near land)."""
    T = towns(project_root)
    out = []
    for s in swath(points)[::3]:
        d = np.hypot((T["lat"] - s["lat"]) * 111.2,
                     (((T["lon"] - s["lon"] + 180) % 360) - 180) * 111.2 * math.cos(math.radians(s["lat"])))
        if (d < reach_km).any():
            out.append((round(s["lat"], 2), round(s["lon"], 2)))
    return out[:40]
