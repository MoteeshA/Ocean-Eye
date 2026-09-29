import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { zlibSync } from 'fflate';
import NearRealTimeView, { sampleRegionalData } from './NearRealTimeView';
import { analyzeNrtPath, summarizeNrtSatelliteFrames } from './NrtCycloneFocus';
import { toCurrentGlobeStorms } from './EarthExplorer';
import { buildCyclonePulse } from '../lib/cyclonePulse';

vi.mock('maplibre-gl',()=>({
 Map:class {addControl(){} addSource(){} addLayer(){} setLayoutProperty(){} setPaintProperty(){} flyTo(){} getCanvas(){return {style:{}}} once(_event:string,callback:()=>void){callback()} on(){} remove(){} getLayer(){return false} isStyleLoaded(){return true}},
 NavigationControl:class {},AttributionControl:class {},
}));

afterEach(()=>{cleanup();vi.unstubAllGlobals()});

describe('Near-Real-Time unavailable state',()=>{
 it('keeps unavailable forecast and 3D IR explicit when providers fail',async()=>{
  vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL):Promise<any>=>{
   const url=String(input);
   if(url.endsWith('/api/nrt/status'))return {ok:true,status:200,json:async()=>({providers:[],forecast:{status:'UNAVAILABLE',label:'Forecast unavailable pending NRT validation'},ir_structure:{status:'UNAVAILABLE',label:'unavailable'}}),text:async()=>''};
   return {ok:false,status:503,statusText:'Unavailable',json:async()=>({detail:'provider down'}),text:async()=>'{"detail":"provider down"}'};
  }));
  render(<NearRealTimeView onHistorical={()=>{}} onGlobe={()=>{}}/>);
  expect(await screen.findByText(/CYCLORAAI · EXPERIMENTAL AI/)).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'3D RELATIVE IR'})).toBeDisabled();
  await waitFor(()=>expect(screen.getByText(/Satellite: Error: 503/)).toBeInTheDocument());
  expect(screen.getByText(/SST: Error: 503/)).toBeInTheDocument();expect(screen.getByText(/GFS: Error: 503/)).toBeInTheDocument();
  expect(screen.getAllByText('CURRENT CYCLONE STATUS UNAVAILABLE').length).toBeGreaterThanOrEqual(1);
  expect(screen.queryByText('NO CYCLONES ACTIVE')).not.toBeInTheDocument();
 });
});

function grid(values:number[]){const bytes=new Uint8Array(new Float32Array(values).buffer);return {shape:[2,2],dtype:'float32-le',encoding:'zlib+base64',values:btoa(String.fromCharCode(...zlibSync(bytes))),mask_encoding:'packbits-little+base64',valid_mask:btoa(String.fromCharCode(15))}}
const coords={lat:[10,20],lon:[80,90]};
describe('NRT regional numeric inspection',()=>{
 it('samples the nearest actual SST and GFS grid point with source times',()=>{
  const sst={provider:'NOAA OISST',analysis_date:'2026-09-23',units:'Celsius',coordinates:coords,data:grid([27,28,29,30])} as any;
  const fields={u850:grid([3,0,0,0]),v850:grid([4,0,0,0]),u200:grid([5,0,0,0]),v200:grid([12,0,0,0]),mslp_hpa:grid([1000,1001,1002,1003])};
  const env={provider:'NOAA GFS',valid_time:'2026-09-24T18:00:00Z',coordinates:coords,fields} as any;
  const point=sampleRegionalData(10.2,80.2,sst,env);
  expect(point.sst).toBe(27);expect(point.wind850).toBe(5);expect(point.wind200).toBe(13);expect(point.mslp).toBe(1000);
  expect(point.shear).toBeCloseTo(Math.hypot(2,8));
  expect(point.sstTime).toBe('2026-09-23');expect(point.gfsValidTime).toBe('2026-09-24T18:00:00Z');
 });
 it('leaves unavailable values unavailable instead of deriving them from satellite imagery',()=>{
  const point=sampleRegionalData(10,80,null,null);expect(point.sst).toBeNull();expect(point.wind850).toBeNull();expect(point.wind200).toBeNull();expect(point.shear).toBeNull();expect(point.mslp).toBeNull();
 });
});

