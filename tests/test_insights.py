"""Storm twins, season climatology and the shelter fallback."""
from pathlib import Path

import pytest

from cycloneai.api import insights

ROOT = Path(__file__).resolve().parents[1]
HAS_CATALOG = (ROOT / "data/catalog/ibtracs_v04r01.sqlite").exists()


@pytest.mark.skipif(not HAS_CATALOG, reason="IBTrACS catalog not present")
def test_twins_for_a_bay_of_bengal_storm_find_bay_storms():
    # A storm shaped like Fani (2019) a day before landfall.
    storm = {"id": "t", "current": {"time": "2026-05-01T00:00:00Z", "latitude": 16.5, "longitude": 85.5, "wind_kt": 110},
             "track": [{"time": "2026-04-30T00:00:00Z", "latitude": 15.0, "longitude": 85.0, "wind_kt": 100},
                       {"time": "2026-04-30T12:00:00Z", "latitude": 15.8, "longitude": 85.2, "wind_kt": 105}]}
    out = insights.storm_twins(ROOT, storm)
    assert 1 <= len(out["twins"]) <= 3
    for twin in out["twins"]:
        assert twin["path_after"] and 0 < twin["similarity"] <= 1
        lon, lat = twin["path_after"][0]
        assert 10 < lat < 22 and 80 < lon < 92


@pytest.mark.skipif(not HAS_CATALOG, reason="IBTrACS catalog not present")
def test_climatology_counts_are_plausible():
    out = insights.climatology(ROOT)
    assert 60 < out["average"]["storms"] < 110
    assert 2 < out["average"]["NI"] < 8
    assert sum(out["ni_months"][4:6]) > 0 and sum(out["ni_months"][9:12]) > sum(out["ni_months"][0:3])
    assert all(-90 < g["lat"] < 90 for g in out["genesis"])


def test_shelters_fall_back_to_nominatim_when_overpass_fails(monkeypatch):
    insights._shelter_cache.clear()

    class Boom:
        def raise_for_status(self):
            raise insights.requests.HTTPError("busy")

    class Hits:
        def raise_for_status(self):
            pass

        def json(self):
            return [{"lat": "19.82", "lon": "85.84", "name": "Puri Cyclone Shelter"}]

    monkeypatch.setattr(insights.requests, "post", lambda *a, **k: Boom())
    monkeypatch.setattr(insights.requests, "get", lambda *a, **k: Hits())
    monkeypatch.setattr(insights.time, "sleep", lambda s: None)
    out = insights.shelters(19.81, 85.83)
    assert "Nominatim" in out["source"]
    assert out["places"][0]["name"] == "Puri Cyclone Shelter" and out["places"][0]["distance_km"] < 3
