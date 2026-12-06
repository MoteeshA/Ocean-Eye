"""Build the training table for the cloud-reading intensity model.

For recent storm fixes (IBTrACS last-3-years file; NASA GIBS keeps only about
the last 90 days of geostationary infrared) this fetches the geostationary
Band 13 infrared picture NASA GIBS published at that time, measures the cloud
pattern with the same ``analyse`` code the live app uses, and writes one row of
numbers per fix together with the best-track wind. Pictures are not kept.

    .venv/bin/python scripts/ml/collect_ir_intensity.py --target 3000
"""
from __future__ import annotations

import argparse
import csv
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cycloneai.api.himawari_ir import (SATELLITES, WMS, _smooth, analyse,  # noqa: E402
                                       decode_brightness_temperature, satellite_for, storm_box)
from cycloneai.models.ir_intensity import feature_row  # noqa: E402

OUT = ROOT / "data" / "training" / "ir_intensity_features.csv"
RECENT = ROOT / "data" / "raw" / "ibtracs_recent" / "ibtracs.last3years.list.v04r01.csv"
SIZE = 220
UA = {"User-Agent": "Ocean-Eye/1.0 (cyclone research demo)"}


def _ts(text: str) -> datetime:
    t = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def candidates(seed: int, days: int = 88) -> list[dict]:
    """Recent best-track fixes (IBTrACS last-3-years file) inside NASA GIBS's rolling ~90-day archive."""
    import pandas as pd
    d = pd.read_csv(RECENT, skiprows=[1], low_memory=False, keep_default_na=False, na_values=[" ", ""])
    d["t"] = pd.to_datetime(d["ISO_TIME"], utc=True)
    d["wind"] = pd.to_numeric(d["USA_WIND"], errors="coerce")
    d["lat"] = pd.to_numeric(d["LAT"], errors="coerce")
    d["lon"] = pd.to_numeric(d["LON"], errors="coerce")
    oldest = datetime.now(timezone.utc) - timedelta(days=days)
    d = d[(d["t"] >= oldest) & (d["wind"] >= 20) & (d["lat"].abs() <= 38) & d["NATURE"].isin(["TS", "NR", "MX"])]
    out, last = [], {}
    for r in d.sort_values(["SID", "t"]).itertuples():
        sat = satellite_for(r.lon)
        if sat is None:
            continue
        t = r.t.to_pydatetime()
        if r.SID in last and t - last[r.SID] < timedelta(hours=3):
            continue
        last[r.SID] = t
        out.append({"sid": r.SID, "name": r.NAME, "time": t, "lat": float(r.lat), "lon": float(r.lon),
                    "wind": float(r.wind), "basin": r.BASIN or "NA", "avg": "1-minute (USA agency)", "sat": sat,
                    "frame": t})
    random.Random(seed).shuffle(out)
    return out


def balanced(pool: list[dict], target: int) -> list[dict]:
    """Even out wind bins so strong storms are not swamped by weak ones; at most 80 per storm."""
    per_bin = max(1, target // 12)
    bins: dict[int, int] = {}
    per_storm: dict[str, int] = {}
    picked = []
    for row in pool:
        b = min(int(row["wind"] // 12.5), 11)
        if bins.get(b, 0) >= per_bin or per_storm.get(row["sid"], 0) >= 80:
            continue
        bins[b] = bins.get(b, 0) + 1
        per_storm[row["sid"]] = per_storm.get(row["sid"], 0) + 1
        picked.append(row)
    # Top up from the remainder if some bins were short.
    if len(picked) < target:
        chosen = {id(r) for r in picked}
        for row in pool:
            if len(picked) >= target:
                break
            if id(row) not in chosen and per_storm.get(row["sid"], 0) < 80:
                per_storm[row["sid"]] = per_storm.get(row["sid"], 0) + 1
                picked.append(row)
    return picked[:target]


def measure(row: dict, frame: datetime, session: requests.Session) -> dict | None:
    west, south, east, north = storm_box(row["lat"], row["lon"])
    if east > 180:
        west, east = west - (east - 180), 180.0
    if west < -180:
        west, east = -180.0, east + (-180 - west)
    params = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.1.1", "LAYERS": SATELLITES[row["sat"]]["layer"],
              "STYLES": "", "FORMAT": "image/png", "TRANSPARENT": "true", "SRS": "EPSG:4326",
              "BBOX": f"{west},{south},{east},{north}", "WIDTH": str(SIZE), "HEIGHT": str(SIZE),
              "TIME": frame.strftime("%Y-%m-%dT%H:%M:00Z")}
    for attempt in range(3):
        try:
            r = session.get(WMS, params=params, timeout=60)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
                break
        except requests.RequestException:
            pass
        time.sleep(2 + attempt * 3)
    else:
        return None
    bt = decode_brightness_temperature(r.content)
    if np.isfinite(bt).mean() < 0.85:
        return None
    bt = _smooth(bt)
    lats = np.linspace(north, south, SIZE, dtype=np.float32)
    lons = np.linspace(west, east, SIZE, dtype=np.float32)
    result = analyse(bt, lats, lons, row["lat"], row["lon"])
    if result.get("status") != "OK":
        return None
    feats = feature_row(result, row["lat"])
    return {"sample_id": f"{row['sid']}_{row['time']:%Y%m%dT%H%M}", "sid": row["sid"], "name": row["name"],
            "time": row["time"].strftime("%Y-%m-%dT%H:%MZ"), "frame_time": frame.strftime("%Y-%m-%dT%H:%MZ"),
            "satellite": row["sat"], "basin": row["basin"], "wind_averaging": row["avg"],
            "latitude": row["lat"], "longitude": row["lon"], "wind_kt": row["wind"],
            "pattern": result["pattern"], "bytes": len(r.content), **feats}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=3000)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    pool = candidates(args.seed)
    print(len(pool), "recent storm fixes inside the satellite archive window", flush=True)

    done: set[str] = set()
    if OUT.exists():
        with OUT.open() as fh:
            done = {r["sample_id"] for r in csv.DictReader(fh)}
    todo = [r for r in balanced(pool, args.target)
            if f"{r['sid']}_{r['time']:%Y%m%dT%H%M}" not in done]
    print(len(done), "already measured;", len(todo), "to fetch", flush=True)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    writer = None
    fh = OUT.open("a", newline="")
    session = requests.Session()
    session.headers.update(UA)
    ok = fail = total_bytes = 0
    with ThreadPoolExecutor(args.workers) as pool_ex:
        futures = [pool_ex.submit(measure, r, r["frame"], session) for r in todo]
        for i, fut in enumerate(as_completed(futures), 1):
            try:
                rec = fut.result()
            except Exception as exc:  # one bad picture must not stop the run
                rec = None
                print("error:", exc, flush=True)
            with lock:
                if rec is None:
                    fail += 1
                else:
                    total_bytes += rec.pop("bytes")
                    if writer is None:
                        writer = csv.DictWriter(fh, fieldnames=list(rec))
                        if not done:
                            writer.writeheader()
                    writer.writerow(rec)
                    fh.flush()
                    ok += 1
            if i % 50 == 0:
                print(f"{i}/{len(todo)} fetched, {ok} kept, {fail} skipped, {total_bytes / 1e6:.0f} MB", flush=True)
    fh.close()
    print(f"done: {ok} kept, {fail} skipped, {total_bytes / 1e6:.0f} MB fetched", flush=True)


if __name__ == "__main__":
    main()