describe('future validated current-storm marker interface',()=>{
 const base={id:'fix-1',name:'Example',classification:'DEPRESSION',category:'TROPICAL_DEPRESSION' as const,observation_time:'2026-09-24T12:00:00Z',timestamp:'2026-09-24T12:00:00Z',latitude:15,longitude:85,wind_kt:null,max_wind:null,pressure_hpa:null,basin:'Bay of Bengal',provider:'IMD/RSMC',source_url:'https://example.invalid/bulletin',source_status:'VALIDATED',status:'CURRENT' as const};
 it.each([0,1,2,5])('accepts %i validated storms without assuming a fixed count',count=>{
  const input=Array.from({length:count},(_,i)=>({...base,id:`fix-${i}`,longitude:80+i}));expect(toCurrentGlobeStorms(input)).toHaveLength(count);
 });
 it('rejects fixes that have not passed provider validation',()=>{
  expect(toCurrentGlobeStorms([{...base,source_status:'ACCOUNT_REQUIRED'}])).toHaveLength(0);
 });
 it('renders a selected validated storm without inventing unavailable measurements',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>({ok:false,status:503,statusText:'Unavailable',json:async()=>({detail:'offline'}),text:async()=>'offline'})));
  render(<NearRealTimeView onHistorical={()=>{}} onGlobe={()=>{}} currentStorms={[base]} focusedCurrentStormId={base.id} currentFixStatus="AVAILABLE"/>);
  expect(screen.getAllByText('Example').length).toBeGreaterThanOrEqual(1);expect(screen.queryByText(/Position/)).not.toBeInTheDocument();
  expect(screen.getByText('MAX WIND')).toBeInTheDocument();expect(screen.getAllByText('NOT REPORTED').length).toBeGreaterThanOrEqual(1);
  expect(screen.getByText('DEPRESSION · CURRENT')).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'STORM FOCUS'})).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'REGIONAL'})).toBeInTheDocument();
  expect(screen.getByRole('button',{name:'FIND HISTORICAL OBSERVATION MATCHES'})).toBeInTheDocument();
  expect(screen.getByText(/CYCLORAAI · EXPERIMENTAL AI/)).toBeInTheDocument();
  expect(screen.getByLabelText('Track data legend')).toHaveTextContent('OBSERVED PATH · 1 FIX · NEEDS 2+');
  expect(screen.getByLabelText('Track data legend')).toHaveTextContent('AI TRACK · WAITING FOR ELIGIBLE FIXES');
  expect(screen.getByRole('button',{name:'OBSERVED PATH · 1'})).toBeDisabled();
  expect(screen.getByText(/Only 1 official position is available/i)).toBeInTheDocument();
  expect(screen.getByText(/\+48h and \+72h are not yet validated/i)).toBeInTheDocument();
 });
 it('opens Cyclone Pulse and routes a system card into the existing selected-system inspector',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>({ok:false,status:503,statusText:'Unavailable',json:async()=>({detail:'offline'}),text:async()=>'offline'})));
  const selected=vi.fn();const pulse=buildCyclonePulse({status:'AVAILABLE',systems:[base]});
  const props={onHistorical:()=>{},onGlobe:()=>{},currentStorms:[base],currentFixStatus:'AVAILABLE',cyclonePulse:pulse,onSelectCurrentStorm:selected};
  const {rerender}=render(<NearRealTimeView {...props} focusedCurrentStormId=""/>);
  fireEvent.click(screen.getByRole('button',{name:'PULSE'}));
  fireEvent.click(screen.getByRole('button',{name:/Inspect Example, official observation/}));
  expect(selected).toHaveBeenCalledWith('fix-1');
  rerender(<NearRealTimeView {...props} focusedCurrentStormId="fix-1"/>);
  expect(screen.getByText('DEPRESSION · CURRENT')).toBeInTheDocument();
  expect(screen.queryByRole('button',{name:'Close Cyclone Pulse'})).not.toBeInTheDocument();
 });
 it('labels parsed public track guidance separately from CycloraAI prediction',async()=>{
  const forecast=[{valid_time:'2026-09-25T06:00:00Z',latitude:20.8,longitude:82.8,classification:'DEPRESSION',category:'TROPICAL_DEPRESSION',max_wind:{minimum:45,maximum:55,gust:65,unit:'km/h',averaging_period:'3-minute sustained (IMD convention)'},source:'IMD / RSMC New Delhi',source_url:'https://example.invalid/bulletin',bulletin_time:'2026-09-24T21:00:00Z'}];
  const storm={...base,official_forecast:forecast};
  vi.stubGlobal('fetch',vi.fn(async()=>({ok:false,status:503,statusText:'Unavailable',json:async()=>({detail:'offline'}),text:async()=>'offline'})));
  render(<NearRealTimeView onHistorical={()=>{}} onGlobe={()=>{}} currentStorms={[storm]} focusedCurrentStormId={storm.id} currentFixStatus="AVAILABLE"/>);
  expect(screen.getByText('OFFICIAL RSMC FORECAST · NOT CYCLORAAI')).toBeInTheDocument();
  expect(screen.getByLabelText('Track data legend')).toHaveTextContent('OFFICIAL RSMC FORECAST');
  expect(screen.getAllByText(/DEPRESSION/).length).toBeGreaterThanOrEqual(2);
  expect(screen.getByText(/CYCLORAAI · EXPERIMENTAL AI/)).toBeInTheDocument();
 });
 it('uses distinct no-system, unavailable and stale status text',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>({ok:false,status:503,statusText:'Unavailable',json:async()=>({detail:'offline'}),text:async()=>'offline'})));
  const {rerender}=render(<NearRealTimeView onHistorical={()=>{}} onGlobe={()=>{}} currentFixStatus="AVAILABLE"/>);
  expect(screen.getAllByText('NO CURRENT VALIDATED TROPICAL CYCLONE').length).toBeGreaterThanOrEqual(1);
  rerender(<NearRealTimeView onHistorical={()=>{}} onGlobe={()=>{}} currentFixStatus="PROVIDER_UNAVAILABLE"/>);
  expect(screen.getAllByText('CURRENT CYCLONE STATUS UNAVAILABLE').length).toBeGreaterThanOrEqual(1);
  rerender(<NearRealTimeView onHistorical={()=>{}} onGlobe={()=>{}} currentFixStatus="STALE"/>);
  expect(screen.getAllByText('CURRENT CYCLONE DATA STALE').length).toBeGreaterThanOrEqual(1);
 });
});

