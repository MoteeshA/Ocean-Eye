import { useEffect, useMemo, useRef, useState } from 'react';
import { Map as MapLibreMap, NavigationControl, AttributionControl, LngLatBounds, setWorkerUrl, type GeoJSONSource } from 'maplibre-gl';
import mapLibreWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import type { Feature, FeatureCollection, Geometry } from 'geojson';
import type { ActualReveal, Replay, Satellite } from '../lib/api';
import { decodeSatellite, gridDataUrl } from '../lib/raster';

const EMPTY: FeatureCollection = {type:'FeatureCollection',features:[]};
setWorkerUrl(mapLibreWorker);
const baseStyle='https://tiles.openfreemap.org/styles/dark';
function circleFeature(center:[number,number], radiusKm:number, properties:Record<string,unknown>) {
  const [lon,lat] = center; const points:number[][]=[]; const steps=72;
  for(let i=0;i<=steps;i++) { const b=i/steps*Math.PI*2; const d=radiusKm/6371.0088;
    const p1=lat*Math.PI/180, l1=lon*Math.PI/180;
    const p2=Math.asin(Math.sin(p1)*Math.cos(d)+Math.cos(p1)*Math.sin(d)*Math.cos(b));
    const l2=l1+Math.atan2(Math.sin(b)*Math.sin(d)*Math.cos(p1),Math.cos(d)-Math.sin(p1)*Math.sin(p2));
    points.push([((l2*180/Math.PI+540)%360)-180,p2*180/Math.PI]); }
  return {type:'Feature' as const,properties,geometry:{type:'Polygon' as const,coordinates:[points]}};
}
function fc(features:Feature<Geometry,Record<string,unknown>>[]):FeatureCollection {return {type:'FeatureCollection',features};}

