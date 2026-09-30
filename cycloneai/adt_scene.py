"""ADT scene distillation on verified historical HURSAT crops.

Labels are NOAA ADT algorithm outputs, never independent human truth.
"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import joblib
import numpy as np
from cycloneai.pattern_morphology import hursat_morphology_features

MODEL_ID='oceaneye-adt-scene-v1'
ARTIFACT=Path('models')/f'{MODEL_ID}.joblib'
REPORT=Path('artifacts/classification')/f'{MODEL_ID}.json'
SCENES={'Eye':'EYE','PinholeEye':'EYE','LargeEye':'EYE','CDO':'CDO','IrrCDO':'IRREGULAR_CDO',
        'EmbCenter':'EMBEDDED_CENTER','CurvedBand':'CURVED_BAND','Shear':'SHEAR'}

@lru_cache(maxsize=2)
def _load(root,mtime):
    root=Path(root);report=json.loads((root/REPORT).read_text());path=root/ARTIFACT
    if report.get('model_id')!=MODEL_ID or hashlib.sha256(path.read_bytes()).hexdigest()!=report.get('sha256'):
        raise ValueError('ADT scene artifact checksum/version mismatch')
    return joblib.load(path),report


def model_status(root):
    root=Path(root)
    if not (root/ARTIFACT).is_file() or not (root/REPORT).is_file(): return {'status':'NOT_TRAINED','model_available':False}
    _,report=_load(str(root.resolve()),(root/ARTIFACT).stat().st_mtime_ns)
    return {'status':'TRAINED_LOW_VALIDATION_SKILL','model_available':True,**report}


def classify(root,field,lat,lon):
    root=Path(root)
    if not (root/ARTIFACT).is_file(): return {'status':'NOT_TRAINED'}
    artifact,report=_load(str(root.resolve()),(root/ARTIFACT).stat().st_mtime_ns)
    x,names=hursat_morphology_features(field,lat,lon)
    if names!=artifact['features']: raise ValueError('ADT model feature contract mismatch')
    p=artifact['model'].predict_proba(x.reshape(1,-1))[0];classes=list(artifact['model'].classes_)
    winner=int(np.argmax(p));outside=np.flatnonzero(np.isfinite(x)&((x<artifact['lower'])|(x>artifact['upper']))).tolist()
    return {'status':'LOW_VALIDATION_SKILL','class':classes[winner], 'probabilities':dict(zip(classes,map(float,p))),
        'score_is_calibrated':False,'input_domain':'Manifest-verified HURSAT IRWIN crop',
        'domain_screen':{'status':'OUTSIDE_TRAINING_RANGE' if outside else 'WITHIN_TRAINING_RANGE','features_outside_range':outside},
        'label_source':'NOAA ADT-HURSAT v9 algorithmic scene labels; not expert ground truth',
        'validation':report['validation'],'model_id':MODEL_ID,
        'warning':'Historical algorithm-label approximation. No validated INSAT/upload transfer or seven-class expert diagnosis.'}
