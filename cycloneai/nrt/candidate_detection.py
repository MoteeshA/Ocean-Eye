"""Explainable, experimental organized-convection candidate screening.

This is a cloud-organization screen, not a tropical-cyclone classifier. It
does not produce a probability, intensity, or forecast.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

import numpy as np
from scipy import ndimage

METHOD_VERSION = "scc-screen-0.1.0"
COLD_THRESHOLDS_K = (235.0, 250.0)
MIN_AREA_KM2 = 12_000.0
MIN_COLD_CORE_KM2 = 2_000.0
MATCH_RADIUS_KM = 350.0
OFFICIAL_MATCH_RADIUS_KM = 250.0
OFFICIAL_MATCH_TIME_HOURS = 3.0


def great_circle_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians((lon2 - lon1 + 180) % 360 - 180)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1.0, math.sqrt(a)))


def _cell_area_km2(lat: np.ndarray, lon: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Approximate each curvilinear cell area from adjacent geolocation steps."""
    lat_n = np.roll(lat, -1, axis=0); lon_n = np.roll(lon, -1, axis=0)
    lat_e = np.roll(lat, -1, axis=1); lon_e = np.roll(lon, -1, axis=1)
    dy = np.hypot((lat_n - lat) * 111.195, (lon_n - lon) * 111.195 * np.cos(np.deg2rad(lat)))
    dx = np.hypot((lat_e - lat) * 111.195, (lon_e - lon) * 111.195 * np.cos(np.deg2rad(lat)))
    area = dy * dx
    good = valid & np.isfinite(area) & (area > 0.01) & (area < 10_000)
    fallback = float(np.nanmedian(area[good])) if np.any(good) else 16.0
    area[~good] = fallback
    return np.clip(area, 0.01, 10_000)


def _sector_coverage(y: np.ndarray, x: np.ndarray, cy: float, cx: float) -> float:
    if len(x) < 8:
        return 0.0
    angles = (np.arctan2(y - cy, x - cx) + 2 * np.pi) % (2 * np.pi)
    return float(np.unique(np.floor(angles / (2 * np.pi / 8)).astype(int)).size / 8)


def detect_frame(bt: np.ndarray, latitude: np.ndarray, longitude: np.ndarray,
                 observation_time: str | None = None, source: str = "INSAT-3DS TIR1") -> list[dict[str, Any]]:
    """Find cold cloud clusters and rank their measurable organization.

    Pixels are connected at 250 K; a nested 235 K cold-core fraction,
    geodesic area, normalized compactness, sector coverage, and cold-core
    centroid offset form a 0..1 *organization score* (not probability).
    These hand-set screens require sensor-specific validation before use.
    """
    bt = np.asarray(bt, dtype=np.float32)
    lat, lon = np.asarray(latitude, dtype=np.float32), np.asarray(longitude, dtype=np.float32)
    if bt.ndim != 2 or lat.shape != bt.shape or lon.shape != bt.shape:
        raise ValueError("brightness temperature and latitude/longitude must be matching 2D arrays")
    valid = np.isfinite(bt) & np.isfinite(lat) & np.isfinite(lon)
    valid &= (lat >= -5) & (lat <= 32) & (lon >= 35) & (lon <= 105)
    if valid.sum() < 100:
        return []
    area = _cell_area_km2(lat, lon, valid)
    labels, count = ndimage.label(valid & (bt <= COLD_THRESHOLDS_K[1]), structure=np.ones((3, 3), dtype=np.uint8))
    result = []
    for label in range(1, count + 1):
        ys, xs = np.where(labels == label)
        pix_area = area[ys, xs]
        area_km2 = float(pix_area.sum())
        if area_km2 < MIN_AREA_KM2:
            continue
        cold = bt[ys, xs] <= COLD_THRESHOLDS_K[0]
        cold_area = float(pix_area[cold].sum())
        if cold_area < MIN_COLD_CORE_KM2:
            continue
        weights = pix_area * np.maximum(0.1, (250.0 - bt[ys, xs]) / 35.0)
        cy = float(np.average(lat[ys, xs], weights=weights)); cx = float(np.average(lon[ys, xs], weights=weights))
        if not (-5 <= cy <= 32 and 35 <= cx <= 105):
            continue
        perim = int(np.count_nonzero(labels[ys, xs] != labels[np.clip(ys - 1, 0, bt.shape[0]-1), xs]) +
                    np.count_nonzero(labels[ys, xs] != labels[np.clip(ys + 1, 0, bt.shape[0]-1), xs]) +
                    np.count_nonzero(labels[ys, xs] != labels[ys, np.clip(xs - 1, 0, bt.shape[1]-1)]) +
                    np.count_nonzero(labels[ys, xs] != labels[ys, np.clip(xs + 1, 0, bt.shape[1]-1)]))
        compactness = float(np.clip(4 * np.pi * len(xs) / max(1, perim**2), 0, 1))
        coverage = _sector_coverage(ys, xs, float(np.mean(ys)), float(np.mean(xs)))
        core_offset = float(np.hypot(np.mean(ys[cold]) - np.mean(ys), np.mean(xs[cold]) - np.mean(xs))) if cold.any() else 1.0
        radius = math.sqrt(len(xs) / math.pi)
        core_concentricity = float(np.clip(1 - core_offset / max(radius, 1), 0, 1))
        cold_fraction = float(cold_area / area_km2)
        # Each term is interpretable and bounded; weights are provisional.
        score = float(0.35 * min(area_km2 / 100_000, 1) + 0.30 * min(cold_fraction / 0.55, 1) +
                      0.20 * compactness + 0.10 * coverage + 0.05 * core_concentricity)
        result.append({"center_lat": cy, "center_lon": cx, "observation_time": observation_time,
                       "cloud_top_min_temperature_kelvin": float(np.min(bt[ys, xs])),
                       "organization_metrics": {"cloud_area_km2_approx": round(area_km2, 1),
                           "cold_core_area_km2_approx": round(cold_area, 1), "cold_core_fraction": round(cold_fraction, 4),
                           "compactness_4piA_over_P2_pixel_proxy": round(compactness, 4),
                           "eight_sector_coverage": round(coverage, 4), "core_concentricity_proxy": round(core_concentricity, 4),
                           "pixel_count": int(len(xs))},
                       "organization_score": round(score, 4), "status": "EXPERIMENTAL_CANDIDATE",
                       "source": source, "detection_method_version": METHOD_VERSION})
    return sorted(result, key=lambda c: c["organization_score"], reverse=True)


