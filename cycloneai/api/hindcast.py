"""AI-vs-reality hindcasts: run the track model from any point of an archived IBTrACS storm.

The model only sees the four six-hourly fixes up to the chosen time; the rest of the
archived track is used afterwards to score each forecast lead.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cycloneai.models.global_track import forecast as track_forecast

from .catalog import storm_detail


def _t(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(((lon2 - lon1 + 180) % 360) - 180)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def _at(track: list[dict[str, Any]], when: datetime) -> dict[str, float] | None:
    """Observed position at a time, linearly interpolated between neighbouring fixes (max 6 h gap)."""
    for a, b in zip(track, track[1:]):
        ta, tb = _t(a["timestamp"]), _t(b["timestamp"])
        if ta <= when <= tb and (tb - ta) <= timedelta(hours=6, minutes=30):
            f = 0.0 if tb == ta else (when - ta) / (tb - ta)
            dlon = ((b["longitude"] - a["longitude"] + 180) % 360) - 180
            lon = ((a["longitude"] + dlon * f + 180) % 360) - 180
            return {"latitude": a["latitude"] + (b["latitude"] - a["latitude"]) * f, "longitude": lon}
    return None


def _six_hourly(track: list[dict[str, Any]], anchor_index: int) -> list[dict[str, Any]] | None:
    """Four fixes exactly 6 h apart ending at the anchor fix (main synoptic hours only)."""
    anchor = track[anchor_index]
    t0 = _t(anchor["timestamp"])
    by_time = {_t(p["timestamp"]): p for p in track[: anchor_index + 1]}
    picked = []
    for back in (18, 12, 6, 0):
        p = by_time.get(t0 - timedelta(hours=back))
        if p is None:
            return None
        picked.append(p)
    return picked


def eligible_anchors(track: list[dict[str, Any]]) -> list[int]:
    return [i for i, p in enumerate(track) if _t(p["timestamp"]).hour % 6 == 0 and _six_hourly(track, i)]


def hindcast(project_root: str | Path, sid: str, index: int | None = None) -> dict[str, Any]:
    storm = storm_detail(project_root, sid)
    track = storm["track"]
    anchors = eligible_anchors(track)
    if not anchors:
        raise ValueError("This storm has no stretch of four six-hourly fixes to start a forecast from")
    if index is None:
        index = anchors[len(anchors) // 3]
    else:
        index = min(anchors, key=lambda a: (abs(a - index), -a))
    fixes = [{"observation_time": p["timestamp"], "latitude": p["latitude"], "longitude": p["longitude"],
              "wind_kt": p.get("windKt")} for p in _six_hourly(track, index)]
    result = track_forecast(fixes, project_root, issued_at=_t(track[index]["timestamp"]))
    leads = []
    for h, cv in zip(result["horizons"], result["constant_velocity_horizons"]):
        actual = _at(track, _t(h["valid_time"]))
        row = {"horizon_hours": h["horizon_hours"], "valid_time": h["valid_time"],
               "ai": {"latitude": h["predicted_latitude"], "longitude": h["predicted_longitude"]},
               "baseline": {"latitude": cv["predicted_latitude"], "longitude": cv["predicted_longitude"]},
               "p80_radius_km": h["uncertainty"]["p80_radius_km"], "actual": actual,
               "ai_error_km": None, "baseline_error_km": None, "inside_p80": None}
        if actual:
            row["ai_error_km"] = round(_km(actual["latitude"], actual["longitude"], h["predicted_latitude"], h["predicted_longitude"]), 1)
            row["baseline_error_km"] = round(_km(actual["latitude"], actual["longitude"], cv["predicted_latitude"], cv["predicted_longitude"]), 1)
            row["inside_p80"] = row["ai_error_km"] <= h["uncertainty"]["p80_radius_km"]
        leads.append(row)
    scored = [r for r in leads if r["ai_error_km"] is not None]
    wins = sum(1 for r in scored if r["ai_error_km"] < r["baseline_error_km"])
    return {"storm_id": sid, "storm_name": storm.get("name"), "anchor_index": index, "anchor_time": track[index]["timestamp"],
            "eligible_anchors": anchors, "input_fixes": fixes, "leads": leads,
            "summary": {"scored_leads": len(scored), "ai_beats_baseline": wins,
                        "mean_ai_error_km": round(sum(r["ai_error_km"] for r in scored) / len(scored), 1) if scored else None,
                        "mean_baseline_error_km": round(sum(r["baseline_error_km"] for r in scored) / len(scored), 1) if scored else None},
            "model_id": result["model_id"], "model_version": result["model_version"],
            "caveat": ("Hindcast on an archived track. The model sees only the four fixes up to the start time. "
                       "Storms before the model's training cut-off may have been in its training data.")}


LANDMARK_STORMS = (
    "2020136N10088", "2019116N02090", "2013281N12098", "2014279N11096", "2007314N10093", "2008117N11090",
    "2007151N14072", "2021133N10071", "2023129N08091", "2013306N07162", "2005236N23285", "2019063S18038",
)
_benchmark_cache: dict[str, Any] = {}


def benchmark(project_root: str | Path, storms: tuple[str, ...] = LANDMARK_STORMS) -> dict[str, Any]:
    """Hindcast every eligible six-hourly start point of each landmark storm and pool the errors by lead."""
    key = str(Path(project_root).resolve())
    if key in _benchmark_cache:
        return _benchmark_cache[key]
    disk = Path(project_root) / "data" / "nrt_cache" / "hindcast_benchmark.json"
    try:
        if disk.is_file():
            cached = json.loads(disk.read_text())
            if cached.get("storm_ids") == list(storms):
                _benchmark_cache[key] = cached
                return cached
    except (OSError, ValueError):
        pass
    pooled: dict[int, dict[str, list[float]]] = {}
    per_storm = []
    for sid in storms:
        try:
            storm = storm_detail(project_root, sid)
        except KeyError:
            continue
        ai_24, cv_24, runs = [], [], 0
        for index in eligible_anchors(storm["track"]):
            try:
                result = hindcast(project_root, sid, index)
            except ValueError:
                continue
            runs += 1
            for lead in result["leads"]:
                if lead["ai_error_km"] is None:
                    continue
                bucket = pooled.setdefault(lead["horizon_hours"], {"ai": [], "cv": [], "in": []})
                bucket["ai"].append(lead["ai_error_km"])
                bucket["cv"].append(lead["baseline_error_km"])
                bucket["in"].append(1.0 if lead["inside_p80"] else 0.0)
                if lead["horizon_hours"] == 24:
                    ai_24.append(lead["ai_error_km"])
                    cv_24.append(lead["baseline_error_km"])
        if runs:
            per_storm.append({"storm_id": sid, "name": (storm.get("name") or "").title(), "season": storm.get("season"),
                              "forecasts": runs, "ai_24h_mean_km": round(sum(ai_24) / len(ai_24), 1) if ai_24 else None,
                              "baseline_24h_mean_km": round(sum(cv_24) / len(cv_24), 1) if cv_24 else None})
    leads = []
    for hours in sorted(pooled):
        b = pooled[hours]
        n = len(b["ai"])
        leads.append({"horizon_hours": hours, "cases": n,
                      "ai_mean_km": round(sum(b["ai"]) / n, 1), "baseline_mean_km": round(sum(b["cv"]) / n, 1),
                      "ai_median_km": round(sorted(b["ai"])[n // 2], 1),
                      "ai_better_share": round(sum(1 for a, c in zip(b["ai"], b["cv"]) if a < c) / n, 2),
                      "inside_p80_share": round(sum(b["in"]) / n, 2)})
    out = {"storms": per_storm, "leads": leads, "forecast_count": sum(s["forecasts"] for s in per_storm),
           "method": ("Every six-hourly start point of 12 landmark cyclones in IBTrACS; the model sees four fixes, "
                      "errors are great-circle distances to the archived position. Baseline is straight-line extrapolation "
                      "of the last six hours. Some storms may overlap the model's training years.")}
    out["storm_ids"] = list(storms)
    _benchmark_cache[key] = out
    try:
        disk.parent.mkdir(parents=True, exist_ok=True)
        disk.write_text(json.dumps(out))
    except OSError:
        pass
    return out
