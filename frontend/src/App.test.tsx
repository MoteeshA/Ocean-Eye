import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { zlibSync } from 'fflate';
import App from './App';

vi.mock('./components/EarthExplorer',()=>({default:({storms,currentStorms=[],onSelect,onHistorical,onNrt,mode}:any)=><section data-testid="earth-explorer"><h1>Earth Explorer</h1><button onClick={onHistorical}>Historical</button><button onClick={onNrt}>Near-real-time</button>{storms.map((s:any)=><button key={s.id} onClick={()=>onSelect(s.id)}>Select historical {s.name} {s.year}</button>)}{currentStorms.map((s:any)=><button key={s.id} onClick={()=>onSelect(s.id)}>Select current {s.name}</button>)}{mode==='nrt'&&<button onClick={()=>onSelect('')}>Explore current conditions</button>}</section>}));
vi.mock('./components/StormMap',()=>({default:({replay,satellite,actual,actualProgress,viewMode,satelliteOpacity,forecastStage}:any)=><div data-testid="map" data-progress={actualProgress} data-mode={viewMode} data-opacity={satelliteOpacity} data-forecast-stage={forecastStage}><span>{replay?.forecast?.['+6h']?.track?.latitude??''}</span><span>{satellite?.channel??''}</span>{actual&&<span>ACTUAL FUTURE MAP LAYER</span>}</div>}));
vi.mock('./components/StructureView',()=>({default:({emphasis,style,cameraView,motionEnabled,autoOrbit,centerMarker,resetKey}:any)=><div data-testid="structure-view" data-emphasis={emphasis} data-style={style} data-camera={cameraView} data-motion={String(motionEnabled)} data-auto-orbit={String(autoOrbit)} data-center-marker={String(centerMarker)} data-reset-key={resetKey}>Measured HURSAT surface · relative IR structure · not physical cloud height</div>}));
vi.mock('./components/NearRealTimeView',()=>({default:({onHistorical,onGlobe}:any)=><section data-testid="nrt-view"><h1>Near-real-time observations</h1><button onClick={onHistorical}>Return to historical mode</button><button onClick={onGlobe}>Back to Earth</button></section>}));

