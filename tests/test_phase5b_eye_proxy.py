"""Leakage and determinism tests for the small Phase 5B proxy experiment."""
import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

from scripts.ml.run_phase5b_eye_proxy import (
    LABEL_MAP, PROHIBITED_MODEL_FEATURES, _channel_data, _center_pad,
    cnn_arrays, development_labels, development_records, fit_pixel_normalization,
    image_statistics, leave_one_storm_out, metric_dict, model_provenance,
    positive_class_weight,
)


class Phase5BEyeProxyTests(unittest.TestCase):
    def test_leave_one_storm_out_has_no_same_storm_leakage(self):
        storms = np.array(["A", "A", "B", "B", "C"])
        folds = leave_one_storm_out(storms)
        self.assertEqual(len(folds), 3)
        for train, evaluate, heldout in folds:
            self.assertTrue(len(evaluate))
            self.assertNotIn(heldout, storms[train])
            self.assertEqual(set(storms[evaluate]), {heldout})
            self.assertEqual(set(storms[train]) & set(storms[evaluate]), set())

    def test_ambiguous_labels_are_excluded_from_supervised_table(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "phase5a.csv"
            pd.DataFrame([
                {"sample_id":"a", "development_split":"train", "rule_version":"archer_eye_proxy_v1", "candidate_pattern_label":"EYE_PRESENT_PROXY"},
                {"sample_id":"b", "development_split":"train", "rule_version":"archer_eye_proxy_v1", "candidate_pattern_label":"NO_EYE_SIGNAL_PROXY"},
                {"sample_id":"c", "development_split":"train", "rule_version":"archer_eye_proxy_v1", "candidate_pattern_label":"AMBIGUOUS"},
            ]).to_csv(p, index=False)
            labels = development_labels(p)
        self.assertEqual(set(labels.sample_id), {"a", "b"})
        self.assertEqual(set(labels.target), set(LABEL_MAP.values()))

    def test_archer_odt_future_and_target_fields_are_prohibited(self):
        for field in ("eye_prob", "eye_comp", "ARCHER ring scores", "odt84", "wind_speed_kt", "central_pressure_hpa", "future fields", "label fields"):
            self.assertIn(field, PROHIBITED_MODEL_FEATURES)
        scene = {"fields":{"IRWIN":np.arange(16,dtype=np.float32).reshape(4,4)},
                 "masks":{"IRWIN":np.ones((4,4),dtype=bool)},
                 "lat":np.linspace(10,10.21,4,dtype=np.float32),
                 "lon":np.linspace(70,70.21,4,dtype=np.float32)}
        _, names = image_statistics([scene], ("IRWIN",))
        self.assertFalse(any(any(term in name.lower() for term in ("eye_prob","eye_comp","odt","wind","pressure","future","label")) for name in names))

    def test_normalization_is_fit_only_from_passed_training_scenes(self):
        def scene(value):
            x = np.full((2,2), value, dtype=np.float32)
            return {"fields":{"IRWIN":x},"masks":{"IRWIN":np.ones_like(x,dtype=bool)}}
        mean_a, std_a = fit_pixel_normalization([scene(200), scene(210)], ("IRWIN",))
        mean_b, std_b = fit_pixel_normalization([scene(200), scene(210)], ("IRWIN",))
        self.assertEqual(mean_a, mean_b); self.assertEqual(std_a, std_b)
        self.assertAlmostEqual(mean_a["IRWIN"], 205.0)
        self.assertAlmostEqual(std_a["IRWIN"], 5.0)
        # An evaluation storm is not an argument to the fitting routine.
        evaluation = scene(320)
        self.assertEqual(evaluation["fields"]["IRWIN"].mean(), 320)
        self.assertEqual(fit_pixel_normalization([scene(200),scene(210)],("IRWIN",))[0],mean_a)

    def test_preprocessing_is_deterministic_and_retains_missing_masks(self):
        ds = xr.Dataset({"IRWIN":(("lat","lon"),np.array([[200,np.nan],[400,250]],dtype=np.float32))},
                        coords={"lat":[10.,10.1],"lon":[70.,70.1]})
        values, mask = _channel_data(ds,"IRWIN")
        np.testing.assert_array_equal(mask,[[True,False],[False,True]])
        self.assertTrue(np.isnan(values[0,1]))
        scene = {"fields":{"IRWIN":values},"masks":{"IRWIN":mask}}
        pad1 = _center_pad(np.where(mask,values,0))
        pad2 = _center_pad(np.where(mask,values,0))
        np.testing.assert_array_equal(pad1,pad2)
        self.assertEqual(pad1.shape,(229,229))
        self.assertEqual(int(np.count_nonzero(pad1)),2)
        means,stds=fit_pixel_normalization([scene],("IRWIN",))
        x1=cnn_arrays([scene],("IRWIN",),means,stds)
        x2=cnn_arrays([scene],("IRWIN",),means,stds)
        np.testing.assert_array_equal(x1,x2)
        self.assertEqual(x1.shape,(1,2,229,229))
        self.assertEqual(float(x1[0,1].sum()),2.0)

    def test_class_weight_uses_training_fold_counts_without_oversampling(self):
        weight = positive_class_weight(np.array([0,0,0,1]))
        self.assertEqual(weight,3.0)
        with self.assertRaises(ValueError): positive_class_weight(np.array([0,0,0]))

    def test_model_provenance_records_rule_and_training_storms(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"labels.csv";p.write_text("frozen proposal")
            records=[{"sample_id":"A1","storm_id":"A"},{"sample_id":"B1","storm_id":"B"}]
            provenance=model_provenance("cnn_ir",records,p)
        self.assertEqual(provenance["target_version"],"archer_eye_proxy_v1")
        self.assertEqual(provenance["training_sample_ids"],["A1","B1"])
        self.assertEqual(provenance["training_storm_ids"],["A","B"])
        self.assertIn("odt84",provenance["prohibited_model_inputs"])
        self.assertEqual(len(provenance["phase5a_labels_sha256"]),64)

    def test_development_loader_ignores_former_test_measurements(self):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td);labels_path=td/"labels.csv";obs_path=td/"observations.csv"
            pd.DataFrame([{"sample_id":"TRAIN1","storm_id":"A","storm_name":"ALPHA","timestamp":"2000-01-01T00:00:00Z","development_split":"train","candidate_pattern_label":"EYE_PRESENT_PROXY","rule_version":"archer_eye_proxy_v1"}]).to_csv(labels_path,index=False)
            fields=["sample_id","split","storm_id","storm_name","timestamp","hursat_path","longitude","wind_speed_kt","central_pressure_hpa","quality_flag","hursat_eye_prob_pct","hursat_eye_completeness","hursat_odt84","wv_path","vis_path","future_wind_speed_kt_6h"]
            common={"storm_name":"ALPHA","timestamp":"2000-01-01T00:00:00Z","hursat_path":"train.nc","longitude":"70","wind_speed_kt":"50","central_pressure_hpa":"990","quality_flag":"OK","hursat_eye_prob_pct":"6","hursat_eye_completeness":".96","hursat_odt84":"4.2","wv_path":"train.nc","vis_path":"train.nc","future_wind_speed_kt_6h":"999"}
            with obs_path.open("w",newline="") as f:
                writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
                writer.writerow({**common,"sample_id":"TRAIN1","split":"train","storm_id":"A"})
                writer.writerow({**common,"sample_id":"FORMER_TEST1","split":"test","storm_id":"POISON","hursat_path":"missing-and-must-not-open.nc","wind_speed_kt":"bad-on-purpose","hursat_eye_prob_pct":"bad-on-purpose"})
            labels=development_labels(labels_path)
            rows=development_records(labels,obs_path)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["sample_id"],"TRAIN1")
        self.assertNotIn("future_wind_speed_kt_6h",rows[0])
        # Target-source metrics are present only as audit side information; model features are arrays.
        self.assertEqual(rows[0]["hursat_eye_prob_pct"],"6")

    def test_single_class_storm_metrics_are_explicitly_undefined(self):
        m=metric_dict(np.array([0,0]),np.array([.1,.7]))
        self.assertTrue(np.isnan(m["balanced_accuracy"]))
        self.assertEqual(m["balanced_accuracy_undefined_reason"],"single class in evaluation storm")
        self.assertTrue(np.isnan(m["roc_auc"]))
        self.assertEqual(m["roc_auc_undefined_reason"],"single class in evaluation storm")


if __name__ == "__main__":
    unittest.main()
