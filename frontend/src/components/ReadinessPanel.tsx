import {useEffect,useState} from 'react';
import {api} from '../lib/api';
type Item={id:string;name:string;status:string;detail:string};
export default function ReadinessPanel(){
 const [items,setItems]=useState<Item[]>([]),[error,setError]=useState('');
 useEffect(()=>{const abort=new AbortController();api<{capabilities:Item[]}>('/api/readiness',abort.signal).then(r=>{if(!abort.signal.aborted)setItems(Array.isArray(r.capabilities)?r.capabilities:[])}).catch(()=>{if(!abort.signal.aborted)setError('Capability status could not be loaded.')});return()=>abort.abort()},[]);
 return <section className="mission-section" aria-label="Model and delivery readiness"><div className="mission-section-title"><span className="eyebrow">Model & delivery readiness</span><small>Installed models and remaining requirements</small></div>{error&&<p role="status">{error}</p>}<div className="mission-provider-grid">{items.map(item=><article className="mission-provider" key={item.id}><span>{item.name}</span><b>{(t=>t.charAt(0).toUpperCase()+t.slice(1))(item.status.replaceAll('_',' ').toLowerCase())}</b><small>{item.detail}</small></article>)}</div></section>
}
