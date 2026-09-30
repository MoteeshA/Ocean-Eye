from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from cycloneai.models.imd_intensity import HORIZONS, forecast

ROOT = Path(__file__).resolve().parents[1]


def fixes():
    anchor = datetime(2026, 9, 20, 18, tzinfo=timezone.utc)
    return [{
        "observation_time": (anchor - timedelta(hours=18 - index * 6)).isoformat().replace("+00:00", "Z"),
        "latitude": 15 + index * .4,
        "longitude": 70 - index * .6,
        "wind_kt": 35 + index * 5,
        "intensity_wind_kt": 34 + index * 5,
        "wind_averaging_period": "3-minute sustained (IMD convention)",
    } for index in range(4)]


def test_versioned_intensity_model_forecasts_supported_horizons_from_matching_winds():
    result = forecast(fixes(), ROOT)
    assert result["model_id"] == "cyclora-imd-3min-intensity"
    assert result["model_version"] == "ibtracs-newdelhi-3min-hgb-v1"
    assert result["wind_averaging_period"].startswith("3-minute")
    assert [row["horizon_hours"] for row in result["horizons"]] == list(HORIZONS)
    assert all(np.isfinite(row["predicted_wind_kt"]) for row in result["horizons"])
    assert all(row["heldout_storm_count"] == 37 for row in result["horizons"])
    assert result["operational_guidance"] is False


def test_intensity_model_rejects_unmatched_wind_convention_and_irregular_history():
    sample = fixes()
    sample[0]["wind_averaging_period"] = "10-minute"
    with pytest.raises(ValueError, match="3-minute sustained"):
        forecast(sample, ROOT)
    sample = fixes()
    sample[-1]["observation_time"] = "2026-09-20T20:00:00Z"
    with pytest.raises(ValueError, match="six hours"):
        forecast(sample, ROOT)
