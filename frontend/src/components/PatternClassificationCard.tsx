import { useEffect, useState, useRef } from 'react';
import AdtSceneResult from './AdtSceneResult';
import { Activity } from 'lucide-react';
import { api, pathPart } from '../lib/api';

type Sample={sample_id:string;storm_id:string;storm_name:string;timestamp:string;split:string};
type Morphology={status:string;class?:string;probabilities?:Record<string,number>;score_is_calibrated?:boolean;reason?:string;warning?:string;training?:Record<string,unknown>};
type Result={storm_name:string;observation_time:string;development_split:string;prediction:{status:string;class?:string;score?:number;validation?:string;reason?:string;warning?:string};morphology?:Morphology;scope:string;adt_scene?:{class?:string;status:string;label_source?:string;validation?:{balanced_accuracy:number;storm_count:number};probabilities?:Record<string,number>}};
type ModelStatus={status:string;model_available:boolean;limitation?:string;training_command?:string;labels_available?:boolean;training_eligible?:boolean;label_coverage?:Record<string,{train_scenes:number;train_storms:number}>};

/** Shared entry point for the supported archive proxy in every workflow. */
export default function PatternClassificationCard({sampleId,source,channel='IRWIN'}:{sampleId?:string|null;source?:string|null;channel?:string}){
 const requestId=useRef(0);
 const [samples,setSamples]=useState<Sample[]>([]),[selectedId,setSelectedId]=useState(''),[result,setResult]=useState<Result|null>(null),[modelStatus,setModelStatus]=useState<ModelStatus|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(false),[listing,setListing]=useState(true);
 useEffect(()=>{const controller=new AbortController();void api<{items:Sample[]}>('/api/classification/hursat?limit=250',controller.signal).then(data=>{if(controller.signal.aborted)return;setSamples(data.items??[]);setSelectedId(current=>sampleId&&data.items?.some(item=>item.sample_id===sampleId)?sampleId:current||data.items?.[0]?.sample_id||'')}).catch(()=>{if(!controller.signal.aborted)setError('Archive classifier samples could not be loaded.')}).finally(()=>{if(!controller.signal.aborted)setListing(false)});return()=>controller.abort()},[]);
 useEffect(()=>{if(sampleId&&samples.some(item=>item.sample_id===sampleId))setSelectedId(sampleId)},[sampleId,samples]);
 useEffect(()=>{const controller=new AbortController();void api<ModelStatus>('/api/classification/morphology/status',controller.signal).then(setModelStatus).catch(()=>{if(!controller.signal.aborted)setModelStatus(null)});return()=>controller.abort()},[]);
 const matchingSource=/hursat/i.test(source??'')&&channel==='IRWIN';
 async function classify(id=selectedId){if(!id)return;const sequence=++requestId.current;setLoading(true);setError('');setResult(null);try{const response=await api<Result>(`/api/classification/hursat/${pathPart(id)}`);if(sequence===requestId.current)setResult(response)}catch(reason){if(sequence!==requestId.current)return;const message=reason instanceof Error?reason.message:'';setError(message.includes('403')?'Held-out test scene: inference is withheld to protect the frozen evaluation.':message.includes('404')?'This scene is not in the supported classifier manifest.':'Classification unavailable for this archive scene.')}finally{if(sequence===requestId.current)setLoading(false)}}
 useEffect(()=>{if(matchingSource&&sampleId)void classify(sampleId)},[sampleId,matchingSource,samples]);
 useEffect(()=>()=>{requestId.current++},[]);
 const prediction=result?.prediction;
 return <section className="pattern-classification-card" aria-label="Satellite pattern classification">
  <div className="pattern-classification-head"><Activity size={14}/><b>IR pattern · Research proxy</b><span>{loading?'RUNNING':prediction?.status??(error?'WITHHELD':'READY')}</span></div>
  {matchingSource&&sampleId?<p>Current replay frame is from the supported HURSAT IR domain.</p>:<p>{source?`${source} is outside the validated classifier input domain.`:'Select a verified historical HURSAT IR frame to run the supported proxy.'} The archive model below can be run without changing this frame.</p>}
  <label className="pattern-classification-select">Verified archive sample<select aria-label="HURSAT archive sample" value={selectedId} disabled={listing||!samples.length} onChange={event=>{requestId.current++;setLoading(false);setSelectedId(event.target.value);setResult(null);setError('')}}><option value="">{listing?'Loading samples…':'No supported samples'}</option>{samples.map(sample=><option key={sample.sample_id} value={sample.sample_id}>{sample.storm_name} · {sample.timestamp} · {sample.split}</option>)}</select></label>
  <button type="button" className="pattern-classification-run" disabled={!selectedId||loading} onClick={()=>void classify()}>{loading?'CLASSIFYING…':'Run IR pattern model'}</button>
  {prediction?.class?<div className="pattern-classification-result"><strong>{prediction.class.replaceAll('_',' ')}</strong><span>Uncalibrated proxy score · {((prediction.score??0)*100).toFixed(1)}%</span><small>{result?.storm_name} · {result?.observation_time} · {prediction.validation}</small></div>:error&&<p role="status">{error}</p>}
  <AdtSceneResult scene={result?.adt_scene}/>
  <div className="pattern-morphology-status"><b>Seven-class morphology model · {modelStatus?.status??'Status unavailable'}</b><small>{modelStatus?.model_available&&result?.morphology?.class?`Consensus-trained research classification: ${result.morphology.class.replaceAll('_',' ')} · probabilities uncalibrated.`:modelStatus?.labels_available?'Independent labels are loaded but do not yet meet seven-class storm-coverage requirements.':modelStatus?.limitation??'No independent seven-class labels are loaded. The ARCHER eye proxy is not used as morphology truth.'}</small>{modelStatus?.label_coverage&&<div className="pattern-morphology-probabilities">{Object.entries(modelStatus.label_coverage).map(([name,count])=><span key={name}>{name.replaceAll('_',' ')} <b>{count.train_scenes} · {count.train_storms} storms</b></span>)}</div>}{modelStatus?.model_available&&result?.morphology?.probabilities&&<div className="pattern-morphology-probabilities">{Object.entries(result.morphology.probabilities).map(([name,value])=><span key={name}>{name.replaceAll('_',' ')} <b>{(value*100).toFixed(0)}%</b></span>)}</div>}</div>
  <small className="pattern-classification-limit">The existing output is an ARCHER-derived eye-signal proxy. Full morphology requires independently annotated scenes. Inference is restricted to HURSAT IRWIN; INSAT/NRT transfer is not validated.</small>
 </section>;
}
