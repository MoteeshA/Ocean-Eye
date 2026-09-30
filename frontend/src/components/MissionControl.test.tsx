import { afterEach,describe,expect,it,vi } from 'vitest';
import { cleanup,fireEvent,render,screen } from '@testing-library/react';
import MissionControl from './MissionControl';

afterEach(()=>{cleanup();vi.unstubAllGlobals()});

describe('Mission Control forecast boundary',()=>{
 it('keeps operational guidance withheld and opens the shadow lab with the live gate reason',async()=>{
  vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL):Promise<any>=>{
   const url=String(input);
   if(url.endsWith('/api/shadow/status'))return {ok:true,status:200,json:async()=>({eligible_input:{eligible:false,reasons:['Official IMD/RSMC feed is STALE; latest fix is 35 hours old.'],available_fixes:0,required_fixes:4},counts:{forecasts_issued:0}}),text:async()=>''};
   if(url.endsWith('/api/nrt/systems'))return {ok:true,status:200,json:async()=>({status:'STALE',systems:[],last_known_systems:[]}),text:async()=>''};
   if(url.endsWith('/api/health'))return {ok:true,status:200,json:async()=>({status:'ok'}),text:async()=>''};
   return {ok:true,status:200,json:async()=>({providers:[]}),text:async()=>''};
  }));
  const onForecastLab=vi.fn();
  render(<MissionControl pulse={{providerState:'STALE'} as any} currentCount={0} lastKnownCount={0} onClose={()=>{}} onNrt={()=>{}} onCatalog={()=>{}} onResearch={()=>{}} onPulse={()=>{}} onForecastLab={onForecastLab}/>);
  expect(await screen.findByText('WAITING · NO ELIGIBLE OFFICIAL INPUT')).toBeInTheDocument();
  expect(screen.getByText('Official IMD/RSMC feed is STALE; latest fix is 35 hours old.')).toBeInTheDocument();
  expect(screen.getByText('TRAINED MODELS · NRT INPUT GATED')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button',{name:/OPEN AI FORECAST & VERIFICATION/i}));
  expect(onForecastLab).toHaveBeenCalledOnce();
 });
});
