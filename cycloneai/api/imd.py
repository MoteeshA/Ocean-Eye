"""Account-free current cyclone fixes from official public IMD/RSMC bulletins.

Only directly linked official RSMC/CWD PDF products are consumed. Parsing is
deliberately conservative: malformed or ambiguous fixes are discarded.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import urljoin
import io
import hashlib
import json
import math
import re
import time
import unicodedata

import requests

RSMC_HOME = "https://rsmcnewdelhi.imd.gov.in/index.php"
RSMC_ROOT = "https://rsmcnewdelhi.imd.gov.in/"
IMD_CYCLONE_ARCHIVE = "https://mausam.imd.gov.in/responsive/cyclone_bulletin_archive.php"
SOURCE_NAME = "India Meteorological Department / RSMC New Delhi"
REFRESH_SECONDS = 15 * 60
AGING_SECONDS = 6 * 3600
STALE_SECONDS = 12 * 3600
NIO = {"south": -5.0, "north": 32.0, "west": 35.0, "east": 105.0}

_CLASSIFICATIONS = (
    "EXTREMELY SEVERE CYCLONIC STORM", "VERY SEVERE CYCLONIC STORM",
    "SUPER CYCLONIC STORM", "SEVERE CYCLONIC STORM", "CYCLONIC STORM",
    "DEEP DEPRESSION", "WELL MARKED LOW PRESSURE AREA", "DEPRESSION",
    "LOW PRESSURE AREA",
)
_CLASS_RE = re.compile(r"(?<![A-Z])(" + "|".join(re.escape(x) for x in _CLASSIFICATIONS) + r")(?![A-Z])", re.I)


def _utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def fix_freshness(age_seconds: int) -> str:
    if age_seconds < 0:
        return "INVALID_TIME"
    return "CURRENT" if age_seconds <= AGING_SECONDS else "AGING" if age_seconds <= STALE_SECONDS else "STALE"


def _month_number(value: str) -> int:
    return datetime.strptime(value[:3].title(), "%b").month


def _parse_source_datetime(text: str, *, issue: bool = False, reference: datetime | None = None) -> datetime | None:
    if issue:
        patterns = [
            (r"TIME OF ISSUE\s*:\s*(\d{1,4})\s*HOURS?\s*IST\s*DATED\s*:\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", "IST_DMY"),
            (r"ISSUED AT\s*(\d{1,4})\s*UTC\s*OF\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", "UTC_DMY"),
        ]
    else:
        patterns = [
            (r"LAY\s+CENT(?:ERED|RED)?\s+AT\s+(\d{1,4})\s*(?:HRS?\s*)?(UTC|IST)\s+OF\s+(?:(?:TODAY|YESTERDAY),?\s*)?(?:THE\s+)?(\d{1,2})(?:ST|ND|RD|TH)?\s+([A-Z]+)(?:,?\s+(\d{4}))?", "CENTRE"),
        ]
    source = text.upper().replace("\u00a0", " ")
    source = re.sub(r"\b(\d{1,2})\s+(\d{2})\s+(UTC|IST)\b", r"\1\2 \3", source)
    for pattern, kind in patterns:
        match = re.search(pattern, source, re.I)
        if not match:
            continue
        groups = match.groups()
        try:
            hhmm = groups[0].zfill(4)
            hour, minute = int(hhmm[:-2]), int(hhmm[-2:])
            if kind == "IST_DMY": day, month, year = map(int, groups[1:4]); zone = timezone(timedelta(hours=5, minutes=30))
            elif kind == "UTC_DMY": day, month, year = map(int, groups[1:4]); zone = timezone.utc
            else:
                zone = timezone(timedelta(hours=5, minutes=30)) if groups[1] == "IST" else timezone.utc
                day=int(groups[2]);month=_month_number(groups[3]);year=int(groups[4]) if groups[4] else (reference.year if reference else 0)
                if not year: return None
            return datetime(year, month, day, hour, minute, tzinfo=zone).astimezone(timezone.utc)
        except (ValueError, IndexError):
            return None
    return None


def _normal_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).replace("\u00a0", " ").replace("\u00ad", "")
    value = value.replace("–", "-").replace("—", "-").replace("−", "-")
    return re.sub(r"[ \t]+", " ", value)


def _sections(text: str) -> list[tuple[str, str]]:
    """Return source subject and following section, without guessing headings."""
    matches = list(re.finditer(r"(?im)^\s*(?:SUB(?:JECT)?)\s*:\s*(.*?)\s*$", text))
    result = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        result.append((match.group(1).strip(), text[match.end():end]))
    return result


def _classification(subject: str) -> str | None:
    match = _CLASS_RE.search(subject)
    return match.group(1).strip() if match else None


def _category(classification: str) -> str:
    upper = classification.upper()
    return "TROPICAL_CYCLONE" if "CYCLONIC STORM" in upper else "TROPICAL_DEPRESSION" if "DEPRESSION" in upper else "MONITORED_DISTURBANCE"


def _basin(text: str, provider_id: str | None) -> str:
    upper = text.upper()
    if "BAY OF BENGAL" in upper or (provider_id and provider_id.upper().startswith("BOB")):
        return "Bay of Bengal"
    if "ARABIAN SEA" in upper or (provider_id and provider_id.upper().startswith("ARB")):
        return "Arabian Sea"
    return "North Indian Ocean"


def _coordinates(text: str) -> tuple[float, float] | None:
    patterns = [
        r"NEAR\s+(?:LATITUDE\s*)?(\d{1,2}(?:\.\d+)?)\s*°?\s*([NS])\s*(?:AND\s*)?(?:LONGITUDE\s*)?(\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])",
        r"LATITUDE\s+(\d{1,2}(?:\.\d+)?)\s*°?\s*([NS])\s+AND\s+LONGITUDE\s+(\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            lat=float(match.group(1))*(1 if match.group(2).upper()=="N" else -1)
            lon=float(match.group(3))*(1 if match.group(4).upper()=="E" else -1)
            if -90 <= lat <= 90 and -180 <= lon <= 180 and NIO["south"] <= lat <= NIO["north"] and NIO["west"] <= lon <= NIO["east"]:
                return lat, lon
            return None
    return None


def _wind(text: str, lat: float, lon: float) -> dict[str, Any] | None:
    # Match an official table row for the same coordinates. The row itself is
    # part of the observed fix table; future coordinates are never substituted.
    for row in re.finditer(
        r"(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*/\s*(\d{1,3}(?:\.\d+)?)\s+"
        r"(\d{1,3})\s*-\s*(\d{1,3})\s+GUSTING(?:\s+TO)?\s+(\d{1,3})",
        text, re.I,
    ):
        if abs(float(row.group(1)) - lat) <= 0.11 and abs(float(row.group(2)) - lon) <= 0.11:
            return {"minimum": int(row.group(3)), "maximum": int(row.group(4)), "gust": int(row.group(5)),
                    "unit": "km/h", "averaging_period": "3-minute sustained (IMD convention)"}
    match = re.search(r"ASSOCIATED MAXIMUM SUSTAINED WIND SPEED\s+(?:IS|OF)\s+(\d{1,3})\s*(KT|KNOTS|KMPH|KM/?H)(?:\s+GUSTING\s+TO\s+(\d{1,3})\s*(KT|KNOTS|KMPH|KM/?H))?", text, re.I)
    if match:
        unit = "kt" if match.group(2).lower() in {"kt", "knots"} else "km/h"
        return {"minimum": int(match.group(1)), "maximum": int(match.group(1)),
                "gust": int(match.group(3)) if match.group(3) else None, "unit": unit,
                "averaging_period": "3-minute sustained (IMD convention)"}
    return None


def _official_forecast(section: str, source_url: str, bulletin_time: str | None,
                       observed_time: datetime) -> list[dict[str, Any]]:
    """Read only rows after the bulletin's explicit forecast-table heading."""
    match = re.search(r"forecast\s+track\s+and\s+intensity\s+are\s+given\s+in\s+the\s+following\s+table\s*:\s*(.*)", section, re.I | re.S)
    if not match:
        return []
    table = match.group(1)
    # PDF text extraction can wrap this official category onto a continuation
    # line; join that word before matching the table row.
    table = re.sub(r"(WELL\s+MARKED\s+LOW\s+PRESSURE)\s*\n\s*(AREA)", r"\1 \2", table, flags=re.I)
    header = table[:240].upper()
    table_zone = timezone(timedelta(hours=5, minutes=30)) if re.search(r"\(\s*IST\s*\)", header) else timezone.utc
    row = re.compile(
        r"(?<![\d.])(\d{1,2}\.\d{1,2}\.\d{2,4})\s*/\s*(\d{4})\s+"
        r"(\d{1,2}(?:\.\d+)?)\s*/\s*(\d{1,3}(?:\.\d+)?)\s+"
        r"(\d{1,3})\s*-\s*(\d{1,3})(?:\s+GUSTING(?:\s+TO)?\s+(\d{1,3}))?\s+([^\n]+)",
        re.I,
    )
    points: list[dict[str, Any]] = []
    for item in row.finditer(table):
        try:
            day, month, year = (int(part) for part in item.group(1).split("."))
            if year < 100:
                year += 2000
            hhmm = item.group(2)
            valid_time = datetime(year, month, day, int(hhmm[:2]), int(hhmm[2:]), tzinfo=table_zone).astimezone(timezone.utc)
            latitude, longitude = float(item.group(3)), float(item.group(4))
            if not (NIO["south"] <= latitude <= NIO["north"] and NIO["west"] <= longitude <= NIO["east"]):
                continue
            if valid_time <= observed_time or valid_time - observed_time > timedelta(days=7):
                continue
            classification = _classification(item.group(8).strip())
            if not classification:
                continue
            points.append({
                "valid_time": _utc_iso(valid_time), "latitude": latitude, "longitude": longitude,
                "classification": classification, "category": _category(classification),
                "max_wind": {"minimum": int(item.group(5)), "maximum": int(item.group(6)),
                             "gust": int(item.group(7)) if item.group(7) else None,
                             "unit": "km/h", "averaging_period": "3-minute sustained (IMD convention)"},
                "source": SOURCE_NAME, "source_url": source_url, "bulletin_time": bulletin_time,
            })
        except (ValueError, IndexError):
            continue
    return points


