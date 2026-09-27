import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ChevronLeft, ChevronRight, Pause, Play, RotateCcw, Search, SkipBack, SkipForward } from 'lucide-react';
import { AttributionControl, LngLatBounds, Map as MapLibreMap, NavigationControl, setWorkerUrl, type GeoJSONSource } from 'maplibre-gl';
import mapLibreWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { api } from '../lib/api';
import { longitudeNear, mapTrackSegments, shortestLongitude, wrappedLongitude } from '../lib/catalogTrack';
import { useCatalogReplay } from '../lib/catalogReplay';
import CatalogGlobe from './CatalogGlobe';
import ShareCyclone from './ShareCyclone';
import { catalogShareModel } from '../lib/shareModel';

setWorkerUrl(mapLibreWorker);

export type CatalogPoint={timestamp:string;latitude:number;longitude:number;basin:string;subbasin:string|null;nature:string|null;windKt:number|null;pressureHpa:number|null;reportingAgency:string|null;windAveragingPeriod:string|null};
export type CatalogSummary={id:string;name:string|null;season:number;basin:string;basinName:string;basins:string[];startTime:string;endTime:string;peakWindKt:number|null;minimumPressureHpa:number|null;pointCount:number;domain:'catalog_historical';source:{provider:string;dataset:string;version:string;url:string}};
export type CatalogDetail=CatalogSummary&{track:CatalogPoint[]};
type CatalogList={items:CatalogSummary[];page:number;pageSize:number;total:number;domain:'catalog_historical';scope:string};
type CatalogMeta={total:number;firstSeason:number;lastSeason:number;basins:{code:string;name:string;count:number}[];version:string;sourceUrl:string};

const shown=(value:number|null,unit:string)=>value===null?'Not available':`${value.toFixed(value%1?1:0)} ${unit}`;
const date=(value:string)=>value.replace('T',' ').replace('Z',' UTC');
const coordinate=(value:number,positive:string,negative:string)=>`${Math.abs(value).toFixed(2)}°${value<0?negative:positive}`;
const natureName:Record<string,string>={DS:'Disturbance',TS:'Tropical',ET:'Extratropical',SS:'Subtropical',MX:'Mixed reports'};

