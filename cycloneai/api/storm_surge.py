"""Rough storm-surge estimate along a cyclone track.

Storm surge is the sea pushed up onto the coast by a cyclone. This estimate adds two parts at
every stretch of coast (sea cells next to land on a 0.1 degree depth grid) for every hour of the
track:

* **Low pressure** lifts the sea about 1 cm for every hPa the pressure drops (inverse barometer).
  The pressure drop comes from the wind speed (Atkinson-Holliday) and a Holland profile.
* **Wind pushing water onshore.** The wind's drag on the sea, pointed at the coast, piles water up
  against it. Shallow, wide sea floors (the head of the Bay of Bengal, the northern Gulf of Mexico)
  pile it much higher than steep coasts, so the push is added up along a line running out to sea
  from each stretch of coast: setup = sum of onshore stress / (water density * g * depth) * step.

The wind field is a modelled vortex (Holland 1980 profile, 20 degrees inflow, half the storm's
motion added on), so the right-hand side of the track (left in the southern hemisphere) gets more.
One overall scale is fitted to observed peak surges of well-known storms (see CALIBRATION).

It leaves out waves, tides, rivers and the exact shape of bays, so it is a rough guide in metres,
not a flood map. Official surge warnings come from national weather services.
"""
from __future__ import annotations

import math
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from .people_at_risk import _fmt_people, _steps, _t, towns

GRID = Path("data/places/etopo_0p1.npz")
RHO_AIR, RHO_SEA, G = 1.15, 1025.0, 9.81
KT = 0.5144
INFLOW = math.radians(20)
TRANSECT_KM = 240
TRANSECT_STEP_KM = 4
MIN_DEPTH_M = 4.0
TOWN_KM = 20
# One scale for the wind-pushed part, fitted by scripts/ml/calibrate_surge.py to the storms in
# CALIBRATION. A steady pile-up is an upper bound: real storms move on before it fully builds.
WIND_SCALE = 0.8
LEVELS = ((3.0, "Extreme", "over 3 m: deadly, sweeps away homes near the shore"),
          (2.0, "Very high", "2-3 m: floods coastal towns, evacuate low ground"),
          (1.0, "High", "1-2 m: floods roads and low-lying homes near the sea"),
          (0.5, "Moderate", "0.5-1 m: flooding at the shore and river mouths"))

# Observed peak surge (m, above normal tide) used to check and scale the model.
CALIBRATION = {
    "2005236N23285": ("Katrina 2005", 8.5),
    "2018280N18273": ("Michael 2018", 4.7),
    "2022266N12294": ("Ian 2022", 4.5),
    "2020233N14313": ("Laura 2020", 5.2),
    "2023239N21274": ("Idalia 2023", 3.0),
    "2024279N21265": ("Milton 2024", 3.0),
    "2024268N17278": ("Helene 2024", 4.6),
    "2017228N14314": ("Harvey 2017", 2.0),
    "2013306N07162": ("Haiyan 2013", 6.0),
    "2007314N10093": ("Sidr 2007", 5.5),
    "2008117N11090": ("Nargis 2008", 4.0),
    "2020136N10088": ("Amphan 2020", 4.0),
    "2019116N02090": ("Fani 2019", 1.5),
    "2014279N11096": ("Hudhud 2014", 1.4),
    "2023129N08091": ("Mocha 2023", 3.0),
}

_lock = threading.Lock()
_grid: dict[str, Any] = {}


def grid(project_root: Path) -> dict[str, Any] | None:
    """Height grid (m, negative = sea depth, clipped to -2000..50) with its corner and spacing."""
    with _lock:
        if not _grid:
            path = project_root / GRID
            if not path.is_file():
                return None
            d = np.load(path)
            _grid.update(z=d["z"].astype(np.float32), lat0=float(d["lat0"]), lon0=float(d["lon0"]), step=float(d["step"]))
        return _grid