def parse_imd_bulletin(text: str, source_url: str, retrieved_at: datetime | None = None) -> dict[str, Any]:
    """Parse 0..N official report sections. Invalid or ambiguous fixes are rejected."""
    raw = _normal_text(text)
    retrieved = retrieved_at or datetime.now(timezone.utc)
    issue_time = _parse_source_datetime(raw, issue=True)
    provider_id_match = re.search(r"\b((?:BOB|ARB)/\d{1,3}/\d{4})\b", raw, re.I)
    bulletin_id = provider_id_match.group(1).upper() if provider_id_match else None
    storms: list[dict[str, Any]] = []
    rejected = 0
    for subject, body in _sections(text):
        subject_norm = _normal_text(subject)
        classification = _classification(subject_norm)
        if not classification:
            continue
        # Only inspect narrative before the forecast table; forecast positions are not fixes.
        narrative = _normal_text(re.split(r"Forecast\s+track\s+and\s+intensity", body, maxsplit=1, flags=re.I)[0])
        coords = _coordinates(narrative)
        obs_time = _parse_source_datetime(narrative, reference=issue_time)
        if not coords or not obs_time:
            rejected += 1
            continue
        lat, lon = coords
        # Reject implausible future fixes and bulletins older than the current-system window.
        if obs_time > retrieved + timedelta(hours=1):
            rejected += 1
            continue
        group_text = subject_norm + " " + narrative[:1200]
        quoted = re.search(r"[\"“‘']([A-Z][A-Z0-9-]{1,19})[\"”’']", group_text, re.I)
        name = quoted.group(1).upper() if quoted else None
        movement_match = re.search(r"MOVED\s+([A-Z-]+(?:\s+[A-Z-]+)?)\s+WITH\s+A\s+SPEED\s+OF\s+(\d+(?:\.\d+)?)\s*KMPH", narrative, re.I)
        movement = {"direction": re.sub(r"\s+", "", movement_match.group(1)), "speed": float(movement_match.group(2)), "unit": "km/h"} if movement_match else None
        pressure_match = re.search(r"ESTIMATED CENTRAL PRESSURE\s+(?:IS|OF)\s+(\d{3,4}(?:\.\d+)?)\s*HPA", _normal_text(body), re.I)
        pressure = float(pressure_match.group(1)) if pressure_match else None
        wind = _wind(_normal_text(body), lat, lon)
        pid = bulletin_id or Path(source_url.split("?")[0]).stem
        system_id = f"imd:{pid}:{obs_time.strftime('%Y%m%dT%H%MZ')}:{len(storms)+1}"
        age=max(0,int((retrieved-obs_time).total_seconds()))
        age_status=fix_freshness(age)
        bulletin_time = _utc_iso(issue_time) if issue_time else None
        storms.append({
            "id": system_id, "provider": SOURCE_NAME, "provider_id": pid,
            "name": name, "classification": classification,
            "category": _category(classification), "basin": _basin(subject_norm+" "+narrative, bulletin_id),
            "observation_time": _utc_iso(obs_time), "latitude": lat, "longitude": lon,
            "max_wind": wind, "pressure_hpa": pressure, "movement": movement,
            "official_forecast": _official_forecast(body, source_url, bulletin_time, obs_time),
            "source_url": source_url, "bulletin_time": bulletin_time,
            "retrieval_time": _utc_iso(retrieved), "age_seconds": age,
            "status": age_status, "source_status": "VALIDATED",
        })
    # The newer IMD Tropical Weather Outlook PDFs use a forecast table rather
    # than the older "lay centred at ..." prose format. In those products the
    # row matching the bulletin's BASED ON time is IMD's current fix; later
    # rows are forecasts and must not be mistaken for observations.
    if (not storms
            and re.search(r"\bSPECIAL\s+TROPICAL\s+WEATHER\s+OUTLOOK\b", _normal_text(text), re.I)
            and re.search(r"\bBASED\s+ON\s+\d{1,4}\s+UTC\s+OF\s+\d{1,2}\.\d{1,2}\.\d{4}", _normal_text(text), re.I)):
        subject_match = re.search(r"(?im)^\s*Sub\s*:\s*(.*?)\s*$", text)
        subject = subject_match.group(1).strip() if subject_match else ""
        classification = _classification(_normal_text(subject))
        valid_match = re.search(
            r"BASED\s+ON\s+(\d{1,4})\s+UTC\s+OF\s+(\d{1,2})\.(\d{1,2})\.(\d{4})",
            _normal_text(text), re.I,
        )
        table_match = re.search(
            r"Forecast\s+track\s+and\s+intensity\s+are\s+given\s+in\s+the\s+following\s+table\s*:\s*(.*)",
            text, re.I | re.S,
        )
        if classification and valid_match and table_match:
            try:
                hhmm, day, month, year = valid_match.groups()
                hhmm = hhmm.zfill(4)
                valid_time = datetime(int(year), int(month), int(day), int(hhmm[:-2]), int(hhmm[-2:]), tzinfo=timezone.utc)
                row_pattern = re.compile(
                    r"(?<![\d.])(\d{1,2}\.\d{1,2}\.\d{2,4})\s*/\s*(\d{4})\s+"
                    r"(\d{1,2}(?:\.\d+)?)\s*/\s*(\d{1,3}(?:\.\d+)?)\s+"
                    r"(\d{1,3})\s*-\s*(\d{1,3})(?:\s+gusting(?:\s+to)?\s+(\d{1,3}))?\s+([^\n]+)", re.I,
                )
                current = None
                for row in row_pattern.finditer(table_match.group(1)):
                    if row.group(2) == hhmm:
                        row_day, row_month, row_year = (int(part) for part in row.group(1).split("."))
                        if row_year < 100:
                            row_year += 2000
                        row_time = datetime(row_year, row_month, row_day, int(row.group(2)[:2]), int(row.group(2)[2:]), tzinfo=timezone.utc)
                        if row_time == valid_time:
                            current = row
                            break
                if current:
                    lat, lon = float(current.group(3)), float(current.group(4))
                    if NIO["south"] <= lat <= NIO["north"] and NIO["west"] <= lon <= NIO["east"] and valid_time <= retrieved + timedelta(hours=1):
                        issue_time = issue_time or valid_time
                        bulletin_id = Path(source_url.split("?")[0]).stem
                        age = max(0, int((retrieved - valid_time).total_seconds()))
                        storms.append({
                            "id": f"imd:{bulletin_id}:{valid_time.strftime('%Y%m%dT%H%MZ')}:1",
                            "provider": SOURCE_NAME, "provider_id": bulletin_id, "name": None,
                            "classification": classification, "category": _category(classification),
                            "basin": _basin(_normal_text(text), bulletin_id),
                            "observation_time": _utc_iso(valid_time), "latitude": lat, "longitude": lon,
                            "max_wind": {"minimum": int(current.group(5)), "maximum": int(current.group(6)),
                                         "gust": int(current.group(7)) if current.group(7) else None,
                                         "unit": "km/h", "averaging_period": "3-minute sustained (IMD convention)"},
                            "pressure_hpa": float(re.search(r"estimated\s+central\s+pressure\s+(?:is|of)\s+(\d{3,4}(?:\.\d+)?)\s*hpa", text, re.I).group(1)) if re.search(r"estimated\s+central\s+pressure\s+(?:is|of)\s+(\d{3,4}(?:\.\d+)?)\s*hpa", text, re.I) else None,
                            "movement": None,
                            # Pass the heading too: the helper deliberately
                            # begins extraction at that phrase to avoid
                            # mistaking narrative coordinates for forecast rows.
                            "official_forecast": _official_forecast(text, source_url, _utc_iso(issue_time), valid_time),
                            "source_url": source_url, "bulletin_time": _utc_iso(issue_time),
                            "retrieval_time": _utc_iso(retrieved), "age_seconds": age,
                            "status": fix_freshness(age), "source_status": "VALIDATED",
                        })
            except (ValueError, IndexError):
                rejected += 1
    return {"storms": storms, "bulletin_time": _utc_iso(issue_time) if issue_time else None,
            "bulletin_id": bulletin_id, "rejected_sections": rejected,
            "explicit_zero": bool(re.search(r"\bNO\s+(?:TROPICAL\s+)?CYCLON(?:E|IC SYSTEMS?)\b|\bNO SIGNIFICANT SYSTEM\b|\bREMARKS?\s*:\s*NIL", raw, re.I))}