function TrackMap({storm,selectedIndex,showFullTrack,speed}:{storm:CatalogDetail|null;selectedIndex:number;showFullTrack:boolean;speed:number}){
 const host=useRef<HTMLDivElement>(null),map=useRef<MapLibreMap|null>(null),lastFitted=useRef(''),previousIndex=useRef(0),previousStorm=useRef('');const [ready,setReady]=useState(false),[failed,setFailed]=useState(false);
 useEffect(()=>{if(!host.current)return;const instance=new MapLibreMap({container:host.current,style:'https://tiles.openfreemap.org/styles/dark',center:[80,15],zoom:2.2,attributionControl:false,renderWorldCopies:true});map.current=instance;instance.addControl(new NavigationControl({showCompass:false}),'top-left');instance.addControl(new AttributionControl({compact:true,customAttribution:'© OpenFreeMap · © OpenStreetMap contributors'}),'bottom-left');instance.on('load',()=>{instance.addSource('catalog-track',{type:'geojson',data:{type:'FeatureCollection',features:[]}});instance.addLayer({id:'catalog-line',type:'line',source:'catalog-track',filter:['==',['get','kind'],'track'],paint:{'line-color':'#79d9c8','line-width':2.8,'line-opacity':.9}});instance.addLayer({id:'catalog-points',type:'circle',source:'catalog-track',filter:['==',['get','kind'],'point'],paint:{'circle-radius':2.5,'circle-color':'#9ce8d6','circle-opacity':.7}});instance.addLayer({id:'catalog-selected',type:'circle',source:'catalog-track',filter:['==',['get','kind'],'selected'],paint:{'circle-radius':8,'circle-color':'#ffca79','circle-stroke-width':2,'circle-stroke-color':'#fff4de'}});setReady(true)});instance.on('error',()=>setFailed(true));return()=>{instance.remove();map.current=null}},[]);
 useEffect(()=>{const instance=map.current;if(!ready||!instance)return;const source=instance.getSource('catalog-track') as GeoJSONSource|undefined;if(!source)return;if(!storm?.track.length){source.setData({type:'FeatureCollection',features:[]});return}
  const selected=storm.track[Math.min(selectedIndex,storm.track.length-1)];const selectedLon=wrappedLongitude(selected.longitude);
  const isNewStorm=previousStorm.current!==storm.id;const fromIndex=previousIndex.current;
  previousStorm.current=storm.id;previousIndex.current=selectedIndex;
  const draw=(position:{latitude:number;longitude:number},observedCutoff:number)=>{
    const linePoints=showFullTrack?storm.track:[...storm.track.slice(0,observedCutoff),position];
    const trackFeatures=mapTrackSegments(linePoints).map(line=>({type:'Feature' as const,properties:{kind:'track'},geometry:{type:'LineString' as const,coordinates:line}}));
    const sampleFeatures=storm.track.slice(0,observedCutoff).filter((_,index)=>index%Math.max(1,Math.floor(storm.track.length/80))===0).map(point=>({type:'Feature' as const,properties:{kind:'point'},geometry:{type:'Point' as const,coordinates:[wrappedLongitude(point.longitude),point.latitude]}}));
    const selectedFeature={type:'Feature' as const,properties:{kind:'selected'},geometry:{type:'Point' as const,coordinates:[wrappedLongitude(position.longitude),position.latitude]}};
    source.setData({type:'FeatureCollection',features:[...trackFeatures,...sampleFeatures,selectedFeature]});
  };
  if(lastFitted.current!==storm.id){lastFitted.current=storm.id;instance.resize();if(storm.track.length>1){const lons=storm.track.map(point=>longitudeNear(selectedLon,point.longitude)),lats=storm.track.map(point=>point.latitude);const west=Math.min(...lons),east=Math.max(...lons),south=Math.min(...lats),north=Math.max(...lats);if(east-west<180){instance.fitBounds(new LngLatBounds([west,south],[east,north]),{padding:42,maxZoom:6,duration:0})}else instance.flyTo({center:[selectedLon,selected.latitude],zoom:3,duration:0})}else instance.flyTo({center:[selectedLon,selected.latitude],zoom:5,duration:0})}
  const reduced=window.matchMedia?.('(prefers-reduced-motion: reduce)').matches??false;
  if(isNewStorm||reduced||selectedIndex!==fromIndex+1||showFullTrack){draw(selected,selectedIndex+1);return}
  const from=storm.track[fromIndex];const start=performance.now();const duration=Math.max(110,550/speed);let raf=0;
  const frame=(now:number)=>{const t=Math.min(1,(now-start)/duration);draw({latitude:from.latitude+(selected.latitude-from.latitude)*t,longitude:shortestLongitude(from.longitude,selected.longitude,t)},fromIndex+1);if(t<1)raf=requestAnimationFrame(frame);else draw(selected,selectedIndex+1)};
  raf=requestAnimationFrame(frame);return()=>cancelAnimationFrame(raf);
 },[storm,selectedIndex,showFullTrack,speed,ready]);
 return <div className="catalog-map" ref={host} role="img" aria-label={storm?`Observed IBTrACS track for ${storm.name??'unnamed storm'}`:'Historical world map'}>{failed&&<span className="catalog-map-error">Basemap unavailable. Track metadata remains accessible.</span>}</div>;
}

