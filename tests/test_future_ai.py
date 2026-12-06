"""Cloud-reading intensity, people-at-risk wind zones and steering-wind forecast."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from cycloneai.api import people_at_risk as par
from cycloneai.models import ir_intensity, steering

ROOT = Path(__file__).resolve().parents[1]


# --- people at risk -----------------------------------------------------------

def test_estimated_radii_grow_with_wind():
    assert par.estimated_radii_nm(25) == {}
    ts = par.estimated_radii_nm(40)
    assert set(ts) == {"34"}
    cat3 = par.estimated_radii_nm(110)
    assert set(cat3) == {"34", "50", "64"}
    assert cat3["34"]["ne"] > cat3["50"]["ne"] > cat3["64"]["ne"] > 0
    assert cat3["34"]["ne"] > ts["34"]["ne"]


def test_quadrant_radii_only_count_the_right_side():
    steps = [{"lat": 20.0, "lon": 88.0, "radii": {"34": {"ne": 100, "se": 0, "sw": 0, "nw": 0}}}]
    lat = np.array([21.0, 19.0])  # one town NE, one SW, both ~150 km away
    lon = np.array([89.0, 87.0])
    level, first = par.zone_hits(steps, lat, lon)
    assert level.tolist() == [1, 0]
    assert first.tolist() == [0, -1]


def test_people_at_risk_counts_towns_on_the_track_and_none_at_sea():
    near_kolkata = [
        {"time": "2020-05-20T06:00:00Z", "latitude": 21.0, "longitude": 88.2, "wind_kt": 90},
        {"time": "2020-05-20T12:00:00Z", "latitude": 22.5, "longitude": 88.4, "wind_kt": 80},
    ]
    r = par.people_at_risk(ROOT, near_kolkata)
    assert r["status"] == "OK" and r["estimated_radii"] is True
    assert r["total_people"] > 5_000_000
    assert [z["code"] for z in r["zones"]] == ["64", "50", "34"]
    assert r["zones"][0]["people"] <= r["zones"][1]["people"] <= r["zones"][2]["people"]
    assert any(t["name"] == "Kolkata" for t in r["towns"])
    assert r["overlay"]["image"].startswith("data:image/png;base64,")

    open_sea = [{"time": "2026-12-06T06:00:00Z", "latitude": -12.0, "longitude": 70.0, "wind_kt": 90,
                 "wind_radii_nm": {"34": {"ne": 40, "se": 40, "sw": 40, "nw": 40}}}]
    sea = par.people_at_risk(ROOT, open_sea)
    assert sea["total_people"] == 0 and sea["estimated_radii"] is False


def test_weak_track_has_no_wind_zones():
    r = par.people_at_risk(ROOT, [{"time": "2020-01-01T00:00:00Z", "latitude": 15, "longitude": 80, "wind_kt": 25}])
    assert r["zones"] == [] and r["total_people"] == 0


# --- cloud-reading intensity ------------------------------------------------------

def _analysis(eye: bool) -> dict:
    return {"status": "OK", "pattern": "Eye" if eye else "Curved band", "coldest_k": 190.0,
            "eye": {"radius_km": 18, "contrast_k": 60} if eye else None, "eye_k": 270.0, "eyewall_k": 200.0,
            "eye_contrast_k": 70.0 if eye else 3.0, "cold_cloud_km2_below_minus60c": 90000,
            "cold_cloud_km2_below_minus70c": 40000, "cold_fraction_200km_below_minus40c": 0.9, "symmetry": 0.9,
            "radial_profile": [{"radius_km": r, "mean_k": 200.0 + r / 10, "min_k": 190.0} for r in ir_intensity.RINGS]}


def test_feature_row_has_every_model_feature():
    row = ir_intensity.feature_row(_analysis(True), -12.5)
    assert set(ir_intensity.FEATURES) <= set(row)
    assert row["abs_lat"] == 12.5 and row["has_eye"] == 1.0 and row["pattern_0"] == 1.0
    assert row["profile_slope_k"] == pytest.approx(row["ring400_mean_k"] - row["ring50_mean_k"])


def test_category_thresholds():
    assert ir_intensity.category(30) == "Depression"
    assert ir_intensity.category(64) == "Category 1"
    assert ir_intensity.category(140) == "Category 5"


def test_estimate_without_a_trained_model(tmp_path):
    assert ir_intensity.estimate(tmp_path, _analysis(True), 15)["status"] == "UNAVAILABLE"


@pytest.mark.skipif(not (ROOT / ir_intensity.ARTIFACT).is_file(), reason="cloud model not trained")
def test_trained_model_reads_an_eye_as_stronger_than_a_loose_band():
    eye = ir_intensity.estimate(ROOT, _analysis(True), 15)
    band = ir_intensity.estimate(ROOT, _analysis(False), 15)
    assert eye["status"] == band["status"] == "OK"
    assert eye["range_kt"][0] <= eye["wind_kt"] <= eye["range_kt"][1]
    assert eye["wind_kt"] > band["wind_kt"]


# --- steering winds ---------------------------------------------------------------------

def test_wind_direction_to_components():
    u, v = steering._uv([10.0, 10.0], [0.0, 270.0])  # from the north, from the west
    assert u[0] == pytest.approx(0, abs=1e-9) and v[0] == pytest.approx(-10)
    assert u[1] == pytest.approx(10) and v[1] == pytest.approx(0, abs=1e-9)


def test_ring_points_sit_about_five_degrees_out():
    pts = steering.ring_points(20.0, 88.0)
    assert len(pts) == 8
    for lat, lon in pts:
        d = math.hypot(lat - 20.0, (lon - 88.0) * math.cos(math.radians(20.0)))
        assert d == pytest.approx(5.0, abs=0.2)


def test_case_features_flip_north_south_for_the_southern_hemisphere():
    winds = {"deep": (-3.0, 2.0), "shallow": (-4.0, 1.0)}
    nh = steering.case_features(24, (-100, 50), (-90, 40), winds, 80, 1.0)
    sh = steering.case_features(24, (-100, -50), (-90, -40), {"deep": (-3.0, -2.0), "shallow": (-4.0, -1.0)}, 80, -1.0)
    assert nh == pytest.approx(sh)
    assert len(nh) == len(steering.FEATURE_NAMES)
    assert nh[4] == pytest.approx(-3.0 * 24 * 3.6)


def test_steering_forecast_without_a_trained_model(tmp_path):
    fixes = [{"observation_time": f"2026-12-06T{h:02d}:00:00Z", "latitude": 15, "longitude": 88} for h in (0, 6, 12, 18)]
    assert steering.forecast(tmp_path, fixes)["status"] == "UNAVAILABLE"


# --- repainted infrared tiles -------------------------------------------------------------

def test_calm_palette_hides_clear_sky_and_brightens_cold_tops():
    from cycloneai.api import ir_tiles
    bt = np.array([[300.0, 273.15 - 40, 273.15 - 80, np.nan]])
    rgba = ir_tiles.paint(bt, "enhanced")
    assert rgba[0, 0, 3] == 0            # warm sea: see-through
    assert rgba[0, 1, 3] > 150           # ordinary cloud: visible grey-white
    assert rgba[0, 2, :3].min() > 200    # coldest top: near-white glow
    assert rgba[0, 3, 3] == 0            # no data: see-through


def test_tile_requests_are_validated():
    from cycloneai.api import ir_tiles
    assert ir_tiles.valid("Himawari_AHI_Band13_Clean_Infrared", "2026-12-06T10:00:00Z", 4, 8, 11)
    assert not ir_tiles.valid("../../etc", "2026-12-06T10:00:00Z", 4, 8, 11)
    assert not ir_tiles.valid("Himawari_AHI_Band13_Clean_Infrared", "now", 4, 8, 11)
    assert not ir_tiles.valid("Himawari_AHI_Band13_Clean_Infrared", "2026-12-06T10:00:00Z", 9, 0, 0)


def test_natural_clouds_are_white_and_fade_out_over_warm_sea():
    from cycloneai.api import ir_tiles
    rgba = ir_tiles.paint(np.array([[300.0, 273.15 - 20, 273.15 - 80]]), "natural")
    assert rgba[0, 0, 3] == 0
    assert 0 < rgba[0, 1, 3] < rgba[0, 2, 3]
    assert (rgba[0, 2, :3] > 240).all()
