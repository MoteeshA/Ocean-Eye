"""Account-free geostationary infrared for cyclones from NASA GIBS.

Covers Himawari-9 (Indian Ocean east of ~62E and the West Pacific), GOES-West
(central and East Pacific) and GOES-East (Atlantic). The Indian Ocean map
overlay uses Himawari.

Himawari-9 AHI Band 13 (10.4 um "clean" longwave IR) is published by NASA
GIBS every 10 minutes as a colour-enhanced image. The full disk reaches west
to about 62E, so it covers the Bay of Bengal, the eastern Arabian Sea and the
South Indian Ocean east of that line.

GIBS does not publish the raw brightness temperatures for this layer, so
``decode_brightness_temperature`` inverts the standard IR enhancement the
image uses (grey for warm scenes, then blue, green, yellow, red and dark red
for colder cloud tops). The result is an *approximate* brightness temperature
(about +/-5 K), good for cold-cloud structure and display relief. It is not a
calibrated retrieval and every payload says so.
"""
from __future__ import annotations

import base64
import io
import math
import re
import threading
import time
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image

SATELLITES: dict[str, dict[str, str]] = {
    "himawari": {"layer": "Himawari_AHI_Band13_Clean_Infrared", "name": "Himawari-9",
                 "provider": "NASA GIBS · Himawari-9 AHI", "product": "AHI Band 13 · 10.4 µm clean IR", "channel": "AHI_B13"},
    "goes-west": {"layer": "GOES-West_ABI_Band13_Clean_Infrared", "name": "GOES-West",
                  "provider": "NASA GIBS · GOES-West ABI", "product": "ABI Band 13 · 10.3 µm clean IR", "channel": "ABI_B13"},
    "goes-east": {"layer": "GOES-East_ABI_Band13_Clean_Infrared", "name": "GOES-East",
                  "provider": "NASA GIBS · GOES-East ABI", "product": "ABI Band 13 · 10.3 µm clean IR", "channel": "ABI_B13"},
}
LAYER = SATELLITES["himawari"]["layer"]
PROVIDER = SATELLITES["himawari"]["provider"]
PRODUCT = SATELLITES["himawari"]["product"]
WMS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
DOMAINS = ("https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/1.0.0/"
           "{layer}/default/2km/all/{start}--{end}.xml")
# Map overlay box: the useful part of the disk over the Indian Ocean.
REGION = (40.0, -25.0, 125.0, 40.0)
DISK_WEST = 62.0
METHOD = ("Approximate brightness temperature decoded from NASA GIBS's colour-enhanced "
          "Band 13 clean-IR image (inverse of the standard IR enhancement, about ±5 K). "
          "Not a calibrated retrieval.")

# Enhancement anchors, warm to cold, for the coloured part of the scale (°C).
# Below about -30 °C the image switches from greyscale to colour.
_ANCHORS: list[tuple[float, tuple[int, int, int]]] = [
    (-30.0, (150, 205, 215)),
    (-34.0, (60, 190, 215)),
    (-37.0, (0, 110, 145)),
    (-40.0, (0, 40, 120)),
    (-42.0, (0, 16, 119)),
    (-44.0, (0, 95, 83)),
    (-46.0, (0, 123, 60)),
    (-49.0, (33, 255, 0)),
    (-52.0, (126, 255, 0)),
    (-55.0, (227, 221, 0)),
    (-58.0, (251, 193, 0)),
    (-63.0, (255, 46, 0)),
    (-69.0, (200, 0, 0)),
    (-76.0, (45, 1, 1)),
]
_GREY_WARM_C, _GREY_COLD_C = 57.0, -30.0

_lock = threading.Lock()
_times_cache: dict[str, dict[str, Any]] = {}
_probe_cache: dict[str, bool] = {}


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = "Ocean-Eye/1.0 (cyclone monitor)"
    return s


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")


