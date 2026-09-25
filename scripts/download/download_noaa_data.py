#!/usr/bin/env python3
"""Download public NOAA HURSAT and daily OISST files without credentials; validate and preserve raw inputs."""
from pathlib import Path
from datetime import datetime, timedelta
import hashlib, logging, tarfile, requests, pandas as pd, yaml, xarray as xr
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[2]
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s'); LOG=logging.getLogger('download_noaa')
def sha256(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def verify(path,is_archive):
 if is_archive:
  with tarfile.open(path,'r:gz') as tf:
   ms=tf.getmembers()
   if not ms or not any(m.isfile() and m.name.endswith('.nc') for m in ms):raise RuntimeError(f'Invalid or empty HURSAT archive: {path}')
 else:
  with xr.open_dataset(path,engine='netcdf4') as ds:
   if not {'sst','lat','lon','time'}.issubset(ds.variables):raise RuntimeError(f'Invalid OISST NetCDF: {path}')
   expected=path.name.split('.')[-2]
   actual=pd.Timestamp(ds.time.values[0]).strftime('%Y%m%d') if ds.sizes.get('time',0)==1 else ''
   if actual!=expected:raise RuntimeError(f'OISST time coordinate does not match filename {path.name}: {actual}')
def fetch(url,path):
 path.parent.mkdir(parents=True,exist_ok=True)
 if path.exists() and path.stat().st_size:
  verify(path,url.endswith('.tar.gz'));LOG.info('Preserving verified raw %s sha256=%s',path,sha256(path));return
 tmp=path.with_suffix(path.suffix+'.part');h=hashlib.sha256();n=0
 try:
  with requests.get(url,stream=True,timeout=(30,240)) as r:
   r.raise_for_status()
   with tmp.open('wb') as f:
    for b in r.iter_content(1024*1024):
     if b:f.write(b);h.update(b);n+=len(b)
  if not n:raise RuntimeError(f'Empty response: {url}')
  verify(tmp,url.endswith('.tar.gz'));tmp.replace(path);LOG.info('Downloaded %s (%d bytes sha256=%s)',path,n,h.hexdigest())
 except Exception:
  tmp.unlink(missing_ok=True);raise
def extract(archive,target):
 target=target.resolve();target.mkdir(parents=True,exist_ok=True)
 with tarfile.open(archive,'r:gz') as tf:
  members=tf.getmembers()
  for m in members:
   if not (target/m.name).resolve().is_relative_to(target):raise ValueError(f'Unsafe archive member: {m.name}')
  for m in members:
   dest=target/m.name
   if dest.exists() and dest.stat().st_size==m.size:continue
   tf.extract(m,target)
def main():
 cfg=yaml.safe_load((ROOT/'configs/cyclones.yaml').read_text()); days=set()
 for storm in cfg['storms']:
  archive=ROOT/'data/raw/noaa/hursat'/storm['hursat_archive_filename'];fetch(storm['hursat_archive_url'],archive)
  extract(archive,ROOT/f"data/interim/extracted/hursat/{storm['storm_id']}_{storm['storm_name']}")
  track=pd.read_csv(ROOT/'data/interim/extracted/ibtracs_ni_cleaned.csv'); t=track[track.storm_id.astype(str)==str(storm['storm_id'])]
  for stamp in pd.to_datetime(t.timestamp,utc=True).dt.strftime('%Y%m%d').unique():days.add(stamp)
 pending=[]
 for stamp in sorted(days):
  d=datetime.strptime(stamp,'%Y%m%d');url=f'https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/{d:%Y%m}/oisst-avhrr-v02r01.{stamp}.nc';path=ROOT/f'data/raw/noaa/oisst/oisst-avhrr-v02r01.{stamp}.nc'
  if path.exists() and path.stat().st_size:verify(path,False);LOG.info('Preserving verified raw %s',path)
  else:pending.append((stamp,url,path))
 def download_bytes(item):
  stamp,url,path=item;tmp=path.with_suffix(path.suffix+'.part');size=0
  try:
   with requests.get(url,stream=True,timeout=(30,240)) as response:
    response.raise_for_status()
    with tmp.open('wb') as dest:
     for chunk in response.iter_content(1024*1024):
      if chunk:dest.write(chunk);size+=len(chunk)
   if not size:raise RuntimeError(f'Empty response for {url}')
   tmp.replace(path);return stamp,path,size
  except Exception:tmp.unlink(missing_ok=True);raise
 with ThreadPoolExecutor(max_workers=4) as pool:
  for stamp,path,size in pool.map(download_bytes,pending):LOG.info('Downloaded %s (%d bytes)',path,size)
 # NetCDF/HDF verification is intentionally serialized for library safety.
 for stamp,url,path in pending:verify(path,False);LOG.info('Validated OISST %s sha256=%s',path,sha256(path))
 LOG.info('Complete: %d storm archives and %d unique OISST days',len(cfg['storms']),len(days))
if __name__=='__main__':main()
