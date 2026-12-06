"""Offline tests for the geostationary infrared decoder, satellite choice and cloud analysis."""
import io

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from cycloneai.api import himawari_ir as ir


def _png(rgba: np.ndarray) -> bytes:
    out = io.BytesIO()
    Image.fromarray(rgba.astype(np.uint8), "RGBA").save(out, format="PNG")
    return out.getvalue()


@pytest.mark.parametrize("lon,expected", [
    (86.5, "himawari"), (169.0, "himawari"), (-175.0, "himawari"), (190.0, "himawari"),
    (-150.0, "goes-west"), (-75.0, "goes-east"), (20.0, None), (55.0, None),
])
def test_satellite_for_longitude(lon, expected):
    assert ir.satellite_for(lon) == expected


def test_decoder_orders_grey_temperatures_and_masks_space():
    rgba = np.zeros((1, 4, 4), dtype=np.uint8)
    rgba[0, 0] = (60, 60, 60, 255)     # dark grey: warm surface
    rgba[0, 1] = (220, 220, 220, 255)  # light grey: cold cloud top
    rgba[0, 2] = (0, 0, 0, 255)        # black: off the satellite disk
    rgba[0, 3] = (200, 200, 200, 0)    # transparent: no data
    bt = ir.decode_brightness_temperature(_png(rgba))[0]
    assert bt[0] > bt[1]
    assert 230 < bt[1] < 300 and 250 < bt[0] < 335
    assert np.isnan(bt[2]) and np.isnan(bt[3])


def test_decoder_colour_anchors_are_colder_than_grey():
    cold_rgb = ir._ANCHORS[-1][1]
    rgba = np.array([[[*cold_rgb, 255], [200, 200, 200, 255]]], dtype=np.uint8)
    bt = ir.decode_brightness_temperature(_png(rgba))[0]
    assert bt[0] < bt[1]
    assert bt[0] == pytest.approx(ir._ANCHORS[-1][0] + 273.15, abs=1.0)


def _synthetic_storm(eye: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lats = np.linspace(4.0, -14.0, 181)
    lons = np.linspace(77.0, 95.0, 181)
    lon_g, lat_g = np.meshgrid(lons, lats)
    r = np.hypot((lat_g + 5.0) * 111.2, (lon_g - 86.0) * 111.2)
    bt = np.full(r.shape, 295.0, dtype=np.float32)
    bt[r < 350] = 195.0                 # cold central dense overcast
    if eye:
        bt[r < 20] = 285.0              # warm, clear eye
    return bt, lats, lons


def test_analyse_finds_an_eye():
    bt, lats, lons = _synthetic_storm(eye=True)
    out = ir.analyse(bt, lats, lons, -5.0, 86.0)
    assert out["status"] == "OK"
    assert out["pattern"] == "Eye"
    assert out["eye_contrast_k"] > 50
    assert out["cold_cloud_km2_below_minus70c"] > 100_000


def test_analyse_finds_central_dense_overcast_without_eye():
    bt, lats, lons = _synthetic_storm(eye=False)
    out = ir.analyse(bt, lats, lons, -5.0, 86.0)
    assert out["pattern"] == "Central dense overcast"
    assert out["symmetry"] == pytest.approx(1.0, abs=0.05)


def test_analyse_without_coverage():
    bt = np.full((10, 10), np.nan, dtype=np.float32)
    out = ir.analyse(bt, np.linspace(0, -9, 10), np.linspace(80, 89, 10), -5.0, 86.0)
    assert out == {"status": "NO_COVERAGE"}


def test_gonu_demo_pack_endpoints():
    from cycloneai.api.app import app
    client = TestClient(app)
    listing = client.get("/api/demo/gonu")
    if listing.status_code == 404:
        pytest.skip("Demo pack not present in this checkout")
    body = listing.json()
    assert len(body["files"]) == 4 and all(name.endswith(".nc") for name in body["files"])
    assert client.get(f"/api/demo/gonu/{body['files'][0]}").status_code == 200
    assert client.get("/api/demo/gonu/START_HERE.txt").status_code == 404
    assert client.get("/api/demo/gonu/..%2F..%2FREADME.md").status_code == 404
