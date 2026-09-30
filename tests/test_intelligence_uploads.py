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
    assert result["pattern_model"]["status"] == "NOT RUN"
    assert "source is not verified HURSAT" in result["pattern_model"]["reason"]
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


def test_archive_hursat_proxy_endpoint_runs_only_on_development_samples(tmp_path):
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    rows = __import__("csv").DictReader((root / "data/metadata/observations.csv").open())
    sample = next(row for row in rows if row["split"] == "train" and row["hursat_path"])
    client = TestClient(create_app(root))
    response = client.get(f"/api/classification/hursat/{sample['sample_id']}")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["labels_used_for_inference"] is False
    assert result["source"].startswith("HURSAT-B1")
    assert result["morphology"]["status"] == "NOT_TRAINED"
    assert result["morphology"]["classes"] == ["EYE", "EMBEDDED_CENTER", "CDO", "CURVED_BAND", "SHEAR", "POST_TROPICAL", "NO_STORM"]
    assert result["prediction"]["status"] in {"RESEARCH PROXY ONLY", "MODEL UNAVAILABLE"}
    if result["prediction"]["status"] == "RESEARCH PROXY ONLY":
        assert 0 <= result["prediction"]["score"] <= 1
        assert result["prediction"]["input_domain"].startswith("HURSAT-B1")


def test_morphology_model_status_exposes_label_readiness_without_claiming_training():
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    response = TestClient(create_app(root)).get("/api/classification/morphology/status")
    assert response.status_code == 200
    status = response.json()
    assert status["model_id"] == "oceaneye_hursat_morphology_logistic_v1"
    assert status["model_available"] is False
    assert status["status"] == "AWAITING_INDEPENDENT_LABELS"
    assert status["labels_available"] is False
    assert status["training_eligible"] is False


def test_archive_hursat_proxy_endpoint_rejects_held_out_test_samples():
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    rows = __import__("csv").DictReader((root / "data/metadata/observations.csv").open())
    sample = next(row for row in rows if row["split"] == "test" and row["hursat_path"])
    response = TestClient(create_app(root)).get(f"/api/classification/hursat/{sample['sample_id']}")
    assert response.status_code == 403
