#!/usr/bin/env python3
"""Inspect, geospatially subset, align and index all configured NOAA cyclone samples."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, logging, re, random
import numpy as np, pandas as pd, xarray as xr, matplotlib.pyplot as plt, yaml
ROOT=Path(__file__).resolve().parents[2]
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s');LOG=logging.getLogger('build_noaa_dataset')
NAME=re.compile(r'\.(\d{4})\.(\d{2})\.(\d{2})\.(\d{4})\.'); CHANNELS=['VSCHN','IRWIN','IRWVP']
def sha256(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def clean_encoding(ds):
 for var in ds.variables:
  ds[var].attrs.pop('missing_value',None)
  missing=ds[var].encoding.pop('missing_value',None)
  if missing is not None:ds[var].encoding['_FillValue']=missing
 return ds
def valid_fraction(v,limits):
 a=np.asarray(v.values,dtype=float); ok=np.isfinite(a); fill=v.encoding.get('_FillValue')
 if fill is not None:ok &= a!=float(fill)
 if v.name in {'IRWIN','IRWVP'}:ok &= (a>=limits['brightness_temperature_kelvin'][0])&(a<=limits['brightness_temperature_kelvin'][1])
 if v.name=='VSCHN':ok &= (a>=limits['visible_reflectance'][0])&(a<=limits['visible_reflectance'][1])
 return float(ok.mean()) if ok.size else 0.0
def main():
 cfg=yaml.safe_load((ROOT/'configs/cyclones.yaml').read_text());all_track=pd.read_csv(ROOT/'data/interim/extracted/ibtracs_ni_cleaned.csv');all_track['timestamp']=pd.to_datetime(all_track.timestamp,utc=True)
 tol=pd.Timedelta(minutes=cfg['time_alignment_tolerance_minutes']);rad=float(cfg['crop_radius_degrees']);rows=[];align=[];quality=[];inspection=[];storm_summary=[]
 for storm in cfg['storms']:
  sid=str(storm['storm_id']);name=storm['storm_name'];track=all_track[all_track.storm_id.astype(str)==sid].sort_values('timestamp').reset_index(drop=True)
  if track.empty:raise RuntimeError(f'No IBTrACS track for configured storm {sid}')
  files=sorted((ROOT/f"data/interim/extracted/hursat/{sid}_{name}").glob('*.nc'))
  if not files:raise RuntimeError(f'No extracted HURSAT scenes for {sid}; run download_noaa_data.py')
  candidates=[];storm_dir=ROOT/f'data/interim/cyclone_crops/{sid}';storm_dir.mkdir(parents=True,exist_ok=True)
  for f in files:
   try:
    with xr.open_dataset(f) as ds:
     if not {'htime','lat','lon'}.issubset(ds.coords):raise ValueError('missing HURSAT htime/lat/lon coordinates')
     m=NAME.search(f.name)
     if not m:raise ValueError('unrecognized nominal timestamp in HURSAT filename')
     ts=pd.Timestamp(datetime.strptime(''.join(m.groups()),'%Y%m%d%H%M').replace(tzinfo=timezone.utc));dt=(track.timestamp-ts).abs();ti=dt.idxmin();tr=track.loc[ti]
     av={ch:valid_fraction(ds[ch],cfg['quality_limits']) if ch in ds else 0.0 for ch in CHANNELS};lat=abs(ds.lat.values-float(tr.latitude))<=rad;dlon=((ds.lon.values-float(tr.longitude)+180)%360)-180;lon=abs(dlon)<=rad
     if not lat.any() or not lon.any():raise ValueError('geographic crop falls outside scene grid')
     score=sum(av.values()); sat=f.name.split('.')[-5]
     candidates.append({'file':f,'timestamp':ts,'track_index':ti,'score':score,'availability':av,'satellite':sat,'track':tr})
     inspection.append({'storm_id':sid,'storm_name':name,'file':str(f),'timestamp':ts.isoformat(),'satellite':sat,'dimensions':str(dict(ds.sizes)),'variables':';'.join(ds.data_vars),'channels_valid_pct':';'.join(f'{k}={100*v:.2f}' for k,v in av.items()),'channel_value_ranges':';'.join(f"{ch}={float(np.nanmin(np.asarray(ds[ch].values,dtype=float))):.5g}..{float(np.nanmax(np.asarray(ds[ch].values,dtype=float))):.5g}" if ch in ds and np.isfinite(np.asarray(ds[ch].values,dtype=float)).any() else f'{ch}=NO_VALID_VALUES' for ch in CHANNELS),'global_attrs':str({k:ds.attrs.get(k) for k in ['TC_id','TC_name','IBTrACS_Version','geospatial_lat_resolution','geospatial_lon_resolution']})})
     quality.append({'storm_id':sid,'timestamp':ts.isoformat(),'product':'HURSAT-B1-v06','status':'INSPECTED','missing_percentage':round(100*(1-min(av.values())),3),'quality_flag':'CHANNEL_COVERAGE_MEASURED','reason':'All channels tested for finite/fill values; see file_inspection.csv','filename':str(f)})
   except Exception as e:
    LOG.exception('HURSAT inspection failed %s',f);quality.append({'storm_id':sid,'timestamp':'','product':'HURSAT-B1-v06','status':'ERROR','missing_percentage':'','quality_flag':'UNREADABLE','reason':str(e),'filename':str(f)})
  grouped={}
  for c in candidates:grouped.setdefault(c['timestamp'],[]).append(c)
  selected=[]
  for ts,group in sorted(grouped.items()):
   group.sort(key=lambda c:(-c['score'],c['file'].name));chosen=group[0]
   for c in group:
    tr=c['track'];minutes=abs((tr.timestamp-ts).total_seconds())/60;ok=minutes<=tol.total_seconds()/60;sel=c is chosen
    align.append({'storm_id':sid,'satellite_timestamp':ts.isoformat(),'track_timestamp':tr.timestamp.isoformat() if ok else '','time_difference_minutes':minutes if ok else '', 'filename':str(c['file']),'satellite':c['satellite'],'selected_for_sample':sel,'status':'MATCHED_SELECTED' if sel and ok else 'MATCHED_ALTERNATE' if ok else 'OUTSIDE_TOLERANCE','reason':'Best channel valid-coverage score; lexical filename tie-break' if sel else 'Alternate satellite scene at the same nominal time'})
   if abs((chosen['track'].timestamp-ts).total_seconds())<=tol.total_seconds():selected.append(chosen)
  # Native-coordinate crops and row-level best-track/future targets.
  for c in selected:
   ts=c['timestamp'];tr=c['track'];tag=ts.strftime('%Y%m%dT%H%MZ');dest=storm_dir/f'hursat_{tag}.nc'
   with xr.open_dataset(c['file']) as src:
    lat=abs(src.lat.values-float(tr.latitude))<=rad;dlon=((src.lon.values-float(tr.longitude)+180)%360)-180;lon=abs(dlon)<=rad
    keep=[v for v in CHANNELS if v in src];sub=src[keep].isel(lat=np.where(lat)[0],lon=np.where(lon)[0]).load()
    for channel in ['IRWIN','IRWVP']:
     if channel in sub:sub[channel]=sub[channel].where((sub[channel]>=cfg['quality_limits']['brightness_temperature_kelvin'][0])&(sub[channel]<=cfg['quality_limits']['brightness_temperature_kelvin'][1]))
    if 'VSCHN' in sub:sub['VSCHN']=sub['VSCHN'].where((sub['VSCHN']>=cfg['quality_limits']['visible_reflectance'][0])&(sub['VSCHN']<=cfg['quality_limits']['visible_reflectance'][1]))
    extra={}
    for key,var in [('hursat_eye_prob_pct','eye_prob'),('hursat_eye_completeness','eye_comp'),('hursat_odt84','odt84')]:
     extra[key]=float(np.asarray(src[var].values).reshape(-1)[0]) if var in src and np.isfinite(np.asarray(src[var].values,dtype=float)).any() else np.nan
    provenance=str(src.attrs.get('IBTrACS_Version','unknown'))
   sub.attrs.update({'storm_id':sid,'storm_name':name,'nominal_satellite_timestamp_utc':ts.isoformat(),'ibtracs_match_timestamp_utc':tr.timestamp.isoformat(),'time_difference_minutes':abs((tr.timestamp-ts).total_seconds())/60,'crop_method':'geographic lat/lon subset around IBTrACS v04r01 centre; native HURSAT grid retained','crop_radius_degrees':rad,'HURSAT_IBTrACS_Version':provenance,'note':'eye_prob/eye_comp/odt84 are source morphology metrics, not project pattern labels'})
   clean_encoding(sub).to_netcdf(dest)
   day=ts.strftime('%Y%m%d');sst=storm_dir/f'oisst_{day}.nc';av=c['availability'];r={'sample_id':f'{sid}_{tag}','storm_id':sid,'storm_name':name,'timestamp':ts.isoformat(),'latitude':tr.latitude,'longitude':tr.longitude,'wind_speed_kt':tr.wind_speed_kt,'wind_speed_kt_source':tr.wind_speed_kt_source,'central_pressure_hpa':tr.central_pressure_hpa,'central_pressure_hpa_source':tr.central_pressure_hpa_source,'storm_status':tr.storm_status,'hursat_path':str(dest),'satellite_file':str(c['file']),'satellite':c['satellite'],'satellite_track_timestamp':tr.timestamp.isoformat(),'time_difference_minutes':abs((tr.timestamp-ts).total_seconds())/60,'ir_path':str(dest) if 'IRWIN' in keep else '','wv_path':str(dest) if 'IRWVP' in keep else '','vis_path':str(dest) if 'VSCHN' in keep else '','sst_path':str(sst),'wind_path':'','pressure_path':'','wind_timestamp':'','wind_time_difference_minutes':'','pattern_label':'','split':storm['split'],'quality_flag':'OK' if all(x==1.0 for x in av.values()) else 'PARTIAL_OR_MISSING_CHANNEL_DATA',**extra}
   for lead in cfg['future_lead_hours']:
    target=ts+pd.Timedelta(hours=lead);diff=(track.timestamp-target).abs();ix=diff.idxmin();match=track.loc[ix] if diff.loc[ix]<=tol else None
    for var in ['latitude','longitude','wind_speed_kt']:r[f'future_{var}_{lead}h']=match[var] if match is not None else ''
   envraw=ROOT/f'data/raw/noaa/ncep_reanalysis_v1/ncep_r1_environment_{sid}.nc'
   if envraw.exists():
    with xr.open_dataset(envraw) as eds:
     envtimes=pd.to_datetime(eds.time.values,utc=True);mins=np.abs((envtimes-ts).total_seconds()/60);ei=int(np.argmin(mins));wdiff=float(mins[ei])
     if wdiff<=float(cfg['environmental_time_tolerance_minutes']):
      envlat=abs(eds.lat.values-float(tr.latitude))<=rad;edlon=((eds.lon.values-float(tr.longitude)+180)%360)-180;envlon=abs(edlon)<=rad
      if envlat.any() and envlon.any():
       enpath=storm_dir/f'ncep_env_{tag}.nc';envsub=eds[['u_wind','v_wind','slp']].isel(time=ei,lat=np.where(envlat)[0],lon=np.where(envlon)[0]).load();envfrac={}
       for v,limkey in [('u_wind','ncep_wind_m_s'),('v_wind','ncep_wind_m_s'),('slp','ncep_slp_pa')]:
        lo,hi=cfg['quality_limits'][limkey]
        envsub[v]=envsub[v].where((envsub[v]>=lo)&(envsub[v]<=hi))
        envfrac[v]=float(np.isfinite(envsub[v].values).mean())
       envsub.attrs.update({'source_product':'NOAA/PSL NCEP-NCAR Reanalysis 1','source_resolution':'6-hourly, 2.5 degree','matched_source_timestamp_utc':envtimes[ei].isoformat(),'time_difference_minutes':wdiff,'spatial_method':'native-grid crop around IBTrACS track; no spatial or temporal interpolation'})
       clean_encoding(envsub).to_netcdf(enpath);r['wind_path']=str(enpath);r['pressure_path']=str(enpath);r['wind_timestamp']=envtimes[ei].isoformat();r['wind_time_difference_minutes']=wdiff
       for var,label in [('u_wind/v_wind','NCEP-R1-environmental-wind'),('slp','NCEP-R1-sea-level-pressure')]:
        frac=min(envfrac.values()) if '/' in var else envfrac[var];quality.append({'storm_id':sid,'timestamp':ts.isoformat(),'product':label,'status':'MATCHED' if frac==1 else 'PARTIAL','missing_percentage':100*(1-frac),'quality_flag':'NATIVE_6_HOURLY_2.5DEG','reason':f'nearest source time {envtimes[ei].isoformat()}, Δt={wdiff:.0f} min; valid fraction={frac:.5f}; no interpolation','filename':str(envraw)})
      else:quality.append({'storm_id':sid,'timestamp':ts.isoformat(),'product':'NCEP-R1-environment','status':'FLAGGED','missing_percentage':'','quality_flag':'EMPTY_SPATIAL_CROP','reason':'Configured geographic crop has no NCEP grid cells','filename':str(envraw)})
     else:quality.append({'storm_id':sid,'timestamp':ts.isoformat(),'product':'NCEP-R1-environment','status':'FLAGGED','missing_percentage':'','quality_flag':'OUTSIDE_TIME_TOLERANCE','reason':f'Nearest environmental time differs by {wdiff:.0f} min','filename':str(envraw)})
   else:raise RuntimeError(f'Missing configured NOAA/PSL environmental reanalysis subset: {envraw}; run download_noaa_environment.py')
   rows.append(r)
   for ch,v in av.items():quality.append({'storm_id':sid,'timestamp':ts.isoformat(),'product':'HURSAT-'+ch,'status':'OK' if v==1 else 'PARTIAL' if v>0 else 'FLAGGED','missing_percentage':100*(1-v),'quality_flag':'NO_MISSING_CELLS' if v==1 else 'PARTIAL_MISSING_CELLS' if v>0 else 'MISSING_OR_ALL_FILL','reason':(f'Valid fraction={v:.6f}; IR brightness temperatures outside the configured product range are masked in derived crops' if ch in {'IRWIN','IRWVP'} else (f'Valid fraction={v:.6f}; visible reflectance outside the configured product range is masked in derived crops' if ch=='VSCHN' else f'Valid finite fraction={v:.6f}')),'filename':str(c['file'])})
  storm_summary.append({'storm_id':sid,'storm_name':name,'basin':'NI','start_time':track.timestamp.min().isoformat(),'end_time':track.timestamp.max().isoformat(),'track_observations':len(track),'satellite_samples':len(selected),'max_wind_kt':track.wind_speed_kt.max(),'max_wind_source':';'.join(sorted(track.loc[track.wind_speed_kt.eq(track.wind_speed_kt.max()),'wind_speed_kt_source'].dropna().unique())),'min_pressure_hpa':track.central_pressure_hpa.min(),'bounding_box_west':track.longitude.min()-rad,'bounding_box_south':track.latitude.min()-rad,'bounding_box_east':track.longitude.max()+rad,'bounding_box_north':track.latitude.max()+rad,'pattern_label':'','split':storm['split']})
  LOG.info('%s: %d track fixes, %d HURSAT scenes, %d matched samples',sid,len(track),len(files),len(selected))
 obs=pd.DataFrame(rows)
 # Produce one daily native-grid SST crop per storm/day, then link all same-day samples.
 for sid,name in obs[['storm_id','storm_name']].drop_duplicates().itertuples(index=False,name=None):
  ss=obs[obs.storm_id.astype(str)==str(sid)];storm_dir=ROOT/f'data/interim/cyclone_crops/{sid}'
  for day,group in ss.groupby(pd.to_datetime(ss.timestamp,utc=True).dt.strftime('%Y%m%d')):
   source=ROOT/f'data/raw/noaa/oisst/oisst-avhrr-v02r01.{day}.nc';out=storm_dir/f'oisst_{day}.nc';clat=float(group.latitude.mean());clon=float(group.longitude.mean())
   with xr.open_dataset(source) as ds:
    if not {'lat','lon','sst'}.issubset(ds.variables):raise ValueError(f'OISST fields missing in {source}')
    dl=((ds.lon.values-clon+180)%360)-180;la=abs(ds.lat.values-clat)<=rad;lo=abs(dl)<=rad
    if not la.any() or not lo.any():raise ValueError('OISST geographic crop empty')
    sub=ds[['sst']].isel(lat=np.where(la)[0],lon=np.where(lo)[0]).load();sub.attrs.update({'crop_method':'coordinate-based crop centered on daily mean IBTrACS position; native 0.25 degree grid retained','center_latitude':clat,'center_longitude':clon,'crop_radius_degrees':rad,'source_product':'NOAA OISST v2.1 AVHRR daily'})
    clean_encoding(sub).to_netcdf(out);arr=np.asarray(sub.sst.values,dtype=float)
   obs.loc[group.index,'sst_path']=str(out);quality.append({'storm_id':sid,'timestamp':f'{day[:4]}-{day[4:6]}-{day[6:]}T00:00:00Z','product':'NOAA-OISST-v2.1','status':'INSPECTED','missing_percentage':100*float(np.isnan(arr).mean()),'quality_flag':'NATIVE_DAILY_0.25DEG','reason':f'cropped from sst in Celsius; native grid and daily time retained; dims={dict(sub.sizes)}','filename':str(source)})
 obs=obs.sort_values(['storm_id','timestamp']).reset_index(drop=True);obs.to_csv(ROOT/'data/metadata/observations.csv',index=False)
 # Four-frame model input windows: t-18h, t-12h, t-6h, t; keep incomplete candidates flagged.
 seq=[]
 for sid,g in obs.groupby('storm_id'):
  bytime={pd.Timestamp(r.timestamp):r for r in g.itertuples(index=False)}
  for anchor in g.itertuples(index=False):
   t=pd.Timestamp(anchor.timestamp);item={'sequence_id':f'{sid}_{t.strftime("%Y%m%dT%H%MZ")}_18h','storm_id':sid,'storm_name':anchor.storm_name,'anchor_timestamp':anchor.timestamp,'split':anchor.split}
   complete=True
   for label,hours in [('t_minus_18h',-18),('t_minus_12h',-12),('t_minus_6h',-6),('t',0)]:
    frame=bytime.get(t+pd.Timedelta(hours=hours));item[f'sample_id_{label}']=frame.sample_id if frame else '';item[f'hursat_path_{label}']=frame.hursat_path if frame else '';item[f'sst_path_{label}']=frame.sst_path if frame else '';item[f'wind_path_{label}']=frame.wind_path if frame else '';item[f'pressure_path_{label}']=frame.pressure_path if frame else '';complete &= frame is not None
   item['sequence_status']='READY' if complete else 'INCOMPLETE_CONTEXT';item['wind_target_6h_kt']=anchor.future_wind_speed_kt_6h;item['wind_target_12h_kt']=anchor.future_wind_speed_kt_12h;item['wind_target_24h_kt']=anchor.future_wind_speed_kt_24h;item['wind_target_48h_kt']=anchor.future_wind_speed_kt_48h
   
   for lead in cfg['future_lead_hours']:
    for v in ['latitude','longitude','wind_speed_kt']:item[f'future_{v}_{lead}h']=getattr(anchor,f'future_{v}_{lead}h')
   seq.append(item)
 seqdf=pd.DataFrame(seq);seqdf.to_csv(ROOT/'data/metadata/sequence_index.csv',index=False)
 storms=pd.DataFrame(storm_summary);storms.to_csv(ROOT/'data/metadata/cyclones.csv',index=False);all_track[all_track.storm_id.astype(str).isin(storms.storm_id.astype(str))].to_csv(ROOT/'data/metadata/selected_cyclone_track.csv',index=False)
 pd.DataFrame(align).to_csv(ROOT/'data/metadata/satellite_track_alignment.csv',index=False);pd.DataFrame(inspection).to_csv(ROOT/'data/metadata/file_inspection.csv',index=False);qualitydf=pd.DataFrame(quality);qualitydf.to_csv(ROOT/'data/metadata/data_quality_report.csv',index=False)
 coverage=qualitydf.groupby(['product','status'],dropna=False).agg(records=('product','size'),mean_missing_percentage=('missing_percentage','mean')).reset_index();coverage.to_csv(ROOT/'data/metadata/source_product_coverage.csv',index=False)
 # Full raw input manifest with the resolved public source URL and SHA-256.
 pcfg=yaml.safe_load((ROOT/'configs/project.yaml').read_text())
 rawfiles=sorted(p for p in (ROOT/'data/raw').rglob('*') if p.is_file() and not p.name.endswith('.part'));manifest=[]
 for f in rawfiles:
  if f.name.startswith('ibtracs.'):product='IBTrACS-NI-v04r01';url=pcfg['ibtracs']['url'];sid=''
  elif '/hursat/' in f.as_posix():product='HURSAT-B1-v06';entry=next(x for x in cfg['storms'] if x['hursat_archive_filename']==f.name);url=entry['hursat_archive_url'];sid=entry['storm_id']
  elif '/ncep_reanalysis_v1/' in f.as_posix():
   product='NOAA-NCEP-NCAR-Reanalysis-1';sid=f.stem.split('_')[-1]
   with xr.open_dataset(f) as source_ds:url=source_ds.attrs.get('source_urls','')
  else:
   product='OISST-v2.1';stamp=f.name.split('.')[-2];url=f'https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr/{stamp[:6]}/{f.name}';sid=''
  manifest.append({'storm_id':sid,'product':product,'filename':str(f),'source':'NOAA/NCEI public archive','source_url':url,'file_timestamp_utc':datetime.fromtimestamp(f.stat().st_mtime,timezone.utc).isoformat(),'file_size':f.stat().st_size,'checksum_sha256':sha256(f)})
 pd.DataFrame(manifest).to_csv(ROOT/'data/metadata/download_manifest.csv',index=False)
 splits=pd.DataFrame([{'storm_id':s['storm_id'],'storm_name':s['storm_name'],'split':s['split'],'method':'whole_storm_stratified_assignment','seed':cfg['split_seed']} for s in cfg['storms']]);splits.to_csv(ROOT/'data/metadata/splits.csv',index=False)
 for split in ['train','validation','test']:
  part=ROOT/f'data/processed/{split}';part.mkdir(parents=True,exist_ok=True);obs.loc[obs.split==split].to_csv(part/'observations.csv',index=False);seqdf.loc[seqdf.split==split].to_csv(part/'sequence_index.csv',index=False);splits.loc[splits.split==split].to_csv(part/'storm_registry.csv',index=False)
 stats=obs.groupby(['storm_id','storm_name','split'],dropna=False).agg(observations=('sample_id','count'),start=('timestamp','min'),end=('timestamp','max'),wind_missing_pct=('wind_speed_kt',lambda s:100*s.isna().mean()),pressure_missing_pct=('central_pressure_hpa',lambda s:100*s.isna().mean()),sst_linked=('sst_path',lambda s:s.ne('').sum()),wind_linked=('wind_path',lambda s:s.ne('').sum()),pressure_linked=('pressure_path',lambda s:s.ne('').sum()),ir_linked=('ir_path',lambda s:s.ne('').sum()),wv_linked=('wv_path',lambda s:s.ne('').sum()),visible_linked=('vis_path',lambda s:s.ne('').sum()),eye_metric_coverage=('hursat_eye_prob_pct',lambda s:100*s.notna().mean()),fully_valid_channel_samples=('quality_flag',lambda s:s.eq('OK').sum()),partial_channel_samples=('quality_flag',lambda s:s.ne('OK').sum())).reset_index()
 stats=stats.merge(storms[['storm_id','max_wind_kt','min_pressure_hpa','bounding_box_west','bounding_box_south','bounding_box_east','bounding_box_north']],on='storm_id',how='left');stats['linked_multisource_samples']=stats[['sst_linked','wind_linked','pressure_linked','ir_linked','wv_linked']].min(axis=1);stats['cyclone_count_total']=storms.storm_id.nunique();stats['pattern_class_distribution']='undefined; no project labels assigned';stats.to_csv(ROOT/'data/metadata/dataset_statistics.csv',index=False)
 # One deterministically selected multi-source quality image per storm.
 rng=random.Random(cfg['split_seed']);diag=ROOT/'data/metadata/diagnostics';diag.mkdir(parents=True,exist_ok=True);wanted={f'{g.iloc[rng.randrange(len(g))].sample_id}.png' for _,g in obs.groupby('storm_id')}
 for old_plot in diag.glob('*.png'):
  if old_plot.name not in wanted:old_plot.unlink()
 rng=random.Random(cfg['split_seed']);track_all=pd.read_csv(ROOT/'data/metadata/selected_cyclone_track.csv')
 for sid,g in obs.groupby('storm_id'):
  r=g.iloc[rng.randrange(len(g))];tr=track_all[track_all.storm_id.astype(str)==str(sid)]
  with xr.open_dataset(r.hursat_path) as h,xr.open_dataset(r.sst_path) as s:
   fig,axs=plt.subplots(2,3,figsize=(17,9))
   for ax,var,title in [(axs[0,0],'IRWIN','IRWIN brightness temperature (K)'),(axs[0,1],'IRWVP','Water-vapour brightness temperature (K)'),(axs[0,2],'VSCHN','Visible reflectance')]:
    if var in h:
     im=ax.pcolormesh(h.lon,h.lat,h[var].squeeze(),shading='auto');fig.colorbar(im,ax=ax);ax.plot(tr.longitude,tr.latitude,'w-',lw=1);ax.plot(r.longitude,r.latitude,'r+',ms=12,mew=2);ax.set(xlabel='Longitude (°E)',ylabel='Latitude (°N)',title=title)
    else:ax.set_title(title+' (unavailable)')
   im=axs[1,0].pcolormesh(s.lon,s.lat,s.sst.squeeze(),shading='auto');fig.colorbar(im,ax=axs[1,0],label='°C');axs[1,0].plot(r.longitude,r.latitude,'r+',ms=12,mew=2);axs[1,0].set(xlabel='Longitude (°E)',ylabel='Latitude (°N)',title='Daily OISST (native 0.25° grid)')
   if r.wind_path:
    with xr.open_dataset(r.wind_path) as w:
     u=w.u_wind.sel(level=850).squeeze();v=w.v_wind.sel(level=850).squeeze();xx,yy=np.meshgrid(w.lon.values,w.lat.values);axs[1,1].quiver(xx,yy,u.values,v.values);axs[1,1].plot(r.longitude,r.latitude,'r+',ms=12,mew=2);axs[1,1].set(xlabel='Longitude (°E)',ylabel='Latitude (°N)',title='850 hPa environmental wind (m s⁻¹)')
     slp=w.slp.squeeze()/100;im=axs[1,2].pcolormesh(w.lon,w.lat,slp,shading='auto');fig.colorbar(im,ax=axs[1,2],label='hPa');axs[1,2].plot(r.longitude,r.latitude,'r+',ms=12,mew=2);axs[1,2].set(xlabel='Longitude (°E)',ylabel='Latitude (°N)',title='Environmental sea-level pressure (hPa)')
   else:axs[1,1].set_title('Environmental wind unavailable');axs[1,2].set_title('Sea-level pressure unavailable')
   fig.suptitle(f"{r.storm_name} | satellite {r.timestamp} | track {r.satellite_track_timestamp} | Δt {r.time_difference_minutes:.0f} min");fig.tight_layout();fig.savefig(diag/f'{r.sample_id}.png',dpi=140);plt.close(fig)
 # Human-readable overview includes basin coordinates, split counts and intensity coverage.
 peak=storms.max_wind_kt.dropna();ready=int(seqdf.sequence_status.eq('READY').sum())
 ov=ROOT/'data/metadata/dataset_overview.txt';ov.write_text(f"Cyclones: {len(storms)}\nMatched observations: {len(obs)}\nWhole-storm split counts: {splits.split.value_counts().to_dict()}\nTraining storms: {', '.join(splits.loc[splits.split=='train','storm_name'])}\nValidation storms: {', '.join(splits.loc[splits.split=='validation','storm_name'])}\nTest storms: {', '.join(splits.loc[splits.split=='test','storm_name'])}\nFour-frame sequence windows ready: {ready} / {len(seqdf)}\nPeak wind (kt) across storms min/median/max: {peak.min()}/{peak.median()}/{peak.max()}\nSource-linked observations: {int(stats.linked_multisource_samples.sum())}\nFully valid-channel samples: {int(stats.fully_valid_channel_samples.sum())}; partial/missing channel samples: {int(stats.partial_channel_samples.sum())}\nPattern labels: undefined; no project taxonomy assigned.\n")
 print(f'Complete: {len(storms)} storms, {len(obs)} aligned observations, {len(align)} HURSAT source scenes, {len(manifest)} immutable raw files.')
if __name__=='__main__':main()
