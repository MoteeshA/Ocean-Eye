"""Current NASA GIBS imagery layers for the live map.

The map loads GIBS WMTS tiles directly. This module only reads the public
capabilities document to learn each layer's latest available time, so the map
never requests a date that has no data (for example the Suomi-NPP VIIRS layer,
which stopped updating on 2 November 2026).
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

CAPABILITIES = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/1.0.0/WMTSCapabilities.xml"
TILE = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/{layer}/default/{time}/{matrix}/{{z}}/{{y}}/{{x}}.{ext}"

# Geostationary infrared covers different longitudes; together they give an
# hourly cloud-top picture for most tropical basins. True colour is a daily
# polar-orbiter mosaic.
LAYERS = [
    {"id": "Himawari_AHI_Band13_Clean_Infrared", "group": "ir", "label": "Himawari-9 IR",
     "coverage": "Asia, Australia, West Pacific, eastern Indian Ocean", "bounds": [70, -60, 210, 60]},
    {"id": "GOES-West_ABI_Band13_Clean_Infrared", "group": "ir", "label": "GOES-West IR",
     "coverage": "Central and East Pacific", "bounds": [-210, -60, -100, 60]},
    {"id": "GOES-East_ABI_Band13_Clean_Infrared", "group": "ir", "label": "GOES-East IR",
     "coverage": "Americas and Atlantic", "bounds": [-140, -60, -10, 60]},
    {"id": "VIIRS_NOAA20_CorrectedReflectance_TrueColor", "group": "truecolor", "label": "NOAA-20 VIIRS true colour",
     "coverage": "Global daily mosaic", "bounds": [-180, -85, 180, 85]},
    {"id": "VIIRS_NOAA21_CorrectedReflectance_TrueColor", "group": "truecolor_backup", "label": "NOAA-21 VIIRS true colour",
     "coverage": "Global daily mosaic", "bounds": [-180, -85, 180, 85]},
]

_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "payload": None}


def _fetch(url: str) -> str:
    with httpx.Client(timeout=httpx.Timeout(30.0, connect=8.0)) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.text


def parse_capabilities(xml: str) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    wanted = {layer["id"] for layer in LAYERS}
    for block in re.findall(r"<Layer>(.*?)</Layer>", xml, re.DOTALL):
        ident = re.search(r"<ows:Identifier>(.*?)</ows:Identifier>", block)
        if not ident or ident.group(1) not in wanted:
            continue
        default = re.search(r"<Default>(.*?)</Default>", block)
        matrix = re.search(r"<TileMatrixSet>(.*?)</TileMatrixSet>", block)
        fmt = re.search(r"<Format>image/(png|jpeg)</Format>", block)
        if default and matrix:
            found[ident.group(1)] = {"time": default.group(1), "matrix": matrix.group(1),
                                     "ext": "jpg" if fmt and fmt.group(1) == "jpeg" else "png"}
    return found


def _age_hours(value: str, now: datetime) -> float | None:
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return round((now - stamp).total_seconds() / 3600, 1)


def current_layers(fetch: Callable[[str], str] = _fetch, ttl: int = 900) -> dict[str, Any]:
    with _lock:
        if _cache["payload"] is not None and time.time() - _cache["at"] < ttl:
            return _cache["payload"]
        now = datetime.now(timezone.utc)
        try:
            caps = parse_capabilities(fetch(CAPABILITIES))
            error = None
        except Exception as exc:  # keep the previous list when GIBS is down
            if _cache["payload"] is not None:
                return {**_cache["payload"], "status": "STALE_CACHE", "error": str(exc)[:200]}
            caps, error = {}, str(exc)[:200]
        layers = []
        for layer in LAYERS:
            info = caps.get(layer["id"])
            if not info:
                continue
            age = _age_hours(info["time"], now)
            # Daily mosaics are dated at midnight; allow two days before calling them stale.
            limit = 6 if layer["group"] == "ir" else 48
            layers.append({**layer, "time": info["time"], "age_hours": age,
                           "fresh": age is not None and age <= limit,
                           "tile_url": TILE.format(layer=layer["id"], time=info["time"],
                                                   matrix=info["matrix"], ext=info["ext"]),
                           "max_zoom": int(re.sub(r"\D", "", info["matrix"]) or 6)})
        truecolor = [l for l in layers if l["group"].startswith("truecolor")]
        if truecolor:
            best = max(truecolor, key=lambda l: (l["fresh"], l["time"]))
            layers = [l for l in layers if not l["group"].startswith("truecolor")] + [{**best, "group": "truecolor"}]
        payload = {"status": "OK" if layers else "UNAVAILABLE", "error": error, "checked_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
                   "layers": layers, "attribution": "NASA GIBS / EOSDIS · NOAA GOES · JMA Himawari"}
        _cache.update(at=time.time(), payload=payload)
        return payload
