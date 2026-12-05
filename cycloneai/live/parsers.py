"""Parsers for public tropical-cyclone warning products.

Sources
-------
* JTWC RSS feed and JMV 3.0 ``.tcw`` warning files (West Pacific, North Indian
  Ocean, Southern Hemisphere).
* NOAA NHC ``CurrentStorms.json`` plus ATCF best-track (``b*.dat``) and official
  forecast (``*.fst``) files (Atlantic, East and Central Pacific).

Every parser is pure (text in, dicts out) so it can be tested against saved
product samples. Values keep the issuing agency's conventions: JTWC and NHC
maximum winds are one-minute sustained winds in knots.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

QUADRANTS = ("ne", "se", "sw", "nw")


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _tenths(value: str) -> Optional[float]:
    """Parse ATCF/JTWC tenths-of-degree coordinates such as ``052S`` or ``1690E``."""
    match = re.fullmatch(r"\s*(\d+)([NSEW])\s*", value or "")
    if not match:
        return None
    number = int(match.group(1)) / 10.0
    if match.group(2) in "SW":
        number = -number
    return number


def _normalize_lon(lon: float) -> float:
    return round(((lon + 180.0) % 360.0) - 180.0, 2)


def _int(value: str) -> Optional[int]:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number


# --------------------------------------------------------------------------- JTWC

_JTWC_STORM = re.compile(
    r"Tropical\s+(?:Cyclone|Depression|Storm)\s+(?P<code>\d{2}[A-Z])\s*\((?P<name>[^)]+)\)\s*Warning\s*#?\s*(?P<num>\d+)"
    r"(?P<rest>.*?)(?=Tropical\s+(?:Cyclone|Depression|Storm)\s+\d{2}[A-Z]\s*\(|$)",
    re.IGNORECASE | re.DOTALL,
)


def parse_jtwc_rss(text: str) -> list[dict[str, Any]]:
    """Return active JTWC warnings listed in the RSS feed."""
    descriptions = re.findall(r"<description>\s*<!\[CDATA\[(.*?)\]\]>\s*</description>", text, re.DOTALL)
    warnings: list[dict[str, Any]] = []
    seen: set[str] = set()
    for block in descriptions:
        plain = html.unescape(block)
        for match in _JTWC_STORM.finditer(plain):
            rest = match.group("rest")
            product = re.search(r"products/([a-z]{2}\d{4})\.tcw", rest)
            if not product or product.group(1) in seen:
                continue
            seen.add(product.group(1))
            issued = re.search(r"Issued at\s*(\d{2})/(\d{4})Z", rest)
            sat = re.search(r"(https?://[^'\"]+sair\.jpg)", rest)
            warnings.append({
                "code": match.group("code").upper(),
                "name": match.group("name").strip().upper(),
                "warning_number": int(match.group("num")),
                "final_warning": "final warning" in rest.lower(),
                "product": product.group(1),
                "issued_day_time": f"{issued.group(1)}/{issued.group(2)}Z" if issued else None,
                "satellite_image_url": sat.group(1) if sat else None,
            })
    return warnings


def _parse_radii(segment: str) -> dict[str, dict[str, int]]:
    radii: dict[str, dict[str, int]] = {}
    for threshold, body in re.findall(r"R(\d{3})((?:\s+\d{3}\s+[NS][EW]\s+QD)+)", segment):
        values = re.findall(r"(\d{3})\s+([NS][EW])\s+QD", body)
        radii[str(int(threshold))] = {quad.lower(): int(nm) for nm, quad in values}
    return radii


def parse_jtwc_tcw(text: str) -> dict[str, Any]:
    """Parse a JTWC JMV 3.0 warning file into current state, forecast and track."""
    lines = [line.rstrip() for line in text.splitlines()]
    header = next((line for line in lines if re.match(r"^\d{10}\s+\d{2}[A-Z]\s+", line)), None)
    if header is None:
        raise ValueError("JTWC warning header not found")
    parts = header.split()
    base_time = datetime.strptime(parts[0], "%Y%m%d%H").replace(tzinfo=timezone.utc)
    code, name = parts[1], parts[2]
    numbers = [int(p) for p in parts[3:] if p.isdigit()]
    warning_number = numbers[0] if numbers else None
    movement_dir = numbers[2] if len(numbers) > 2 else None
    movement_speed = numbers[3] if len(numbers) > 3 else None

    forecast: list[dict[str, Any]] = []
    for line in lines:
        match = re.match(r"^T(\d{3})\s+(\d{3}[NS])\s+(\d{4}[EW])\s+(\d{3})(.*)$", line)
        if not match:
            continue
        tau = int(match.group(1))
        lat, lon = _tenths(match.group(2)), _tenths(match.group(3))
        if lat is None or lon is None:
            continue
        forecast.append({
            "tau_hours": tau,
            "valid_time": iso(base_time + timedelta(hours=tau)),
            "latitude": lat,
            "longitude": _normalize_lon(lon),
            "wind_kt": int(match.group(4)),
            "wind_radii_nm": _parse_radii(match.group(5)),
        })

    track: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in lines:
        match = re.match(r"^(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\s*(\d{1,3}[NS])\s*(\d{1,4}[EW])\s+(\d+)\s*$", line)
        if not match:
            continue
        _, yy, mm, dd, hh = match.groups()[:5]
        stamp = datetime(2000 + int(yy), int(mm), int(dd), int(hh), tzinfo=timezone.utc)
        key = iso(stamp)
        lat, lon = _tenths(match.group(6)), _tenths(match.group(7))
        if key in seen or lat is None or lon is None:
            continue
        seen.add(key)
        track.append({"time": key, "latitude": lat, "longitude": _normalize_lon(lon),
                      "wind_kt": int(match.group(8)), "pressure_hpa": None})
    track.sort(key=lambda p: p["time"])

    current = next((p for p in forecast if p["tau_hours"] == 0), None)
    if current is None and track:
        current = {"latitude": track[-1]["latitude"], "longitude": track[-1]["longitude"],
                   "wind_kt": track[-1]["wind_kt"], "wind_radii_nm": {}}
    if current is None:
        raise ValueError("JTWC warning has no current position")
    gust = re.search(r"WARNING POSITION:.*?GUSTS\s+(\d{3})\s*KT", text, re.DOTALL)
    return {
        "code": code,
        "name": name,
        "warning_number": warning_number,
        "base_time": iso(base_time),
        "current": {
            "time": iso(base_time),
            "latitude": current["latitude"],
            "longitude": current["longitude"],
            "wind_kt": current["wind_kt"],
            "gust_kt": int(gust.group(1)) if gust else None,
            "pressure_hpa": None,
            "movement_dir_deg": movement_dir,
            "movement_speed_kt": movement_speed,
            "wind_radii_nm": current.get("wind_radii_nm", {}),
        },
        "forecast": [p for p in forecast if p["tau_hours"] > 0],
        "track": track,
        "wind_averaging": "1-minute sustained (JTWC)",
    }


def jtwc_basin(code: str, product: str) -> dict[str, str]:
    suffix = code[-1:].upper()
    names = {"W": "Western North Pacific", "A": "Arabian Sea", "B": "Bay of Bengal",
             "S": "South Indian Ocean", "P": "South Pacific", "E": "Eastern North Pacific",
             "C": "Central North Pacific"}
    label = names.get(suffix)
    if label is None:
        label = {"wp": "Western North Pacific", "io": "North Indian Ocean", "sh": "Southern Hemisphere"}.get(product[:2], "Unknown basin")
    return {"code": suffix, "label": label}


# --------------------------------------------------------------------------- NHC / ATCF

def parse_atcf(text: str, tech: Optional[str] = None) -> list[dict[str, Any]]:
    """Parse ATCF a/b-deck style rows (also used by NHC ``.fst`` files)."""
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        cols = [c.strip() for c in line.split(",")]
        if len(cols) < 9:
            continue
        if tech and cols[4] != tech:
            continue
        try:
            base = datetime.strptime(cols[2], "%Y%m%d%H").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        lat, lon = _tenths(cols[6]), _tenths(cols[7])
        if lat is None or lon is None:
            continue
        tau = _int(cols[5]) or 0
        wind = _int(cols[8])
        pressure = _int(cols[9]) if len(cols) > 9 else None
        threshold = _int(cols[11]) if len(cols) > 11 else None
        radii = {}
        if threshold and len(cols) > 16 and cols[12] == "NEQ":
            radii = {str(threshold): {q: _int(v) or 0 for q, v in zip(QUADRANTS, cols[13:17])}}
        rows.append({
            "base_time": iso(base), "tau_hours": tau, "valid_time": iso(base + timedelta(hours=tau)),
            "latitude": lat, "longitude": _normalize_lon(lon), "wind_kt": wind,
            "pressure_hpa": pressure if pressure and pressure > 800 else None,
            "development": cols[10] if len(cols) > 10 else None,
            "wind_radii_nm": radii,
        })
    return rows


def merge_atcf_rows(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Merge duplicate ATCF rows (one row per wind-radius threshold)."""
    merged: dict[Any, dict[str, Any]] = {}
    for row in rows:
        existing = merged.get(row[key])
        if existing is None:
            merged[row[key]] = {**row, "wind_radii_nm": dict(row["wind_radii_nm"])}
        else:
            existing["wind_radii_nm"].update(row["wind_radii_nm"])
            if existing.get("pressure_hpa") is None:
                existing["pressure_hpa"] = row.get("pressure_hpa")
    return [merged[k] for k in sorted(merged)]


