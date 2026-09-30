"""End-to-end contracts for the local satellite upload workspace."""
from __future__ import annotations

from io import BytesIO

import numpy as np
import xarray as xr
from fastapi.testclient import TestClient

from cycloneai.api.app import create_app


def _netcdf_bytes() -> bytes:
    lat = np.linspace(8.0, 24.0, 229, dtype=np.float32)
    lon = np.linspace(60.0, 76.0, 229, dtype=np.float32)
    yy, xx = np.meshgrid(lat, lon, indexing="ij")
    field = 285.0 - 70.0 * np.exp(-((yy - 16.0) ** 2 + (xx - 68.0) ** 2) / 7.0)
    ds = xr.Dataset(
        {"IRWIN": (("lat", "lon"), field.astype(np.float32), {"units": "K"})},
        coords={"lat": lat, "lon": lon, "time": np.datetime64("2015-11-04T18:00:00", "ns")},
    )
    return ds.to_netcdf()


def test_netcdf_upload_accepts_product_embedded_naive_utc_time(tmp_path):
    client = TestClient(create_app(tmp_path))
    response = client.post(
        "/api/intelligence/uploads",
        files={"file": ("megh.nc", BytesIO(_netcdf_bytes()), "application/x-netcdf")},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["observation_time"] == "2015-11-04T18:00:00Z"
    assert result["units"] == "K"
    assert result["field_shape"] == [229, 229]
    assert result["valid_pixels"] == 229 * 229
    assert result["image_url"].endswith("/image")
    assert result["pattern_model"]["status"] in {"RESEARCH PROXY ONLY", "MODEL UNAVAILABLE"}
    assert client.get(result["image_url"]).status_code == 200


def test_manual_naive_upload_time_is_still_rejected(tmp_path):
    client = TestClient(create_app(tmp_path))
    response = client.post(
        "/api/intelligence/uploads",
        data={"observation_time": "2015-11-04T18:00:00"},
        files={"file": ("frame.png", BytesIO(b"not-needed"), "image/png")},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Observation time must include a timezone"
