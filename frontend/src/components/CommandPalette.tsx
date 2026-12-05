import { useEffect, useMemo, useRef, useState } from 'react';
import { Activity, BookOpen, Database, Search, Satellite, X, Globe2 } from 'lucide-react';

export type Command='live'|'mission'|'nrt'|'historical'|'catalog'|'research'|'evidence'|'forecast-lab'|'data'|'about'|'pulse'|'compare'|'explain'|'share'|'similarity'|'advisory';
const actions:{id:Command;label:string;hint:string;icon:typeof Globe2;terms:string;contextual?:boolean}[]=[
 {id:'live',label:'Open live cyclone tracker',hint:'All active tropical cyclones worldwide',icon:Globe2,terms:'live current active now cyclone hurricane typhoon world global jtwc nhc'},
 {id:'mission',label:'Mission Control',hint:'System status overview',icon:Activity,terms:'overview status dashboard'},
 {id:'nrt',label:'Near-Real-Time monitor',hint:'Official NIO monitoring',icon:Satellite,terms:'live current nrt cyclone monitor'},
 {id:'pulse',label:'Cyclone Pulse',hint:'Open NRT and show regional summary',icon:Activity,terms:'pulse active systems'},
 {id:'historical',label:'Earth Explorer',hint:'Return to the globe',icon:Globe2,terms:'earth globe home'},
 {id:'catalog',label:'Historical Catalog',hint:'Search archived IBTrACS storms',icon:Database,terms:'search archive storm time machine'},
 {id:'research',label:'Research Replay',hint:'Open historical research workspace',icon:BookOpen,terms:'research replay'},
 {id:'evidence',label:'Model Evidence',hint:'Baselines and evaluation',icon:Activity,terms:'metrics evaluation models'},
 {id:'forecast-lab',label:'AI Forecast & Verification',hint:'Trained track and intensity models; live evidence review',icon:Activity,terms:'shadow forecast prospective verification lab'},
 {id:'data',label:'Data and Sources',hint:'Datasets and provider provenance',icon:Database,terms:'data source'},
 {id:'about',label:'Methodology',hint:'How the research system works',icon:BookOpen,terms:'about methodology'},
 {id:'compare',label:'Compare archived cyclones',hint:'Choose two or three historical storms',icon:Activity,terms:'compare storms tracks',},
 {id:'explain',label:'Explain selected cyclone',hint:'Open the evidence-bounded explanation',icon:BookOpen,terms:'explain evidence AI',contextual:true},
 {id:'share',label:'Share selected cyclone',hint:'Preview sourced cyclone information',icon:Activity,terms:'share copy link card',contextual:true},
 {id:'similarity',label:'Find similar historical observations',hint:'Only for an eligible current official fix',icon:Database,terms:'similarity analogues archive',contextual:true},
 {id:'advisory',label:'View official advisory',hint:'Open the selected system’s official source',icon:Satellite,terms:'official IMD RSMC advisory',contextual:true},
];
export default function CommandPalette({open,onClose,onAction,contextualCommands=[]}:{open:boolean;onClose:()=>void;onAction:(command:Command)=>void;contextualCommands?:Command[]}){
 const [query,setQuery]=useState(''),[active,setActive]=useState(0);const input=useRef<HTMLInputElement>(null),previousFocus=useRef<HTMLElement|null>(null),filteredRef=useRef<typeof actions>(actions),activeRef=useRef(0),onCloseRef=useRef(onClose),onActionRef=useRef(onAction);
 onCloseRef.current=onClose;onActionRef.current=onAction;
 const filtered=useMemo(()=>{const q=query.trim().toLowerCase();return actions.filter(x=>(!x.contextual||contextualCommands.includes(x.id))&&(!q||`${x.label} ${x.hint} ${x.terms}`.toLowerCase().includes(q)))},[query,contextualCommands]);
 filteredRef.current=filtered;activeRef.current=active;
 useEffect(()=>{if(!open)return;previousFocus.current=document.activeElement as HTMLElement;setQuery('');setActive(0);requestAnimationFrame(()=>input.current?.focus());const key=(e:KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();onCloseRef.current()}else if(e.key==='ArrowDown'){e.preventDefault();setActive(i=>filteredRef.current.length?(i+1)%filteredRef.current.length:0)}else if(e.key==='ArrowUp'){e.preventDefault();setActive(i=>filteredRef.current.length?(i-1+filteredRef.current.length)%filteredRef.current.length:0)}else if(e.key==='Enter'&&filteredRef.current[activeRef.current]){e.preventDefault();onActionRef.current(filteredRef.current[activeRef.current].id)}else if(e.key==='Tab'){const nodes=[...document.querySelectorAll<HTMLElement>('.command-dialog button:not([disabled]),.command-dialog input')];if(!nodes.length)return;const first=nodes[0],last=nodes[nodes.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}}};window.addEventListener('keydown',key);return()=>{window.removeEventListener('keydown',key);previousFocus.current?.focus?.()}},[open]);
 if(!open)return null;
 return <div className="command-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)onCloseRef.current()}}><section className="command-dialog" role="dialog" aria-modal="true" aria-label="Ocean-Eye command palette"><div className="command-search"><Search size={19}/><input ref={input} role="combobox" aria-expanded="true" aria-controls="command-options" aria-activedescendant={filtered[active]?`command-${filtered[active].id}`:undefined} value={query} onChange={e=>{setQuery(e.target.value);setActive(0)}} placeholder="Search Ocean-Eye…" aria-label="Search commands"/><kbd>ESC</kbd><button onClick={()=>onCloseRef.current()} aria-label="Close command palette"><X size={17}/></button></div><div className="command-results" id="command-options" role="listbox" aria-label="Available commands">{filtered.map((item,index)=>{const Icon=item.icon;return <button id={`command-${item.id}`} key={item.id} role="option" aria-selected={active===index} className={active===index?'active':''} onMouseEnter={()=>setActive(index)} onClick={()=>onActionRef.current(item.id)}><Icon size={18}/><span><b>{item.label}</b><small>{item.hint}</small></span><kbd>↵</kbd></button>})}{!filtered.length&&<p className="command-empty">No matching Ocean-Eye commands.</p>}</div><footer>Navigate ↑ ↓ <span>·</span> Select ↵ <span>·</span> Close Esc</footer></section></div>
}
