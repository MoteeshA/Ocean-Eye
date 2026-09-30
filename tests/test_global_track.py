from pathlib import Path
import unittest

from fastapi.testclient import TestClient
from cycloneai.api.app import create_app
from cycloneai.models.global_track import forecast
from cycloneai.shadow_lab import issue_global_track_forecast, list_forecasts, prospective_metrics, verify_pending
from datetime import datetime, timedelta, timezone
import tempfile
import shutil
from unittest.mock import patch
from importlib import import_module


ROOT = Path(__file__).resolve().parents[1]


def sample_fixes():
    return [
        {"observation_time": f"2026-09-20T{hour:02d}:00:00Z", "latitude": lat,
         "longitude": lon, "wind_kt": wind}
        for hour, lat, lon, wind in (
            (0, 15.0, 70.0, 35), (6, 15.4, 69.4, 40),
            (12, 15.9, 68.8, 45), (18, 16.4, 68.2, 50),
        )
    ]


class GlobalTrackForecastTests(unittest.TestCase):
    def test_track_forecast_includes_ai_and_constant_velocity_paths(self):
        result = forecast(sample_fixes(), ROOT)
        self.assertEqual([point["horizon_hours"] for point in result["horizons"]], [6, 12, 24, 48, 72])
        self.assertEqual([point["horizon_hours"] for point in result["constant_velocity_horizons"]], [6, 12, 24, 48, 72])
        self.assertEqual(result["input_fix_count"], 4)
        for point in result["horizons"] + result["constant_velocity_horizons"]:
            self.assertTrue(-90 <= point["predicted_latitude"] <= 90)
            self.assertTrue(-180 <= point["predicted_longitude"] <= 180)

    def test_historical_model_comparison_has_holdout_scores(self):
        result = forecast(sample_fixes(), ROOT)
        self.assertEqual([row["horizon_hours"] for row in result["model_comparison"]], [6, 12, 24, 48, 72])
        for row in result["model_comparison"]:
            self.assertIsNotNone(row["retrospective_mean_error_km"])
            self.assertIsNotNone(row["constant_velocity_retrospective_mean_error_km"])
            self.assertGreater(row["heldout_storm_count"], 0)
            self.assertIn("NOT LIVE SKILL", row["status"])

    def test_model_rejects_insufficient_and_irregular_fix_history(self):
        with self.assertRaises(ValueError):
            forecast(sample_fixes()[:3], ROOT)
        irregular = sample_fixes()
        irregular[-1]["observation_time"] = "2026-09-20T20:00:00Z"
        with self.assertRaises(ValueError):
            forecast(irregular, ROOT)

    def test_track_forecast_api_exposes_comparison_and_district_screen(self):
        with TestClient(create_app(ROOT)) as client:
            response = client.post("/api/intelligence/track-forecast", json={"fixes": sample_fixes()})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(len(body["constant_velocity_horizons"]), 5)
        self.assertEqual(len(body["model_comparison"]), 5)
        self.assertIn("district_exposure", body)

    def test_eligible_global_forecast_is_append_only_and_verifiable(self):
        anchor_time = datetime(2026, 9, 20, 18, 0, tzinfo=timezone.utc)
        now = anchor_time + timedelta(minutes=10)
        positions = sample_fixes()
        fixes = []
        for point in positions:
            observed = datetime.fromisoformat(point["observation_time"].replace("Z", "+00:00"))
            fixes.append({**point, "provider": "India Meteorological Department / RSMC New Delhi",
                          "source_url": "https://example.test/bulletin.pdf",
                          "retrieved_at": (observed + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")})
        for fix in fixes[:-1]:
            fix["max_wind"] = {"minimum": 42, "maximum": 46, "unit": "kt",
                               "averaging_period": "3-minute sustained (IMD convention)"}
        storm = {**fixes[-1], "id": "storm-1", "system_id": "storm-1", "status": "CURRENT",
                 "max_wind": {"minimum": 48, "maximum": 52, "unit": "kt",
                              "averaging_period": "3-minute sustained (IMD convention)"},
                 "recent_official_fixes": fixes[:-1]}
        feed = {"status": "AVAILABLE", "provider": "India Meteorological Department / RSMC New Delhi",
                "source_url": storm["source_url"], "retrieved_at": now.isoformat().replace("+00:00", "Z"),
                "storms": [storm]}
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "shadow.sqlite3"
            first = issue_global_track_forecast(db_path, ROOT, feed, storm, now)
            second = issue_global_track_forecast(db_path, ROOT, feed, storm, now + timedelta(seconds=30))
            self.assertTrue(first["issued"])
            self.assertEqual(second["status"], "ALREADY_ISSUED")
            self.assertEqual(first["forecast_id"], second["forecast_id"])
            saved = [row for row in list_forecasts(db_path) if row["model_id"] == "cyclora-global-track-ml"]
            self.assertEqual(len(saved), 1)
            self.assertEqual(len(saved[0]["horizons"]), 10)  # five forecasts, each with two named baselines
            self.assertEqual(len(saved[0]["provenance"]), 4)
            self.assertEqual(saved[0]["input_snapshot_json"]["intensity_model_version"], "ibtracs-newdelhi-3min-hgb-v1")
            self.assertTrue(all(row["predicted_wind_kt"] is not None for row in saved[0]["horizons"] if row["horizon_hours"] <= 24))
            self.assertTrue(all("prospective wind verification pending" in row["wind_status"].lower()
                                for row in saved[0]["horizons"] if row["horizon_hours"] <= 24))

            verify_time = anchor_time + timedelta(hours=6, minutes=10)
            verify_fix = {"observation_time": (anchor_time + timedelta(hours=6)).isoformat().replace("+00:00", "Z"),
                          "latitude": 16.9, "longitude": 67.5,
                          "provider": "India Meteorological Department / RSMC New Delhi",
                          "source_url": storm["source_url"],
                          "max_wind": {"minimum": 52, "maximum": 58, "unit": "km/h",
                                       "averaging_period": "3-minute sustained (IMD convention)"},
                          "retrieved_at": (anchor_time + timedelta(hours=6, minutes=1)).isoformat().replace("+00:00", "Z"),
                          "validated": True, "system_id": "storm-1"}
            verify_feed = {**feed, "retrieved_at": verify_time.isoformat().replace("+00:00", "Z"),
                           "storms": [{**verify_fix, "id": "storm-1", "system_id": "storm-1", "status": "CURRENT"}]}
            result = verify_pending(db_path, verify_feed, verify_time)
            self.assertEqual(result["verified"], 1)
            refreshed = [row for row in list_forecasts(db_path) if row["model_id"] == "cyclora-global-track-ml"][0]
            h6 = next(row for row in refreshed["horizons"] if row["horizon_hours"] == 6)
            self.assertEqual(h6["verified_status"], "VERIFIED")
            self.assertIsNotNone(h6["track_error_km"])
            self.assertIsNotNone(h6["wind_error_kt"])
            metric = next(row for row in prospective_metrics(db_path)["by_horizon"]
                          if row["model_id"] == "cyclora-global-track-ml" and row["horizon_hours"] == 6)
            self.assertEqual(metric["wind_verified_n"], 1)
            self.assertIsNotNone(metric["wind_mae_kt"])

    def test_nrt_systems_route_issues_only_from_a_fresh_four_fix_official_feed(self):
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        fixes = []
        for index, (lat, lon) in enumerate(((15.0, 70.0), (15.4, 69.4), (15.9, 68.8), (16.4, 68.2))):
            observed = now - timedelta(hours=18 - 6 * index, minutes=5)
            fixes.append({"observation_time": observed.isoformat().replace("+00:00", "Z"), "latitude": lat,
                          "longitude": lon, "provider": "India Meteorological Department / RSMC New Delhi",
                          "source_url": "https://example.test/official.pdf",
                          "retrieved_at": (observed + timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
                          "max_wind": {"minimum": 48 + index, "maximum": 52 + index, "unit": "kt",
                                       "averaging_period": "3-minute sustained (IMD convention)"}, "pressure_hpa": 990 - index})
        storm = {**fixes[-1], "id": "nrt-storm", "system_id": "nrt-storm", "name": "TEST",
                 "status": "CURRENT", "recent_official_fixes": fixes[:-1],
                 "official_forecast": []}
        feed = {"provider": "India Meteorological Department / RSMC New Delhi", "status": "AVAILABLE",
                "source_url": storm["source_url"], "retrieved_at": now.isoformat().replace("+00:00", "Z"),
                "storms": [storm], "last_known_storms": []}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for relative in ("models/global_track", "artifacts/global_track", "models/shadow",
                             "artifacts/evaluation/storm_loso", "models/nrt_intensity", "artifacts/nrt_intensity",
                             "models/imd_intensity", "artifacts/imd_intensity",
                             "cycloneai/resources"):
                source = ROOT / relative
                destination = root / relative
                if source.is_dir():
                    shutil.copytree(source, destination)
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)
            app_module = import_module("cycloneai.api.app")
            with patch.object(app_module.IMDPublicBulletinProvider, "latest", return_value=feed):
                with TestClient(create_app(root)) as client:
                    response = client.get("/api/nrt/systems")
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertEqual(len(body["ai_track_forecasts"]), 1)
            issued = body["ai_track_forecasts"][0]
            self.assertEqual(issued["model_id"], "cyclora-global-track-ml")
            self.assertEqual([point["horizon_hours"] for point in issued["horizons"]], [6, 12, 24, 48, 72])
            self.assertEqual(len(issued["constant_velocity_horizons"]), 5)
            self.assertEqual(issued["readiness"], "PROSPECTIVE SHADOW VALIDATION · NOT OPERATIONAL")
            self.assertEqual(issued["intensity"]["model_version"], "ibtracs-newdelhi-3min-hgb-v1")
            self.assertEqual([point["horizon_hours"] for point in issued["intensity"]["horizons"]], [6, 12, 24])
            self.assertTrue(any(row["forecast_id"] == issued["forecast_id"] for row in body["shadow_forecasts"]))


if __name__ == "__main__":
    unittest.main()
