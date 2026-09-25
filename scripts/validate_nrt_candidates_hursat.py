"""Storm-grouped exploratory check; excludes the compromised former test storms."""
from __future__ import annotations
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import xarray as xr

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cycloneai.nrt.candidate_detection import detect_frame, great_circle_km, METHOD_VERSION

obs=pd.read_csv(ROOT/"data/metadata/observations.csv")
meta=pd.read_csv(ROOT/"data/metadata/cyclones.csv").set_index("storm_id")
rows=[]
for row in obs.itertuples(index=False):
    if row.split=="test":
        continue
    p=Path(row.hursat_path)
    if not p.is_file():
        continue
    try:
        with xr.open_dataset(p,decode_cf=True,mask_and_scale=True) as ds:
            if "IRWIN" not in ds: continue
            bt=np.asarray(ds["IRWIN"].values,dtype=np.float32).squeeze()
            lat=np.asarray(ds["lat"].values,dtype=np.float32).squeeze()
            lon=np.asarray(ds["lon"].values,dtype=np.float32).squeeze()
            if lat.ndim==1 and lon.ndim==1: lat,lon=np.meshgrid(lat,lon,indexing="ij")
            if bt.ndim!=2 or lat.shape!=bt.shape or lon.shape!=bt.shape: continue
        candidates=detect_frame(bt,lat,lon,row.timestamp,"NOAA HURSAT-B1 IRWIN (exploratory proxy)")
        distances=[great_circle_km(float(row.latitude),float(row.longitude),c["center_lat"],c["center_lon"]) for c in candidates]
        nearest=min(distances) if distances else None
        maxdist=min(distances) if distances else None
        rows.append({"storm_id":row.storm_id,"storm_name":row.storm_name,"split":row.split,"timestamp":row.timestamp,
            "wind_speed_kt":None if pd.isna(row.wind_speed_kt) else float(row.wind_speed_kt),"candidate_count":len(candidates),
            "nearest_center_distance_km":round(nearest,2) if nearest is not None else None,
            "hit_within_250km":bool(maxdist is not None and maxdist<=250),
            "hit_within_500km":bool(maxdist is not None and maxdist<=500)})
    except Exception as exc:
        rows.append({"storm_id":row.storm_id,"storm_name":row.storm_name,"split":row.split,"timestamp":row.timestamp,"error":str(exc)})

df=pd.DataFrame(rows)
storms=[]
for storm_id,part in df.groupby("storm_id"):
    distances=part.nearest_center_distance_km.dropna()
    storms.append({"storm_id":storm_id,"storm_name":str(part.storm_name.iloc[0]),"split":str(part.split.iloc[0]),
        "scenes":int(len(part)),"scenes_with_candidates":int(part.candidate_count.gt(0).sum()),
        "misses":int(part.candidate_count.eq(0).sum()),"multiple_candidate_scenes":int(part.candidate_count.gt(1).sum()),
        "median_nearest_distance_km":float(distances.median()) if len(distances) else None,
        "hit_rate_250km":float(part.hit_within_250km.mean()),"hit_rate_500km":float(part.hit_within_500km.mean())})
all_df=pd.DataFrame(storms)
report={"method_version":METHOD_VERSION,"sensor_domain":"HURSAT-B1 historical proxy only; not INSAT-3DS validation",
 "evaluation_design":"Fixed detector thresholds; whole storms grouped; former test partition excluded; exploratory descriptive evaluation, no tuning",
 "storm_count":len(storms),"scene_count":len(df),"storms":storms,
 "aggregate":{"scene_detection_rate":float(df.candidate_count.gt(0).mean()) if len(df) else None,
    "hit_rate_within_250km":float(df.hit_within_250km.mean()) if len(df) else None,
    "hit_rate_within_500km":float(df.hit_within_500km.mean()) if len(df) else None,
    "median_nearest_center_distance_km":float(df.nearest_center_distance_km.median()) if df.nearest_center_distance_km.notna().any() else None,
    "missed_scenes":int(df.candidate_count.eq(0).sum()),"multiple_candidate_scenes":int(df.candidate_count.gt(1).sum()),
    "independent_negative_scenes":0,"false_positive_rate":None},
 "by_intensity":[]}
if len(df):
    bins=pd.cut(df.wind_speed_kt,[-np.inf,33,63,95,np.inf],labels=["<=33 kt","34-63 kt","64-95 kt",">95 kt"])
    for name,part in df.assign(intensity_bin=bins).groupby("intensity_bin",observed=False):
        if part.wind_speed_kt.notna().any():
            report["by_intensity"].append({"bin":str(name),"n_scenes":int(part.wind_speed_kt.notna().sum()),
              "detection_rate":float(part.candidate_count.gt(0).mean()),
              "hit_rate_250km":float(part.hit_within_250km.mean()),
              "median_nearest_center_distance_km":float(part.nearest_center_distance_km.median()) if part.nearest_center_distance_km.notna().any() else None})
out=ROOT/"artifacts/nrt_candidate_hursat_exploratory.json";out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
print(json.dumps(report,indent=2))
