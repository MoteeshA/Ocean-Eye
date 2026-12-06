"""Build the training table for the steering-wind track model.

For start points on 2021-10 .. 2025 storms in the IBTrACS catalog (all after the
track AI's 2015 training cut-off) this runs the track AI, fetches the GFS
upper-air winds on a ring around the storm at the start time (Open-Meteo
historical-forecast archive), and records where the storm really was 6-72 h
later. Requests are paced to stay inside Open-Meteo's free limits.

    .venv/bin/python scripts/ml/collect_steering.py --cases 800
"""
from __future__ import annotations

import argparse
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

from cycloneai.api.hindcast import _at, _six_hourly, _t  # noqa: E402
from cycloneai.models.global_track import forecast as track_forecast  # noqa: E402
from cycloneai.models.steering import (FEATURE_NAMES, LEADS, _offset_km, case_features, fetch_points,  # noqa: E402
                                       layer_winds, ring_mean, ring_points)

DB = ROOT / "data" / "catalog" / "ibtracs_v04r01.sqlite"
OUT = ROOT / "data" / "training" / "steering_cases.csv"
SECONDS_PER_REQUEST = 6.5  # 8 locations per request -> ~4,400 Open-Meteo calls an hour


def tracks() -> dict[str, list[dict]]:
    con = sqlite3.connect(DB)
    rows = con.execute("SELECT sid, timestamp, latitude, longitude, wind_kt FROM track_points "
                       "WHERE timestamp >= '2021-10-01' ORDER BY sid, timestamp").fetchall()
    con.close()
    out: dict[str, list[dict]] = {}
    for sid, ts, lat, lon, wind in rows:
        out.setdefault(sid, []).append({"timestamp": ts, "latitude": lat, "longitude": lon, "windKt": wind})
    return out


def anchors(all_tracks: dict[str, list[dict]], seed: int, per_storm: int = 4) -> list[tuple[str, int]]:
    rng = random.Random(seed)
    picked = []
    for sid, track in all_tracks.items():
        ok = []
        for i, p in enumerate(track):
            t0 = _t(p["timestamp"])
            if t0.hour % 6 or (p["windKt"] or 0) < 30 or not _six_hourly(track, i):
                continue
            if _at(track, t0 + timedelta(hours=72)) is None:
                continue
            ok.append(i)
        rng.shuffle(ok)
        chosen: list[int] = []
        for i in ok:
            t = _t(track[i]["timestamp"])
            if all(abs((t - _t(track[j]["timestamp"])).total_seconds()) >= 24 * 3600 for j in chosen):
                chosen.append(i)
            if len(chosen) >= per_storm:
                break
        picked += [(sid, i) for i in chosen]
    rng.shuffle(picked)
    return picked


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=800)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    all_tracks = tracks()
    todo = anchors(all_tracks, args.seed)[: args.cases]
    done: set[str] = set()
    if OUT.exists():
        with OUT.open() as fh:
            done = {r["case_id"] for r in csv.DictReader(fh)}
    print(len(all_tracks), "storms;", len(todo), "start points;", len(done), "already done", flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fields = ["case_id", "sid", "anchor_time", "anchor_lat", "anchor_lon", "wind_kt", "lead", "true_east", "true_north",
              "deep_u", "deep_v", "shallow_u", "shallow_v"] + [f"f{i}" for i in range(len(FEATURE_NAMES))]
    fh = OUT.open("a", newline="")
    writer = csv.DictWriter(fh, fieldnames=fields)
    if not done:
        writer.writeheader()
    session = requests.Session()
    last = 0.0
    kept = 0
    for n, (sid, i) in enumerate(todo, 1):
        track = all_tracks[sid]
        anchor = track[i]
        case_id = f"{sid}_{anchor['timestamp'][:13]}"
        if case_id in done:
            continue
        t0 = _t(anchor["timestamp"])
        lat0, lon0 = anchor["latitude"], anchor["longitude"]
        fixes = [{"observation_time": p["timestamp"], "latitude": p["latitude"], "longitude": p["longitude"],
                  "wind_kt": p["windKt"]} for p in _six_hourly(track, i)]
        try:
            ai = track_forecast(fixes, ROOT, issued_at=t0)
        except Exception as exc:  # noqa: BLE001 - skip unusable start points
            print("skip", case_id, exc, flush=True)
            continue
        wait = SECONDS_PER_REQUEST - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        last = time.time()
        try:
            data = fetch_points(ring_points(lat0, lon0), archive=True, start=t0, end=t0, session=session)
        except Exception as exc:  # noqa: BLE001
            print("wind fetch failed", case_id, exc, flush=True)
            continue
        k = next((j for j, t in enumerate(data["times"]) if t == t0), None)
        if k is None:
            continue
        u_lv, v_lv = ring_mean(data["u"][k], data["v"][k])
        if not (u_lv == u_lv).all():
            continue
        winds = layer_winds(u_lv, v_lv)
        hemi = 1.0 if lat0 >= 0 else -1.0
        for h, cv in zip(ai["horizons"], ai["constant_velocity_horizons"]):
            lead = int(h["horizon_hours"])
            if lead not in LEADS:
                continue
            truth = _at(track, _t(h["valid_time"]))
            if truth is None:
                continue
            a = _offset_km(lat0, lon0, h["predicted_latitude"], h["predicted_longitude"])
            c = _offset_km(lat0, lon0, cv["predicted_latitude"], cv["predicted_longitude"])
            te, tn = _offset_km(lat0, lon0, truth["latitude"], truth["longitude"])
            feats = case_features(lead, a, c, winds, anchor["windKt"], hemi)
            writer.writerow({"case_id": case_id, "sid": sid, "anchor_time": anchor["timestamp"], "anchor_lat": lat0,
                             "anchor_lon": lon0, "wind_kt": anchor["windKt"], "lead": lead,
                             "true_east": round(te, 2), "true_north": round(tn, 2),
                             "deep_u": round(winds["deep"][0], 3), "deep_v": round(winds["deep"][1], 3),
                             "shallow_u": round(winds["shallow"][0], 3), "shallow_v": round(winds["shallow"][1], 3),
                             **{f"f{j}": round(v, 3) for j, v in enumerate(feats)}})
        fh.flush()
        kept += 1
        if n % 25 == 0:
            print(f"{n}/{len(todo)} start points, {kept} kept", flush=True)
    fh.close()
    print(f"done: {kept} start points kept", flush=True)


if __name__ == "__main__":
    main()
