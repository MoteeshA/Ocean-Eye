import { afterEach,describe,expect,it,vi } from 'vitest';
import { cleanup,render,screen } from '@testing-library/react';
import ExperimentalForecastLab from './ExperimentalForecastLab';

afterEach(()=>{cleanup();vi.unstubAllGlobals()});

describe('Experimental Forecast Lab',()=>{
 it('shows the real blocked input reason and zero stored records without fabricating a case',async()=>{
  vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL):Promise<any>=>{
   const url=String(input);
   if(url.endsWith('/api/shadow/status'))return {ok:true,status:200,json:async()=>({title:'Experimental Forecast Lab',operational_guidance:'IMD/RSMC official guidance',cyclora_operational_status:'WITHHELD',label:'Experimental / RESEARCH — NOT OPERATIONAL GUIDANCE',models:[],eligible_input:{eligible:false,reasons:['Waiting for sufficient official observation history: 2/4 validated fixes.'],available_fixes:2,required_fixes:4},counts:{forecasts_issued:0,horizons_pending:0,horizons_verified:0,horizons_unverified:0},small_sample_warning:'Too few prospective cases for a reliable performance conclusion.'}),text:async()=>''};
   if(url.endsWith('/api/shadow/forecasts'))return {ok:true,status:200,json:async()=>({forecasts:[]}),text:async()=>''};
   return {ok:true,status:200,json:async()=>({versions:[],by_horizon:[],warning:'Too few prospective cases for a reliable performance conclusion.'}),text:async()=>''};
  }));
  render(<ExperimentalForecastLab/>);
  expect(await screen.findByText('AI Forecast & Verification')).toBeInTheDocument();
  expect(screen.getByText('Waiting for sufficient official observation history: 2/4 validated fixes.')).toBeInTheDocument();
  expect(screen.getByText('2/4 required official fixes · waiting')).toBeInTheDocument();
  expect(screen.getByText(/No eligible official observation sequence has been available/)).toBeInTheDocument();
  expect(screen.getByText('Research model outputs · live skill verification in progress')).toBeInTheDocument();
 });
});
