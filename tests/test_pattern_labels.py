"""Tests for the proposed ARCHER eye-proxy artifact; no model is trained."""
import csv
import tempfile
import unittest
from pathlib import Path

from scripts.analysis.propose_pattern_labels import (
    ALLOWED_INPUTS, build_proposal, label_row, training_rows, write_proposal,
)


def row(**overrides):
    value = {
        "sample_id": "S1_T0", "storm_id": "STORM1", "storm_name": "ALPHA",
        "timestamp": "2001-01-01T00:00:00Z", "split": "train",
        "hursat_eye_prob_pct": "6", "hursat_eye_completeness": ".96",
        "hursat_odt84": "4.2", "ir_path": "ir.nc", "wv_path": "wv.nc",
        "vis_path": "vis.nc", "longitude": "70", "quality_flag": "OK",
        "wind_speed_kt": "50", "future_wind_speed_kt_6h": "999",
        "satellite_file": "source-scene.nc", "satellite": "MET-7", "hursat_path": "crop.nc",
    }
    value.update(overrides)
    return value


class ProposedPatternLabelTests(unittest.TestCase):
    def test_deterministic_eye_proxy_label_and_provenance(self):
        a = label_row(row())
        b = label_row(row())
        self.assertEqual(a, b)
        self.assertEqual(a["candidate_pattern_label"], "EYE_PRESENT_PROXY")
        self.assertEqual(a["label_confidence_status"], "HIGH_PROXY_RULE_SUPPORT")
        self.assertEqual(a["label_reason"], "PUBLISHED_EYE_THRESHOLD_MET")
        self.assertIn("HURSAT-B1 v06 ARCHER", a["label_source"])
        self.assertEqual(a["source_scene_file"], "source-scene.nc")
        self.assertEqual(a["source_satellite"], "MET-7")
        self.assertEqual(a["rule_version"], "archer_eye_proxy_v1")
        self.assertEqual(a["storm_id"], "STORM1")

    def test_threshold_boundaries_are_explicit(self):
        self.assertEqual(label_row(row(hursat_eye_prob_pct="5", hursat_eye_completeness=".90"))["candidate_pattern_label"], "NO_EYE_SIGNAL_PROXY")
        self.assertEqual(label_row(row(hursat_eye_prob_pct="5.0001", hursat_eye_completeness=".95"))["candidate_pattern_label"], "AMBIGUOUS")
        self.assertEqual(label_row(row(hursat_eye_prob_pct="5.1", hursat_eye_completeness=".9501"))["candidate_pattern_label"], "EYE_PRESENT_PROXY")

    def test_missing_metrics_and_disagreement_are_ambiguous(self):
        missing = label_row(row(hursat_eye_prob_pct="-1"))
        conflict = label_row(row(hursat_eye_prob_pct="80", hursat_eye_completeness=".2"))
        self.assertEqual(missing["candidate_pattern_label"], "AMBIGUOUS")
        self.assertEqual(missing["label_reason"], "MISSING_ARCHER_METRIC")
        self.assertEqual(conflict["candidate_pattern_label"], "AMBIGUOUS")
        self.assertEqual(conflict["label_reason"], "THRESHOLD_DISAGREEMENT")

    def test_future_columns_do_not_change_label(self):
        a = label_row(row(future_wind_speed_kt_6h="999"))
        b = label_row(row(future_wind_speed_kt_6h="-999", future_latitude_48h="88"))
        self.assertEqual(a, b)
        self.assertNotIn("future_wind_speed_kt_6h", ALLOWED_INPUTS)

    def test_training_reader_excludes_nontraining_partitions(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "observations.csv"
            fields = list(ALLOWED_INPUTS) + ["future_wind_speed_kt_6h"]
            with source.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fields)
                writer.writeheader()
                writer.writerow(row())
                writer.writerow(row(sample_id="VALIDATION", split="validation", hursat_eye_prob_pct="100", hursat_eye_completeness="1"))
                writer.writerow(row(sample_id="FORMER_TEST", split="test", hursat_eye_prob_pct="100", hursat_eye_completeness="1"))
            found = training_rows(source)
            result = build_proposal(found)
            self.assertEqual(result.sample_id.tolist(), ["S1_T0"])
            self.assertEqual(result.storm_id.tolist(), ["STORM1"])

    def test_output_refuses_to_overwrite_observations(self):
        with tempfile.TemporaryDirectory() as td:
            obs = Path(td) / "observations.csv"
            obs.write_text("original\n")
            before = obs.read_bytes()
            import pandas as pd
            with self.assertRaises(ValueError):
                write_proposal(pd.DataFrame([label_row(row())]), obs, obs)
            self.assertEqual(obs.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
