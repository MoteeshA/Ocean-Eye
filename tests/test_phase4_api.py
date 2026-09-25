"""Phase 4A API and truth-boundary checks (uses only train/validation partitions)."""
import unittest
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from cycloneai.api.app import create_app
from cycloneai.api.service import ReplayService
from cycloneai.data import CycloneSequenceDataset

ROOT = Path(__file__).resolve().parents[1]


class Phase4ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = ReplayService(ROOT)
        cls.client = TestClient(create_app(ROOT, cls.service))
        row = cls.service.replay_ds.sequences.iloc[0]
        cls.storm = str(row.storm_id)
        cls.anchor = pd.to_datetime(row.anchor_timestamp, utc=True).isoformat().replace("+00:00", "Z")

    def test_forecast_loader_excludes_future_target_columns(self):
        ds = CycloneSequenceDataset(ROOT, split="validation", include_targets=False)
        self.assertFalse(any(c.startswith("future_") or c.startswith("wind_target_") for c in ds.sequences.columns))
        item = ds[0]
        self.assertEqual(item["targets"], {})
        self.assertLessEqual(max(pd.to_datetime(item["input_times"], utc=True)), pd.Timestamp(item["anchor_time"]))

    def test_api_contract_and_historical_scope(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        storms = self.client.get("/api/storms").json()
        self.assertEqual(len(storms), 3)
        self.assertEqual({x["split"] for x in storms}, {"confirmation_validation"})
        self.assertEqual(self.client.get("/api/methodology").status_code, 200)
        evaluation = self.client.get("/api/evaluation").json()
        self.assertNotIn("former_test_results", evaluation)
        self.assertFalse(evaluation["independent_blinded_final_test_available"])
        paths = self.client.get("/openapi.json").json()["paths"]
        for path in ("/api/replay/{storm_id}/{timestamp}", "/api/forecast/{storm_id}/{timestamp}",
                     "/api/actual/{storm_id}/{timestamp}", "/api/satellite/{storm_id}/{timestamp}/{channel}",
                     "/api/storm-structure/{storm_id}/{timestamp}"):
            self.assertIn(path, paths)

    def test_replay_has_only_observations_at_or_before_anchor(self):
        response = self.client.get(f"/api/replay/{self.storm}/{self.anchor}")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        anchor = pd.Timestamp(payload["anchor_time"])
        self.assertTrue(all(pd.Timestamp(row["timestamp"]) <= anchor for row in payload["observed_track"]))
        self.assertEqual([f["offset_hours"] for f in payload["satellite_frames"]], [-18, -12, -6, 0])
        self.assertNotIn("actual_future", payload)
        self.assertEqual(payload["truth_state"].split(";")[0], "hidden")

    def test_forecast_truth_is_separate_and_horizons_are_exact(self):
        response = self.client.get(f"/api/forecast/{self.storm}/{self.anchor}")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(set(payload["forecast"]), {"+6h", "+12h", "+24h"})
        self.assertEqual(payload["truth_state"], "not_loaded")
        self.assertFalse(hasattr(self.service, "actual_ds"))
        self.assertNotIn("actual_future", payload)
        self.assertNotIn("forecast_errors", payload)
        for entry in payload["forecast"].values():
            self.assertIn("track", entry)
            self.assertIn("intensity", entry)
            self.assertEqual(entry["uncertainty"]["track"]["percentile"], 80)
            self.assertGreater(entry["uncertainty"]["track"]["sample_count"], 0)

    def test_actual_is_only_available_from_explicit_reveal_route(self):
        result = self.client.get(f"/api/actual/{self.storm}/{self.anchor}")
        self.assertEqual(result.status_code, 200, result.text)
        payload = result.json()
        self.assertIn("actual_future", payload)
        forecast = self.client.get(f"/api/forecast/{self.storm}/{self.anchor}").json()
        self.assertNotIn("actual_future", forecast)

    def test_analogue_candidates_and_satellite_products(self):
        analogue = self.client.get(f"/api/analogues/{self.storm}/{self.anchor}")
        self.assertEqual(analogue.status_code, 200, analogue.text)
        cases = analogue.json()["cases"]
        self.assertGreaterEqual(len(cases), 3)
        self.assertLessEqual(len(cases), 5)
        self.assertTrue(all(c["storm_id"] in set(self.service.train_ds.sequences.storm_id.astype(str)) for c in cases))
        sat = self.client.get(f"/api/satellite/{self.storm}/{self.anchor}/IRWIN")
        self.assertEqual(sat.status_code, 200, sat.text)
        scene = sat.json()
        self.assertEqual(scene["channel"], "IRWIN")
        self.assertEqual(scene["timestamp"], self.anchor)
        self.assertIn("lat", scene["coordinates"])
        self.assertIn("valid_mask", scene["data"])
        structure = self.client.get(f"/api/storm-structure/{self.storm}/{self.anchor}")
        self.assertEqual(structure.status_code, 200, structure.text)
        self.assertIn("not geometric cloud height", structure.json()["z_axis"])


if __name__ == "__main__":
    unittest.main()