export default function HistoricalCatalog({onClose}:{onClose:()=>void}){
 const [meta,setMeta]=useState<CatalogMeta|null>(null),[query,setQuery]=useState(''),[season,setSeason]=useState(''),[basin,setBasin]=useState(''),[page,setPage]=useState(1),[result,setResult]=useState<CatalogList|null>(null),[detail,setDetail]=useState<CatalogDetail|null>(null),[busy,setBusy]=useState(true),[error,setError]=useState(''),[showFullTrack,setShowFullTrack]=useState(false),[view,setView]=useState<'map'|'globe'>('map');
 const initialLink=useRef(new URLSearchParams(window.location.search));
 const linkRestored=useRef(false);
 const initialFix=detail?.id===initialLink.current.get('catalog')?Number(initialLink.current.get('fix')??0):0;
 const replay=useCatalogReplay(detail?.id??null,detail?.track.length??0,Number.isInteger(initialFix)?initialFix:0);
 useEffect(()=>{const controller=new AbortController();api<CatalogMeta>('/api/catalog/meta',controller.signal).then(setMeta).catch(err=>{if(!controller.signal.aborted)setError(String(err))});return()=>controller.abort()},[]);
 useEffect(()=>{const id=initialLink.current.get('catalog');if(!id)return;const controller=new AbortController();api<CatalogDetail>(`/api/catalog/storms/${encodeURIComponent(id)}`,controller.signal).then(setDetail).catch(err=>{if(!controller.signal.aborted)setError(String(err))});return()=>controller.abort()},[]);
 useEffect(()=>{if(!detail)return;if(!linkRestored.current&&detail.id===initialLink.current.get('catalog')&&initialFix>0&&replay.index===0)return;linkRestored.current=true;const url=new URL(window.location.href);url.searchParams.set('catalog',detail.id);url.searchParams.set('fix',String(replay.index));window.history.replaceState(null,'',url)},[detail?.id,replay.index]);
 useEffect(()=>{if(!detail)return;const onKey=(event:KeyboardEvent)=>{const target=event.target as HTMLElement|null;if(target?.closest('input,select,textarea,button,[contenteditable="true"]'))return;if(event.key==='ArrowRight'){event.preventDefault();replay.step(1)}else if(event.key==='ArrowLeft'){event.preventDefault();replay.step(-1)}else if(event.code==='Space'){event.preventDefault();replay.state==='playing'?replay.pause():replay.play()}};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[detail,replay]);
 useEffect(()=>{const controller=new AbortController();const timer=window.setTimeout(()=>{setBusy(true);setError('');const params=new URLSearchParams({page:String(page),page_size:'24'});if(query.trim())params.set('q',query.trim());if(season)params.set('season',season);if(basin)params.set('basin',basin);api<CatalogList>(`/api/catalog/storms?${params}`,controller.signal).then(setResult).catch(err=>{if(!controller.signal.aborted)setError(String(err))}).finally(()=>{if(!controller.signal.aborted)setBusy(false)})},250);return()=>{window.clearTimeout(timer);controller.abort()}},[query,season,basin,page]);
 const select=async(id:string)=>{setError('');replay.restart();try{const selected=await api<CatalogDetail>(`/api/catalog/storms/${encodeURIComponent(id)}`);setDetail(selected);setShowFullTrack(false)}catch(err){setError(String(err))}};
 const point=detail?.track[replay.index]??null;
 const pagination=useMemo(()=>result?Math.max(1,Math.ceil(result.total/result.pageSize)):1,[result]);
 return <main className="catalog-shell"><header className="catalog-header"><button onClick={onClose}><ArrowLeft size={17}/> EARTH EXPLORER</button><div><span className="eyebrow">CYCLORAAI · ARCHIVED OBSERVATIONS</span><h1>Historical cyclone catalog</h1></div><span className="catalog-total">{meta?`${meta.total.toLocaleString()} storms · ${meta.firstSeason}–${meta.lastSeason}`:'Loading archive…'}</span></header>
  <div className="catalog-layout"><aside className="catalog-search" aria-label="Historical catalog search"><p>Search global observed tracks. This archive is separate from CycloraAI research forecasts and near-real-time monitoring.</p><label className="catalog-query"><Search size={16}/><input aria-label="Search storm name or year" placeholder="Search name or year · Fani, Amphan, 2019" value={query} onChange={e=>{setQuery(e.target.value);setPage(1)}}/></label><div className="catalog-filters"><label>SEASON<input aria-label="Filter by season" type="number" min="1980" max={meta?.lastSeason??2100} value={season} onChange={e=>{setSeason(e.target.value);setPage(1)}} placeholder="Any year"/></label><label>BASIN<select aria-label="Filter by basin" value={basin} onChange={e=>{setBasin(e.target.value);setPage(1)}}><option value="">All basins</option>{meta?.basins.map(item=><option key={item.code} value={item.code}>{item.name} ({item.count})</option>)}</select></label></div>
   <div className="catalog-result-heading"><strong>{busy?'Searching…':`${result?.total.toLocaleString()??0} matching storms`}</strong><small>IBTrACS v04r01 · main tracks</small></div>{error&&<div className="catalog-error" role="alert">{error}</div>}{!busy&&!error&&!result?.items.length&&<div className="catalog-empty">No archived storms match these filters.</div>}<div className="catalog-results">{result?.items.map(item=><button key={item.id} className={detail?.id===item.id?'selected':''} onClick={()=>void select(item.id)}><span><b>{item.name??'Unnamed storm'}</b><small>{item.season} · {item.basinName}</small></span><span>{item.pointCount} fixes<ChevronRight size={15}/></span></button>)}</div><div className="catalog-pages"><button disabled={page<=1} onClick={()=>setPage(value=>value-1)} aria-label="Previous catalog page"><ChevronLeft size={16}/></button><span>Page {page} / {pagination}</span><button disabled={page>=pagination} onClick={()=>setPage(value=>value+1)} aria-label="Next catalog page"><ChevronRight size={16}/></button></div>
  </aside><section className="catalog-view" aria-label="Selected historical track"><div className="catalog-visual"><div className="catalog-view-switch" aria-label="Historical replay view"><button className={view==='map'?'selected':''} aria-pressed={view==='map'} onClick={()=>setView('map')}>2D MAP</button><button className={view==='globe'?'selected':''} aria-pressed={view==='globe'} onClick={()=>setView('globe')}>3D GLOBE</button></div>{view==='map'?<TrackMap storm={detail} selectedIndex={replay.index} showFullTrack={showFullTrack} speed={replay.speed}/>:<CatalogGlobe storm={detail} selectedIndex={replay.index} showFullTrack={showFullTrack} speed={replay.speed}/>}</div>{detail?<div className="catalog-detail">
    <span className="eyebrow">HISTORICAL OBSERVATION REPLAY · {detail.basinName} · {detail.season}</span><h2>{detail.name??'Unnamed storm'}</h2>
    <p>{date(detail.startTime)} → {date(detail.endTime)} · {detail.pointCount} source track points</p>
    <div className="catalog-replay-controls" aria-label="Historical observation playback">
      <button onClick={replay.restart} aria-label="Restart historical replay"><RotateCcw size={15}/></button>
      <button onClick={()=>replay.step(-1)} aria-label="Previous observed fix"><SkipBack size={16}/></button>
      <button className="catalog-play" onClick={replay.state==='playing'?replay.pause:replay.play} aria-label={replay.state==='playing'?'Pause historical replay':'Play historical replay'}>{replay.state==='playing'?<Pause size={17}/>:<Play size={17}/>} {replay.state==='playing'?'PAUSE':'PLAY'}</button>
      <button onClick={()=>replay.step(1)} aria-label="Next observed fix"><SkipForward size={16}/></button>
      <select aria-label="Playback speed" value={replay.speed} onChange={e=>replay.setSpeed(Number(e.target.value))}>{[0.5,1,2,4].map(value=><option key={value} value={value}>{value}×</option>)}</select>
    </div>
    <label className="catalog-timeline">OBSERVED FIX <input aria-label="Inspect observed catalog fix" type="range" min="0" max={Math.max(0,detail.track.length-1)} value={replay.index} onChange={e=>replay.seek(Number(e.target.value))}/><span>{replay.index+1} / {detail.track.length}</span></label>
    <label className="catalog-full-track"><input type="checkbox" checked={showFullTrack} onChange={e=>setShowFullTrack(e.target.checked)}/> Show full archived track</label>
    <p className="catalog-science-note">Replay follows archived IBTrACS observations. Smooth marker movement between recorded positions is visual interpolation only; it does not add observations or a forecast.</p>
    {point&&<div className="catalog-point"><b>{date(point.timestamp)}</b><span>{coordinate(point.latitude,'N','S')} · {coordinate(wrappedLongitude(point.longitude),'E','W')}</span><span>Wind {shown(point.windKt,'kt')} {point.windAveragingPeriod?`(${point.windAveragingPeriod})`:''} · Pressure {shown(point.pressureHpa,'hPa')}</span><span>Source nature: {point.nature?`${natureName[point.nature]??point.nature} (${point.nature})`:'Not available'} · Reporting agency: {point.reportingAgency??'Not available'} · Basin: {point.basin}</span></div>}
    {point&&<ShareCyclone model={catalogShareModel(detail,point,replay.index)}/>}
    <div className="catalog-stats"><div><small>PEAK REPORTED WMO WIND</small><strong>{shown(detail.peakWindKt,'kt')}</strong></div><div><small>MINIMUM REPORTED WMO PRESSURE</small><strong>{shown(detail.minimumPressureHpa,'hPa')}</strong></div></div>
    <p className="catalog-science-note">Wind values may use different agency averaging periods. These peaks are source summaries, not a cross-basin category or CycloraAI forecast.</p>
    <a href={detail.source.url} target="_blank" rel="noreferrer">NOAA/NCEI IBTrACS v04r01 source ↗</a><small className="catalog-domain">CATALOG ONLY · Research-model forecast unavailable for this archive selection.</small>
  </div>:<div className="catalog-detail catalog-placeholder"><h2>Select an archived cyclone</h2><p>Its observed track and source measurements will appear here. This archive does not indicate current activity.</p></div>}</section></div></main>;
}
