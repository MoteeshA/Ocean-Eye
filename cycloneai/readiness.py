"""Current artifact-backed capabilities, with machine-readable missing prerequisites."""
import json
from pathlib import Path
from cycloneai import notifications
from cycloneai.adt_scene import model_status
from cycloneai.pattern_morphology import morphology_model_status
from cycloneai.models.track_ensemble import METRICS, ARTIFACT


def readiness(root):
    root=Path(root)
    track=json.loads((root/METRICS).read_text()) if (root/METRICS).is_file() else {}
    intensity_path=root/'artifacts/imd_intensity/ibtracs-newdelhi-3min-hgb-v1.json'
    intensity=json.loads(intensity_path.read_text()) if intensity_path.is_file() else {}
    morphology=morphology_model_status(root/'models/oceaneye_hursat_morphology_logistic_v1.joblib',root/'data/metadata/pattern_labels_crowd_consensus.csv')
    return {'operational_forecast_certified':False,'capabilities':[
      {'id':'track','name':'Track ensemble','status':'TRAINED' if (root/ARTIFACT).is_file() else 'MISSING_ARTIFACT',
       'detail':'+6, +12, +24, +48 and +72 hours; four official fixes required. Live skill is still being measured.',
       'evidence':track.get('evaluation',{})},
      {'id':'intensity','name':'IMD intensity','status':'TRAINED' if intensity else 'MISSING_ARTIFACT',
       'detail':f"3-minute sustained wind; {intensity.get('training_storm_count',0)} training / {intensity.get('heldout_storm_count',0)} evaluation storms."},
      {'id':'adt','name':'ADT scene model','status':model_status(root)['status'],
       'detail':'Trained on NOAA algorithmic scene labels. Validation skill is low; requires review.'},
      {'id':'morphology','name':'Expert morphology','status':morphology['status'],
       'detail':'Seven-class model still requires independent human labels and subsequent evaluation.'},
      {'id':'email','name':'Email delivery','status':notifications.status(root/'data/nrt_cache/notifications.sqlite3')['status'],
       'detail':'Persistent queue and server worker implemented. Requires enabled sender credentials.'},
      {'id':'ir','name':'Satellite evolution','status':'OBSERVED_FRAMES',
       'detail':'Replay uses available dated observations. Future cloud evolution is not predicted.'},
      {'id':'hazards','name':'Rain, wind and surge impacts','status':'REQUIRES_HAZARD_DATA_AND_MODELS',
       'detail':'District proximity is implemented; hazard probabilities and damage estimates are not.'},
      {'id':'multimodal','name':'Live satellite and atmosphere forecasting','status':'REQUIRES_ALIGNED_DATA_AND_TRAINING',
       'detail':'Current track models use position history. Satellite and weather layers remain separate observations/guidance.'}
    ]}
