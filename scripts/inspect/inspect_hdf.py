#!/usr/bin/env python3
"""Inspect NetCDF/HDF scientific data and write actual dimensions, coordinates, attributes and value ranges."""
from pathlib import Path
import argparse,json,logging
import numpy as np,pandas as pd,xarray as xr
ROOT=Path(__file__).resolve().parents[2]
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s'); LOG=logging.getLogger('inspect_science')
def main():
 p=argparse.ArgumentParser(); p.add_argument('path',nargs='?',default='data/raw/noaa'); a=p.parse_args(); base=Path(a.path); base=base if base.is_absolute() else ROOT/base
 files=[base] if base.is_file() else sorted([*base.rglob('*.nc'),*base.rglob('*.nc4')])
 if not files: LOG.error('No NetCDF files under %s',base); return 1
 rows=[]
 for f in files:
  try:
   with xr.open_dataset(f) as ds:
    LOG.info('FILE %s dims=%s coords=%s attrs=%s',f,dict(ds.sizes),list(ds.coords),dict(ds.attrs))
    for n,v in ds.variables.items():
     arr=np.asarray(v.values); finite=np.isfinite(arr) if np.issubdtype(arr.dtype,np.number) else np.ones(arr.shape,dtype=bool); vals=arr[finite] if finite.any() else []
     row={'file':str(f),'variable':n,'dimensions':str(v.dims),'shape':str(v.shape),'dtype':str(v.dtype),'units':v.attrs.get('units',''),'valid_min':float(np.min(vals)) if len(vals) else '', 'valid_max':float(np.max(vals)) if len(vals) else '', 'missing_percentage':float(100*(1-finite.mean())) if finite.size and np.issubdtype(arr.dtype,np.number) else '', 'attrs_json':json.dumps(dict(v.attrs),default=str),'coordinates':'lat='+str(ds.lat.values[[0,-1]].tolist())+';lon='+str(ds.lon.values[[0,-1]].tolist()) if 'lat' in ds and 'lon' in ds else ''}
     rows.append(row); LOG.info('  %s dims=%s shape=%s units=%s range=%s..%s attrs=%s',n,v.dims,v.shape,row['units'],row['valid_min'],row['valid_max'],dict(v.attrs))
  except Exception as e: LOG.exception('Unreadable science file %s',f); rows.append({'file':str(f),'variable':'','attrs_json':json.dumps({'error':str(e)})})
 out=ROOT/'data/metadata/netcdf_inspection.csv'; out.parent.mkdir(parents=True,exist_ok=True); pd.DataFrame(rows).to_csv(out,index=False); LOG.info('Wrote %s',out); return 0
if __name__=='__main__': raise SystemExit(main())
