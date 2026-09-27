import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { BrainCircuit, LoaderCircle, X } from 'lucide-react';
import { apiPost } from '../lib/api';

export type ExplanationContext = {
  domain: 'historical_observation'|'historical_research'|'official_current'|'official_stale'|'official_forecast_context';
  storm_name?: string|null;
  source: {label:string;url?:string|null};
  observation?: {time:string;latitude:number;longitude:number;wind_text?:string|null;pressure_hpa?:number|null;classification?:string|null;wind_averaging_period?:string|null}|null;
  previous_observation?: {time:string;latitude:number;longitude:number;wind_text?:string|null;pressure_hpa?:number|null;classification?:string|null;wind_averaging_period?:string|null}|null;
  forecast_point?: {label?:string|null;valid_time:string;latitude:number;longitude:number;classification?:string|null;wind_text?:string|null}|null;
  research_forecast?: {label:string;prediction:{valid_time:string;latitude:number;longitude:number;classification?:string|null;wind_text?:string|null};actual?:{valid_time:string;latitude:number;longitude:number;classification?:string|null;wind_text?:string|null}|null}[]|null;
  research_model?:string|null; actual_revealed?:boolean; retrieved_time?:string|null;
};
type Response={ai_generated:boolean;explanation:{summary:string;details:string[];limitations:string[]};notice:string|null};
const num=(n:number|null|undefined)=>n==null?'Not reported':String(n);
export default function ExplainCyclone({context,label='EXPLAIN THIS CYCLONE'}:{context:ExplanationContext;label?:string}){
 const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[result,setResult]=useState<Response|null>(null),[resultKey,setResultKey]=useState(''),[error,setError]=useState('');
 const evidenceKey=JSON.stringify(context);
 useEffect(()=>{if(!open)return;const controller=new AbortController(),payload=JSON.parse(evidenceKey) as ExplanationContext;setError('');setBusy(true);apiPost<Response>('/api/explain',payload,controller.signal).then(value=>{setResult(value);setResultKey(evidenceKey)}).catch(e=>{if(!controller.signal.aborted)setError((e as Error).message)}).finally(()=>{if(!controller.signal.aborted)setBusy(false)});return()=>controller.abort()},[open,evidenceKey]);
 const load=()=>{setOpen(true)};
 const resultCurrent=resultKey===evidenceKey;
 const obs=context.observation;
 return <><button className="explain-open" onClick={load}><BrainCircuit size={15}/>{label}</button>{open&&createPortal(<div className="share-backdrop explain-backdrop" role="presentation" onClick={()=>setOpen(false)}><section className="share-dialog explain-dialog" role="dialog" aria-modal="true" aria-label="Explain this cyclone" onClick={e=>e.stopPropagation()}><button className="share-close" aria-label="Close explanation" onClick={()=>setOpen(false)}><X size={17}/></button><span className="eyebrow">EVIDENCE-BOUNDED EXPLANATION</span><h2>What the available evidence says</h2><div className="explain-attribution"><b>{resultCurrent&&result?.ai_generated?'AI-GENERATED · GROUNDED IN PROVIDED EVIDENCE':'DETERMINISTIC SUMMARY'}</b><span>Source: {context.source.label}</span>{context.source.url&&<a href={context.source.url} target="_blank" rel="noopener noreferrer">Open source ↗</a>}</div>{obs&&<div className="explain-evidence"><b>{context.domain==='official_stale'?'LAST-KNOWN OBSERVATION':'OBSERVATION'}</b><span>{obs.time} · {obs.latitude.toFixed(2)}°, {obs.longitude.toFixed(2)}°</span><span>{obs.classification??'Classification not reported'} · Wind {obs.wind_text??'not reported'} · Pressure {num(obs.pressure_hpa)}{obs.pressure_hpa==null?'':' hPa'}</span></div>}{context.forecast_point&&<div className="explain-evidence"><b>OFFICIAL FORECAST · NOT CYLORAAI</b><span>Valid {context.forecast_point.valid_time} · {context.forecast_point.latitude.toFixed(2)}°, {context.forecast_point.longitude.toFixed(2)}°</span><span>{context.forecast_point.classification??'Classification not reported'} · Wind {context.forecast_point.wind_text??'not reported'}</span></div>}{!resultCurrent&&result&&<p className="explain-limit">Evidence changed; this older explanation is out of date. Regenerating for the latest selected observation…</p>}{busy&&<p className="explain-loading"><LoaderCircle size={16}/> {result?'Updating explanation…':'Preparing explanation…'}</p>}{error&&<p role="alert" className="explain-limit">{error}</p>}{result&&resultCurrent&&<><p className="explain-summary">{result.explanation.summary}</p>{result.explanation.details.map((line,i)=><p key={i}>{line}</p>)}{result.explanation.limitations.map((line,i)=><p className="explain-limit" key={i}>{line}</p>)}{result.notice&&<p className="explain-limit">{result.notice}</p>}</>}<p className="explain-fixed-label">CycloraAI explanation · source attribution and evidence are supplied by the application. This is not a warning or safety advisory.</p></section></div>,document.body)}</>;
}