def link_frames(frames: list[dict[str, Any]], max_gap_hours: float = 2.0) -> list[dict[str, Any]]:
    """Link observed frame candidates by nearest center, without interpolation."""
    if not frames:
        return []
    latest_time=max(frame["observation_time"] for frame in frames)
    tracks: list[list[dict[str, Any]]] = []
    for frame in sorted(frames, key=lambda f: f["observation_time"]):
        now = datetime.fromisoformat(frame["observation_time"].replace("Z", "+00:00"))
        used: set[int] = set()
        for candidate in frame.get("candidates", []):
            options = []
            for i, track in enumerate(tracks):
                prev = track[-1]
                then = datetime.fromisoformat(prev["observation_time"].replace("Z", "+00:00"))
                hours = abs((now - then).total_seconds()) / 3600
                if i not in used and 0 < hours <= max_gap_hours:
                    options.append((great_circle_km(candidate["center_lat"], candidate["center_lon"], prev["center_lat"], prev["center_lon"]), i))
            if options and min(options)[0] <= MATCH_RADIUS_KM:
                _, i = min(options); tracks[i].append(candidate); used.add(i)
            else:
                tracks.append([candidate]); used.add(len(tracks)-1)
    out = []
    for track in tracks:
        if track[-1]["observation_time"] != latest_time:
            continue
        latest = track[-1]
        item = dict(latest)
        item["candidate_id"] = f"scc:{item['observation_time']}:{item['center_lat']:.2f}:{item['center_lon']:.2f}"
        item["persistence_frames"] = len(track)
        item["observed_frame_times"] = [x["observation_time"] for x in track]
        item["observed_centers"] = [{"observation_time":x["observation_time"],"latitude":x["center_lat"],"longitude":x["center_lon"]} for x in track]
        item["persistence_label"] = "PERSISTENT IN OBSERVED FRAMES" if len(track) > 1 else "SINGLE OBSERVATION — LOWER RELIABILITY"
        if len(track) > 1:
            first = track[0]; a = datetime.fromisoformat(first["observation_time"].replace("Z", "+00:00")); b = datetime.fromisoformat(latest["observation_time"].replace("Z", "+00:00"))
            hours = max((b-a).total_seconds()/3600, 1e-6)
            item["observed_motion_km_per_hour"] = round(great_circle_km(first["center_lat"], first["center_lon"], latest["center_lat"], latest["center_lon"])/hours, 2)
        out.append(item)
    return sorted(out, key=lambda c: c["organization_score"], reverse=True)


def match_official(candidate: dict[str, Any], fixes: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach a fresh official fix only when both documented tolerances pass."""
    obs = datetime.fromisoformat(candidate["observation_time"].replace("Z", "+00:00"))
    for fix in fixes:
        if fix.get("status") != "CURRENT" or fix.get("source_status") != "VALIDATED":
            continue
        time_value = fix.get("observation_time") or fix.get("timestamp")
        if not time_value:
            continue
        try:
            dt = datetime.fromisoformat(time_value.replace("Z", "+00:00"))
            dist = great_circle_km(candidate["center_lat"], candidate["center_lon"], float(fix["latitude"]), float(fix["longitude"]))
        except (ValueError, TypeError, KeyError):
            continue
        delta = abs((obs - dt).total_seconds()) / 3600
        if delta <= OFFICIAL_MATCH_TIME_HOURS and dist <= OFFICIAL_MATCH_RADIUS_KM:
            is_cyclone=fix.get("category") == "TROPICAL_CYCLONE"
            return {"verification_status": "OFFICIAL CYCLONE — CANDIDATE MATCHED" if is_cyclone else "OFFICIAL FIX — CANDIDATE MATCHED", "official_fix": fix,
                    "match_distance_km": round(dist, 1), "match_time_difference_hours": round(delta, 2)}
    return {"verification_status": "CYCLONEAI EXPERIMENTAL CANDIDATE — NOT OFFICIALLY CONFIRMED", "official_fix": None,
            "match_tolerance": {"distance_km": OFFICIAL_MATCH_RADIUS_KM, "time_hours": OFFICIAL_MATCH_TIME_HOURS}}
