#!/usr/bin/env python3
"""Audit checksums, source coverage, sample links, sequences, physical ranges and storm splits."""
from pathlib import Path
import hashlib
import numpy as np,pandas as pd,xarray as xr,yaml
ROOT=Path(__file__).resolve().parents[2]
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def main():
 errors=[];cfg=yaml.safe_load((ROOT/'configs/cyclones.yaml').read_text());obs=pd.read_csv(ROOT/'data/metadata/observations.csv');man=pd.read_csv(ROOT/'data/metadata/download_manifest.csv');align=pd.read_csv(ROOT/'data/metadata/satellite_track_alignment.csv');splits=pd.read_csv(ROOT/'data/metadata/splits.csv');inventory=pd.read_csv(ROOT/'data/metadata/file_inspection.csv');seq=pd.read_csv(ROOT/'data/metadata/sequence_index.csv')
 if obs.empty:errors.append('observations.csv is empty')
 if obs.sample_id.duplicated().any():errors.append('duplicate sample_id values')
 if pd.to_datetime(obs.timestamp,utc=True).duplicated().any():errors.append('duplicate timestamps (may reveal storm identifier loss)')
 if obs.storm_id.astype(str).nunique()!=len(cfg['storms']):errors.append(f'expected configured {len(cfg["storms"])} storms; found {obs.storm_id.nunique()}')
 if len(align)!=len(inventory):errors.append(f'alignment rows ({len(align)}) differ from inspected HURSAT files ({len(inventory)})')
 if (align.status=='MATCHED_SELECTED').sum()!=len(obs):errors.append('selected alignment row count differs from observations')
 for _,r in splits.iterrows():
  assigned=obs.loc[obs.storm_id.astype(str)==str(r.storm_id),'split'].dropna().unique()
  if len(assigned)!=1 or assigned[0]!=r.split:errors.append(f'split leakage or inconsistency for storm {r.storm_id}')
 if set(splits.split)!={'train','validation','test'}:errors.append('train/validation/test do not all contain at least one complete storm')
 if len(seq)!=len(obs):errors.append('sequence index must explicitly account for every observation anchor')
 ready=seq[seq.sequence_status=='READY']
 for c in [f'sample_id_{h}' for h in ['t_minus_18h','t_minus_12h','t_minus_6h','t']]:
  if c in ready and ready[c].fillna('').eq('').any():errors.append(f'ready sequence has missing context link {c}')
 for col in ['hursat_path','sst_path','wind_path','pressure_path']:
  for p in obs[col].dropna().unique():
   if not p or not Path(p).exists():errors.append(f'missing referenced file in {col}: {p}')
 if (pd.to_numeric(obs.wind_time_difference_minutes,errors='coerce').dropna()>float(cfg['environmental_time_tolerance_minutes'])).any():errors.append('NCEP time mismatch exceeds configured tolerance')
 if not obs.pattern_label.fillna('').eq('').all():errors.append('pattern labels must remain undefined')
 for _,r in man.iterrows():
  p=Path(r.filename)
  if not p.exists():errors.append(f'missing manifest raw file: {p}')
  elif p.stat().st_size!=int(r.file_size):errors.append(f'manifest size mismatch: {p}')
  elif digest(p)!=r.checksum_sha256:errors.append(f'manifest checksum mismatch: {p}')
 for split in ['train','validation','test']:
  base=ROOT/f'data/processed/{split}'
  for filename in ['observations.csv','sequence_index.csv','storm_registry.csv']:
   if not (base/filename).exists():errors.append(f'missing processed {split} index: {filename}')
   elif filename=='observations.csv' and len(pd.read_csv(base/filename))!=int(obs.split.eq(split).sum()):errors.append(f'processed {split} observation index count mismatch')
 for p in obs.hursat_path.unique():
  try:
   with xr.open_dataset(p) as ds:
    if not {'lat','lon','IRWIN','IRWVP'}.issubset(set(ds.variables)):errors.append(f'missing HURSAT channels/geolocation: {p}')
    for var in ['IRWIN','IRWVP']:
     a=np.asarray(ds[var].values,dtype=float);v=np.isfinite(a)
     if np.any(v&((a<cfg['quality_limits']['brightness_temperature_kelvin'][0])|(a>cfg['quality_limits']['brightness_temperature_kelvin'][1]))):errors.append(f'out-of-range brightness temperature: {p}:{var}')
    if 'VSCHN' in ds:
     a=np.asarray(ds.VSCHN.values,dtype=float);v=np.isfinite(a)
     if np.any(v&((a<cfg['quality_limits']['visible_reflectance'][0])|(a>cfg['quality_limits']['visible_reflectance'][1]))):errors.append(f'visible reflectance outside configured physical range: {p}')
  except Exception as e:errors.append(f'unreadable cropped HURSAT {p}: {e}')
 for p in obs.sst_path.unique():
  try:
   with xr.open_dataset(p) as ds:
    a=np.asarray(ds.sst.values,dtype=float);v=np.isfinite(a)
    if np.any(v&((a< -3)|(a>45))):errors.append(f'OISST Celsius value outside physical range: {p}')
  except Exception as e:errors.append(f'unreadable cropped SST {p}: {e}')
 for p in obs.wind_path.unique():
  try:
   with xr.open_dataset(p) as ds:
    if not {'u_wind','v_wind','slp'}.issubset(ds.data_vars):errors.append(f'missing NCEP environment variables in {p}')
    for var,key in [('u_wind','ncep_wind_m_s'),('v_wind','ncep_wind_m_s'),('slp','ncep_slp_pa')]:
     a=np.asarray(ds[var].values,dtype=float);v=np.isfinite(a);lo,hi=cfg['quality_limits'][key]
     if np.any(v&((a<lo)|(a>hi))):errors.append(f'out-of-range NCEP {var} in {p}')
  except Exception as e:errors.append(f'unreadable NCEP crop {p}: {e}')
 report=ROOT/'data/metadata/validation.txt';report.write_text(('DATASET AUDIT: PASS\n' if not errors else 'DATASET AUDIT: FAIL\n')+f'Cyclones: {obs.storm_id.nunique()}\nSamples: {len(obs)}\nComplete sequences: {len(ready)} / {len(seq)}\nRaw manifest files: {len(man)}\nHURSAT alignment rows: {len(align)}\nWhole-storm split counts: {splits.split.value_counts().to_dict()}\n'+'\n'.join('- '+e for e in errors)+'\n');print(report.read_text(),end='');return 1 if errors else 0
if __name__=='__main__':raise SystemExit(main())
