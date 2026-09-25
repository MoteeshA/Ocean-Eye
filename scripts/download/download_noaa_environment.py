#!/usr/bin/env python3
"""Fetch account-free NOAA/PSL NCEP reanalysis wind and sea-level-pressure subsets for configured storms."""
from pathlib import Path
import logging
import pandas as pd
import xarray as xr
import yaml
ROOT=Path(__file__).resolve().parents[2]
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s');LOG=logging.getLogger('download_environment')
BASE='https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis'
def main():
 cfg=yaml.safe_load((ROOT/'configs/cyclones.yaml').read_text());track=pd.read_csv(ROOT/'data/interim/extracted/ibtracs_ni_cleaned.csv');outdir=ROOT/'data/raw/noaa/ncep_reanalysis_v1';outdir.mkdir(parents=True,exist_ok=True);rad=float(cfg['crop_radius_degrees'])
 for storm in cfg['storms']:
  sid=str(storm['storm_id']);rows=track[track.storm_id.astype(str)==sid].copy();rows['timestamp']=pd.to_datetime(rows.timestamp,utc=True);year=int(rows.timestamp.dt.year.min())
  if rows.timestamp.dt.year.nunique()!=1:raise RuntimeError(f'Cross-year storm needs segmented reanalysis fetch: {sid}')
  out=outdir/f'ncep_r1_environment_{sid}.nc'
  if out.exists():
   with xr.open_dataset(out) as check:
    if not {'u_wind','v_wind','slp','level','lat','lon','time'}.issubset(set(check.variables)|set(check.coords)):raise RuntimeError(f'Existing reanalysis subset incomplete: {out}')
    if str(check.attrs.get('storm_id'))!=sid:raise RuntimeError(f'Reanalysis storm ID does not match file name: {out}')
   LOG.info('Verified and preserving %s',out);continue
  lat0=float(rows.latitude.min())-rad;lat1=float(rows.latitude.max())+rad;lon0=max(0,float(rows.longitude.min())-rad);lon1=min(360,float(rows.longitude.max())+rad)
  t0=rows.timestamp.min().tz_localize(None).to_datetime64();t1=rows.timestamp.max().tz_localize(None).to_datetime64();region={'time':slice(t0,t1),'lat':slice(lat1,lat0),'lon':slice(lon0,lon1)}
  parts=[];urls=[]
  for folder,var,new in [('pressure','uwnd','u_wind'),('pressure','vwnd','v_wind'),('surface','slp','slp')]:
   url=f'{BASE}/{folder}/{var}.{year}.nc';urls.append(url);LOG.info('Subsetting official PSL source %s',url)
   with xr.open_dataset(url,engine='netcdf4') as ds:
    sel={k:v for k,v in region.items() if k in ds.dims or k in ds.coords}
    if folder=='pressure':sel['level']=[850,200]
    part=ds[[var]].sel(sel).load().rename({var:new})
    if part.sizes.get('time',0)==0 or part.sizes.get('lat',0)==0 or part.sizes.get('lon',0)==0:raise RuntimeError(f'Empty reanalysis selection for {sid} {var}')
    parts.append(part)
  combined=xr.merge(parts,compat='no_conflicts').sortby('time');combined.attrs={'storm_id':sid,'source_product':'NOAA PSL NCEP/NCAR Reanalysis 1','source_urls':' | '.join(urls),'source_resolution':'6-hourly, 2.5 degree','spatial_method':'native-coordinate extraction over track extent plus configured margin; no interpolation','u_v_levels_hPa':'850 and 200; slp in Pa'}
  tmp=out.with_suffix('.nc.part')
  try:combined.to_netcdf(tmp);tmp.replace(out)
  except Exception:tmp.unlink(missing_ok=True);raise
  LOG.info('Saved source-value subset %s dims=%s',out,dict(combined.sizes))
if __name__=='__main__':main()
