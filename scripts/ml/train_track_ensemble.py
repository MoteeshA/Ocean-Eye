#!/usr/bin/env python3
"""Frozen chronological storm split, bootstrap ensemble and separate calibration."""
from __future__ import annotations
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from collections import defaultdict
from datetime import datetime, timedelta
import hashlib
import json
import math
import sqlite3
import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.multioutput import MultiOutputRegressor
from cycloneai.models.global_track import _features, _great_circle_km
from cycloneai.models.track_ensemble import ARTIFACT, METRICS, VERSION, HORIZONS, destination


def conformal_quantile(values, coverage=.8):
    a = np.sort(np.asarray(values, float))
    if not len(a) or not np.isfinite(a).all(): raise ValueError('Calibration errors must be finite and nonempty')
    rank = math.ceil((len(a)+1)*coverage)
    if rank > len(a): raise ValueError('Not enough independent storms for requested coverage')
    return float(a[rank-1])


def split_year(year):
    return 'train' if year <= 2015 else 'calibration' if year <= 2019 else 'evaluation'


def main():
    db = sqlite3.connect(ROOT/'data/catalog/ibtracs_v04r01.sqlite'); db.row_factory=sqlite3.Row
    storms=defaultdict(list)
    for row in db.execute('SELECT * FROM track_points ORDER BY sid,timestamp'):
        storms[row['sid']].append(dict(row))
    db.close()
    arrays={lead: [] for lead in HORIZONS}
    for sid, rows in storms.items():
        year=int(rows[0]['timestamp'][:4]); partition=split_year(year)
        by_time={datetime.fromisoformat(r['timestamp'].replace('Z','+00:00')):r for r in rows}
        for stamp, anchor in by_time.items():
            if stamp.hour%6 or stamp.minute: continue
            history=[by_time.get(stamp-timedelta(hours=h)) for h in (18,12,6,0)]
            if any(r is None for r in history): continue
            try: x=_features([{**r,'observation_time':r['timestamp']} for r in history])
            except (ValueError,TypeError): continue
            if not np.isfinite(x[:12]).all(): continue
            lat,lon=anchor['latitude'],anchor['longitude']
            for lead in HORIZONS:
                target=by_time.get(stamp+timedelta(hours=lead))
                if target is None or abs(target['latitude'])>60: continue
                # Exactly inverse to the serving projection, including dateline wrap.
                y=[((target['longitude']-lon+180)%360-180)*111.195*np.cos(np.radians(lat)),(target['latitude']-lat)*111.195]
                arrays[lead].append((sid,partition,x,y,lat,lon,target['latitude'],target['longitude'],anchor['basin']))
    artifact={'model_version':VERSION,'ensemble_size':3,'estimators':{}}
    report={'model_id':'cyclora-global-track-ml','model_version':VERSION,'horizons_hours':list(HORIZONS),
      'training_source':'NOAA/NCEI IBTrACS v04r01 local catalog, exact six-hour fixes',
      'training_method':'3 whole-storm bootstrap histogram-gradient-boosting regressors per lead',
      'split':'Whole storm by first observation year: train <=2015, calibration 2016–2019, evaluation >=2020',
      'evaluation_is_blind_final_test':False,
      'limitations':['Previous model versions used this catalog. Temporal evaluation is independent of this fit, not a previously unseen project-wide final test.',
        'Track history only; current satellite, SST and atmospheric fields are not inputs.',
        'Targets require surviving reported track positions at each lead; scores are conditional on target availability.',
        'No prospective live skill or live probability coverage established. Ensemble spread is not a probability.',
        'Long-lead tracks can be less accurate than official meteorological guidance.'],
      'evaluation':{},'calibration':{},'training_counts':{}}
    rng=np.random.default_rng(26070)
    for lead,rows in arrays.items():
        print(f'Training +{lead}h: {len(rows)} sequences',flush=True)
        x=np.asarray([r[2] for r in rows]); y=np.asarray([r[3] for r in rows]); groups=np.asarray([r[0] for r in rows])
        partitions=np.asarray([r[1] for r in rows]); tr=partitions=='train'; ca=partitions=='calibration'; ev=partitions=='evaluation'
        if any(len(set(groups[m]))<10 for m in (tr,ca,ev)): raise ValueError('Insufficient independent storms')
        if lead==6:
            artifact['domain']={'lower':np.nanquantile(x[tr],.001,axis=0).tolist(),'upper':np.nanquantile(x[tr],.999,axis=0).tolist()}
        unique=np.unique(groups[tr]); models=[]
        for member in range(3):
            sampled=rng.choice(unique,len(unique),replace=True); counts={s:int(sum(sampled==s)) for s in unique}
            weights=np.asarray([counts[s] for s in groups[tr]],float)
            model=MultiOutputRegressor(HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=15,
                min_samples_leaf=50,learning_rate=.06,l2_regularization=2,early_stopping=False,random_state=26070+member))
            model.fit(x[tr],y[tr],sample_weight=weights);models.append(model)
        artifact['estimators'][lead]=models
        predictions=np.mean([m.predict(x[~tr]) for m in models],axis=0)
        errors=defaultdict(list); baseline=defaultdict(list); basins=defaultdict(list)
        for row,pred in zip([r for r in rows if r[1]!='train'],predictions):
            sid,part,features,_,lat,lon,alat,alon,basin=row
            plat,plon=destination(lat,lon,*pred)
            error=_great_circle_km(plat,plon,alat,alon);errors[(part,sid)].append(error)
            clat,clon=destination(lat,lon,-features[7]*lead/features[11],-features[8]*lead/features[11])
            baseline[(part,sid)].append(_great_circle_km(clat,clon,alat,alon))
            if part=='evaluation': basins[basin].append(error)
        cal=[max(v) for (part,sid),v in errors.items() if part=='calibration']
        radius=conformal_quantile(cal)
        test=[v for (part,sid),v in errors.items() if part=='evaluation']
        cv=[v for (part,sid),v in baseline.items() if part=='evaluation']
        report['calibration'][str(lead)]={'storm_count':len(cal),'storm_max_p80_km':radius,'nominal_coverage':.8}
        report['evaluation'][str(lead)]={'storm_count':len(test),'sequence_count':int(ev.sum()),
          'mean_storm_error_km':float(np.mean([np.mean(v) for v in test])),
          'cv_mean_storm_error_km':float(np.mean([np.mean(v) for v in cv])),
          'median_error_km':float(np.median(np.concatenate(test))),
          'storm_coverage':float(np.mean([max(v)<=radius for v in test])),
          'basin_mean_error_km':{b:float(np.mean(v)) for b,v in basins.items()}}
        report['training_counts'][str(lead)]={'storms':len(unique),'sequences':int(tr.sum())}
        print(json.dumps(report['evaluation'][str(lead)]),flush=True)
    report['training_storm_count']=report['training_counts']['6']['storms'];report['training_sequence_count']=report['training_counts']['6']['sequences']
    report['heldout_storm_count']=report['evaluation']['6']['storm_count']
    path=ROOT/ARTIFACT;path.parent.mkdir(parents=True,exist_ok=True);joblib.dump(artifact,path,compress=3)
    report['artifact_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT/METRICS).write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print('Saved '+str(path),flush=True)

if __name__=='__main__': main()
