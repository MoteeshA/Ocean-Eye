"""Behavior tests for independently annotated multi-class morphology labels."""
import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from cycloneai.pattern_labels import PATTERN_CLASSES, aggregate_pattern_annotations, dawid_skene
from cycloneai.pattern_morphology import FEATURE_VERSION, hursat_morphology_features
from scripts.classification.train_pattern_morphology import train


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class PatternCrowdConsensusTests(unittest.TestCase):
    def test_feature_contract_keeps_fixed_ir_and_geolocation_and_rejects_resizing(self):
        axis = np.linspace(-8, 8, 229, dtype=np.float32)
        lat, lon = np.meshgrid(axis, axis, indexing="ij")
        field = 285 - 70 * np.exp(-((lat / 1.5) ** 2 + (lon / 1.5) ** 2))
        vector, names = hursat_morphology_features(field, lat, lon)
        self.assertEqual(len(vector), len(names))
        self.assertEqual(len(vector), 40)
        self.assertEqual(names[0], "valid_fraction")
        self.assertEqual(FEATURE_VERSION, "hursat_ir_radial_azimuth_stats_v1")
        with self.assertRaisesRegex(ValueError, "fixed HURSAT 229×229"):
            hursat_morphology_features(field[:100, :100], lat[:100, :100], lon[:100, :100])

    def test_dawid_skene_recovers_consensus_with_one_noisy_annotator(self):
        labels = ("EYE", "CURVED_BAND", "SHEAR")
        rows = []
        for label in labels:
            for i in range(20):
                for worker in range(10):
                    vote = label if worker < 8 else labels[(labels.index(label) + 1) % len(labels)]
                    rows.append({"sample_id": f"{label}_{i}", "annotator_id": f"r{worker}", "label": vote})
        post, _, _ = dawid_skene(rows)
        for label in labels:
            self.assertEqual(PATTERN_CLASSES[int(post[f"{label}_0"].argmax())], label)

    def test_aggregator_uses_manifest_identity_and_reports_quorum_and_soft_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "observations.csv"
            annotations = root / "ratings.csv"
            output = root / "consensus.csv"
            write_csv(manifest, [
                {"sample_id":"A", "storm_id":"ST1", "storm_name":"ONE", "timestamp":"t1", "split":"train"},
                {"sample_id":"B", "storm_id":"ST2", "storm_name":"TWO", "timestamp":"t2", "split":"validation"},
            ])
            ratings = []
            for worker in range(10):
                ratings.extend([
                    {"sample_id":"A", "annotator_id":f"r{worker}", "label":"eye"},
                    {"sample_id":"B", "annotator_id":f"r{worker}", "label":"curved band"},
                ])
            write_csv(annotations, ratings)
            result = aggregate_pattern_annotations(annotations, manifest, output_csv=output)
            self.assertEqual(result["annotated_samples"], 2)
            self.assertEqual(result["quorum_met"], 2)
            self.assertEqual(result["items"][0]["consensus_label"], "EYE")
            self.assertEqual(result["items"][1]["split"], "validation")
            self.assertGreater(result["items"][0]["p_eye"], .99)
            self.assertTrue(output.is_file())
            self.assertFalse(result["model_training_ready"])

    def test_test_partition_and_duplicate_votes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "observations.csv"
            annotations = root / "ratings.csv"
            write_csv(manifest, [{"sample_id":"TEST", "storm_id":"ST", "storm_name":"X", "timestamp":"t", "split":"test"}])
            write_csv(annotations, [{"sample_id":"TEST", "annotator_id":"r1", "label":"eye"},
                                    {"sample_id":"TEST", "annotator_id":"r1", "label":"eye"}])
            with self.assertRaisesRegex(ValueError, "more than once"):
                aggregate_pattern_annotations(annotations, manifest)
            write_csv(annotations, [{"sample_id":"TEST", "annotator_id":"r1", "label":"eye"}])
            with self.assertRaisesRegex(ValueError, "Former-test"):
                aggregate_pattern_annotations(annotations, manifest)

    def test_unmapped_and_unknown_labels_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "observations.csv"
            annotations = root / "ratings.csv"
            write_csv(manifest, [{"sample_id":"A", "storm_id":"ST", "storm_name":"X", "timestamp":"t", "split":"train"}])
            write_csv(annotations, [{"sample_id":"NOT_IN_MANIFEST", "annotator_id":"r1", "label":"eye"}])
            with self.assertRaisesRegex(ValueError, "Unknown sample_id"):
                aggregate_pattern_annotations(annotations, manifest)
            write_csv(annotations, [{"sample_id":"A", "annotator_id":"r1", "label":"intensifying"}])
            with self.assertRaisesRegex(ValueError, "unsupported label"):
                aggregate_pattern_annotations(annotations, manifest)

    def test_common_review_taxonomy_aliases_normalize_to_canonical_classes(self):
        from cycloneai.pattern_labels import _read_annotations
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "ratings.csv"
            write_csv(source, [{"sample_id":"A", "annotator_id":"r1", "label":"CBD"},
                               {"sample_id":"B", "annotator_id":"r2", "label":"central dense overcast"}])
            self.assertEqual([row["label"] for row in _read_annotations(source)], ["CURVED_BAND", "CDO"])

    def test_trainer_refuses_to_claim_a_model_without_independent_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(FileNotFoundError, "Aggregate expert/crowd annotations first"):
                train(labels_path=Path(tmp) / "missing-consensus.csv")


if __name__ == "__main__":
    unittest.main()
