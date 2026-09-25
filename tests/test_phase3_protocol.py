import unittest
from unittest.mock import patch
from pathlib import Path
import pandas as pd
import numpy as np

from cycloneai import phase3
from cycloneai.data import TrainOnlyStandardizer


class Phase3ProtocolTests(unittest.TestCase):
    def test_grouped_folds_never_split_a_storm(self):
        groups = np.repeat(np.array(["A", "B", "C", "D", "E", "F", "G", "H", "I"]), 4)
        for fit, held in phase3.grouped_folds(groups, 3):
            self.assertFalse(set(groups[fit]) & set(groups[held]))

    def test_every_ridge_oof_prediction_excludes_its_storm(self):
        groups = np.repeat(np.array(["A", "B", "C", "D", "E", "F"]), 8)
        x = np.column_stack([np.arange(len(groups)), np.sin(np.arange(len(groups)))])
        y = x[:, 0] * 0.1 + np.array([ord(s) for s in groups])
        pred, provenance = phase3.ridge_oof_predictions(x, y, groups, np.arange(len(groups)), 3)
        self.assertTrue(np.isfinite(pred).all())
        for i, group in enumerate(groups):
            self.assertNotIn(group, provenance[i].split(";"))

    def test_preprocessor_rejects_nontraining_fit_rows(self):
        with self.assertRaises(ValueError):
            TrainOnlyStandardizer().fit(np.ones((2, 2)), ["train", "validation"])

    def test_alpha_endpoints(self):
        base = np.array([1.0, -3.0])
        correction = np.array([4.0, 9.0])
        np.testing.assert_array_equal(phase3.alpha_blend(base, correction, 0), base)
        np.testing.assert_array_equal(phase3.alpha_blend(base, correction, 1), base + correction)

    def test_residual_target_is_actual_minus_baseline(self):
        np.testing.assert_array_equal(phase3.residual_target(np.array([12.0, -1.0]), np.array([10.0, 4.0])),
                                      np.array([2.0, -5.0]))

    def test_local_displacement_reconstructs(self):
        anchor = (18.0, 82.0)
        target = (20.0, 85.0)
        ne = phase3.displacement_ne_km(*anchor, *target)
        got = phase3.reconstruct_from_ne(*anchor, *ne)
        self.assertAlmostEqual(got[0], target[0], places=3)
        self.assertAlmostEqual(got[1], target[1], places=3)

    def test_training_loader_can_only_request_training_partition(self):
        with patch.object(phase3, "CycloneSequenceDataset", return_value="train-dataset") as mock_ds:
            self.assertEqual(phase3.load_training_partition("/project"), "train-dataset")
        mock_ds.assert_called_once_with("/project", split="train")

    def test_phase3_feature_context_cutoff_is_at_anchor(self):
        root = Path(__file__).resolve().parents[1]
        ds = phase3.load_training_partition(root)
        item = ds[0]
        anchor = pd.Timestamp(item["anchor_time"])
        self.assertTrue(all(pd.Timestamp(t) <= anchor for t in item["input_times"]))
        self.assertEqual(set(ds.sequences.split), {"train"})

    def test_analogue_fit_pool_contains_only_passed_training_storms(self):
        groups = np.array(["A", "A", "B", "B"])
        x = np.array([[0.0], [1.0], [2.0], [3.0]])
        y = np.array([1.0, 2.0, 3.0, 4.0])
        model = phase3.fit_residual_model("analogue", x, y, groups, k=1)
        self.assertEqual(set(model[4]), {"A", "B"})
        pred = phase3.predict_residual(model, np.array([[1.5]]), query_storms=np.array(["C"]))
        self.assertEqual(pred.shape, (1,))
        # A query belonging to one candidate storm cannot retrieve that storm's own row.
        pred_a = phase3.predict_residual(model, np.array([[0.0]]), query_storms=np.array(["A"]))
        self.assertEqual(float(pred_a[0]), 3.0)

    def test_phase3_scripts_never_request_compromised_partition(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "scripts/ml/run_phase3.py").read_text()
        self.assertNotIn('split="test"', source)
        self.assertNotIn("data/processed/test", source)

    def test_frozen_confirmation_is_config_driven_and_no_selector_in_confirmation(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "scripts/ml/run_phase3.py").read_text()
        section = source.split("def _confirmation", 1)[1].split("def main", 1)[0]
        self.assertIn("FROZEN.open()", section)
        self.assertNotIn("_select_config", section)
        self.assertLess(source.index("json.dump(config"), source.index("pred, val_metrics, val_per = _confirmation"))

    def test_phase3_selector_has_no_validation_input(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "scripts/ml/run_phase3.py").read_text()
        selector = source.split("def _select_config", 1)[1].split("def _write_uncertainty", 1)[0]
        self.assertNotIn("validation", selector.lower())
        self.assertNotIn("CycloneSequenceDataset", selector)

    def test_motion_features_use_only_four_observed_track_frames(self):
        item = {"track": np.array([[0, 0, 20, 1000], [1, 2, 22, 999],
                                    [3, 4, 25, 998], [6, 7, 26, 997]], dtype=float)}
        values, names = phase3.motion_features(item)
        self.assertEqual(len(values), len(names))
        self.assertIn("turn1_heading_cross", names)
        self.assertNotIn("future", " ".join(names).lower())


if __name__ == "__main__":
    unittest.main()
