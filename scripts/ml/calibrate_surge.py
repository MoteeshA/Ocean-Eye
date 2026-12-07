"""Check and scale the storm-surge estimate against observed peak surges of well-known storms.

    .venv/bin/python scripts/ml/calibrate_surge.py

Prints each storm's estimate for a range of wind scales and the scale with the smallest error.
Put the chosen scale into WIND_SCALE and the errors into ACCURACY in cycloneai/api/storm_surge.py.
"""
from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cycloneai.api.people_at_risk import _steps  # noqa: E402
from cycloneai.api.storm_surge import CALIBRATION, peak_surge  # noqa: E402


def track(con: sqlite3.Connection, sid: str) -> list[dict]:
    rows = con.execute("SELECT timestamp, latitude, longitude, wind_kt FROM track_points WHERE sid=? AND wind_kt IS NOT NULL "
                       "ORDER BY timestamp", (sid,)).fetchall()
    return [{"time": t, "latitude": la, "longitude": lo, "wind_kt": w} for t, la, lo, w in rows]


def main() -> None:
    con = sqlite3.connect(ROOT / "data" / "catalog" / "ibtracs_v04r01.sqlite")
    scales = np.round(np.arange(0.2, 1.01, 0.05), 2)
    table = {}
    for sid, (name, observed) in CALIBRATION.items():
        steps = _steps(track(con, sid))
        t0 = time.time()
        table[sid] = [float(peak_surge(ROOT, steps, s)["surge"].max()) for s in scales]
        print(f"{name:14s} observed {observed:4.1f} m   scale 0.4 -> {table[sid][4]:.1f} m  1.0 -> {table[sid][-1]:.1f} m  ({time.time() - t0:.1f}s)")
    obs = np.array([CALIBRATION[s][1] for s in table])
    est = np.array([table[s] for s in table])
    err = np.abs(np.log(est / obs[:, None])).mean(axis=0)
    k = int(np.argmin(err))
    best = est[:, k]
    print(f"\nbest scale {scales[k]}  typical factor off x{np.exp(err[k]):.2f}  "
          f"mean abs error {np.abs(best - obs).mean():.2f} m  within 50%: {(np.abs(best / obs - 1) <= 0.5).mean() * 100:.0f}%")
    for sid, b in zip(table, best):
        print(f"  {CALIBRATION[sid][0]:14s} observed {CALIBRATION[sid][1]:4.1f}  estimated {b:4.1f}")


if __name__ == "__main__":
    main()
