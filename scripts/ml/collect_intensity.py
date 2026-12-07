"""Collect training cases for the strength (intensity-change) forecast.

For start points on 2021-10 .. 2025 storms in the IBTrACS catalog, record what a forecaster
knows at that moment:

* the storm's wind now and 12 / 24 hours ago (from the catalog);
* the ocean surface temperature under the centre (Open-Meteo marine API, ECMWF analysis);
* the 850 and 200 hPa winds at the centre (Open-Meteo historical GFS), giving vertical wind shear.

What happened next (wind 24 and 48 hours later) also comes from the catalog. Writes
data/training/intensity_cases.csv; resumable (storms already written are skipped).

    .venv/bin/python scripts/ml/collect_intensity.py
"""
from __future__ import annotations

import argparse
import math
import csv
import random
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cycloneai.api.hindcast import _t  # noqa: E402

DB = ROOT / "data" / "catalog" / "ibtracs_v04r01.sqlite"
OUT = ROOT / "data" / "training" / "intensity_cases.csv"
GFS = "https://historical-forecast-api.open-meteo.com/v1/forecast"
MARINE = "https://marine-api.open-meteo.com/v1/marine"
UA = {"User-Agent": "Ocean-Eye/1.0 (cyclone research demo)"}
SECONDS_PER_CALL = 0.75  # Open-Meteo free tier: about 5,000 location-calls an hour
FIELDS = ["sid", "time", "lat", "lon", "wind_kt", "wind_m12", "wind_m24", "wind_p24", "wind_p48",
          "lat_p24", "lon_p24", "lat_p48", "lon_p48", "lat_m12", "lon_m12", "sst_c", "u850", "v850", "u200", "v200"]


def tracks() -> dict[str, list[dict]]:
    con = sqlite3.connect(DB)
    rows = con.execute("SELECT sid, timestamp, latitude, longitude, wind_kt FROM track_points "
                       "WHERE timestamp >= '2021-10-01' AND wind_kt IS NOT NULL ORDER BY sid, timestamp").fetchall()
    con.close()
    out: dict[str, list[dict]] = {}
    for sid, ts, lat, lon, wind in rows:
        out.setdefault(sid, []).append({"timestamp": ts, "latitude": lat, "longitude": lon, "windKt": wind})
    return out


def _at(track: list[dict], when: datetime) -> dict | None:
    """Position and wind at a time, interpolated between fixes no more than 6.5 h apart."""
    for a, b in zip(track, track[1:]):
        ta, tb = _t(a["timestamp"]), _t(b["timestamp"])
        if ta <= when <= tb and (tb - ta) <= timedelta(hours=6, minutes=30):
            f = 0.0 if tb == ta else (when - ta) / (tb - ta)
            dlon = ((b["longitude"] - a["longitude"] + 180) % 360) - 180
            wa, wb = a["windKt"], b["windKt"]
            wind = None if wa is None or wb is None else round(wa + (wb - wa) * f, 1)
            return {"latitude": round(a["latitude"] + (b["latitude"] - a["latitude"]) * f, 3),
                    "longitude": round(((a["longitude"] + dlon * f + 180) % 360) - 180, 3), "windKt": wind}
    return None


def anchors(track: list[dict], rng: random.Random, per_storm: int) -> list[int]:
    ok = []
    for i, p in enumerate(track):
        t0 = _t(p["timestamp"])
        if t0.hour % 6 or p["windKt"] is None or p["windKt"] < 25:
            continue
        after = _at(track, t0 + timedelta(hours=24))
        if after is None or after.get("windKt") is None:
            continue
        ok.append(i)
    rng.shuffle(ok)
    chosen: list[int] = []
    for i in ok:
        t = _t(track[i]["timestamp"])
        if all(abs((t - _t(track[j]["timestamp"])).total_seconds()) >= 12 * 3600 for j in chosen):
            chosen.append(i)
        if len(chosen) >= per_storm:
            break
    return sorted(chosen)


def _get(session: requests.Session, url: str, params: dict) -> list[dict]:
    for attempt in range(5):
        r = session.get(url, params=params, headers=UA, timeout=60)
        if r.status_code == 429:
            time.sleep(40 * (attempt + 1))
            continue
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, list) else [data]
    raise RuntimeError("Open-Meteo rate limit")


