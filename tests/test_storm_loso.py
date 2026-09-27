import numpy as np

from scripts.ml.run_storm_loso import FEATURES, _predict_ridge, storm_folds


def test_leave_one_storm_out_is_disjoint_and_exhaustive():
    storms = ["A", "A", "B", "C", "D"]
    folds = list(storm_folds(storms))
    assert len(folds) == 4
    assert {held[0] for _, held in folds} == {"A", "B", "C", "D"}
    for train, held in folds:
        assert set(train).isdisjoint(held)
        assert set(train) | set(held) == {"A", "B", "C", "D"}


def test_ablation_schema_is_a_subset_of_full_and_has_feature_groups():
    assert all(len(indices) and indices.max() < 90 for indices in FEATURES.values())
    assert len(FEATURES["track_only"]) == 18
    assert len(FEATURES["position_history_only"]) == 8
    assert len(FEATURES["track_sst"]) == 34
    assert len(FEATURES["track_environment"]) == 78
    assert len(FEATURES["track_satellite_proxy"]) == 30
    assert len(FEATURES["full_multimodal"]) == 90


def test_storm_fold_rejects_empty_population():
    assert list(storm_folds([])) == []