type Lead='+6h'|'+12h'|'+24h';
type RasterHover={x:number;y:number;lat:number;lon:number;value:number;units:string;channel:string};
export default function StormMap({replay,satellite,actual,actualProgress,stormChanged,viewMode,structureImage,onSatelliteError,satelliteOpacity=80,forecastStage=3,baseLayer='map',timestamp='',channel='IRWIN',satelliteDisplay='scientific',selectedLead=null,showSatelliteLayer=true,showObservedTrack=true,showForecastTrack=true,showErrorRange=true,showActualPath=true,onForecastSelect}:{replay:Replay|null;satellite:Satellite|null;actual:ActualReveal|null;actualProgress:number;stormChanged:number;viewMode:'2d'|'3d';structureImage?:{url:string;coordinates:[[number,number],[number,number],[number,number],[number,number]]}|null;onSatelliteError?:(message:string)=>void;satelliteOpacity?:number;forecastStage?:number;baseLayer?:'map'|'light'|'satellite';timestamp?:string;channel?:'IRWIN'|'IRWVP'|'VSCHN';satelliteDisplay?:'scientific'|'immersive';selectedLead?:Lead|null;showSatelliteLayer?:boolean;showObservedTrack?:boolean;showForecastTrack?:boolean;showErrorRange?:boolean;showActualPath?:boolean;onForecastSelect?:(lead:Lead)=>void}) {
  const host=useRef<HTMLDivElement>(null); const map=useRef<MapLibreMap|null>(null); const initialized=useRef(false);
  const lastFitStorm=useRef<string|null>(null);
  const onForecastSelectRef=useRef(onForecastSelect),hursatLayerIds=useRef<string[]>([]),hursatCounter=useRef(0),lastHoverAt=useRef(0);
  const [loaded,setLoaded]=useState(false);
  const [styleUnavailable,setStyleUnavailable]=useState(false);
  const [rasterHover,setRasterHover]=useState<RasterHover|null>(null);
  const [forecastHover,setForecastHover]=useState<{lead:Lead;x:number;y:number}|null>(null);
  useEffect(()=>{onForecastSelectRef.current=onForecastSelect},[onForecastSelect]);
  const decodedSatellite=useMemo(()=>satellite?decodeSatellite(satellite.data):null,[satellite]);
  const forecastFeatures=useMemo(()=>{
    if(!replay) return [];
    const current: [number,number]=[replay.current_state.longitude,replay.current_state.latitude];
    const leads=['+6h','+12h','+24h'] as const;
    const points: [number,number][]=[current,...leads.map(k=>[replay.forecast[k].track.longitude,replay.forecast[k].track.latitude] as [number,number])];
    const revealedLeads=Math.max(0,Math.min(3,forecastStage));
    const visibleLeads=showForecastTrack?revealedLeads:0;
    const features:Feature<Geometry,Record<string,unknown>>[]=[];
    if(visibleLeads>0){features.push({type:'Feature',properties:{kind:'forecast'},geometry:{type:'LineString',coordinates:points.slice(0,visibleLeads+1)}});
      features.push(...leads.slice(0,visibleLeads).map((key,i)=>{const f=replay.forecast[key];return {type:'Feature' as const,properties:{kind:'forecast-marker',label:key.toUpperCase(),lead:key,selected:selectedLead===key,wind:f.intensity.wind_speed_kt,latitude:f.track.latitude,longitude:f.track.longitude,radius:f.uncertainty.track.radius_km},geometry:{type:'Point' as const,coordinates:points[i+1]}}}));}
    for(let i=0;i<revealedLeads;i++) {const key=leads[i],f=replay.forecast[key],radius=f.uncertainty.track.radius_km;
      if(showErrorRange&&radius){features.push(circleFeature(points[i+1],radius,{kind:'uncertainty',lead:key,label:`±${radius.toFixed(0)} km` }));features.push({type:'Feature',properties:{kind:'uncertainty-label',label:`±${radius.toFixed(0)} km`},geometry:{type:'Point',coordinates:[points[i+1][0],points[i+1][1]-radius/111.2]}});}}
    return features;
  },[replay,forecastStage,showForecastTrack,showErrorRange,selectedLead]);
  const actualFeatures=useMemo(()=>{
    if(!actual||!replay)return [];
    const points:[number,number][]=[[replay.current_state.longitude,replay.current_state.latitude]];
    for(const h of ['+6h','+12h','+24h'].slice(0,actualProgress) as ('+6h'|'+12h'|'+24h')[]){const a=actual.actual_future[h].actual;if(a.latitude!==null&&a.longitude!==null)points.push([a.longitude,a.latitude]);}
    if(points.length<2)return [];
    return [{type:'Feature' as const,properties:{kind:'actual'},geometry:{type:'LineString' as const,coordinates:points}},...points.slice(1).map((p,i)=>({type:'Feature' as const,properties:{kind:'actual-marker',label:['+6H','+12H','+24H'][i]},geometry:{type:'Point' as const,coordinates:p}}))];
  },[actual,actualProgress,replay]);
  useEffect(()=>{
    if(!host.current||map.current)return;
    const m=new MapLibreMap({container:host.current,style:baseStyle,center:[84,15],zoom:4.1,attributionControl:false,renderWorldCopies:false});
    let styleTimer=window.setTimeout(()=>{if(!initialized.current)setStyleUnavailable(true)},10000);
    m.on('error',(event)=>{const message=String(event.error?.message??event.error??'');if(/network|fetch|ERR_|failed to load/i.test(message))setStyleUnavailable(true)});
    m.addControl(new NavigationControl({showCompass:true,visualizePitch:true}),'top-left');
    m.addControl(new AttributionControl({compact:true,customAttribution:'© OpenFreeMap · © OpenStreetMap contributors'}),'bottom-left');
    m.on('load',()=>{
      window.clearTimeout(styleTimer);setStyleUnavailable(false);
      m.addSource('observed',{type:'geojson',data:EMPTY});m.addSource('forecast',{type:'geojson',data:EMPTY});m.addSource('actual',{type:'geojson',data:EMPTY});
      m.addLayer({id:'uncertainty-fill',type:'fill',source:'forecast',filter:['==',['get','kind'],'uncertainty'],paint:{'fill-color':'#7bd7c7','fill-opacity':0.08}});
      m.addLayer({id:'uncertainty-line',type:'line',source:'forecast',filter:['==',['get','kind'],'uncertainty'],paint:{'line-color':'#91e5d4','line-opacity':0.32,'line-width':1.1,'line-dasharray':[2,2]}});
      m.addLayer({id:'uncertainty-labels',type:'symbol',source:'forecast',filter:['==',['get','kind'],'uncertainty-label'],layout:{'text-field':['get','label'],'text-size':8,'text-offset':[0,2.6],'text-font':['Noto Sans Regular']},paint:{'text-color':'#b7e7dc','text-halo-color':'#071117','text-halo-width':1.6}});
      m.addLayer({id:'observed-line',type:'line',source:'observed',filter:['==',['get','kind'],'line'],paint:{'line-color':'#7acaba','line-width':2.2,'line-opacity':0.76}});
      m.addLayer({id:'observed-points',type:'circle',source:'observed',filter:['==',['get','kind'],'point'],paint:{'circle-radius':2.2,'circle-color':'#8ed7ca','circle-opacity':0.65,'circle-stroke-width':0.8,'circle-stroke-color':'#071117'}});
      m.addLayer({id:'forecast-line',type:'line',source:'forecast',filter:['==',['get','kind'],'forecast'],paint:{'line-color':'#ffbf69','line-width':3.2,'line-opacity':0.98,'line-dasharray':[1.4,1.3]}});
      m.addLayer({id:'forecast-points',type:'circle',source:'forecast',filter:['==',['get','kind'],'forecast-marker'],paint:{'circle-radius':['case',['get','selected'],9,6.2],'circle-color':['case',['get','selected'],'#ffe1a9','#f3bb69'],'circle-stroke-width':['case',['get','selected'],3,2],'circle-stroke-color':'#fff2d8','circle-opacity':0.98}});
      m.addLayer({id:'actual-line',type:'line',source:'actual',filter:['==',['get','kind'],'actual'],paint:{'line-color':'#ff6577','line-width':3,'line-dasharray':[1.2,1.4]}});
      m.addLayer({id:'actual-points',type:'circle',source:'actual',filter:['==',['get','kind'],'actual-marker'],paint:{'circle-radius':6,'circle-color':'#ff6577','circle-stroke-width':2,'circle-stroke-color':'#ffe9ed'}});
      m.addLayer({id:'current-ring',type:'circle',source:'observed',filter:['==',['get','kind'],'current'],paint:{'circle-radius':13,'circle-color':'#7bd7c7','circle-opacity':0.14,'circle-stroke-width':1.5,'circle-stroke-color':'#7bd7c7'}});
      m.addLayer({id:'current-center',type:'circle',source:'observed',filter:['==',['get','kind'],'current'],paint:{'circle-radius':5.5,'circle-color':'#effff9','circle-stroke-width':2.3,'circle-stroke-color':'#71d6c4'}});
      m.addLayer({id:'time-labels',type:'symbol',source:'forecast',filter:['==',['get','kind'],'forecast-marker'],layout:{'text-field':['get','label'],'text-size':10,'text-offset':[0,1.5],'text-font':['Noto Sans Regular']},paint:{'text-color':'#ffd9a3','text-halo-color':'#071117','text-halo-width':1.4}});
      m.addLayer({id:'actual-labels',type:'symbol',source:'actual',filter:['==',['get','kind'],'actual-marker'],layout:{'text-field':['get','label'],'text-size':10,'text-offset':[0,1.5],'text-font':['Noto Sans Regular']},paint:{'text-color':'#ff9aa6','text-halo-color':'#071117','text-halo-width':1.4}});
      m.on('click','forecast-points',event=>{const lead=event.features?.[0]?.properties?.lead as Lead|undefined;if(lead)onForecastSelectRef.current?.(lead)});
      m.on('mouseenter','forecast-points',()=>{m.getCanvas().style.cursor='pointer'});
      m.on('mouseleave','forecast-points',()=>{m.getCanvas().style.cursor=''});
      m.on('mousemove','forecast-points',event=>{const lead=event.features?.[0]?.properties?.lead as Lead|undefined;if(lead)setForecastHover({lead,x:event.point.x,y:event.point.y})});
      m.on('mouseleave','forecast-points',()=>setForecastHover(null));
      initialized.current=true;setLoaded(true);
    });
    map.current=m;return()=>{window.clearTimeout(styleTimer);m.remove();map.current=null;initialized.current=false;};
  },[]);
  useEffect(()=>{
    const m=map.current;if(!m||!initialized.current||!loaded||!replay)return;
    const current:Feature<Geometry,Record<string,unknown>>={type:'Feature',properties:{kind:'current'},geometry:{type:'Point',coordinates:[replay.current_state.longitude,replay.current_state.latitude]}};
    const observed=replay.observed_track.filter(p=>p.latitude!==null&&p.longitude!==null);
    const history=observed.filter((_,i)=>i%3===0||i===observed.length-1).map(p=>({type:'Feature' as const,properties:{kind:'point',timestamp:p.timestamp},geometry:{type:'Point' as const,coordinates:[p.longitude!,p.latitude!]}}));
    const coords=observed.map(p=>[p.longitude!,p.latitude!]);
    const line:Feature<Geometry,Record<string,unknown>>={type:'Feature',properties:{kind:'line'},geometry:{type:'LineString',coordinates:coords}};
    (m.getSource('observed') as GeoJSONSource).setData(fc([line,...history,current]));
    (m.getSource('forecast') as GeoJSONSource).setData(fc(forecastFeatures));
    (m.getSource('actual') as GeoJSONSource).setData(fc(actualFeatures));
    if(lastFitStorm.current!==replay.storm.storm_id){
      const recent=coords.slice(-8);const predicted=['+6h','+12h','+24h'].map(h=>[replay.forecast[h as '+6h'|'+12h'|'+24h'].track.longitude,replay.forecast[h as '+6h'|'+12h'|'+24h'].track.latitude]);
      const all=[...recent,[replay.current_state.longitude,replay.current_state.latitude],...predicted];
      if(all.length){const bounds=all.reduce((b,p)=>b.extend(p as [number,number]),new LngLatBounds(all[0] as [number,number],all[0] as [number,number]));
        m.fitBounds(bounds,{padding:{top:165,bottom:150,left:95,right:window.innerWidth>900?390:20},maxZoom:5.8,duration:stormChanged?1350:0,essential:false});lastFitStorm.current=replay.storm.storm_id;}
    }
  },[replay,forecastFeatures,actualFeatures,stormChanged,loaded]);
  useEffect(()=>{
    const m=map.current;if(!m||!initialized.current||!loaded)return;
    if(!satellite){for(const layerId of hursatLayerIds.current){const sourceId=layerId.replace('-layer','');if(m.getLayer(layerId))m.removeLayer(layerId);if(m.getSource(sourceId))m.removeSource(sourceId)}hursatLayerIds.current=[];return;}
    let cleanupTimer=0;try{const id=`hursat-${++hursatCounter.current}`,layerId=`${id}-layer`;
      const {url,coordinates}=gridDataUrl(decodedSatellite!,satellite.display.range[0],satellite.display.range[1],satellite.display.palette,satellite.coordinates,{displayMode:satelliteDisplay});
      m.addSource(id,{type:'image',url,coordinates});
      m.addLayer({id:layerId,type:'raster',source:id,paint:{'raster-opacity':0,'raster-opacity-transition':{duration:320,delay:0},'raster-fade-duration':300}},'uncertainty-fill');
      hursatLayerIds.current.push(layerId);
      requestAnimationFrame(()=>{if(m.getLayer(layerId))m.setPaintProperty(layerId,'raster-opacity',showSatelliteLayer?satelliteOpacity/100:0)});
      cleanupTimer=window.setTimeout(()=>{for(const oldLayer of hursatLayerIds.current.filter(x=>x!==layerId)){const sourceId=oldLayer.replace('-layer','');if(m.getLayer(oldLayer))m.removeLayer(oldLayer);if(m.getSource(sourceId))m.removeSource(sourceId)}hursatLayerIds.current=[layerId]},360);
    } catch(error){onSatelliteError?.(error instanceof Error?error.message:'Satellite display product could not be decoded');}
    return()=>{if(cleanupTimer)window.clearTimeout(cleanupTimer)};
  },[satellite,decodedSatellite,satelliteDisplay,loaded,onSatelliteError]);
  useEffect(()=>{
    const m=map.current;if(!m||!initialized.current||!loaded)return;
    const id='basemap-overlay';
    if(m.getLayer(id))m.removeLayer(id);
    if(m.getSource(id))m.removeSource(id);
    if(baseLayer==='map')return;
    const date=(timestamp||replay?.anchor_time||satellite?.timestamp||new Date().toISOString()).slice(0,10);
    const tiles=baseLayer==='satellite'
      ? [`https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/${date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`]
      : ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'];
    const attribution=baseLayer==='satellite'?'NASA GIBS · MODIS Terra Corrected Reflectance':'© OpenStreetMap contributors';
    m.addSource(id,{type:'raster',tiles,tileSize:256,maxzoom:baseLayer==='satellite'?9:19,attribution});
    const activeHursat=[...hursatLayerIds.current].reverse().find(layerId=>m.getLayer(layerId));
    const before=activeHursat??(m.getLayer('uncertainty-fill')?'uncertainty-fill':undefined);
    m.addLayer({id,type:'raster',source:id,paint:{'raster-opacity':0.98,'raster-fade-duration':350}},before);
  },[baseLayer,timestamp,replay?.anchor_time,satellite?.timestamp,loaded]);
  useEffect(()=>{const m=map.current;if(m)for(const layerId of hursatLayerIds.current)if(m.getLayer(layerId))m.setPaintProperty(layerId,'raster-opacity',showSatelliteLayer?satelliteOpacity/100:0);},[satelliteOpacity,showSatelliteLayer]);
  useEffect(()=>{const m=map.current;if(!m||!initialized.current||!loaded)return;
    const visibility:Record<string,boolean>={'observed-line':showObservedTrack,'observed-points':showObservedTrack,'forecast-line':showForecastTrack,'forecast-points':showForecastTrack,'time-labels':showForecastTrack,'uncertainty-fill':showErrorRange,'uncertainty-line':showErrorRange,'uncertainty-labels':showErrorRange,'actual-line':showActualPath,'actual-points':showActualPath,'actual-labels':showActualPath};
    for(const [id,visible] of Object.entries(visibility))if(m.getLayer(id))m.setLayoutProperty(id,'visibility',visible?'visible':'none');
  },[showObservedTrack,showForecastTrack,showErrorRange,showActualPath,loaded]);
  useEffect(()=>{const m=map.current;if(!m||!loaded||!replay||window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    let phase=0;const timer=window.setInterval(()=>{phase=(phase+0.045)%1;const pulse=(Math.sin(phase*Math.PI*2)+1)/2;
      if(m.getLayer('current-ring')){m.setPaintProperty('current-ring','circle-radius',11+pulse*5);m.setPaintProperty('current-ring','circle-opacity',0.1+pulse*0.1);}
    },90);return()=>window.clearInterval(timer);
  },[loaded,Boolean(replay)]);
  useEffect(()=>{const m=map.current;if(!m||!loaded)return;
    const move=(event:{lngLat:{lat:number;lng:number};point:{x:number;y:number}})=>{
      if(!satellite||!decodedSatellite||!showSatelliteLayer||satelliteOpacity===0){setRasterHover(null);return;}
      const now=performance.now();if(now-lastHoverAt.current<60)return;lastHoverAt.current=now;
      const {lat:latAxis,lon:lonAxis}=satellite.coordinates,grid=decodedSatellite,lat=event.lngLat.lat,lon=event.lngLat.lng;
      const minLat=Math.min(latAxis[0],latAxis[latAxis.length-1]),maxLat=Math.max(latAxis[0],latAxis[latAxis.length-1]);
      const minLon=Math.min(lonAxis[0],lonAxis[lonAxis.length-1]),maxLon=Math.max(lonAxis[0],lonAxis[lonAxis.length-1]);
      if(lat<minLat||lat>maxLat||lon<minLon||lon>maxLon){setRasterHover(null);return;}
      const y=Math.max(0,Math.min(grid.height-1,Math.round((lat-latAxis[0])/(latAxis[latAxis.length-1]-latAxis[0])*(grid.height-1))));
      const x=Math.max(0,Math.min(grid.width-1,Math.round((lon-lonAxis[0])/(lonAxis[lonAxis.length-1]-lonAxis[0])*(grid.width-1))));
      const index=y*grid.width+x,value=grid.values[index];
      if(!grid.valid[index]||!Number.isFinite(value)){setRasterHover(null);return;}
      setRasterHover({x:event.point.x,y:event.point.y,lat,lon,value,units:satellite.units,channel:channel==='IRWIN'?'IR':channel==='IRWVP'?'WV':'VIS'});
    };
    const clear=()=>setRasterHover(null);m.on('mousemove',move);m.on('mouseout',clear);return()=>{m.off('mousemove',move);m.off('mouseout',clear)};
  },[loaded,satellite,decodedSatellite,showSatelliteLayer,satelliteOpacity,channel]);
  useEffect(()=>{
    const m=map.current;if(!m||!initialized.current||!loaded||!structureImage||viewMode!=='3d')return;
    const old=m.getSource('structure-context');if(old){if(m.getLayer('structure-context-layer'))m.removeLayer('structure-context-layer');m.removeSource('structure-context');}
    m.addSource('structure-context',{type:'image',url:structureImage.url,coordinates:structureImage.coordinates});
    m.addLayer({id:'structure-context-layer',type:'raster',source:'structure-context',paint:{'raster-opacity':0.48}},'uncertainty-fill');
  },[structureImage,viewMode,loaded]);
  return <><div ref={host} className="map-host" aria-label="Cyclone historical replay map" />
    {forecastHover&&replay&&<div className="map-node-tooltip" role="tooltip" style={{left:forecastHover.x+12,top:forecastHover.y+12}}><small>{forecastHover.lead.toUpperCase()} Forecast</small><b>{fmtCoordinate(replay.forecast[forecastHover.lead].track.latitude,replay.forecast[forecastHover.lead].track.longitude)}</b><span>Wind {replay.forecast[forecastHover.lead].intensity.wind_speed_kt.toFixed(0)} kt</span><span>Historical error range ±{replay.forecast[forecastHover.lead].uncertainty.track.radius_km?.toFixed(0)??'—'} km</span></div>}
    {rasterHover&&<div className="raster-readout" role="tooltip" style={{left:rasterHover.x+14,top:rasterHover.y+14}}><small>{rasterHover.channel} · {rasterHover.units}</small><b>{rasterHover.lat.toFixed(2)}° · {rasterHover.lon.toFixed(2)}°</b><span>{rasterHover.channel==='IR'?'IR temperature':rasterHover.channel==='WV'?'Water vapour':'Visible value'} · {rasterHover.value.toFixed(1)} {rasterHover.units}</span></div>}
    {styleUnavailable&&<div className="map-network-fallback glass-panel"><b>Map tiles need network</b><span>NASA satellite imagery or OpenFreeMap tiles are unavailable. Local HURSAT observations and forecast values remain available.</span>{replay&&<small>{replay.storm.storm_name} · {replay.anchor_time} · {replay.current_state.latitude.toFixed(2)}°N, {replay.current_state.longitude.toFixed(2)}°E</small>}<small>Switch to MAP or return to the globe for geographic context.</small></div>}
  </>;
}
function fmtCoordinate(lat:number,lon:number){return `${Math.abs(lat).toFixed(2)}°${lat>=0?'N':'S'} ${Math.abs(lon).toFixed(2)}°${lon>=0?'E':'W'}`}