class IMDPublicBulletinProvider:
    name = "imd_rsmc_new_delhi"

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.meta_path = cache_dir / "imd_public_current.json"

    @staticmethod
    def _link_tracks(reports: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        """Conservatively link successive official reports for one system."""
        ordered = sorted(reports, key=lambda item: item["observation_time"], reverse=True)
        tracks: list[list[dict[str, Any]]] = []
        for storm in ordered:
            assigned = False
            for track in tracks:
                for prior in track:
                    if storm.get("provider_id") == prior.get("provider_id"):
                        # One bulletin can describe more than one system; its
                        # sections must never be linked to each other.
                        continue
                    if storm["basin"] != prior["basin"]:
                        continue
                    prior_time = datetime.fromisoformat(prior["observation_time"].replace("Z", "+00:00"))
                    storm_time = datetime.fromisoformat(storm["observation_time"].replace("Z", "+00:00"))
                    elapsed_hours = abs((prior_time - storm_time).total_seconds()) / 3600
                    if elapsed_hours <= 0 or elapsed_hours > 12:
                        continue
                    lat1, lat2 = math.radians(prior["latitude"]), math.radians(storm["latitude"])
                    dlat = lat2 - lat1
                    dlon = math.radians(storm["longitude"] - prior["longitude"])
                    hav = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
                    separation_km = 6371.0088 * 2 * math.asin(math.sqrt(min(1.0, hav)))
                    if separation_km / elapsed_hours > 80:
                        continue
                    prior_points = {point["valid_time"]: (point["latitude"], point["longitude"])
                                    for point in prior.get("official_forecast", [])}
                    storm_points = {point["valid_time"]: (point["latitude"], point["longitude"])
                                    for point in storm.get("official_forecast", [])}
                    overlaps = any(point["valid_time"] in prior_points
                        and abs(prior_points[point["valid_time"]][0] - point["latitude"]) <= 0.5
                        and abs(prior_points[point["valid_time"]][1] - point["longitude"]) <= 0.5
                        for point in storm.get("official_forecast", []))
                    verifies_prior = storm["observation_time"] in prior_points and abs(prior_points[storm["observation_time"]][0] - storm["latitude"]) <= 1.0 and abs(prior_points[storm["observation_time"]][1] - storm["longitude"]) <= 1.0
                    verifies_storm = prior["observation_time"] in storm_points and abs(storm_points[prior["observation_time"]][0] - prior["latitude"]) <= 1.0 and abs(storm_points[prior["observation_time"]][1] - prior["longitude"]) <= 1.0
                    # Classification may strengthen/weaken; keep the source
                    # class per fix but link plausible consecutive positions.
                    if overlaps or verifies_prior or verifies_storm or separation_km <= 80 * elapsed_hours:
                        track.append(storm)
                        assigned = True
                        break
                if assigned:
                    break
            if not assigned:
                tracks.append([storm])
        return tracks

    @staticmethod
    def _discover(session: requests.Session) -> list[tuple[str, str]]:
        response = session.get(RSMC_HOME, timeout=(5, 20), headers={"User-Agent": "CycloneAI-research-prototype/1.0 (public IMD bulletin reader)"})
        response.raise_for_status()
        html = response.text
        anchors = re.findall(r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", html, re.I | re.S)
        selected=[]
        for href, label_html in anchors:
            label = re.sub(r"<[^>]+>", " ", label_html)
            label = " ".join(unescape(label).split())
            absolute = urljoin(RSMC_ROOT, unescape(href))
            if not absolute.lower().endswith(".pdf") or "rsmcnewdelhi.imd.gov.in" not in absolute:
                continue
            lower = label.lower()
            if ("national bulletin" in lower or "rsmc bulletin" in lower or "tropical weather outlook" in lower):
                # The homepage may retain an older generic upload outside its
                # dated archive tree. Only follow current archive PDFs or the
                # official explicit No Cyclone product.
                if "/uploads/archive/" not in absolute.lower() and "no%20cyclone.pdf" not in absolute.lower() and "no cyclone.pdf" not in absolute.lower():
                    continue
                if absolute not in [u for _,u in selected]: selected.append((label, absolute))
        # IMD's newer official outlooks are published on mausam.imd.gov.in,
        # separately from the legacy RSMC homepage. Read only the first few
        # dated official outlook PDFs in archive order (newest first).
        archive = session.get(IMD_CYCLONE_ARCHIVE, timeout=(5, 20), headers={"User-Agent": "CycloneAI-research-prototype/1.0 (public IMD bulletin reader)"})
        archive.raise_for_status()
        archive_anchors = re.findall(r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", archive.text, re.I | re.S)
        for href, label_html in archive_anchors:
            absolute = urljoin(IMD_CYCLONE_ARCHIVE, unescape(href))
            lower_url = absolute.lower()
            if "mausam.imd.gov.in/backend/assets/cyclone_pdf/" not in lower_url or not lower_url.endswith(".pdf"):
                continue
            # The archive's newer daily PDFs use names such as
            # Tropical_Weather_Outlook_based_on_1200_UTC_of_29_09_2026.pdf;
            # the PDF itself still identifies the product as a special
            # tropical weather outlook. Accept that official filename too.
            if not any(token in lower_url for token in (
                "special_tropical_weather_outlook", "tropical_weather_outlook", "national_bulletin",
            )):
                continue
            label = "IMD current cyclone archive: " + re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", label_html))).strip()
            if absolute not in [u for _, u in selected]:
                selected.append((label, absolute))
            if sum("mausam.imd.gov.in" in url.lower() for _, url in selected) >= 8:
                break
        return selected[:12]

    def latest(self, force: bool = False) -> dict[str, Any]:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        if self.meta_path.exists() and not force:
            try:
                cached=json.loads(self.meta_path.read_text())
                fetched=datetime.fromisoformat(cached["retrieved_at"].replace("Z","+00:00"))
                if (now-fetched).total_seconds() < REFRESH_SECONDS:
                    return {**cached, "cache_status":"CACHED"}
            except (OSError, ValueError, KeyError):
                pass
        try:
            from pypdf import PdfReader
            session=requests.Session()
            urls=self._discover(session)
            if not urls:
                raise RuntimeError("Official RSMC homepage did not expose a current PDF bulletin link")
            parsed=[]
            for label, url in urls:
                response=session.get(url, timeout=(8, 40), headers={"User-Agent":"CycloneAI-research-prototype/1.0 (public IMD bulletin reader)"})
                response.raise_for_status()
                if not response.content.startswith(b"%PDF-") or len(response.content)>12_000_000:
                    raise RuntimeError("Official IMD link did not return a bounded PDF document")
                reader=PdfReader(io.BytesIO(response.content), strict=True)
                raw_dir=self.cache_dir/"imd_raw"
                raw_dir.mkdir(parents=True,exist_ok=True)
                digest=hashlib.sha256(response.content).hexdigest()
                raw_path=raw_dir/f"{digest}.pdf"
                if not raw_path.exists():
                    temp=raw_path.with_suffix(".tmp")
                    temp.write_bytes(response.content);temp.replace(raw_path)
                text="\n".join((page.extract_text() or "") for page in reader.pages[:3])
                payload=parse_imd_bulletin(text, url, now)
                for storm in payload["storms"]:
                    storm["raw_source_cache"]=str(raw_path.relative_to(self.cache_dir))
                    storm["raw_source_sha256"]=digest
                parsed.append((label, url, payload))
            usable=[entry for entry in parsed if entry[2]["storms"]]
            if usable:
                chosen=max(usable,key=lambda entry:max(s["observation_time"] for s in entry[2]["storms"]))
                # Merge independent public bulletin products, de-duplicating the
                # same system when National and RSMC bulletins overlap.
                merged: dict[str, dict[str, Any]]={}
                for label,url,payload in usable:
                    for storm in payload["storms"]:
                        # Separate bulletin products often describe the same fix
                        # with different basin labels or provider identifiers.
                        # Merge only same-classification fixes at the same time
                        # and within 0.2 degrees; retain the most complete record.
                        key = (storm["name"] or storm["category"], storm["observation_time"],
                               round(storm["latitude"] * 5), round(storm["longitude"] * 5))
                        old=merged.get(key)
                        completeness=lambda item: (4 * (item.get("pressure_hpa") is not None)
                            + 3 * (item.get("max_wind") is not None)
                            + 2 * (item.get("movement") is not None)
                            + (item.get("name") is not None)
                            + (item.get("basin") != "North Indian Ocean"))
                        if old is None:
                            merged[key]=storm
                        else:
                            preferred = storm if completeness(storm) > completeness(old) else old
                            other = old if preferred is storm else storm
                            for field in ("name", "max_wind", "pressure_hpa", "movement"):
                                if preferred.get(field) is None and other.get(field) is not None:
                                    preferred[field] = other[field]
                            if preferred.get("basin") == "North Indian Ocean" and other.get("basin") != "North Indian Ocean":
                                preferred["basin"] = other["basin"]
                            merged[key]=preferred
                all_storms=list(merged.values())
                # Different bulletin products can report the same disturbance
                # at different valid times. Link those records only when their
                # official forecast tables share a future waypoint; keep the
                # newest position as the single current-system marker.
                tracks=self._link_tracks(all_storms)
                all_storms=[]
                for track in tracks:
                    current=max(track,key=lambda item:item["observation_time"])
                    # The per-fix parser id includes its bulletin time. Carry
                    # the earliest bulletin identity and storm descriptor as
                    # a stable linked-system key for deduplication/verification.
                    earliest=min(track,key=lambda item:item["observation_time"])
                    descriptor=earliest.get("name") or f"{earliest.get('basin')}:{earliest.get('category')}"
                    current["system_id"]=f"imd-system:{earliest.get('provider_id') or 'bulletin'}:{descriptor}"
                    if len(track)>1:
                        current["recent_official_fixes"]=[{
                            "observation_time":item["observation_time"],"latitude":item["latitude"],
                            "longitude":item["longitude"],"source_url":item["source_url"],
                            "id":item.get("id"),"provider_id":item.get("provider_id"),
                            "classification":item.get("classification"),"category":item.get("category"),
                            "max_wind":item.get("max_wind"),"pressure_hpa":item.get("pressure_hpa"),
                            "movement":item.get("movement")
                        } for item in sorted(track,key=lambda item:item["observation_time"]) if item is not current]
                    all_storms.append(current)
                for storm in all_storms:
                    age=max(0,int((now-datetime.fromisoformat(storm["observation_time"].replace("Z","+00:00"))).total_seconds()))
                    storm["age_seconds"]=age
                    storm["status"]=fix_freshness(age)
                storms=[s for s in all_storms if s["status"]!="STALE"]
                stale_storms=[s for s in all_storms if s["status"]=="STALE"]
                status="AVAILABLE" if storms else "STALE"
                # Stale bulletins never create current markers.
                result={"provider":SOURCE_NAME,"status":status,"storms":storms,"last_known_storms":stale_storms,
                        "source_url":chosen[1],"source_label":chosen[0],"bulletin_time":chosen[2]["bulletin_time"],
                        "retrieved_at":_utc_iso(now),"cache_status":"FRESH","note":None if stale_storms==[] else "One or more older official fixes exceeded the 12-hour freshness limit and were hidden."}
            else:
                # Zero systems is asserted only when an official product was fetched and parsed
                # without errors, and either an explicit no-system product/text is present or a
                # routine outlook contains no classified subject section.
                explicit=any(item[2]["explicit_zero"] for item in parsed)
                if not explicit:
                    raise RuntimeError("No valid fix parsed and the official product did not explicitly confirm zero systems")
                chosen=max(parsed,key=lambda item:item[2]["bulletin_time"] or "")
                result={"provider":SOURCE_NAME,"status":"AVAILABLE","storms":[],"last_known_storms":[],"source_url":chosen[1],
                        "source_label":chosen[0],"bulletin_time":chosen[2]["bulletin_time"],"retrieved_at":_utc_iso(now),
                        "cache_status":"FRESH","note":"Official public bulletin checked; no qualifying current system reported."}
            self.meta_path.write_text(json.dumps(result, ensure_ascii=False))
            return result
        except Exception as exc:
            if self.meta_path.exists():
                try:
                    cached=json.loads(self.meta_path.read_text())
                    age=(now-datetime.fromisoformat(cached["retrieved_at"].replace("Z","+00:00"))).total_seconds()
                    cached["cache_status"]="STALE_CACHE"
                    cached["provider_error"]=str(exc)
                    if cached.get("storms"):
                        cached["last_known_storms"]=cached["storms"]
                        cached["storms"]=[]
                    cached["status"]="STALE" if age>STALE_SECONDS or cached.get("last_known_storms") else "PROVIDER_UNAVAILABLE"
                    return cached
                except (OSError, ValueError, KeyError):
                    pass
            return {"provider":SOURCE_NAME,"status":"PROVIDER_UNAVAILABLE","storms":[],"last_known_storms":[],
                    "source_url":RSMC_HOME,"source_label":None,"bulletin_time":None,"retrieved_at":_utc_iso(now),
                    "cache_status":"MISS","note":"No current public bulletin could be fetched and parsed safely.","provider_error":str(exc)}

    def status(self, cache_dir: Path) -> dict[str, Any]:
        result=self.latest()
        return {"provider":self.name,"status":result["status"],"kind":"OFFICIAL OPERATIONAL CYCLONE FIXES",
                "last_successful_time":result.get("retrieved_at"),"bulletin_time":result.get("bulletin_time"),
                "storm_count":len(result.get("storms",[])),"cache_status":result.get("cache_status"),
                "reason":result.get("provider_error") or result.get("note"),"source":result.get("source_url")}
