from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from cycloneai.api import storm_surge as ss

ROOT = Path(__file__).resolve().parents[1]
needs_grid = pytest.mark.skipif(not (ROOT / ss.GRID).is_file(), reason="depth grid not built")


def _track(lat0, lon0, dlat, dlon, wind, hours=36):
    t0 = datetime(2024, 9, 1, tzinfo=timezone.utc)
    return [{"time": (t0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ"), "latitude": lat0 + dlat * h / 6,
             "longitude": lon0 + dlon * h / 6, "wind_kt": wind} for h in range(0, hours + 1, 6)]


def test_pressure_drop_follows_atkinson_holliday():
    assert 60 < ss.pressure_drop_hpa(100) < 72
    assert ss.pressure_drop_hpa(0) == 0


def test_vortex_turns_the_right_way_in_each_hemisphere():
    north = {"lat": 20.0, "lon": 90.0, "wind": 100}
    u, v, dp = ss.vortex(north, (0.0, 0.0), np.array([20.0]), np.array([90.5]))
    assert v[0] > 0 and dp[0] > 0  # east of the eye the wind blows north (anticlockwise)
    south = {"lat": -20.0, "lon": 90.0, "wind": 100}
    _, v, _ = ss.vortex(south, (0.0, 0.0), np.array([-20.0]), np.array([90.5]))
    assert v[0] < 0  # clockwise in the south


@needs_grid
def test_grid_knows_land_and_sea():
    land = ss.is_land(ROOT, np.array([23.0, 15.0]), np.array([78.0, 88.0]))
    assert land.tolist() == [True, False]  # central India, Bay of Bengal


@needs_grid
def test_major_hurricane_into_shallow_gulf_coast_gives_big_surge_on_its_right():
    # A 120 kt storm heading north into Mississippi (wide, shallow shelf).
    r = ss.storm_surge(ROOT, _track(27.0, -89.3, 0.9, 0.0, 120), label="test")
    assert r["status"] == "OK"
    assert r["peak_m"] > 4
    assert r["peak_place"]["longitude"] > -89.6  # east (right) of the track
    assert r["levels"][0]["level"] == "Extreme"
    assert r["towns"] and all(t["surge_m"] > 0 for t in r["towns"])


@needs_grid
def test_storm_far_out_at_sea_gives_no_surge():
    r = ss.storm_surge(ROOT, _track(15.0, -40.0, 0.5, -0.5, 110), label="open ocean")
    assert r["status"] == "OK" and r["peak_m"] == 0.0 and r["coast"] == []


def test_needs_a_track():
    assert ss.storm_surge(ROOT, [], label="x")["status"] == "NO_TRACK"
