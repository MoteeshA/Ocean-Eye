import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ExplainCyclone, { type ExplanationContext } from './ExplainCyclone';

const context:ExplanationContext={domain:'historical_research',storm_name:'MEGH',source:{label:'CycloraAI research'},observation:{time:'2015-11-08T06:00:00Z',latitude:12.7,longitude:54.9,wind_text:'95 kt',pressure_hpa:964},research_model:'track model',research_forecast:[{label:'+6h',prediction:{valid_time:'2015-11-08T12:00:00Z',latitude:12.66,longitude:53.73,wind_text:'99 kt'}}]};
const json=(body:unknown)=>Promise.resolve(new Response(JSON.stringify(body),{status:200,headers:{'Content-Type':'application/json'}}));

afterEach(()=>{cleanup();vi.unstubAllGlobals()});

describe('forecast chat',()=>{
 it('asks the local assistant with the selected evidence and shows provider identity',async()=>{
  const fetchMock=vi.fn((input:RequestInfo|URL,init?:RequestInit)=>{
   const url=String(input);
   if(url.endsWith('/api/explain/status'))return json({status:'NOT_CONFIGURED',configured:false,last_attempt:null});
   if(url.endsWith('/api/explain'))return json({ai_generated:false,explanation:{summary:'Historical research summary.',details:[],limitations:['Not official guidance.']},notice:'AI-enhanced explanation is not configured.'});
   if(url.endsWith('/api/chat')){
    const request=JSON.parse(String(init?.body));
    expect(request.context.research_forecast[0].prediction.longitude).toBe(53.73);
    expect(request.question).toBe('Where does the path go?');
    return json({answer:'The supplied research path moves west at the displayed lead.',provider:'ollama',model:'qwen2.5:1.5b',grounded:true,notice:null});
   }
   return Promise.resolve(new Response('',{status:404}));
  });
  vi.stubGlobal('fetch',fetchMock);
  render(<ExplainCyclone context={context}/>);
  fireEvent.click(screen.getByRole('button',{name:'EXPLAIN THIS CYCLONE'}));
  await waitFor(()=>expect(screen.getByText('Historical research summary.')).toBeTruthy());
  fireEvent.change(screen.getByRole('textbox',{name:'Ask about this cyclone forecast'}),{target:{value:'Where does the path go?'}});
  fireEvent.click(screen.getByRole('button',{name:'Send forecast question'}));
  await waitFor(()=>expect(screen.getByText('The supplied research path moves west at the displayed lead.')).toBeTruthy());
  expect(screen.getByText(/LOCAL AI · qwen2.5:1.5b/i)).toBeTruthy();
 });
});
