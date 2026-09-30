import numpy as np
import pytest
from pathlib import Path
from scripts.ml.train_track_ensemble import conformal_quantile,split_year
from cycloneai.models.track_ensemble import destination,domain_status,HORIZONS
from cycloneai.models.global_track import forecast
from tests.test_global_track import sample_fixes

ROOT=Path(__file__).resolve().parents[1]

def test_finite_sample_quantile_and_chronological_partitions():
    assert conformal_quantile(range(10),.8)==8
    with pytest.raises(ValueError): conformal_quantile([], .8)
    assert [split_year(y) for y in (2015,2016,2019,2020)]==['train','calibration','calibration','evaluation']

def test_geography_and_domain_screen():
    lat,lon=destination(10,179,500,0)
    assert lat==10 and -180<=lon<0
    result=domain_status([4,np.nan,1],{'lower':[0,0,0],'upper':[2,2,2]})
    assert result['outside_feature_indices']==[0] and result['missing_feature_indices']==[1]

def test_trained_ensemble_serves_all_leads_with_calibration_evidence():
    result=forecast(sample_fixes(),ROOT)
    assert [p['horizon_hours'] for p in result['horizons']]==list(HORIZONS)
    for point in result['horizons']:
        assert len(point['ensemble_members'])==3
        assert point['uncertainty']['calibration_storms']>=10
        assert 0<=point['uncertainty']['evaluation_storm_coverage']<=1
        assert point['uncertainty']['p80_radius_km']>0
    assert result['model_version']=='ibtracs-track-ensemble-v2'

def test_nonfinite_older_fix_is_rejected():
    fixes=sample_fixes();fixes[0]['longitude']=float('nan')
    with pytest.raises(ValueError,match='finite'):forecast(fixes,ROOT)