def height(g: dict[str, Any], lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """Nearest-cell height (m) at points."""
    z = g["z"]
    i = np.clip(np.rint((np.asarray(lat) - g["lat0"]) / g["step"]).astype(int), 0, z.shape[0] - 1)
    j = np.rint(((np.asarray(lon) - g["lon0"]) % 360) / g["step"]).astype(int) % z.shape[1]
    return z[i, j]


def is_land(project_root: Path, lat: np.ndarray, lon: np.ndarray) -> np.ndarray | None:
    g = grid(project_root)
    return None if g is None else height(g, lat, lon) > 0


def coast_cells(g: dict[str, Any], bbox: tuple[float, float, float, float]) -> dict[str, np.ndarray]:
    """Sea cells touching land inside a box, each with an offshore direction (unit east, north)."""
    from scipy import ndimage

    west, south, east, north = bbox
    z, step = g["z"], g["step"]
    i0 = max(0, int((south - g["lat0"]) / step) - 3)
    i1 = min(z.shape[0], int((north - g["lat0"]) / step) + 4)
    span = int(((east - west) % 360) / step) + 8
    j0 = int(((west - g["lon0"]) % 360) / step) - 3
    cols = np.arange(j0, j0 + span) % z.shape[1]
    sub = z[i0:i1][:, cols]
    sea = sub < 0
    land = ~sea
    coast = sea & ndimage.binary_dilation(land, structure=np.ones((3, 3), bool))
    coast[[0, -1], :] = False
    coast[:, [0, -1]] = False
    # Offshore = towards deeper water, from the smoothed sea floor (land counted as 0 m).
    smooth = ndimage.gaussian_filter(np.minimum(sub, 0).astype(np.float32), 2.0)
    gy, gx = np.gradient(smooth)
    ii, jj = np.nonzero(coast)
    lat = g["lat0"] + (i0 + ii) * step
    lon = ((g["lon0"] + cols[jj] * step + 180) % 360) - 180
    ex = -gx[ii, jj] / np.maximum(np.cos(np.radians(lat)), 0.2)
    ny = -gy[ii, jj]
    norm = np.hypot(ex, ny)
    ok = norm > 1e-6
    return {"lat": lat[ok], "lon": lon[ok], "ox": ex[ok] / norm[ok], "oy": ny[ok] / norm[ok]}


def transects(g: dict[str, Any], cells: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points along a line out to sea from each coast cell, and the water depth there (m, NaN past land)."""
    d = np.arange(TRANSECT_STEP_KM / 2, TRANSECT_KM, TRANSECT_STEP_KM)
    lat = cells["lat"][:, None] + cells["oy"][:, None] * d[None, :] / 111.2
    lon = cells["lon"][:, None] + cells["ox"][:, None] * d[None, :] / (111.2 * np.maximum(np.cos(np.radians(cells["lat"][:, None])), 0.2))
    depth = -height(g, lat, lon).astype(np.float32)
    # Stop the line where it reaches land again (across a narrow gulf or an island).
    hit = np.cumsum(depth <= 0, axis=1) > 0
    depth[hit] = np.nan
    return lat, lon, np.maximum(depth, MIN_DEPTH_M)


def _rmax_km(vmax_ms: float, lat: float) -> float:
    """Radius of strongest winds (Willoughby, Darling & Rahn 2006)."""
    return float(np.clip(46.4 * math.exp(-0.0155 * vmax_ms + 0.0169 * abs(lat)), 10, 120))


def pressure_drop_hpa(wind_kt: float) -> float:
    """Central pressure deficit from maximum wind (Atkinson-Holliday 1977)."""
    return (max(wind_kt, 0.0) / 6.7) ** (1 / 0.644)


def vortex(step: dict[str, Any], motion: tuple[float, float], lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Surface wind (u, v in m/s) and pressure deficit (hPa) at points, from one track position."""
    vmax = max(step["wind"], 0.0) * KT
    rm = _rmax_km(vmax, step["lat"])
    b = float(np.clip(1.0 + vmax / 60.0, 1.1, 2.0))
    k = 111.2 * math.cos(math.radians(step["lat"]))
    dx = (((lon - step["lon"] + 180) % 360) - 180) * k
    dy = (lat - step["lat"]) * 111.2
    r = np.maximum(np.hypot(dx, dy), 1.0)
    x = (rm / r) ** b
    speed = vmax * np.sqrt(x * np.exp(1 - x))
    sign = 1.0 if step["lat"] >= 0 else -1.0
    tx, ty = -dy / r * sign, dx / r * sign
    rx, ry = dx / r, dy / r
    u = speed * (math.cos(INFLOW) * tx - math.sin(INFLOW) * rx) + 0.5 * motion[0] * (speed / max(vmax, 1.0))
    v = speed * (math.cos(INFLOW) * ty - math.sin(INFLOW) * ry) + 0.5 * motion[1] * (speed / max(vmax, 1.0))
    dp = pressure_drop_hpa(step["wind"]) * (1 - np.exp(-x))
    return u, v, dp


def _drag(w: np.ndarray) -> np.ndarray:
    """Sea-surface drag coefficient: rises with wind, levels off in hurricane winds (Powell et al. 2003)."""
    return np.clip((0.49 + 0.065 * w) * 1e-3, 1.1e-3, 2.4e-3)


def _motion(steps: list[dict[str, Any]], i: int) -> tuple[float, float]:
    a, b = steps[max(0, i - 1)], steps[min(len(steps) - 1, i + 1)]
    hours = (b["time"] - a["time"]).total_seconds() / 3600
    if hours <= 0:
        return 0.0, 0.0
    k = 111.2 * math.cos(math.radians(a["lat"]))
    return ((((b["lon"] - a["lon"] + 180) % 360) - 180) * k / hours / 3.6, (b["lat"] - a["lat"]) * 111.2 / hours / 3.6)


def peak_surge(project_root: Path, steps: list[dict[str, Any]], wind_scale: float = WIND_SCALE) -> dict[str, np.ndarray] | None:
    """Highest estimated surge (m) at each stretch of coast near the track, with when it peaks."""
    g = grid(project_root)
    strong = [s for s in steps if s["wind"] >= 30]
    if g is None or not strong:
        return None
    lats = [s["lat"] for s in strong]
    lons = np.array([s["lon"] for s in strong])
    ref = lons[0]
    rel = ((lons - ref + 180) % 360) - 180
    pad = 3.2
    bbox = (ref + rel.min() - pad, max(-80.0, min(lats) - pad), ref + rel.max() + pad, min(80.0, max(lats) + pad))
    cells = coast_cells(g, bbox)
    n = len(cells["lat"])
    if n == 0:
        return None
    tlat, tlon, depth = transects(g, cells)
    valid = np.isfinite(depth)
    dl = TRANSECT_STEP_KM * 1000.0
    best = np.full(n, -np.inf)
    best_wind = np.zeros(n)
    best_pres = np.zeros(n)
    when = np.full(n, -1, dtype=np.int32)
    for i, s in enumerate(steps):
        if s["wind"] < 30:
            continue
        k = 111.2 * math.cos(math.radians(s["lat"]))
        near = np.hypot((((cells["lon"] - s["lon"] + 180) % 360) - 180) * k, (cells["lat"] - s["lat"]) * 111.2) < 450
        if not near.any():
            continue
        idx = np.nonzero(near)[0]
        motion = _motion(steps, i)
        u, v, _ = vortex(s, motion, tlat[idx], tlon[idx])
        w = np.hypot(u, v)
        # Stress towards the coast = against the offshore direction.
        onshore = -(u * cells["ox"][idx, None] + v * cells["oy"][idx, None])
        tau = RHO_AIR * _drag(w) * w * onshore
        wind_part = np.nansum(np.where(valid[idx], tau / (RHO_SEA * G * depth[idx]) * dl, 0.0), axis=1) * wind_scale
        _, _, dp = vortex(s, motion, cells["lat"][idx], cells["lon"][idx])
        pres_part = 0.0099 * dp
        total = wind_part + pres_part
        better = total > best[idx]
        sel = idx[better]
        best[sel] = total[better]
        best_wind[sel] = wind_part[better]
        best_pres[sel] = pres_part[better]
        when[sel] = i
    hit = when >= 0
    return {"lat": cells["lat"][hit], "lon": cells["lon"][hit], "surge": np.maximum(best[hit], 0.0),
            "wind_part": best_wind[hit], "pressure_part": best_pres[hit], "step": when[hit]}


def _level(m: float) -> tuple[str, str] | None:
    for lo, name, effect in LEVELS:
        if m >= lo:
            return name, effect
    return None


_cache: dict[tuple, dict[str, Any]] = {}


def storm_surge(project_root: Path, points: list[dict[str, Any]], *, now: datetime | None = None, label: str = "",
                wind_scale: float = WIND_SCALE) -> dict[str, Any]:
    """Peak surge estimate along a track (list of {time, latitude, longitude, wind_kt}); cached per track."""
    key = (label, wind_scale, now.strftime("%Y%m%d%H") if now else None,
           tuple((str(p.get("time")), p.get("latitude"), p.get("longitude"), p.get("wind_kt")) for p in points))
    with _lock:
        if key in _cache:
            return _cache[key]
    out = _storm_surge(project_root, points, now=now, label=label, wind_scale=wind_scale)
    with _lock:
        _cache[key] = out
        while len(_cache) > 64:
            _cache.pop(next(iter(_cache)))
    return out


def _storm_surge(project_root: Path, points: list[dict[str, Any]], *, now: datetime | None, label: str,
                 wind_scale: float) -> dict[str, Any]:
    points = sorted((p for p in points if p.get("latitude") is not None and p.get("longitude") is not None and p.get("time")),
                    key=lambda p: _t(p["time"]))
    if len(points) < 2:
        return {"status": "NO_TRACK"}
    if grid(project_root) is None:
        return {"status": "UNAVAILABLE", "reason": "The sea-depth grid is missing (scripts/catalog/build_depth_grid.py)."}
    steps = _steps(points)
    res = peak_surge(project_root, steps, wind_scale)
    method = ("Low pressure lifting the sea plus wind piling water against the coast over the local sea floor "
              "(NOAA ETOPO 2022 depths, 0.1 degree), from a modelled wind field along the track. "
              "Leaves out waves, tides, rivers and bay shapes, so treat it as a rough guide; follow official surge warnings.")
    if res is None or not len(res["surge"]) or float(res["surge"].max()) < 0.2:
        return {"status": "OK", "label": label, "peak_m": 0.0, "coast": [], "towns": [], "levels": [], "method": method,
                "message": "The track does not bring strong onshore winds to a coast, so no meaningful surge is expected."}
    surge = res["surge"]
    ref = now
    # Coast points for the map (strongest first, thinned).
    order = np.argsort(-surge)
    coast = [{"latitude": round(float(res["lat"][j]), 3), "longitude": round(float(res["lon"][j]), 3),
              "surge_m": round(float(surge[j]), 2)} for j in order if surge[j] >= 0.3][:1500]
    # Coastal towns: nearest coast point within 20 km (surge runs up river mouths and deltas).
    T = towns(project_root)
    west, east = float(res["lon"].min()) - 0.2, float(res["lon"].max()) + 0.2
    south, north = float(res["lat"].min()) - 0.2, float(res["lat"].max()) + 0.2
    cand = np.nonzero((T["lat"] >= south) & (T["lat"] <= north) & (T["lon"] >= west) & (T["lon"] <= east))[0]
    rows = []
    strong = surge >= 0.5
    if cand.size and strong.any():
        from scipy.spatial import cKDTree

        cl = np.radians(res["lat"][strong])
        cx = np.column_stack([np.cos(cl) * np.cos(np.radians(res["lon"][strong])), np.cos(cl) * np.sin(np.radians(res["lon"][strong])), np.sin(cl)])
        tl = np.radians(T["lat"][cand])
        tx = np.column_stack([np.cos(tl) * np.cos(np.radians(T["lon"][cand])), np.cos(tl) * np.sin(np.radians(T["lon"][cand])), np.sin(tl)])
        dist, nearest = cKDTree(cx).query(tx, distance_upper_bound=TOWN_KM / 6371)
        sub_idx = np.nonzero(strong)[0]
        for t_i, (d_i, n_i) in enumerate(zip(dist, nearest)):
            if not np.isfinite(d_i):
                continue
            j = sub_idx[n_i]
            rows.append((cand[t_i], j))
    town_rows = []
    people_by_level = {name: 0 for _, name, _ in LEVELS}
    for ti, j in rows:
        lvl = _level(float(surge[j]))
        if lvl:
            people_by_level[lvl[0]] += int(T["pop"][ti])
    rows.sort(key=lambda r: (-surge[r[1]], -T["pop"][r[0]]))
    seen = set()
    for ti, j in rows:
        name = str(T["name"][ti])
        if name in seen:
            continue
        seen.add(name)
        t_peak = steps[int(res["step"][j])]["time"]
        lvl = _level(float(surge[j]))
        town_rows.append({"name": name, "country": str(T["cc"][ti]), "population": int(T["pop"][ti]),
                          "latitude": float(T["lat"][ti]), "longitude": float(T["lon"][ti]),
                          "surge_m": round(float(surge[j]), 1), "low_m": round(float(surge[j]) * 0.6, 1),
                          "high_m": round(float(surge[j]) * 1.5, 1), "level": lvl[0] if lvl else "Low",
                          "peak_time": t_peak.strftime("%Y-%m-%dT%H:%MZ"),
                          "hours_until_peak": round((t_peak - ref).total_seconds() / 3600, 1) if ref else None})
        if len(town_rows) >= 12:
            break
    top = int(order[0])
    peak_step = steps[int(res["step"][top])]
    levels = []
    for lo, name, effect in LEVELS:
        km = float((surge >= lo).sum()) * 11.1  # coast cells are about 11 km apart
        if km:
            # Half a metre floods the shore, not whole towns, so people are counted from 1 m up.
            people = people_by_level[name] if lo >= 1.0 else None
            levels.append({"level": name, "from_m": lo, "effect": effect, "coast_km": round(km), "people": people,
                           "people_text": _fmt_people(people) if people is not None else None})
    return {"status": "OK", "label": label,
            "peak_m": round(float(surge[top]), 1), "peak_low_m": round(float(surge[top]) * 0.6, 1),
            "peak_high_m": round(float(surge[top]) * 1.5, 1),
            "peak_place": {"latitude": float(res["lat"][top]), "longitude": float(res["lon"][top]),
                           "time": peak_step["time"].strftime("%Y-%m-%dT%H:%MZ"),
                           "wind_part_m": round(float(res["wind_part"][top]), 2),
                           "pressure_part_m": round(float(res["pressure_part"][top]), 2)},
            "levels": levels, "towns": town_rows, "coast": coast, "method": method,
            "accuracy": ACCURACY}


# From scripts/ml/calibrate_surge.py on the CALIBRATION storms (one scale fitted to the same 15
# storms, so this flatters the model a little). Haiyan's 6 m in the narrow Leyte Gulf is estimated
# at 2 m: bays smaller than the 11 km grid squeeze water higher than this can see.
ACCURACY: dict[str, Any] = {"storms": 15, "mean_error_m": 1.0, "typical_factor": 1.35, "within_half_pct": 80,
                            "text": "Checked on 15 well-known storms (Katrina, Ian, Sidr, Amphan, Fani...): usually within "
                                    "a third of the measured peak; off by about 1 m on average. Narrow bays can be much higher.",
                            # (storm, measured peak m, estimated peak m) at WIND_SCALE 0.8
                            "checked": [("Katrina 2005", 8.5, 8.4), ("Laura 2020", 5.2, 5.2), ("Ian 2022", 4.5, 4.7),
                                        ("Michael 2018", 4.7, 3.6), ("Helene 2024", 4.6, 5.8), ("Idalia 2023", 3.0, 4.6),
                                        ("Milton 2024", 3.0, 2.7), ("Harvey 2017", 2.0, 3.4), ("Haiyan 2013", 6.0, 2.0),
                                        ("Sidr 2007", 5.5, 6.8), ("Nargis 2008", 4.0, 2.8), ("Amphan 2020", 4.0, 4.5),
                                        ("Mocha 2023", 3.0, 1.9), ("Fani 2019", 1.5, 1.8), ("Hudhud 2014", 1.4, 0.9)]}