let unique=0;
const ts=()=>new Date(Date.UTC(2014,9,11,8,unique++)).toISOString().replace('.000Z','Z');
function response(data:unknown,status=200){return {ok:status>=200&&status<300,status,statusText:status===404?'Not Found':'OK',json:async()=>data,text:async()=>JSON.stringify(data)};}
const storms=[
 {storm_id:'SIDR_ID',storm_name:'SIDR',replay_anchors:3,first_anchor:'2007-11-11T00:00:00Z',last_anchor:'2007-11-11T06:00:00Z',split:'confirmation_validation'},
 {storm_id:'HUD_ID',storm_name:'HUDHUD',replay_anchors:3,first_anchor:'2014-10-11T00:00:00Z',last_anchor:'2014-10-11T06:00:00Z',split:'confirmation_validation'},
 {storm_id:'MEGH_ID',storm_name:'MEGH',replay_anchors:3,first_anchor:'2015-11-07T00:00:00Z',last_anchor:'2015-11-07T06:00:00Z',split:'confirmation_validation'},
];
const future=()=>({'+6h':{actual:{latitude:14.5,longitude:83.3,wind_speed_kt:45},forecast_error:{track_error_km:32.1,wind_error_kt_forecast_minus_actual:2.4}},'+12h':{actual:{latitude:14.9,longitude:83.8,wind_speed_kt:48},forecast_error:{track_error_km:61.4,wind_error_kt_forecast_minus_actual:-1.2}},'+24h':{actual:{latitude:15.7,longitude:84.4,wind_speed_kt:53},forecast_error:{track_error_km:105.2,wind_error_kt_forecast_minus_actual:4.3}}});
function replay(stormName='HUDHUD',stamp:string){
 const forecast:any={};for(const [i,h] of ['+6h','+12h','+24h'].entries())forecast[h]={horizon_hours:(i+1)*6,track:{latitude:14.2+i*.4,longitude:83.1+i*.5,method:'constant_velocity'},intensity:{wind_speed_kt:44+i*3,method:'train-fitted tabular ridge (alpha=5)'},uncertainty:{track:{method:'Training-CV',radius_km:52+i*60,percentile:80,sample_count:426,coverage_note:'descriptive'},intensity:{method:'Training-CV',half_width_kt:8+i*8,percentile:80,sample_count:426,coverage_note:'descriptive'}}};
 return {storm:{storm_id:'HUD_ID',storm_name:stormName,split:'confirmation_validation'},anchor_time:stamp,observed_track:[{timestamp:stamp,latitude:14,longitude:82.7,wind_speed_kt:42,pressure_hpa:985}],current_state:{latitude:14,longitude:82.7,wind_speed_kt:42,pressure_hpa:985,movement_speed_kt:9.3,movement_direction_deg:42},satellite_frames:[{timestamp:stamp,sample_id:'s1',offset_hours:0}],environment_summary:{source:'NOAA',available:true,feature_names:[],values:[],wind_time_difference_minutes:0},forecast,analogues:[{storm_id:'TRAIN_1',storm_name:'NARGIS',year:2008,timestamp:'2008-05-02T00:00:00Z',current_at_match:{latitude:14,longitude:82,wind_speed_kt:50,pressure_hpa:970,movement_speed_kmh:14,movement_direction_deg:45},distance:.4,distance_definition:'normalized Euclidean',similarity:.71,subsequent_evolution:{'+6h':{latitude:14.2,longitude:82.5,wind_speed_kt:52},'+12h':{latitude:14.4,longitude:83,wind_speed_kt:54},'+24h':{latitude:14.7,longitude:84,wind_speed_kt:58}}}],truth_state:'hidden'};
}
function product(){const val=new Float32Array([250,240,230,220]);const packed=zlibSync(new Uint8Array(val.buffer));return {storm_id:'HUD_ID',sample_id:'s1',timestamp:'2014-10-11T03:00:00Z',channel:'IRWIN',units:'K',source:'NOAA HURSAT-B1 v06',coordinates:{lat:[15,14],lon:[82,83]},display:{range:[190,310],palette:'thermal'},data:{shape:[2,2],dtype:'float32-le',encoding:'zlib+base64',values:btoa(String.fromCharCode(...packed)),mask_encoding:'packbits-little+base64',valid_mask:btoa(String.fromCharCode(15))}};}
function structure(stamp:string){const p=product();const val=new Float32Array([.1,.4,.7,1]);const raw=zlibSync(new Uint8Array(val.buffer));const data={...p.data,values:btoa(String.fromCharCode(...raw))};return {timestamp:stamp,storm_id:p.storm_id,channel:'IRWIN',raw_units:'K',method:'clip transform',z_axis:'unitless relative convection index; not geometric cloud height',structure_scale_options:[1,5,10,20],coordinates:p.coordinates,raw_brightness_temperature:p.data,structure_index:data};}
let fetchMock:ReturnType<typeof vi.fn>;
function pathFrom(input:RequestInfo|URL){return new URL(String(input),'http://localhost').pathname;}
beforeEach(()=>{
 const stamp=ts(); const timeline=[stamp,new Date(Date.parse(stamp)+3*3600000).toISOString().replace('.000Z','Z'),new Date(Date.parse(stamp)+6*3600000).toISOString().replace('.000Z','Z')];
 fetchMock=vi.fn(async(input:RequestInfo|URL)=>{const p=pathFrom(input);if(p==='/api/health')return response({status:'ok'});if(p==='/api/storms')return response(storms);
  if(p.endsWith('/timeline')||p==='/api/storms/HUD_ID'||p==='/api/storms/SIDR_ID'||p==='/api/storms/MEGH_ID')return response({timeline});
  if(p.startsWith('/api/replay/')){const time=decodeURIComponent(p.split('/').at(-1)!);return response(replay('HUDHUD',time));}
  if(p.startsWith('/api/satellite/')){const channel=p.split('/').at(-1);if(channel==='VSCHN')return response({detail:'VSCHN source is unavailable'},404);return response({...product(),channel});}
  if(p.startsWith('/api/actual/'))return response({storm_id:'HUD_ID',anchor_time:timeline[1],label:'ACTUAL FUTURE — revealed on request',actual_future:future()});
  if(p.startsWith('/api/storm-structure/'))return response(structure(decodeURIComponent(p.split('/').at(-1)!)));
  if(p==='/api/evaluation')return response({baseline_validation:[],phase2_confirmation_validation:[],phase3_confirmation_validation:[],phase3_training_grouped_cv:[],former_test:'omitted',independent_blinded_final_test_available:false});
  return response({detail:`unexpected endpoint ${p}`},404);
 });
 vi.stubGlobal('fetch',fetchMock);
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

async function enterFocus(user:ReturnType<typeof userEvent.setup>,name='HUDHUD'){
 const year=storms.find(s=>s.storm_name===name)!.first_anchor.slice(0,4);
 await user.click(await screen.findByRole('button',{name:`Select historical ${name} ${year}`}));
 await screen.findByText(/Historical forecast/);
}

describe('Ocean-Eye replay interactions',()=>{
 it('switches to an isolated NRT view without invoking historical forecast routes',async()=>{
  const user=userEvent.setup();render(<App/>);await screen.findByText('Earth Explorer');
  await user.click(screen.getByRole('button',{name:/Near-real-time/}));
  await user.click(screen.getByRole('button',{name:'Explore current conditions'}));
  expect(await screen.findByTestId('nrt-view')).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(c=>String(c[0]).includes('/api/forecast/'))).toBe(false);
  expect(fetchMock.mock.calls.some(c=>String(c[0]).includes('/api/storm-structure/'))).toBe(false);
  await user.click(screen.getByRole('button',{name:'Return to historical mode'}));
  expect(await screen.findByText('Earth Explorer')).toBeInTheDocument();
 });
 it('connects to API, selects a storm and scrubs only indexed timeline anchors',async()=>{
  const user=userEvent.setup();render(<App/>);expect(await screen.findByText('Earth Explorer')).toBeInTheDocument();await enterFocus(user);expect(document.querySelector('.health-pill')).toHaveAttribute('title','API connected');
  const selector=screen.getByLabelText('Select validation storm');await user.selectOptions(selector,'SIDR_ID');
  await waitFor(()=>expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/api/storms/SIDR_ID'),expect.anything()));
  const slider=screen.getByRole('slider',{name:'Select an observed anchor'});fireEvent.change(slider,{target:{value:'0'}});
  expect((slider as HTMLInputElement).value).toBe('0');expect(screen.getByTestId('map')).toBeInTheDocument();
 });
 it('renders forecast and switches real HURSAT channel products',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);expect(screen.getByText('44 kt')).toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:'WV'}));await waitFor(()=>expect(fetchMock.mock.calls.some(c=>String(c[0]).endsWith('/IRWVP'))).toBe(true));
  await user.click(screen.getByText('Observation details'));expect(await screen.findByText(/NOAA HURSAT-B1 v06.*IRWVP/)).toBeInTheDocument();
 });
 it('keeps actual hidden until the reveal action and lets the presenter hide it',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);
  expect(screen.queryByText('ACTUAL FUTURE MAP LAYER')).not.toBeInTheDocument();expect(fetchMock.mock.calls.some(c=>String(c[0]).includes('/api/actual/'))).toBe(false);
  await user.click(screen.getByRole('button',{name:/Reveal actual path/}));expect(await screen.findByText('ACTUAL FUTURE MAP LAYER')).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(c=>String(c[0]).includes('/api/actual/HUD_ID/'))).toBe(true);expect(screen.getByText('105.2')).toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:'Hide actual'}));expect(screen.queryByText('ACTUAL FUTURE MAP LAYER')).not.toBeInTheDocument();
 });
 it('resets the presenter flow to Earth Explorer and clears a revealed actual path',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);await user.click(screen.getByRole('button',{name:/Reveal actual path/}));expect(await screen.findByText('ACTUAL FUTURE MAP LAYER')).toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:'Reset demo'}));expect(await screen.findByText('Earth Explorer')).toBeInTheDocument();expect(screen.queryByText('ACTUAL FUTURE MAP LAYER')).not.toBeInTheDocument();
  expect(fetchMock.mock.calls.some(c=>String(c[0]).includes('/api/actual/'))).toBe(true);
 });
 it('presents Phase 5B as proxy research with its limitation, not current classification',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);await user.click(screen.getByRole('button',{name:/Evidence/}));
  expect(await screen.findByText('Pattern classification research')).toBeInTheDocument();expect(screen.getByText(/not independent physical-eye truth/i)).toBeInTheDocument();expect(screen.getByText(/seven-class model is wired to the classifier interface and awaits independent annotations/i)).toBeInTheDocument();
 });
 it('loads measured 3D structure on demand and exposes analogue cases',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);
  await user.click(screen.getByText('Similar historical cases'));expect(await screen.findByText('NARGIS')).toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:/3D structure/}));expect(await screen.findByTestId('structure-view')).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(c=>String(c[0]).includes('/api/storm-structure/HUD_ID/'))).toBe(true);
 });
 it('offers shallow relative-IR emphasis, camera presets and honest rendering styles in 3D',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);await user.click(screen.getByRole('button',{name:/3D structure/}));const view=await screen.findByTestId('structure-view');
  expect(view).toHaveAttribute('data-emphasis','standard');expect(view).toHaveAttribute('data-style','immersive');expect(view).toHaveAttribute('data-camera','perspective');expect(view).toHaveTextContent(/not physical cloud height/i);
  expect(view).toHaveAttribute('data-motion','true');expect(view).toHaveAttribute('data-auto-orbit','true');expect(view).toHaveAttribute('data-center-marker','true');
  await user.click(screen.getByRole('button',{name:/ADVANCED/}));
  await user.click(screen.getByRole('button',{name:'Display motion ON'}));expect(view).toHaveAttribute('data-motion','false');
  await user.click(screen.getByRole('button',{name:'ENHANCED'}));expect(view).toHaveAttribute('data-emphasis','enhanced');await user.click(screen.getByRole('button',{name:'TOP'}));expect(view).toHaveAttribute('data-camera','top');await user.click(screen.getByRole('button',{name:'SCIENTIFIC'}));expect(view).toHaveAttribute('data-style','scientific');
  await user.click(screen.getByRole('button',{name:/Center marker ON/}));expect(view).toHaveAttribute('data-center-marker','false');
  await user.click(screen.getByRole('button',{name:'Reset view'}));expect(view).toHaveAttribute('data-camera','perspective');expect(view).toHaveAttribute('data-reset-key','1');
 });
 it('keeps the camera state while real observed timeline frames load and exposes playback speeds',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);await user.click(screen.getByRole('button',{name:/3D structure/}));const view=await screen.findByTestId('structure-view');
  const cameraBefore=view.getAttribute('data-camera');const slider=screen.getByRole('slider',{name:'Select an observed anchor'});fireEvent.change(slider,{target:{value:'2'}});
  await waitFor(()=>expect(fetchMock.mock.calls.some(c=>String(c[0]).includes('/api/storm-structure/HUD_ID/'))).toBe(true));
  await waitFor(()=>expect(view).toHaveAttribute('data-camera',cameraBefore));
  const speed=screen.getByRole('combobox',{name:'Playback speed'});await user.selectOptions(speed,'2');expect(speed).toHaveValue('2');await user.selectOptions(speed,'0.5');expect(speed).toHaveValue('0.5');
 });
 it('reports unavailable satellite channels and API errors without substituting imagery',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);await user.click(screen.getByRole('button',{name:'VIS'}));
  await user.click(screen.getByText('Observation details'));expect(await screen.findByText(/Channel unavailable/)).toBeInTheDocument();expect(screen.getByTestId('map')).not.toHaveTextContent('IRWIN');
 });
 it('shows service connection failure',async()=>{
  fetchMock.mockImplementation(async(input:RequestInfo|URL)=>pathFrom(input)==='/api/storms'?response({detail:'offline'},503):response({status:'ok'}));
  render(<App/>);expect(await screen.findByText(/Historical replay unavailable/)).toBeInTheDocument();
 });
 it('opens Earth Explorer with only API-provided replay storms and returns to the globe',async()=>{
  const user=userEvent.setup();render(<App/>);expect(await screen.findByText('Earth Explorer')).toBeInTheDocument();
  for(const name of ['SIDR','HUDHUD','MEGH'])expect(await screen.findByRole('button',{name:new RegExp(`Select historical ${name}`)})).toBeInTheDocument();
  expect(screen.queryByText(/FORMER TEST|COMPROMISED/i)).not.toBeInTheDocument();
  await enterFocus(user,'SIDR');expect(screen.getByLabelText('Select validation storm')).toHaveValue('SIDR_ID');
  await user.click(screen.getByRole('button',{name:'Earth explorer'}));expect(await screen.findByText('Earth Explorer')).toBeInTheDocument();
 });
 it('allows satellite opacity changes without changing the forecast payload',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);const before=screen.getByTestId('map').querySelector('span')?.textContent;
  fireEvent.change(await screen.findByRole('slider',{name:'HURSAT overlay opacity'}),{target:{value:'42'}});expect(screen.getByTestId('map')).toHaveAttribute('data-opacity','42');expect(screen.getByTestId('map').querySelector('span')?.textContent).toBe(before);
 });
 it('serializes rapid anchor changes to avoid overlapping replay inference requests',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);let active=0,maxActive=0;const fast=fetchMock.getMockImplementation()! as (input:RequestInfo|URL,init?:RequestInit)=>Promise<any>;
  const before=fetchMock.mock.calls.filter(c=>pathFrom(c[0] as RequestInfo|URL).startsWith('/api/replay/')).length;
  fetchMock.mockImplementation(async(input:RequestInfo|URL,init?:RequestInit)=>{if(pathFrom(input).startsWith('/api/replay/')){active++;maxActive=Math.max(maxActive,active);await new Promise(r=>setTimeout(r,70));active--}return fast(input,init)});
  await user.click(screen.getByRole('button',{name:'Next observed anchor'}));await user.click(screen.getByRole('button',{name:'Next observed anchor'}));
  await waitFor(()=>expect(fetchMock.mock.calls.filter(c=>pathFrom(c[0] as RequestInfo|URL).startsWith('/api/replay/')).length).toBeGreaterThan(before),{timeout:3000});
  await new Promise(r=>setTimeout(r,300));expect(maxActive).toBe(1);
 });
 it('keeps pause available while the next replay frame is loading',async()=>{
  const user=userEvent.setup();render(<App/>);await enterFocus(user);
  fireEvent.change(screen.getByRole('slider',{name:'Select an observed anchor'}),{target:{value:'0'}});
  await waitFor(()=>expect(screen.getByRole('slider',{name:'Select an observed anchor'})).toHaveValue('0'));
  const original=fetchMock.getMockImplementation()! as (input:RequestInfo|URL,init?:RequestInit)=>Promise<any>;
  let release:((value:any)=>void)|undefined;let holdNext=false;
  fetchMock.mockImplementation((input:RequestInfo|URL,init?:RequestInit)=>{
   if(holdNext&&pathFrom(input).startsWith('/api/replay/'))return new Promise(resolve=>{release=resolve});
   return original(input,init);
  });
  await user.click(screen.getByRole('button',{name:'Play timeline'}));
  holdNext=true;
  await user.click(screen.getByRole('button',{name:'Next observed anchor'}));
  await waitFor(()=>expect(release).toBeTypeOf('function'));
  const pause=screen.getByRole('button',{name:'Pause timeline'});
  expect(pause).toBeEnabled();
  await user.click(pause);
  expect(screen.getByRole('button',{name:'Play timeline'})).toBeDisabled();
  release?.(response(replay('HUDHUD',new Date().toISOString())));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Play timeline'})).toBeEnabled());
 });
});
