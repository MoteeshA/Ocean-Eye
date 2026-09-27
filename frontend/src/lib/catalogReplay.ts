import { useCallback, useEffect, useState } from 'react';

export type ReplayState='idle'|'playing'|'paused'|'complete';

/** Observation index is the only scientific time state; no intermediate values are created. */
export function useCatalogReplay(stormId:string|null,pointCount:number,initialIndex=0){
  const [index,setIndex]=useState(0);
  const [state,setState]=useState<ReplayState>('idle');
  const [speed,setSpeed]=useState(1);

  useEffect(()=>{setIndex(Math.max(0,Math.min(pointCount-1,initialIndex)));setState('idle')},[stormId]);
  useEffect(()=>{
    if(state!=='playing'||pointCount<2)return;
    const timer=window.setInterval(()=>setIndex(current=>{
      if(current>=pointCount-1){setState('complete');return current}
      const next=current+1;
      if(next===pointCount-1)setState('complete');
      return next;
    }),Math.max(140,720/speed));
    return()=>window.clearInterval(timer);
  },[state,speed,pointCount,stormId]);

  const play=useCallback(()=>{if(pointCount<2)return;setIndex(current=>current>=pointCount-1?0:current);setState('playing')},[pointCount]);
  const pause=useCallback(()=>setState(current=>current==='playing'?'paused':current),[]);
  const restart=useCallback(()=>{setIndex(0);setState('idle')},[]);
  const seek=useCallback((value:number)=>{setIndex(Math.max(0,Math.min(pointCount-1,value)));setState('paused')},[pointCount]);
  const step=useCallback((delta:number)=>{setIndex(current=>Math.max(0,Math.min(pointCount-1,current+delta)));setState('paused')},[pointCount]);
  return {index,state,speed,setSpeed,play,pause,restart,seek,step};
}
