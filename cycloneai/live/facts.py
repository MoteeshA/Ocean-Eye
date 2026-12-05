"""Plain-language facts about a live storm, computed from agency data.

Small local language models misread raw coordinates (for example inferring the
wrong direction of motion). Giving them the agency's own movement, trend and
forecast as short sentences keeps chat answers accurate and grounded.
"""
from __future__ import annotations

from typing import Any

COMPASS = ["north", "north-northeast", "northeast", "east-northeast", "east", "east-southeast",
           "southeast", "south-southeast", "south", "south-southwest", "southwest", "west-southwest",
           "west", "west-northwest", "northwest", "north-northwest"]


def compass(deg: float | None) -> str | None:
    if deg is None:
        return None
    return COMPASS[round((deg % 360) / 22.5) % 16]


def _pos(lat: float, lon: float) -> str:
    lon = ((lon + 180) % 360) - 180
    return f"{abs(lat):.1f}°{'S' if lat < 0 else 'N'} {abs(lon):.1f}°{'W' if lon < 0 else 'E'}"


def storm_facts(storm: dict[str, Any]) -> dict[str, Any]:
    cur = storm["current"]
    agency = storm["agency"]["code"]
    name = storm["name"].title()
    facts: list[str] = []
    facts.append(f"{name} ({storm['code']}) is an active tropical cyclone in the {storm['basin']['label']}, "
                 f"tracked by {storm['agency']['name']} ({agency}).")
    wind = cur.get("wind_kt")
    facts.append(f"At the latest {agency} fix ({cur['time']}) it was at {_pos(cur['latitude'], cur['longitude'])} "
                 f"with maximum sustained winds of {wind} kt ({round(wind * 1.852)} km/h, 1-minute average)"
                 + (f" and gusts to {cur['gust_kt']} kt" if cur.get("gust_kt") else "") + "."
                 if wind is not None else
                 f"At the latest {agency} fix ({cur['time']}) it was at {_pos(cur['latitude'], cur['longitude'])}.")
    facts.append(f"Intensity category: {storm['category']['label']} (Saffir-Simpson scale on 1-minute wind).")
    direction = compass(cur.get("movement_dir_deg"))
    if direction and cur.get("movement_speed_kt") is not None:
        facts.append(f"It is moving toward the {direction} ({cur['movement_dir_deg']}°) at {cur['movement_speed_kt']} kt "
                     f"({round(cur['movement_speed_kt'] * 1.852)} km/h), according to {agency}.")
    trend = storm.get("intensity") or {}
    if trend.get("change_24h_kt") is not None:
        change = trend["change_24h_kt"]
        word = {"INTENSIFYING": "strengthened", "WEAKENING": "weakened"}.get(trend.get("trend"), "changed little")
        facts.append(f"Over the past 24 hours it {word}: maximum wind changed by {change:+d} kt."
                     + (" That meets the rapid-intensification threshold (30 kt or more in 24 h)." if trend.get("rapid_intensification") else ""))
    if storm.get("peak_wind_kt") is not None:
        facts.append(f"Its peak wind so far was {storm['peak_wind_kt']} kt.")
    forecast = storm.get("forecast") or []
    if forecast:
        picks = [p for p in forecast if p["tau_hours"] in (24, 48, 72, 120)] or forecast[:3]
        parts = [f"+{p['tau_hours']} h ({p['valid_time']}): {_pos(p['latitude'], p['longitude'])}, {p['wind_kt']} kt" for p in picks]
        facts.append(f"The official {agency} forecast: " + "; ".join(parts) + ".")
        peak = storm.get("forecast_peak_wind_kt")
        if peak is not None and wind is not None:
            if peak > wind:
                facts.append(f"{agency} forecasts further strengthening, to a peak of {peak} kt.")
            elif peak < wind:
                facts.append(f"{agency} forecasts weakening; no forecast point is stronger than now.")
        first, last = cur, forecast[-1]
        dlat, dlon = last["latitude"] - first["latitude"], ((last["longitude"] - first["longitude"] + 180) % 360) - 180
        heading = ("south" if dlat < -0.5 else "north" if dlat > 0.5 else "") + ("west" if dlon < -0.5 else "east" if dlon > 0.5 else "")
        if heading:
            facts.append(f"Over the full forecast the official track heads generally {heading}.")
    else:
        facts.append(f"The latest {agency} product contains no forecast positions.")
    if storm.get("final_warning"):
        facts.append(f"{agency} has issued its final warning for this system (it is dissipating or no longer tracked).")
    ai = storm.get("ai_track") or {}
    if ai.get("status") == "AVAILABLE":
        gaps = [f"+{p['tau_hours']} h {round(p['distance_from_official_km'])} km" for p in ai.get("points", [])
                if p.get("distance_from_official_km") is not None]
        facts.append("Ocean-Eye's research AI track (not an official forecast) ran on the last four agency fixes"
                     + (f"; its distance from the official forecast is {', '.join(gaps)}." if gaps else "."))
    fresh = storm.get("freshness") or {}
    if fresh.get("age_hours") is not None:
        facts.append(f"The latest fix is {fresh['age_hours']} hours old ({fresh.get('status', 'UNKNOWN').lower()}).")
    facts.append("For warnings and safety decisions, people should follow the issuing agency and their national meteorological service.")
    return {"storm_id": storm["id"], "facts": facts}
