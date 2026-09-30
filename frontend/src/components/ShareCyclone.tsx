import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Copy, Download, ExternalLink, Share2, X } from 'lucide-react';
import { shareSummary, type ShareModel } from '../lib/shareModel';

const coord=(value:number,positive:string,negative:string)=>`${Math.abs(value).toFixed(2)}°${value<0?negative:positive}`;
const position=(model:ShareModel)=>model.position?`${coord(model.position.latitude,'N','S')} · ${coord(model.position.longitude,'E','W')}`:'Not available';
function drawWrapped(context:CanvasRenderingContext2D,value:string,x:number,y:number,maxWidth:number,lineHeight:number,maxLines:number){
  const words=value.split(/\s+/);let line='',row=0;
  for(const word of words){const next=line?`${line} ${word}`:word;if(context.measureText(next).width>maxWidth&&line){context.fillText(line,x,y+row*lineHeight);row++;line=word;if(row>=maxLines)return}else line=next}
  if(line&&row<maxLines)context.fillText(line,x,y+row*lineHeight);
}

function drawCard(model:ShareModel):HTMLCanvasElement{
  const canvas=document.createElement('canvas');canvas.width=1200;canvas.height=630;const context=canvas.getContext('2d');if(!context)throw new Error('Image export is unavailable in this browser.');
  context.fillStyle='#07171f';context.fillRect(0,0,1200,630);context.fillStyle=model.stale?'#efbd83':model.domain==='HISTORICAL_CATALOG'?'#80d7c5':'#9dc9f4';context.fillRect(0,0,15,630);
  context.font='bold 25px system-ui';context.fillText(model.statusLabel,62,78);context.fillStyle='#eefaf5';context.font='bold 66px system-ui';context.fillText(model.stormName.slice(0,26),62,174);
  context.fillStyle='#afcbc7';context.font='24px system-ui';context.fillText(`${model.timeLabel}: ${model.time??'Not available'}`.slice(0,76),62,229);context.fillText(position(model),62,270);
  context.strokeStyle='#36585c';context.beginPath();context.moveTo(62,306);context.lineTo(1138,306);context.stroke();
  context.fillStyle='#f3f8f4';context.font='bold 32px system-ui';context.fillText(`Wind  ${model.windText}`,62,368);context.fillText(`Pressure  ${model.pressureText}`,62,420);
  context.fillStyle='#b9d6ce';context.font='22px system-ui';drawWrapped(context,`Source: ${model.sourceLabel}`,62,480,1065,25,2);
  context.fillStyle=model.stale?'#f5c586':'#9ed5c9';context.font='bold 18px system-ui';drawWrapped(context,model.disclaimer,62,538,1065,24,2);
  context.fillStyle='#7da39e';context.font='bold 19px system-ui';context.fillText('OCEAN-EYE · SOURCED CYCLONE INFORMATION',62,590);
  return canvas;
}

export default function ShareCyclone({model}:{model:ShareModel}){
  const [open,setOpen]=useState(false),[feedback,setFeedback]=useState('');
  useEffect(()=>{if(!feedback)return;const timer=window.setTimeout(()=>setFeedback(''),3200);return()=>window.clearTimeout(timer)},[feedback]);
  useEffect(()=>{if(!open)return;const close=(event:KeyboardEvent)=>{if(event.key==='Escape')setOpen(false)};window.addEventListener('keydown',close);return()=>window.removeEventListener('keydown',close)},[open]);
  const copy=async(value:string,label:string)=>{try{await navigator.clipboard.writeText(value);setFeedback(`${label} copied`)}catch{setFeedback('Clipboard unavailable. Select and copy the link shown below.')}};
  const nativeShare=async()=>{if(!navigator.share){await copy(model.canonicalUrl,'Link');return}try{await navigator.share({title:`Ocean-Eye · ${model.stormName}`,text:shareSummary(model,false),url:model.canonicalUrl});setFeedback('Shared')}catch(error){if((error as Error).name!=='AbortError')setFeedback('Sharing unavailable. Use Copy Link instead.')}};
  const saveImage=async()=>{try{const canvas=drawCard(model);const blob=await new Promise<Blob|null>(resolve=>canvas.toBlob(resolve,'image/png'));if(!blob)throw new Error('Image encoding failed');const url=URL.createObjectURL(blob);const anchor=document.createElement('a');anchor.href=url;anchor.download=`cyclora-${model.domain.toLowerCase()}-${model.stormName.toLowerCase().replace(/[^a-z0-9]+/g,'-')}.png`;anchor.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000);setFeedback('Information card saved')}catch(error){setFeedback((error as Error).message)}};
  return <><button className="share-open" onClick={()=>setOpen(true)}><Share2 size={15}/> SHARE CYCLONE INFORMATION</button>{open&&createPortal(<div className="share-backdrop" role="presentation" onClick={()=>setOpen(false)}><section className="share-dialog" role="dialog" aria-modal="true" aria-label={`Share ${model.stormName}`} onClick={event=>event.stopPropagation()}><button className="share-close" aria-label="Close sharing preview" onClick={()=>setOpen(false)}><X size={17}/></button><div className={`share-card ${model.stale?'share-card-stale':''}`}><div className="share-status">{model.statusLabel}</div><h2>{model.stormName}</h2><p>{model.timeLabel}: {model.time??'Not available'}</p><p>{position(model)}</p><div className="share-metrics"><span>WIND <b>{model.windText}</b></span><span>PRESSURE <b>{model.pressureText}</b></span></div><p>Source: {model.sourceLabel}</p><strong className="share-disclaimer">{model.disclaimer}</strong><small>OCEAN-EYE · SOURCED CYCLONE INFORMATION</small></div><div className="share-actions"><button onClick={()=>void nativeShare()}><Share2 size={15}/> SHARE</button><button onClick={()=>void copy(model.canonicalUrl,'Link')}><Copy size={15}/> COPY LINK</button><button onClick={()=>void copy(shareSummary(model),'Summary')}><Copy size={15}/> COPY SUMMARY</button><button onClick={()=>void saveImage()}><Download size={15}/> SAVE CARD</button></div><input className="share-link" aria-label="Shareable cyclone URL" readOnly value={model.canonicalUrl} onFocus={event=>event.currentTarget.select()}/>{model.sourceUrl&&<a href={model.sourceUrl} target="_blank" rel="noopener noreferrer"><ExternalLink size={13}/> VIEW SOURCE</a>}{feedback&&<div className="share-feedback" role="status">{feedback}</div>}</section></div>,document.body)}</>;
}