def parse_nhc_best_track(text: str) -> list[dict[str, Any]]:
    rows = merge_atcf_rows(parse_atcf(text, tech="BEST"), "valid_time")
    return [{"time": r["valid_time"], "latitude": r["latitude"], "longitude": r["longitude"],
             "wind_kt": r["wind_kt"], "pressure_hpa": r["pressure_hpa"], "development": r["development"]}
            for r in rows]


def parse_nhc_forecast(text: str) -> list[dict[str, Any]]:
    rows = parse_atcf(text, tech="OFCL")
    if not rows:
        return []
    latest = max(r["base_time"] for r in rows)
    rows = merge_atcf_rows([r for r in rows if r["base_time"] == latest], "tau_hours")
    return [{"tau_hours": r["tau_hours"], "valid_time": r["valid_time"], "latitude": r["latitude"],
             "longitude": r["longitude"], "wind_kt": r["wind_kt"], "pressure_hpa": r["pressure_hpa"],
             "wind_radii_nm": r["wind_radii_nm"]} for r in rows]


NHC_BASINS = {"al": "North Atlantic", "ep": "Eastern North Pacific", "cp": "Central North Pacific"}


def parse_nhc_current(payload: dict[str, Any]) -> list[dict[str, Any]]:
    storms = []
    for item in payload.get("activeStorms") or []:
        storm_id = str(item.get("id") or "").lower()
        if not re.fullmatch(r"(al|ep|cp)\d{6}", storm_id):
            continue
        lat, lon = item.get("latitudeNumeric"), item.get("longitudeNumeric")
        if lat is None or lon is None:
            continue
        speed_mph = item.get("movementSpeed")
        storms.append({
            "atcf_id": storm_id,
            "name": str(item.get("name") or storm_id).upper(),
            "classification": item.get("classification"),
            "time": item.get("lastUpdate"),
            "latitude": float(lat),
            "longitude": _normalize_lon(float(lon)),
            "wind_kt": _int(item.get("intensity")),
            "pressure_hpa": _int(item.get("pressure")),
            "movement_dir_deg": _int(item.get("movementDir")),
            # NHC JSON reports movement speed in mph.
            "movement_speed_kt": round(float(speed_mph) * 0.868976) if speed_mph not in (None, "") else None,
            "advisory_url": (item.get("publicAdvisory") or {}).get("url"),
            "graphics_url": (item.get("forecastGraphics") or {}).get("url"),
            "basin": {"code": storm_id[:2].upper(), "label": NHC_BASINS[storm_id[:2]]},
        })
    return storms
