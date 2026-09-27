"""Phase 7 historical observation matches must remain deterministic and non-forecasting."""
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from cycloneai.api.app import create_app
from cycloneai.api.catalog import connect
from cycloneai.api.similarity import (
    _angular_difference, _haversine_km, _season_delta, _wind_gap, _wind_kt,
    find_similar_observations,
)

PROJECT = Path(__file__).resolve().parents[1]


class FakeProvider:
    def __init__(self, feed):
        self.feed = feed

    def latest(self):
        return self.feed


class HistoricalSimilarityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        catalog_dir = cls.root / "data/catalog"
        catalog_dir.mkdir(parents=True)
        shutil.copyfile(PROJECT / "data/catalog/ibtracs_v04r01.sqlite.gz", catalog_dir / "ibtracs_v04r01.sqlite.gz")
        with connect(cls.root) as con:
            cls.fani = con.execute(
                "SELECT timestamp,latitude,longitude,wind_kt,wind_averaging_period FROM track_points "
                "WHERE sid=(SELECT sid FROM storms WHERE name='FANI' AND season=2019 LIMIT 1) "
                "AND latitude IS NOT NULL AND longitude IS NOT NULL ORDER BY timestamp LIMIT 1"
            ).fetchone()
        cls.app = TestClient(create_app(cls.root))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_geometry_handles_dateline_and_circular_heading(self):
        self.assertLess(_haversine_km(0, 179.5, 0, -179.5), 120)
        self.assertAlmostEqual(_angular_difference(355, 5), 10)

    def test_season_window_wraps_new_year(self):
        dec31 = datetime(2020, 12, 31, tzinfo=timezone.utc)
        jan1 = datetime(2019, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(_season_delta(dec31, jan1), 1)

    def test_wind_is_compared_only_for_explicit_three_minute_values(self):
        current = {"max_wind": {"minimum": 35, "maximum": 45, "unit": "km/h", "averaging_period": "3-minute sustained (IMD convention)"}}
        compatible = _wind_kt(current)
        self.assertIsNotNone(compatible)
        self.assertAlmostEqual(_wind_gap(compatible, 20), 0, places=6)
        current["max_wind"]["averaging_period"] = "10-minute sustained"
        self.assertIsNone(_wind_kt(current))
        self.assertIsNone(_wind_gap(None, 20))

    def test_only_valid_recent_official_observation_can_run_matching(self):
        observed = self.fani["timestamp"].replace(" ", "T")
        if not observed.endswith(("Z", "+00:00")):
            observed += "Z"
        current = {"id": "official-1", "source_status": "VALIDATED", "status": "CURRENT",
                   "observation_time": observed, "latitude": self.fani["latitude"], "longitude": self.fani["longitude"],
                   "basin": "Bay of Bengal", "classification": "DEPRESSION", "max_wind": None}
        now = datetime.fromisoformat(observed.replace("Z", "+00:00"))
        feed = {"status": "AVAILABLE", "cache_status": "FRESH", "storms": [current]}
        response = find_similar_observations(self.root, "official-1", FakeProvider(feed), now=now)
        self.assertEqual(response["status"], "AVAILABLE")
        self.assertEqual(response["current"]["sourceAgency"], "India Meteorological Department / RSMC New Delhi")
        self.assertTrue(response["results"])
        self.assertLessEqual(len(response["results"]), 5)
        self.assertTrue(all(result["basin"] == "North Indian Ocean" for result in response["results"]))
        self.assertFalse(any("forecast" in str(result).lower() for result in response["results"]))
        fani = next(result for result in response["results"] if result["historicalStormName"] == "FANI")
        fani_time = fani["matchedObservationTime"].replace(" ", "T")
        if not fani_time.endswith(("Z", "+00:00")):
            fani_time += "Z"
        self.assertEqual(fani_time, observed)
        self.assertIsNotNone(fani["matchedObservationIndex"])
        self.assertIn("same basin", fani["featuresUsed"])
        self.assertIsNone(fani["evidence"]["windDifferenceKt"])

    def test_stale_experimental_or_absent_fixes_return_unavailable(self):
        observed = "2019-04-25T18:00:00Z"
        valid = {"id": "official-1", "source_status": "VALIDATED", "status": "CURRENT",
                 "observation_time": observed, "latitude": 15, "longitude": 85, "basin": "Bay of Bengal"}
        now = datetime(2019, 4, 25, 18, tzinfo=timezone.utc)
        for storm in ({**valid, "status": "STALE"}, {**valid, "source_status": "EXPERIMENTAL"}):
            result = find_similar_observations(self.root, "official-1", FakeProvider({"status": "AVAILABLE", "storms": [storm]}), now=now)
            self.assertEqual(result["status"], "UNAVAILABLE")
            self.assertEqual(result["results"], [])
        result = find_similar_observations(self.root, "missing", FakeProvider({"status": "AVAILABLE", "storms": [valid]}), now=now)
        self.assertEqual(result["status"], "UNAVAILABLE")
        unavailable = find_similar_observations(self.root, "official-1", FakeProvider({"status": "PROVIDER_UNAVAILABLE", "storms": []}), now=now)
        self.assertEqual(unavailable["status"], "UNAVAILABLE")

    def test_api_constructs_input_from_provider_not_client_coordinates(self):
        from unittest.mock import patch
        now = datetime.now(timezone.utc)
        current = {"id": "official-api", "source_status": "VALIDATED", "status": "CURRENT",
                   "observation_time": now.isoformat().replace("+00:00", "Z"), "latitude": 15.0, "longitude": 85.0,
                   "basin": "Bay of Bengal", "classification": "DEPRESSION"}
        feed = {"status": "AVAILABLE", "cache_status": "FRESH", "storms": [current]}
        with patch("cycloneai.api.similarity.IMDPublicBulletinProvider.latest", return_value=feed):
            response = self.app.get("/api/catalog/similarity/current", params={"system_id": "official-api", "latitude": 0, "longitude": 0})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["current"]["latitude"], 15.0)
        self.assertEqual(body["current"]["longitude"], 85.0)
        self.assertIn("not a forecast", body["disclaimer"].lower())


if __name__ == "__main__":
    unittest.main()
