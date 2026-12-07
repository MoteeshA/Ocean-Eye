import math
from pathlib import Path

import pytest

from cycloneai.models import intensity as im

ROOT = Path(__file__).resolve().parents[1]
needs_grid = pytest.mark.skipif(not (ROOT / "data/places/etopo_0p1.npz").is_file(), reason="depth grid not built")


def test_warmer_sea_allows_stronger_storms():
    assert im.mpi_kt(30.0) > im.mpi_kt(27.0) > im.mpi_kt(24.0)
    assert 150 < im.mpi_kt(30.0) < 175  # about 84 m/s


@needs_grid
def test_land_share_along_a_path():
    assert im.land_share(ROOT, [(15.0, 88.0), (16.0, 88.5)]) == 0.0  # Bay of Bengal
    assert im.land_share(ROOT, [(22.0, 78.0), (23.0, 79.0)]) == 1.0  # central India


@needs_grid
def test_features_measure_shear_trend_and_motion():
    f = dict(zip(im.FEATURES, im.features(
        ROOT, wind_kt=80, wind_m12=70, wind_m24=60, lat=15.0, lon=88.0, lat_m12=14.0, lon_m12=88.0, sst_c=29.0,
        u850=-5.0, v850=0.0, u200=10.0, v200=0.0, path24=[(15.0, 88.0), (16.0, 88.0)], path48=[(15.0, 88.0)], month=5)))
    assert f["dv12"] == 10 and f["dv24"] == 20
    assert f["shear_kt"] == pytest.approx(15 / im.KT)
    assert f["speed_kmh"] == pytest.approx(111.2 / 12, rel=0.01)
    assert f["potential_kt"] == pytest.approx(im.mpi_kt(29.0) - 80)
    assert f["land24"] == 0.0


def test_missing_environment_becomes_nan_not_an_error():
    x = im.features(ROOT, wind_kt=40, wind_m12=None, wind_m24=None, lat=-12.0, lon=60.0, lat_m12=None, lon_m12=None,
                    sst_c=None, u850=None, v850=None, u200=None, v200=None, path24=[(-12.0, 60.0)], path48=[(-12.0, 60.0)], month=1)
    f = dict(zip(im.FEATURES, x))
    assert math.isnan(f["sst_c"]) and math.isnan(f["shear_kt"]) and math.isnan(f["dv12"])


def test_explanations_name_the_main_cause():
    base = {"land24": 0.0, "shear_kt": 30.0, "sst_c": 29.0, "potential_kt": 60.0, "dv12": 0.0}
    assert "shear" in im._explain(base, -15)[0]
    assert "land" in im._explain({**base, "land24": 0.8}, -30)[0]