describe('NRT official track analysis',()=>{
 const fix=(observation_time:string,latitude:number,longitude:number,wind:number)=>({observation_time,latitude,longitude,source_url:'https://example.invalid/fix',classification:'Depression',max_wind:{minimum:wind,maximum:wind+10,gust:null,unit:'km/h',averaging_period:'3-minute sustained (IMD convention)'},pressure_hpa:null});
 it('derives translation and intensity only from dated official fix reports',()=>{
  const analysis=analyzeNrtPath([fix('2026-09-25T00:00:00Z',20,82,35),fix('2026-09-25T03:00:00Z',21,82,45)]);
  expect(analysis.last?.direction).toBe('N');expect(analysis.last?.hours).toBe(3);expect(analysis.last?.speed_kmh).toBeGreaterThan(30);expect(analysis.intensity).toBe('STRENGTHENING');
  expect(analyzeNrtPath([fix('2026-09-25T00:00:00Z',20,82,35)]).last).toBeNull();
 });
 it('summarizes actual cached IR pixels as discrete observations',()=>{
  const summary=summarizeNrtSatelliteFrames([{source_time:'2026-09-25T09:30:00Z',raw_brightness_temperature:grid([210,240,280,300])} as any]);
  expect(summary).toEqual([{time:'2026-09-25T09:30:00Z',valid:4,coldFraction:.25,minKelvin:210,maxKelvin:300}]);
 });
 it('opens the NRT focus workspace and its path-analysis workflow from the selected system',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>({ok:false,status:503,statusText:'Unavailable',json:async()=>({detail:'offline'}),text:async()=>'offline'})));
  const storm={id:'imd:current',name:'Example',classification:'Depression',category:'TROPICAL_DEPRESSION' as const,observation_time:'2026-09-25T03:00:00Z',timestamp:'2026-09-25T03:00:00Z',latitude:21,longitude:82,wind_kt:null,max_wind:{minimum:45,maximum:55,gust:null,unit:'km/h',averaging_period:'3-minute sustained (IMD convention)'},pressure_hpa:null,basin:'Bay of Bengal',provider:'IMD/RSMC',source_url:'https://example.invalid/bulletin',source_status:'VALIDATED',status:'CURRENT' as const,recent_official_fixes:[fix('2026-09-25T00:00:00Z',20,82,35)],official_forecast:[{valid_time:'2026-09-25T12:00:00Z',latitude:22,longitude:82,classification:'Depression'}]};
  render(<NearRealTimeView onHistorical={()=>{}} onGlobe={()=>{}} currentStorms={[storm]} focusedCurrentStormId={storm.id} currentFixStatus="AVAILABLE"/>);
  fireEvent.click(screen.getByRole('button',{name:'ANALYZE CURRENT SYSTEM'}));
  expect(await screen.findByText('NRT CYCLONE FOCUS · OFFICIAL SYSTEM')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button',{name:'OFFICIAL TRACK'}));
  fireEvent.click(screen.getByRole('button',{name:'ANALYZE PATH'}));
  expect(screen.getByText(/Observed track analysis/)).toBeInTheDocument();expect(screen.getByText(/NOT VALIDATED/)).toBeInTheDocument();
 });
});