def _pick(loc: dict, key: str, when: datetime) -> float | None:
    times = loc["hourly"]["time"]
    stamp = when.strftime("%Y-%m-%dT%H:%M")
    if stamp not in times:
        return None
    v = loc["hourly"][key][times.index(stamp)]
    return None if v is None else float(v)


def environment(session: requests.Session, points: list[tuple[datetime, float, float]]) -> list[dict]:
    """SST and 850/200 hPa wind at each (time, lat, lon); one request per source for the whole storm."""
    start = min(p[0] for p in points).strftime("%Y-%m-%d")
    end = max(p[0] for p in points).strftime("%Y-%m-%d")
    lats = ",".join(f"{p[1]:.2f}" for p in points)
    lons = ",".join(f"{p[2]:.2f}" for p in points)
    common = {"latitude": lats, "longitude": lons, "start_date": start, "end_date": end, "timezone": "GMT"}
    gfs = _get(session, GFS, {**common, "hourly": "wind_speed_850hPa,wind_direction_850hPa,wind_speed_200hPa,wind_direction_200hPa",
                              "wind_speed_unit": "ms"})
    time.sleep(SECONDS_PER_CALL * len(points))
    sea = _get(session, MARINE, {**common, "hourly": "sea_surface_temperature"})
    time.sleep(SECONDS_PER_CALL * len(points) * 0.5)
    out = []
    for (when, _lat, _lon), g, m in zip(points, gfs, sea):
        row: dict = {"sst_c": _pick(m, "sea_surface_temperature", when)}
        for lv in (850, 200):
            s, d = _pick(g, f"wind_speed_{lv}hPa", when), _pick(g, f"wind_direction_{lv}hPa", when)
            if s is None or d is None:
                row[f"u{lv}"] = row[f"v{lv}"] = None
            else:
                row[f"u{lv}"] = round(-s * math.sin(math.radians(d)), 2)
                row[f"v{lv}"] = round(-s * math.cos(math.radians(d)), 2)
        out.append(row)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-storm", type=int, default=8)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    all_tracks = tracks()
    done: set[str] = set()
    if OUT.is_file():
        with OUT.open() as fh:
            done = {r["sid"] for r in csv.DictReader(fh)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    new = not OUT.is_file()
    session = requests.Session()
    sids = [s for s in all_tracks if s not in done]
    rng.shuffle(sids)
    with OUT.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        if new:
            w.writeheader()
        for n, sid in enumerate(sids, 1):
            track = all_tracks[sid]
            idx = anchors(track, rng, args.per_storm)
            if not idx:
                continue
            points = [(_t(track[i]["timestamp"]).replace(tzinfo=timezone.utc), track[i]["latitude"], track[i]["longitude"]) for i in idx]
            try:
                env = environment(session, points)
            except Exception as exc:  # keep going; a later run retries this storm
                print(f"{sid}: {exc}", flush=True)
                continue
            for i, (when, lat, lon), e in zip(idx, points, env):
                def at(h: int, i: int = i):
                    return _at(track, _t(track[i]["timestamp"]) + timedelta(hours=h))
                m12, m24, p24, p48 = at(-12), at(-24), at(24), at(48)
                w.writerow({"sid": sid, "time": when.strftime("%Y-%m-%dT%H:%MZ"), "lat": lat, "lon": lon,
                            "wind_kt": track[i]["windKt"],
                            "wind_m12": m12 and m12.get("windKt"), "wind_m24": m24 and m24.get("windKt"),
                            "wind_p24": p24 and p24.get("windKt"), "wind_p48": p48 and p48.get("windKt"),
                            "lat_p24": p24 and p24["latitude"], "lon_p24": p24 and p24["longitude"],
                            "lat_p48": p48 and p48["latitude"], "lon_p48": p48 and p48["longitude"],
                            "lat_m12": m12 and m12["latitude"], "lon_m12": m12 and m12["longitude"], **e})
            fh.flush()
            if n % 10 == 0:
                print(f"{n}/{len(sids)} storms", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
