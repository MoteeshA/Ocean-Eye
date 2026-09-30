from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cycloneai.data import CHANNELS, CycloneSequenceDataset, TrainOnlyStandardizer, assert_storm_split_integrity, haversine_km, resolve_dataset_path
from cycloneai.baselines import constant_velocity
from cycloneai.features import TrainOnlyNormalizer, displacement_to_latlon, environmental_summary, local_displacement_km, pad_satellite_frame, solar_daylight_proxy, visible_mask_with_daylight
from cycloneai.training import assert_train_validation_only, masked_forecast_loss
from cycloneai.models.forecast import ForecastModel, count_parameters
import torch


class IntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.splits = pd.read_csv(ROOT / "data/metadata/splits.csv")
        cls.index = pd.read_csv(ROOT / "data/metadata/sequence_index.csv")

    def test_whole_storm_split_integrity(self):
        assert_storm_split_integrity(self.splits, self.index)
        self.assertEqual(self.splits.groupby("split").storm_id.nunique().to_dict(), {"test": 3, "train": 9, "validation": 3})

    def test_preprocessing_fit_rejects_non_train_rows(self):
        x = np.array([[1.0, np.nan], [3.0, 5.0]])
        with self.assertRaises(ValueError):
            TrainOnlyStandardizer().fit(x, ["train", "validation"])
        p = TrainOnlyStandardizer().fit(x, ["train", "train"])
        np.testing.assert_allclose(p.transform(x)[0], [-1, 0])

    def test_neural_normalizer_is_train_storm_only_and_transform_does_not_refit(self):
        split_map = dict(zip(self.splits.storm_id.astype(str), self.splits.split.astype(str)))
        train = np.asarray([[[1.0, np.nan], [3.0, 5.0]], [[5.0, 7.0], [7.0, 9.0]]])
        storms = self.splits[self.splits.split == "train"].storm_id.astype(str).tolist()[:2]
        norm = TrainOnlyNormalizer().fit(train, storms, split_map)
        state = norm.state_dict()
        with self.assertRaises(ValueError):
            TrainOnlyNormalizer().fit(train, [storms[0], self.splits[self.splits.split == "validation"].storm_id.iloc[0]], split_map)
        transformed = norm.transform(np.asarray([[[1e9, -1e9]]]))
        self.assertEqual(state, norm.state_dict())
        self.assertEqual(transformed.shape, (1, 1, 4))  # two values + two missing indicators

    def test_latlon_displacement_round_trip(self):
        east_north = local_displacement_km(15.0, 72.0, 15.7, 73.1)
        lat, lon = displacement_to_latlon(15.0, 72.0, east_north[0], east_north[1])
        self.assertLess(haversine_km(lat, lon, 15.7, 73.1), 0.5)

    def test_satellite_padding_keeps_values_and_marks_padding(self):
        source = np.arange(228 * 229, dtype=np.float32).reshape(228, 229)
        mask = np.ones_like(source, dtype=bool); mask[2, 3] = False
        padded, padded_mask = pad_satellite_frame(source, mask, (229, 229))
        np.testing.assert_array_equal(padded[:228], np.where(mask, source, 0.0))
        self.assertFalse(padded_mask[228].any())
        self.assertFalse(padded_mask[2, 3])

    def test_visible_channel_daylight_proxy(self):
        self.assertTrue(solar_daylight_proxy("2015-01-01T06:00:00Z", 0.0))
        self.assertFalse(solar_daylight_proxy("2015-01-01T00:00:00Z", 0.0))
        mask = np.ones((3, 4), bool)
        self.assertTrue(visible_mask_with_daylight(mask, True).all())
        self.assertFalse(visible_mask_with_daylight(mask, False).any())

    def test_train_validation_partition_guard_excludes_test_storms(self):
        split_map = dict(zip(self.splits.storm_id.astype(str), self.splits.split.astype(str)))
        train = self.splits[self.splits.split == "train"].storm_id.astype(str).tolist()
        validation = self.splits[self.splits.split == "validation"].storm_id.astype(str).tolist()
        test = self.splits[self.splits.split == "test"].storm_id.astype(str).tolist()
        assert_train_validation_only(train, validation, split_map)
        with self.assertRaises(ValueError):
            assert_train_validation_only(train + test[:1], validation, split_map)

    def test_split_loader_reads_only_its_partition(self):
        train = CycloneSequenceDataset(ROOT, split="train")
        val = CycloneSequenceDataset(ROOT, split="validation")
        self.assertEqual(set(train.observations.split), {"train"})
        self.assertEqual(set(train.sequences.split), {"train"})
        self.assertEqual(set(val.observations.split), {"validation"})
        self.assertEqual(set(val.sequences.split), {"validation"})
        self.assertFalse(set(train.sequences.storm_id) & set(val.sequences.storm_id))

    def test_environment_summary_shape(self):
        row = pd.read_csv(ROOT / "data/processed/train/observations.csv").iloc[0]
        values = environmental_summary(row)
        self.assertEqual(values.shape, (19,))

    def test_masked_loss_ignores_unavailable_targets_and_output_shape(self):
        model = ForecastModel("track", track_features=22).eval()
        track = torch.zeros((2, 4, 22), dtype=torch.float32)
        first = model(track)
        self.assertEqual(tuple(first.shape), (2, 3, 3))
        self.assertEqual(count_parameters(model) > 0, True)
        target = torch.zeros_like(first); mask = torch.ones_like(first, dtype=torch.bool)
        loss_a = masked_forecast_loss(first, target, mask)[0]
        target[0, 0, 2] = 1e6; mask[0, 0, 2] = False
        loss_b = masked_forecast_loss(first, target, mask)[0]
        # Since one element became unavailable, compare its standalone masked contribution invariance.
        pred2 = first.clone(); target2 = target.clone(); target2[0, 0, 2] = -1e6
        self.assertEqual(masked_forecast_loss(pred2, target, mask)[0].item(),
                         masked_forecast_loss(pred2, target2, mask)[0].item())

    def test_all_model_variants_have_multihorizon_output(self):
        track = torch.zeros((2, 4, 22), dtype=torch.float32)
        env = torch.zeros((2, 4, 38), dtype=torch.float32)
        sat = torch.zeros((2, 4, 6, 64, 64), dtype=torch.float32)
        for variant in ("track_env", "track_sat", "full"):
            model = ForecastModel(variant, track_features=22, env_features=38).eval()
            with torch.no_grad():
                output = model(track, env=env if variant in {"track_env", "full"} else None,
                               satellite=sat if variant in {"track_sat", "full"} else None)
            self.assertEqual(tuple(output.shape), (2, 3, 3))

    def test_future_targets_after_anchor_and_inputs_cut_off(self):
        ready = self.index[self.index.sequence_status == "READY"].iloc[0]
        anchor = pd.Timestamp(ready.anchor_timestamp)
        obs = pd.read_csv(ROOT / "data/metadata/observations.csv").set_index("sample_id")
        ids = [ready[f"sample_id_{s}"] for s in ("t_minus_18h", "t_minus_12h", "t_minus_6h", "t")]
        times = pd.to_datetime([obs.loc[i].timestamp for i in ids], utc=True)
        self.assertEqual(list(times), sorted(times))
        self.assertTrue(all(t <= anchor for t in times))
        self.assertEqual(times[-1], anchor)
        for lead in (6, 12, 24, 48):
            self.assertGreater(anchor + pd.Timedelta(hours=lead), times[-1])

    def test_train_targets_match_a_future_reference_fix(self):
        seq = self.index[(self.index.split == "train") & (self.index.sequence_status == "READY")].iloc[20]
        obs = pd.read_csv(ROOT / "data/metadata/observations.csv")
        obs = obs[obs.storm_id == seq.storm_id].copy()
        obs["time"] = pd.to_datetime(obs.timestamp, utc=True)
        anchor = pd.Timestamp(seq.anchor_timestamp)
        for lead in (6, 12, 24, 48):
            expected = anchor + pd.Timedelta(hours=lead)
            nearest = obs.iloc[(obs.time - expected).abs().argsort()[:1]].iloc[0]
            self.assertGreater(nearest.time, anchor)
            self.assertLessEqual(abs((nearest.time - expected).total_seconds()), 90 * 60)
            for col, target in (("latitude", f"future_latitude_{lead}h"),
                                ("longitude", f"future_longitude_{lead}h"),
                                ("wind_speed_kt", f"future_wind_speed_kt_{lead}h")):
                self.assertAlmostEqual(float(nearest[col]), float(seq[target]), places=5)

    def test_linked_source_times_do_not_exceed_observation_time(self):
        obs = pd.read_csv(ROOT / "data/metadata/observations.csv")
        obs["time"] = pd.to_datetime(obs.timestamp, utc=True)
        obs["track_time"] = pd.to_datetime(obs.satellite_track_timestamp, utc=True)
        obs["environment_time"] = pd.to_datetime(obs.wind_timestamp, utc=True)
        self.assertTrue((obs.track_time <= obs.time).all())
        self.assertTrue((obs.environment_time <= obs.time).all())

    def test_sequence_shape_order_and_target_masks(self):
        ds = CycloneSequenceDataset(ROOT, split="train")
        item = ds[0]
        self.assertEqual(item["track"].shape, (4, 4))
        self.assertEqual(item["track_mask"].shape, (4, 4))
        self.assertEqual(item["input_times"], sorted(item["input_times"]))
        self.assertEqual(list(item["targets"]), ["6h", "12h", "24h", "48h"])
        for t in item["targets"].values():
            self.assertEqual(t["values"].shape, (3,))
            np.testing.assert_array_equal(t["mask"], np.isfinite(t["values"]))

    def test_haversine_known_distance(self):
        self.assertAlmostEqual(haversine_km(0, 0, 0, 1), 111.195, delta=0.2)

    def test_physical_baseline_is_deterministic(self):
        item = CycloneSequenceDataset(ROOT, split="train")[0]
        self.assertEqual(constant_velocity(item, 24), constant_velocity(item, 24))

    def test_real_science_fields_and_missing_masks(self):
        # Load one actual ready window containing one of the six flagged partial/missing channel samples.
        obs = pd.read_csv(ROOT / "data/metadata/observations.csv")
        flagged_ids = set(obs.loc[obs.quality_flag != "OK", "sample_id"])
        seq = self.index[self.index.sequence_status == "READY"]
        flagged = obs[obs.sample_id.isin(flagged_ids)]
        import xarray as xr
        sample = None
        for _, candidate in flagged.iterrows():
            with xr.open_dataset(resolve_dataset_path(candidate.hursat_path, ROOT)) as opened:
                if any(c not in opened for c in CHANNELS):
                    sample = candidate
                    break
        self.assertIsNotNone(sample)
        fields = CycloneSequenceDataset._read(resolve_dataset_path(sample.hursat_path, ROOT), CHANNELS)
        self.assertTrue(any(fields[c]["missing"] for c in CHANNELS),
                        "missing source channel should be explicit in the loader mask record")
        # Exercise actual four-frame model-ready shape without stacking spatial grids.
        ready = next(r for _, r in seq.reset_index(drop=True).iterrows()
                     if sample.sample_id in [r[f"sample_id_{s}"] for s in ("t_minus_18h", "t_minus_12h", "t_minus_6h", "t")])
        ds = CycloneSequenceDataset(ROOT, split=ready.split)
        item_index = list(ds.sequences.sequence_id).index(ready.sequence_id)
        item = ds.__getitem__(item_index, include_fields=True)
        self.assertEqual(item["track"].shape, (4, 4))
        self.assertEqual(len(item["satellite"]), 4)
        self.assertEqual(len(item["sst"]), 4)
        self.assertEqual(len(item["environment"]), 4)
        self.assertEqual(item["sample_ids"], [ready[f"sample_id_{s}"] for s in ("t_minus_18h", "t_minus_12h", "t_minus_6h", "t")])


if __name__ == "__main__":
    unittest.main()
