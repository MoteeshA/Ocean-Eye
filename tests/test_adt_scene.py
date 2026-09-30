from pathlib import Path
import csv
import numpy as np
import xarray as xr
from cycloneai.adt_scene import model_status,classify,SCENES
from cycloneai.api.pattern_classifier import match_verified_upload

ROOT=Path(__file__).resolve().parents[1]
def test_algorithmic_labels_are_separate_from_expert_truth():
    status=model_status(ROOT)
    assert status['model_available']
    assert status['status']=='TRAINED_LOW_VALIDATION_SKILL'
    assert status['label_type']=='NOAA ADT-HURSAT v9 algorithm labels'
    assert 'NO_STORM' not in status['classes']
    assert SCENES['PinholeEye']=='EYE'
    with (ROOT/'data/metadata/adt_scene_labels.csv').open() as stream:
        rows=list(csv.DictReader(stream))
    assert all(row['split'] in ('train','validation') for row in rows)
    assert max(float(row['time_offset_seconds']) for row in rows)<=2700

def test_verified_upload_identity_and_fitted_scene_inference(tmp_path):
    rows=list(csv.DictReader((ROOT/'data/metadata/observations.csv').open()))
    row=next(r for r in rows if r['split']=='train')
    original=ROOT/row['hursat_path'];uploaded=tmp_path/'renamed.nc';uploaded.write_bytes(original.read_bytes())
    assert match_verified_upload(ROOT,uploaded)==row['sample_id']
    uploaded.write_bytes(b'arbitrary image');assert match_verified_upload(ROOT,uploaded) is None
    with xr.open_dataset(original) as ds:
        result=classify(ROOT,ds.IRWIN.squeeze().values,ds.lat.squeeze().values,ds.lon.squeeze().values)
    assert result['status']=='LOW_VALIDATION_SKILL'
    assert np.isclose(sum(result['probabilities'].values()),1)
    assert result['score_is_calibrated'] is False
