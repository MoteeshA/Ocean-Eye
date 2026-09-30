#!/usr/bin/env python3
"""Download real NOAA ADT scene records, join by source time, fit and evaluate."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from collections import Counter
import hashlib,json
import numpy as np,pandas as pd,requests,xarray as xr,joblib
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.metrics import balanced_accuracy_score,accuracy_score,f1_score,confusion_matrix
from sklearn.model_selection import LeaveOneGroupOut
from cycloneai.adt_scene import ARTIFACT,REPORT,SCENES,MODEL_ID
from cycloneai.pattern_morphology import hursat_morphology_features


def estimator():
    return make_pipeline(SimpleImputer(add_indicator=True),StandardScaler(),LogisticRegression(C=.1,class_weight='balanced',max_iter=3000))


def metrics(actual,predicted,classes):
    return {'n':len(actual),'accuracy':float(accuracy_score(actual,predicted)),
      'balanced_accuracy':float(balanced_accuracy_score(actual,predicted)),
      'macro_f1':float(f1_score(actual,predicted,labels=classes,average='macro',zero_division=0)),
      'confusion_matrix':confusion_matrix(actual,predicted,labels=classes).tolist(),'class_order':classes}


def main():
    observations=pd.read_csv(ROOT/'data/metadata/observations.csv');observations=observations[observations.split.isin(['train','validation'])]
    cache=ROOT/'data/raw/adt';cache.mkdir(parents=True,exist_ok=True)
    records=[];vectors=[];sources=[];skipped=Counter()
    for sid,rows in observations.groupby('storm_id'):
        url=f'https://storage.googleapis.com/noaa-ncei-ipg/datasets/hursat/adt/history-files/{sid}.nc';path=cache/f'{sid}.nc'
        if not path.is_file():
            response=requests.get(url,timeout=40);response.raise_for_status();path.write_bytes(response.content)
        sources.append({'storm_id':sid,'url':url,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        with xr.open_dataset(path) as ds:
            stamps=pd.to_datetime([str(a)+str(b).zfill(6) for a,b in zip(ds.Date.values,ds.Time.values)],format='%Y%b%d%H%M%S',utc=True)
            scenes=ds.Scene.values.astype(str);land=ds.Land.values
        for row in rows.to_dict('records'):
            target=pd.to_datetime(row['satellite_track_timestamp'],utc=True)
            delta=np.abs((stamps-target).total_seconds());index=int(np.argmin(delta))
            if delta[index]>45*60: skipped['time_mismatch']+=1;continue
            if land[index]!=2 or scenes[index] not in SCENES: skipped['land_or_unsupported_scene']+=1;continue
            with xr.open_dataset(ROOT/row['hursat_path']) as scene:
                try: x,names=hursat_morphology_features(scene.IRWIN.squeeze().values,scene.lat.squeeze().values,scene.lon.squeeze().values)
                except ValueError: skipped['input_contract']+=1;continue
            vectors.append(x);records.append({'sample_id':row['sample_id'],'storm_id':sid,'split':row['split'],
              'scene':SCENES[scenes[index]],'source_scene':scenes[index],'source_time':stamps[index].isoformat(),
              'time_offset_seconds':float(delta[index]),'source_url':url})
    frame=pd.DataFrame(records);x=np.asarray(vectors);y=frame.scene.to_numpy();train=frame.split.eq('train').to_numpy();val=~train
    classes=sorted(set(y[train]));counts=Counter(y[train]);groups=frame.storm_id.to_numpy()
    if len(classes)<3 or min(counts.values())<3: raise ValueError(f'Insufficient scene coverage: {counts}')
    folds=[];oof=np.empty(train.sum(),dtype=object)
    for fit,hold in LeaveOneGroupOut().split(x[train],y[train],groups[train]):
        model=estimator().fit(x[train][fit],y[train][fit]);pred=model.predict(x[train][hold]);oof[hold]=pred
        folds.append({'storm':str(groups[train][hold][0]),**metrics(y[train][hold],pred,classes)})
    model=estimator().fit(x[train],y[train]);pred=model.predict(x[val])
    artifact={'model':model,'features':names,'lower':np.nanmin(x[train],axis=0),'upper':np.nanmax(x[train],axis=0)}
    joblib.dump(artifact,ROOT/ARTIFACT,compress=3)
    report={'model_id':MODEL_ID,'label_type':'NOAA ADT-HURSAT v9 algorithm labels','classes':classes,
      'training_samples':int(train.sum()),'training_storms':len(set(groups[train])), 'training_class_counts':dict(counts),
      'validation':{**metrics(y[val],pred,classes),'storm_count':len(set(groups[val]))},
      'training_storm_cross_validation':metrics(y[train],oof,classes),'folds':folds,'sources':sources,'skipped':dict(skipped),
      'sha256':hashlib.sha256((ROOT/ARTIFACT).read_bytes()).hexdigest(),
      'limitations':['Algorithmic labels are not independent expert morphology truth.',
       'ADT uses HURSAT v07b; project crops can use an earlier HURSAT release. Matched by storm and satellite-source time within 45 minutes.',
       'Land and unknown scenes excluded. No POST_TROPICAL or NO_STORM classification.',
       'No validated INSAT or arbitrary upload transfer. Scores are uncalibrated.',
       'Development/validation storms only; no previously unseen project-wide final test.']}
    (ROOT/REPORT).parent.mkdir(parents=True,exist_ok=True);(ROOT/REPORT).write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    frame.to_csv(ROOT/'data/metadata/adt_scene_labels.csv',index=False)
    print(json.dumps({k:v for k,v in report.items() if k not in ('sources','folds')},indent=2))
if __name__=='__main__':main()