def _parse_domain(text: str) -> list[datetime]:
    """Expand a GIBS DescribeDomains time list into individual frame times."""
    m = re.search(r"<Domain>([^<]*)</Domain>", text)
    if not m:
        return []
    out: list[datetime] = []
    for part in m.group(1).split(","):
        bits = part.strip().split("/")
        if len(bits) != 3:
            continue
        start = datetime.fromisoformat(bits[0].replace("Z", "+00:00"))
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        end = datetime.fromisoformat(bits[1].replace("Z", "+00:00"))
        step = int(re.sub(r"\D", "", bits[2]) or 10)
        t = start
        while t <= end and len(out) < 2000:
            out.append(t)
            t += timedelta(minutes=step)
    return sorted(set(out))


def satellite_for(lon: float) -> str | None:
    """Geostationary satellite whose disk sees this longitude well (None for Africa/Europe/West IO)."""
    lon = ((lon + 180.0) % 360.0) - 180.0
    if 64.0 <= lon <= 180.0 or lon <= -170.0:
        return "himawari"
    if -170.0 < lon <= -112.0:
        return "goes-west"
    if -112.0 < lon <= -8.0:
        return "goes-east"
    return None


def available_times(now: datetime | None = None, hours: int = 12, layer: str = LAYER) -> list[datetime]:
    """Frame times published in the last ``hours`` (cached for 5 minutes)."""
    with _lock:
        hit = _times_cache.get(layer)
        if hit and time.time() - hit["at"] < 300 and hit["times"]:
            return list(hit["times"])
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(hours=hours)
    url = DOMAINS.format(layer=layer, start=_iso(start), end=_iso(now + timedelta(hours=1)))
    r = _session().get(url, timeout=20)
    r.raise_for_status()
    times = [t for t in _parse_domain(r.text) if t >= start]
    with _lock:
        _times_cache[layer] = {"at": time.time(), "times": times}
    return times


