"""India district track-proximity screening from historical track-error rings.

This is geographic exposure context, not a wind/rain hazard or district risk model.
"""
from __future__ import annotations

import gzip
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

EARTH_KM = 6371.0088
ADM1_FILE = "geoBoundaries-IND-ADM1_simplified.geojson.gz"
ADM2_FILE = "geoBoundaries-IND-ADM2_simplified.geojson.gz"
BOUNDARY_YEAR = "2021"


def _read(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def _polygons(geometry: dict[str, Any]) -> Iterable[list[list[list[float]]]]:
    kind, coordinates = geometry.get("type"), geometry.get("coordinates", [])
    if kind == "Polygon":
        yield coordinates
    elif kind == "MultiPolygon":
        yield from coordinates


def _ring_contains(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    if len(ring) < 3:
        return False
    x0, y0 = ring[-1][0], ring[-1][1]
    for point in ring:
        x1, y1 = point[0], point[1]
        if (y1 > lat) != (y0 > lat):
            crossing = (x0 - x1) * (lat - y1) / (y0 - y1) + x1
            if lon < crossing:
                inside = not inside
        x0, y0 = x1, y1
    return inside


def _polygon_contains(lon: float, lat: float, polygon: list[list[list[float]]]) -> bool:
    return bool(polygon) and _ring_contains(lon, lat, polygon[0]) and not any(
        _ring_contains(lon, lat, hole) for hole in polygon[1:])


def _segment_distance_km(lon: float, lat: float, a: list[float], b: list[float]) -> float:
    scale_x = 111.195 * max(0.15, math.cos(math.radians(lat)))
    px, py = (lon - a[0]) * scale_x, (lat - a[1]) * 111.195
    bx, by = (b[0] - a[0]) * scale_x, (b[1] - a[1]) * 111.195
    denominator = bx * bx + by * by
    fraction = 0.0 if denominator == 0 else max(0.0, min(1.0, (px * bx + py * by) / denominator))
    return math.hypot(px - fraction * bx, py - fraction * by)


def _distance_to_feature(lon: float, lat: float, feature: dict[str, Any]) -> float:
    best = math.inf
    for polygon in _polygons(feature.get("geometry") or {}):
        if _polygon_contains(lon, lat, polygon):
            return 0.0
        for ring in polygon:
            for index in range(1, len(ring)):
                best = min(best, _segment_distance_km(lon, lat, ring[index - 1], ring[index]))
    return best


def _bounds(feature: dict[str, Any]) -> tuple[float, float, float, float]:
    coords: list[tuple[float, float]] = []
    def visit(node: Any) -> None:
        if isinstance(node, list) and len(node) >= 2 and isinstance(node[0], (int, float)) and isinstance(node[1], (int, float)):
            coords.append((float(node[0]), float(node[1])))
        elif isinstance(node, list):
            for child in node:
                visit(child)
    visit((feature.get("geometry") or {}).get("coordinates", []))
    if not coords:
        return (0.0, 0.0, 0.0, 0.0)
    return min(x for x, _ in coords), min(y for _, y in coords), max(x for x, _ in coords), max(y for _, y in coords)


def _point_in_feature(lon: float, lat: float, feature: dict[str, Any]) -> bool:
    return any(_polygon_contains(lon, lat, polygon) for polygon in _polygons(feature.get("geometry") or {}))


def _representative_point(feature: dict[str, Any]) -> tuple[float, float] | None:
    polygons = list(_polygons(feature.get("geometry") or {}))
    if not polygons:
        return None
    ring = max((polygon[0] for polygon in polygons if polygon), key=len, default=[])
    if not ring:
        return None
    lon = sum(point[0] for point in ring[:-1] or ring) / len(ring[:-1] or ring)
    lat = sum(point[1] for point in ring[:-1] or ring) / len(ring[:-1] or ring)
    if any(_polygon_contains(lon, lat, polygon) for polygon in polygons):
        return lon, lat
    bbox = _bounds(feature)
    center = ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    if any(_polygon_contains(*center, polygon) for polygon in polygons):
        return center
    # A boundary vertex nudged toward the ring average is reliable for the
    # mostly convex administrative shapes in this simplified dataset.
    point = ring[0]
    return (point[0] * .99 + lon * .01, point[1] * .99 + lat * .01)


@lru_cache(maxsize=4)
def _admin2_index(root: str) -> list[tuple[dict[str, Any], tuple[float, float, float, float], str | None]]:
    base = Path(root) / "cycloneai" / "resources"
    adm2 = _read(base / ADM2_FILE).get("features", [])
    adm1 = _read(base / ADM1_FILE).get("features", [])
    state_index = [(feature, _bounds(feature)) for feature in adm1]
    result = []
    for feature in adm2:
        bbox = _bounds(feature)
        representative = _representative_point(feature)
        parent = None
        if representative:
            lon, lat = representative
            for state, state_box in state_index:
                if state_box[0] <= lon <= state_box[2] and state_box[1] <= lat <= state_box[3] and _point_in_feature(lon, lat, state):
                    parent = state.get("properties", {}).get("shapeName")
                    break
        result.append((feature, bbox, str(parent) if parent else None))
    return result


def district_track_proximity(forecast: dict[str, Any], project_root: str | Path) -> dict[str, Any]:
    """Find ADM2 polygons touched by pooled empirical forecast-error circles."""
    points = forecast.get("horizons", [])
    if not any(35 <= float(p.get("predicted_longitude", -1000)) <= 105 and
               -5 <= float(p.get("predicted_latitude", -1000)) <= 32 for p in points):
        return {"status": "OUTSIDE INDIA BOUNDARY COVERAGE", "method": "India-only ADM2 coverage.",
                "boundary_year": BOUNDARY_YEAR, "districts": [], "operational_guidance": False}
    district_index = _admin2_index(str(Path(project_root).resolve()))
    districts = [item[0] for item in district_index]
    boundary_count = len(districts)

    best_by_district: dict[str, dict[str, Any]] = {}
    for point in forecast.get("horizons", []):
        try:
            lon, lat = float(point["predicted_longitude"]), float(point["predicted_latitude"])
            radius = float((point.get("uncertainty") or {}).get("p80_radius_km"))
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(radius) or radius <= 0:
            continue
        lat_delta = radius / 110.0
        lon_delta = radius / (110.0 * max(.15, math.cos(math.radians(lat))))
        lead = int(point["horizon_hours"])
        for feature, box, state_name in district_index:
            if box[0] > lon + lon_delta or box[2] < lon - lon_delta or box[1] > lat + lat_delta or box[3] < lat - lat_delta:
                continue
            distance = _distance_to_feature(lon, lat, feature)
            if distance > radius:
                continue
            props = feature.get("properties", {})
            shape_id = str(props.get("shapeID", ""))
            row = {"district": props.get("shapeName") or shape_id,
                   "state": state_name, "nearest_forecast_lead_hours": lead,
                   "distance_from_predicted_center_km": round(distance, 1),
                   "historical_p80_error_radius_km": round(radius, 1),
                   "status": "WITHIN_HISTORICAL_TRACK_ERROR_REFERENCE"}
            old = best_by_district.get(shape_id)
            if old is None or distance - radius < old["distance_from_predicted_center_km"] - old["historical_p80_error_radius_km"]:
                best_by_district[shape_id] = row

    results = sorted(best_by_district.values(),
                     key=lambda row: (row["nearest_forecast_lead_hours"], row["distance_from_predicted_center_km"]))
    return {"status": "TRACK PROXIMITY SCREEN · INDIA ADM2",
            "method": "District polygon intersects a pooled historical P80 track-error circle at one or more forecast lead points.",
            "boundary_source": "geoBoundaries gbOpen IND ADM2 / ADM1",
            "boundary_year": BOUNDARY_YEAR, "boundary_district_count": boundary_count,
            "districts": results,
            "limitations": ["This is track proximity only, not a cyclone-risk, damage, wind-radius, rainfall, or landfall estimate.",
                "P80 circles are pooled retrospective track-error references, not calibrated per-storm probabilities.",
                "District boundaries represent 2021 geography and may not match current district splits.",
                "District population, shelters, infrastructure, and local hazard fields are not included."],
            "operational_guidance": False}