def fetch_png(bbox: tuple[float, float, float, float], when: datetime, width: int, height: int,
              cache_dir: Path, layer: str = LAYER) -> bytes:
    west, south, east, north = bbox
    tag = "" if layer == LAYER else layer.split("_")[0] + "_"
    key = f"{tag}{when:%Y%m%dT%H%M}_{west:.2f}_{south:.2f}_{east:.2f}_{north:.2f}_{width}x{height}"
    path = cache_dir / "himawari_ir" / f"{key}.png"
    if path.is_file():
        return path.read_bytes()
    params = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.1.1", "LAYERS": layer,
              "STYLES": "", "FORMAT": "image/png", "TRANSPARENT": "true", "SRS": "EPSG:4326",
              "BBOX": f"{west},{south},{east},{north}", "WIDTH": str(width), "HEIGHT": str(height),
              "TIME": _iso(when)}
    r = _session().get(WMS, params=params, timeout=40)
    r.raise_for_status()
    if not r.headers.get("content-type", "").startswith("image/"):
        raise RuntimeError(f"GIBS returned {r.headers.get('content-type')}: {r.text[:200]}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(r.content)
    _prune(path.parent)
    return r.content


def _prune(folder: Path, keep: int = 160) -> None:
    files = sorted(folder.glob("*.png"), key=lambda p: p.stat().st_mtime)
    for p in files[:-keep]:
        try:
            p.unlink()
        except OSError:
            pass


def decode_brightness_temperature(png: bytes) -> np.ndarray:
    """Approximate brightness temperature (K) per pixel; NaN where there is no data."""
    rgba = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"), dtype=np.float32)
    rgb, alpha = rgba[..., :3], rgba[..., 3]
    flat = rgb.reshape(-1, 3)
    spread = flat.max(axis=1) - flat.min(axis=1)
    out = np.full(flat.shape[0], np.nan, dtype=np.float32)

    grey = spread <= 28
    g = flat[grey].mean(axis=1) / 255.0
    out[grey] = _GREY_WARM_C + (_GREY_COLD_C - _GREY_WARM_C) * g

    colour = ~grey
    if colour.any():
        pts = flat[colour]
        best_d = np.full(pts.shape[0], np.inf, dtype=np.float32)
        best_t = np.zeros(pts.shape[0], dtype=np.float32)
        for (t0, c0), (t1, c1) in zip(_ANCHORS, _ANCHORS[1:]):
            a, b = np.array(c0, np.float32), np.array(c1, np.float32)
            ab = b - a
            u = np.clip(((pts - a) @ ab) / float(ab @ ab), 0.0, 1.0)
            proj = a + u[:, None] * ab
            d = np.sum((pts - proj) ** 2, axis=1)
            better = d < best_d
            best_d[better] = d[better]
            best_t[better] = (t0 + (t1 - t0) * u)[better]
        out[colour] = best_t

    out = out + 273.15
    out[alpha.reshape(-1) < 128] = np.nan
    # Off-disk space renders black; treat near-black as missing.
    out[(flat.max(axis=1) < 12)] = np.nan
    return out.reshape(alpha.shape)


def _smooth(bt: np.ndarray) -> np.ndarray:
    """3x3 median then light 3x3 mean: removes colour-blending noise at enhancement edges."""
    pad = np.pad(bt, 1, mode="edge")
    h, w = bt.shape
    stack = np.stack([pad[y:y + h, x:x + w] for y in range(3) for x in range(3)])
    with np.errstate(all="ignore"):
        med = np.nanmedian(stack, axis=0)
        pad = np.pad(med, 1, mode="edge")
        stack = np.stack([pad[y:y + h, x:x + w] for y in range(3) for x in range(3)])
        out = np.nanmean(stack, axis=0)
    out[~np.isfinite(bt)] = np.nan
    return out.astype(np.float32)


def _clear_off_disk(png: bytes) -> bytes:
    """Make the black space beyond the satellite's view transparent."""
    rgba = np.array(Image.open(io.BytesIO(png)).convert("RGBA"))
    rgba[rgba[..., :3].max(axis=2) < 14, 3] = 0
    out = io.BytesIO()
    Image.fromarray(rgba).save(out, format="PNG", optimize=False, compress_level=6)
    return out.getvalue()


def _encode(a: np.ndarray) -> dict[str, Any]:
    arr = np.asarray(a, dtype="<f4")
    mask = np.isfinite(arr)
    return {"shape": list(arr.shape), "dtype": "float32-le", "encoding": "zlib+base64",
            "values": base64.b64encode(zlib.compress(np.where(mask, arr, 0).tobytes(), 6)).decode(),
            "mask_encoding": "packbits-little+base64",
            "valid_mask": base64.b64encode(np.packbits(mask.ravel(), bitorder="little").tobytes()).decode()}


def storm_box(lat: float, lon: float, half_lat: float = 8.0) -> tuple[float, float, float, float]:
    half_lon = half_lat / max(0.35, math.cos(math.radians(lat)))
    return (lon - half_lon, lat - half_lat, lon + half_lon, lat + half_lat)


def covers(lon: float) -> bool:
    return satellite_for(lon) is not None


def _frame(lat: float, lon: float, when: datetime, cache_dir: Path, size: int = 220, sat: str = "himawari") -> dict[str, Any]:
    info = SATELLITES[sat]
    west, south, east, north = storm_box(lat, lon)
    # WMS boxes cannot cross the antimeridian; slide the box inside it.
    if east > 180:
        west, east = west - (east - 180), 180.0
    if west < -180:
        west, east = -180.0, east + (-180 - west)
    png = fetch_png((west, south, east, north), when, size, size, cache_dir, info["layer"])
    bt = _smooth(decode_brightness_temperature(png))
    h, w = bt.shape
    lats = np.linspace(north, south, h, dtype=np.float32)
    lons = np.linspace(west, east, w, dtype=np.float32)
    lon_grid, lat_grid = np.meshgrid(lons, lats)
    index = np.where(np.isfinite(bt), np.clip((300.0 - bt) / 100.0, 0.0, 1.0), np.nan).astype(np.float32)
    stamp = _iso(when)
    return {"timestamp": stamp, "storm_id": f"{sat}-ir", "channel": info["channel"],
            "provider": info["provider"], "raw_units": "K", "method": METHOD,
            "z_axis": "relative cold-cloud index = clip((300 K - approx. BT) / 100 K, 0, 1); display relief, not cloud height",
            "structure_scale_options": [1, 5, 10, 20],
            "coordinates": {"lat": _encode(lat_grid), "lon": _encode(lon_grid)},
            "raw_brightness_temperature": _encode(bt), "structure_index": _encode(index),
            "source_time": stamp, "retrieval_time": _iso(datetime.now(timezone.utc)),
            "product": info["product"], "coverage": {"west": west, "south": south, "east": east, "north": north},
            "valid_pixels": int(np.isfinite(bt).sum()), "cache_status": "NASA GIBS",
            "display_note": METHOD, "_bt": bt, "_lat": lats, "_lon": lons}


def _public(frame: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in frame.items() if not k.startswith("_")}


def _locate_eye(bt: np.ndarray, lat_grid: np.ndarray, lon_grid: np.ndarray, r: np.ndarray,
                valid: np.ndarray, lat0: float) -> dict[str, Any] | None:
    """Warm spot near the centre that is ringed by cold cloud: the eye, with a rough radius."""
    near = valid & (r < 90)
    if not near.any():
        return None
    idx = np.argwhere(near)
    temps = bt[near]
    order = np.argsort(-temps)[:40]
    best = None
    for k in order:
        y, x = idx[k]
        plat, plon = float(lat_grid[y, x]), float(lon_grid[y, x])
        dy = (lat_grid - plat) * 111.2
        dx = (lon_grid - plon) * 111.2 * math.cos(math.radians(lat0))
        rr = np.hypot(dx, dy)
        ring = bt[valid & (rr >= 20) & (rr < 60)]
        if ring.size < 20:
            continue
        ring_k = float(np.nanmean(ring))
        contrast = float(bt[y, x]) - ring_k
        if ring_k < 228 and contrast > 15 and (best is None or contrast > best[0]):
            best = (contrast, plat, plon, rr)
    if best is None:
        return None
    contrast, plat, plon, rr = best
    # Radius: where temperature first falls below the midpoint between eye and ring.
    mid = float(bt[np.unravel_index(np.argmin(rr), rr.shape)]) - contrast / 2
    radius = None
    for rad in range(4, 60, 2):
        band = bt[valid & (rr >= rad) & (rr < rad + 2)]
        if band.size and float(np.nanmean(band)) < mid:
            radius = rad
            break
    return {"latitude": round(plat, 3), "longitude": round(plon, 3), "radius_km": radius,
            "contrast_k": round(contrast, 1), "offset_km": round(float(r[np.unravel_index(np.argmin(rr), rr.shape)]), 1)}


def analyse(bt: np.ndarray, lats: np.ndarray, lons: np.ndarray, lat: float, lon: float) -> dict[str, Any]:
    """Cold-cloud structure around a storm centre from approximate IR temperatures."""
    lon_grid, lat_grid = np.meshgrid(lons, lats)
    dy = (lat_grid - lat) * 111.2
    dx = (lon_grid - lon) * 111.2 * math.cos(math.radians(lat))
    r = np.hypot(dx, dy)
    valid = np.isfinite(bt)
    px_area = abs(float(lats[0] - lats[1])) * 111.2 * abs(float(lons[1] - lons[0])) * 111.2 * math.cos(math.radians(lat))

    def ring(r0: float, r1: float) -> np.ndarray:
        return bt[valid & (r >= r0) & (r < r1)]

    core = bt[valid & (r < 200)]
    if core.size < 20:
        return {"status": "NO_COVERAGE"}
    # Re-centre on the coldest smoothed spot within 150 km: official fixes can be hours old.
    inner = valid & (r < 150)
    eye_k = float(np.nanmax(bt[valid & (r < 25)])) if (valid & (r < 25)).any() else float("nan")
    eyewall = ring(25, 90)
    eyewall_k = float(np.nanpercentile(eyewall, 10)) if eyewall.size else float("nan")
    radii = [50, 100, 150, 200, 300, 400]
    profile = []
    prev = 0
    for rr in radii:
        vals = ring(prev, rr)
        profile.append({"radius_km": rr, "mean_k": round(float(np.nanmean(vals)), 1) if vals.size else None,
                        "min_k": round(float(np.nanmin(vals)), 1) if vals.size else None})
        prev = rr
    within = valid & (r < 400)
    cold60 = float(np.sum(within & (bt < 213.15)) * px_area)
    cold70 = float(np.sum(within & (bt < 203.15)) * px_area)
    coverage_200 = float(np.mean(bt[valid & (r < 200)] < 233.15))
    eye_contrast = eye_k - eyewall_k if math.isfinite(eye_k) and math.isfinite(eyewall_k) else None
    coldest = float(np.nanmin(bt[inner])) if inner.any() else float(np.nanmin(core))
    # Quadrant symmetry of cold cloud (< -50 °C) within 300 km.
    quads = []
    for q in range(4):
        ang = np.arctan2(dy, dx)
        m = within & (r < 300) & (ang >= -math.pi + q * math.pi / 2) & (ang < -math.pi + (q + 1) * math.pi / 2)
        quads.append(float(np.mean(bt[m] < 223.15)) if m.any() else 0.0)
    symmetry = 1.0 - (max(quads) - min(quads)) if quads else None
    if eye_contrast is not None and eye_contrast > 15 and eyewall_k < 223:
        pattern = "Eye"
    elif coverage_200 > 0.6 and coldest < 203:
        pattern = "Central dense overcast"
    elif coverage_200 > 0.3:
        pattern = "Curved band"
    elif coldest < 233:
        pattern = "Shear / weak convection"
    else:
        pattern = "No deep convection"
    eye = _locate_eye(bt, lat_grid, lon_grid, r, valid, lat) if pattern == "Eye" or (eye_contrast or 0) > 10 else None
    return {"status": "OK", "pattern": pattern, "coldest_k": round(coldest, 1), "eye": eye,
            "eye_k": round(eye_k, 1) if math.isfinite(eye_k) else None,
            "eyewall_k": round(eyewall_k, 1) if math.isfinite(eyewall_k) else None,
            "eye_contrast_k": round(eye_contrast, 1) if eye_contrast is not None else None,
            "cold_cloud_km2_below_minus60c": round(cold60), "cold_cloud_km2_below_minus70c": round(cold70),
            "cold_fraction_200km_below_minus40c": round(coverage_200, 2),
            "symmetry": round(symmetry, 2) if symmetry is not None else None,
            "radial_profile": profile}


class HimawariIR:
    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)

    PROBES = {"himawari": (80.0, -10.0, 100.0, 10.0), "goes-west": (-145.0, 0.0, -125.0, 20.0),
              "goes-east": (-85.0, 5.0, -65.0, 25.0)}

    def has_data(self, when: datetime, sat: str = "himawari") -> bool:
        """GIBS lists a frame a little before its tiles are filled; probe a small box."""
        key = f"{sat}:{_iso(when)}"
        if key in _probe_cache:
            return _probe_cache[key]
        layer = SATELLITES[sat]["layer"]
        box = self.PROBES[sat]
        try:
            png = fetch_png(box, when, 48, 48, self.cache_dir, layer)
            ok = bool(np.isfinite(decode_brightness_temperature(png)).mean() > 0.5)
        except Exception:
            ok = False
        if not ok:
            # Drop the empty probe so a later call can see the filled frame.
            for f in (self.cache_dir / "himawari_ir").glob(f"*{when:%Y%m%dT%H%M}_{box[0]:.2f}_*_48x48.png"):
                f.unlink(missing_ok=True)
        else:
            _probe_cache[key] = True
        return ok

    def latest_times(self, count: int = 1, step_minutes: int = 10, sat: str = "himawari") -> list[datetime]:
        times = available_times(layer=SATELLITES[sat]["layer"])
        while times and not self.has_data(times[-1], sat):
            times = times[:-1]
        if not times:
            raise RuntimeError(f"NASA GIBS lists no recent {SATELLITES[sat]['name']} Band 13 frames")
        picked: list[datetime] = []
        for t in reversed(times):
            if not picked or (picked[-1] - t) >= timedelta(minutes=step_minutes):
                picked.append(t)
            if len(picked) >= count:
                break
        return list(reversed(picked))

    def latest(self) -> dict[str, Any]:
        times = self.latest_times(8, 60)
        latest = times[-1]
        age = (datetime.now(timezone.utc) - latest).total_seconds()
        west, south, east, north = REGION
        return {"provider": PROVIDER, "product": PRODUCT, "layer": LAYER, "kind": "SATELLITE IR (ENHANCED IMAGE)",
                "observation_time": _iso(latest), "age_seconds": int(age),
                "status": "AVAILABLE" if age < 3 * 3600 else "STALE",
                "coverage": {"west": west, "south": south, "east": east, "north": north, "disk_west": DISK_WEST},
                "image_url": f"/api/nrt/ir/image?time={_iso(latest)}&v=2",
                "frames": [{"time": _iso(t), "image_url": f"/api/nrt/ir/image?time={_iso(t)}&v=2"} for t in times],
                "note": METHOD}

    def region_png(self, when: str) -> bytes:
        t = datetime.fromisoformat(when.replace("Z", "+00:00"))
        west, south, east, north = REGION
        png = fetch_png(REGION, t, int((east - west) / 0.06), int((north - south) / 0.06), self.cache_dir)
        return _clear_off_disk(png)

    @staticmethod
    def _sat(lon: float) -> str:
        sat = satellite_for(lon)
        if sat is None:
            raise ValueError("No geostationary IR on NASA GIBS covers this longitude "
                             "(Africa, Europe and the western Indian Ocean need Meteosat, which GIBS does not publish)")
        return sat

    def sequence(self, lat: float, lon: float, limit: int = 6, step_minutes: int = 60) -> dict[str, Any]:
        sat = self._sat(lon)
        info = SATELLITES[sat]
        times = self.latest_times(max(1, min(limit, 12)), step_minutes, sat)
        frames = [_public(_frame(lat, lon, t, self.cache_dir, sat=sat)) for t in times]
        return {"provider": info["provider"], "product": info["product"], "channel": info["channel"], "units": "K",
                "satellite": info["name"],
                "center": {"latitude": lat, "longitude": lon}, "frames": frames, "refresh_error": None,
                "motion_method": f"Real {info['name']} frames {step_minutes} min apart; no interpolated frames"}

    def analysis(self, lat: float, lon: float) -> dict[str, Any]:
        sat = self._sat(lon)
        info = SATELLITES[sat]
        times = self.latest_times(4, 60, sat)
        result = []
        for t in times:
            f = _frame(lat, lon, t, self.cache_dir, sat=sat)
            a = analyse(f["_bt"], f["_lat"], f["_lon"], lat, lon)
            a["time"] = _iso(t)
            result.append(a)
        latest = result[-1]
        trend = None
        firsts = [x for x in result if x.get("status") == "OK"]
        if len(firsts) >= 2:
            d = firsts[-1]["cold_cloud_km2_below_minus60c"] - firsts[0]["cold_cloud_km2_below_minus60c"]
            dk = firsts[-1]["coldest_k"] - firsts[0]["coldest_k"]
            trend = {"hours": round((datetime.fromisoformat(firsts[-1]["time"].replace("Z", "+00:00")) -
                                     datetime.fromisoformat(firsts[0]["time"].replace("Z", "+00:00"))).total_seconds() / 3600, 1),
                     "cold_cloud_change_km2": round(d), "coldest_change_k": round(dk, 1),
                     "reading": "Deepening convection" if d > 5000 or dk < -3 else
                                "Weakening convection" if d < -5000 or dk > 3 else "Steady"}
        return {"provider": info["provider"], "product": info["product"], "satellite": info["name"],
                "center": {"latitude": lat, "longitude": lon}, "latest": latest, "history": result, "trend": trend, "method": METHOD}
