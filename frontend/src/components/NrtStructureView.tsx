import { Canvas, useThree } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import { useEffect, useMemo, useState } from 'react';
import * as THREE from 'three';
import CycloneReferenceCGI from './CycloneReferenceCGI';
import type { DecodedGrid } from '../lib/raster';
import { decodeStructure, formatUtc } from '../lib/raster';
import type { NrtStructure } from '../lib/api';
import './NrtStructure.css';

type Center={latitude:number;longitude:number};
type View='TOP'|'OBLIQUE'|'LOW';
type Hover={x:number;y:number;lat:number;lon:number;bt:number;index:number;time:string};
type Flow={lat:number[];lon:number[];u:DecodedGrid;v:DecodedGrid}|null;
const IR_COLORS=['#ffffff','#2d0101','#c80000','#ff2e00','#fbc100','#e3dd00','#7eff00','#21ff00','#007b3c','#00287a','#3cbed7','#e8ecf0','#a2a9b0','#5b626b','#2a3038'].map(c=>new THREE.Color(c));
const clamp=(x:number,a=0,b=1)=>Math.max(a,Math.min(b,x));
const smooth=(a:number,b:number,x:number)=>{const t=clamp((x-a)/(b-a));return t*t*(3-2*t)};
function colorForTemperature(bt:number,min:number,max:number){const t=max>min?clamp((bt-min)/(max-min)):0.5,p=t*(IR_COLORS.length-1),lo=Math.floor(p),hi=Math.min(IR_COLORS.length-1,lo+1);return IR_COLORS[lo].clone().lerp(IR_COLORS[hi],p-lo)}
function makeAlphaMaterial(opacity:number){
 // Basic shading keeps source BT visible across low-relief warm-cloud fields.
 const material=new THREE.MeshBasicMaterial({vertexColors:true,side:THREE.DoubleSide,transparent:true,opacity,depthWrite:false});
 material.onBeforeCompile=shader=>{shader.vertexShader=`attribute float aCloudAlpha; varying float vCloudAlpha;\n${shader.vertexShader}`.replace('#include <begin_vertex>','#include <begin_vertex>\nvCloudAlpha=aCloudAlpha;');shader.fragmentShader=`varying float vCloudAlpha;\n${shader.fragmentShader}`.replace('#include <color_fragment>','#include <color_fragment>\ndiffuseColor.a *= vCloudAlpha;')};
 material.customProgramCacheKey=()=>`nrt-insat-cloud-alpha-${opacity}`;return material;
}

function CloudLayer({scene,center,layer,style,onHover}:{scene:NrtStructure;center:Center;layer:number;style:'SCIENTIFIC'|'IMMERSIVE';onHover:(hover:Hover|null)=>void}){
 const built=useMemo(()=>{
  const field=decodeStructure(scene.structure_index),bt=decodeStructure(scene.raw_brightness_temperature),lat=decodeStructure(scene.coordinates.lat),lon=decodeStructure(scene.coordinates.lon),{width,height}=field;
  const valid=new Uint8Array(field.valid.length),edgeDistance=new Uint8Array(field.valid.length);edgeDistance.fill(24);
  for(let y=0;y<height;y++)for(let x=0;x<width;x++){const i=y*width+x;valid[i]=field.valid[i]&&bt.valid[i]&&lat.valid[i]&&lon.valid[i]?1:0;if(!valid[i]){edgeDistance[i]=0;continue}edgeDistance[i]=Math.min(x+1,y+1,width-x,height-y,24);if(x)edgeDistance[i]=Math.min(edgeDistance[i],edgeDistance[i-1]+1);if(y)edgeDistance[i]=Math.min(edgeDistance[i],edgeDistance[i-width]+1)}
  for(let y=height-1;y>=0;y--)for(let x=width-1;x>=0;x--){const i=y*width+x;if(!valid[i])continue;if(x+1<width)edgeDistance[i]=Math.min(edgeDistance[i],edgeDistance[i+1]+1);if(y+1<height)edgeDistance[i]=Math.min(edgeDistance[i],edgeDistance[i+width]+1)}
  // Light display-only smoothing for interpolation. Source values and masks stay intact for inspection.
  const smoothed=new Float32Array(field.values.length);for(let y=0;y<height;y++)for(let x=0;x<width;x++){const i=y*width+x;if(!valid[i])continue;let sum=0,n=0;for(let dy=-2;dy<=2;dy++)for(let dx=-2;dx<=2;dx++){const xx=x+dx,yy=y+dy;if(xx<0||xx>=width||yy<0||yy>=height)continue;const j=yy*width+xx;if(!valid[j])continue;const weight=Math.exp(-(dx*dx+dy*dy)/4);sum+=field.values[j]*weight;n+=weight}smoothed[i]=sum/n;}
  const radiusKm=920,cos=Math.cos(center.latitude*Math.PI/180),positions:number[]=[],colors:number[]=[],alphas:number[]=[],uvs:number[]=[],ids:number[]=[],color=new THREE.Color(),layerThreshold=[0,.08,.3,.62][layer],lift=[.015,.04,.065,.09][layer],heightScale=[.55,.78,1.05,1.3][layer],baseAlpha=[.98,.48,.38,.3][layer];
  for(let y=0;y<height;y++)for(let x=0;x<width;x++){const i=y*width+x,validCell=Boolean(valid[i]),dx=(lon.values[i]-center.longitude)*111.2*cos,dz=(lat.values[i]-center.latitude)*111.2,r=Math.hypot(dx,dz)/radiusKm,index=validCell?clamp(smoothed[i]):0,radial=(1-smooth(.78,1,r)),boundary=smooth(0,18,edgeDistance[i]),confidence=validCell&&r<1?radial*boundary:0;const layerAlpha=layer===0?.48+.52*smooth(0,.3,index):smooth(layerThreshold,Math.min(.98,layerThreshold+.18),index);positions.push((dx/radiusKm)*6,lift+index*heightScale,(dz/radiusKm)*6);color.copy(colorForTemperature(bt.values[i],188,305));colors.push(color.r,color.g,color.b);alphas.push(confidence*layerAlpha*baseAlpha);uvs.push(x/Math.max(1,width-1),1-y/Math.max(1,height-1))}
  for(let y=0;y<height-1;y++)for(let x=0;x<width-1;x++){const a=y*width+x,b=a+1,c=a+width,d=c+1;if(alphas[a]>.005&&alphas[b]>.005&&alphas[c]>.005)ids.push(a,c,b);if(alphas[b]>.005&&alphas[c]>.005&&alphas[d]>.005)ids.push(b,c,d)}
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));geometry.setAttribute('aCloudAlpha',new THREE.Float32BufferAttribute(alphas,1));geometry.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));geometry.setIndex(ids);geometry.computeVertexNormals();return {geometry,field,bt,lat,lon,width,height};
 },[scene,center.latitude,center.longitude,layer]);
 const material=useMemo(()=>makeAlphaMaterial(style==='IMMERSIVE'?.98:.96),[style,layer]);useEffect(()=>()=>{built.geometry.dispose();material.dispose()},[built,material]);
 const inspect=(event:any)=>{event.stopPropagation();const uv=event.uv;if(!uv)return;const x=clamp(Math.round(uv.x*(built.width-1)),0,built.width-1),y=clamp(Math.round((1-uv.y)*(built.height-1)),0,built.height-1),i=y*built.width+x;if(!built.field.valid[i]||!built.bt.valid[i]||!built.lat.valid[i]||!built.lon.valid[i]){onHover(null);return}onHover({x:event.nativeEvent.clientX,y:event.nativeEvent.clientY,lat:built.lat.values[i],lon:built.lon.values[i],bt:built.bt.values[i],index:built.field.values[i],time:scene.source_time})};
 return <mesh geometry={built.geometry} material={material} onPointerMove={inspect} onPointerOut={()=>onHover(null)} renderOrder={layer}/>;
}

function WindGuidance({flow,center}:{flow:Flow;center:Center}){
 const geometry=useMemo(()=>{if(!flow)return null;const u=flow.u,v=flow.v,stepY=Math.max(1,Math.ceil(u.height/17)),stepX=Math.max(1,Math.ceil(u.width/24)),positions:number[]=[],radius=920,cos=Math.cos(center.latitude*Math.PI/180);for(let y=0;y<u.height;y+=stepY)for(let x=0;x<u.width;x+=stepX){const i=y*u.width+x;if(!u.valid[i]||!v.valid[i]||flow.lat[y]===undefined||flow.lon[x]===undefined)continue;const east=u.values[i],north=v.values[i],speed=Math.hypot(east,north);if(speed<1)continue;const dx=(flow.lon[x]-center.longitude)*111.2*cos,dz=(flow.lat[y]-center.latitude)*111.2;if(Math.hypot(dx,dz)>radius*.95)continue;const length=.12+Math.min(speed,45)/45*.42,ex=east/speed,ez=north/speed,x0=(dx/radius)*6,z0=(dz/radius)*6,x1=x0+ex*length,z1=z0+ez*length,head=.075,half=.045,px=-ez*half,pz=ex*half,bx=x1-ex*head,bz=z1-ez*head;positions.push(x0,.035,z0,x1,.035,z1,x1,.035,z1,bx+px,.035,bz+pz,x1,.035,z1,bx-px,.035,bz-pz)}const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));return g},[flow,center.latitude,center.longitude]);useEffect(()=>()=>geometry?.dispose(),[geometry]);if(!geometry)return null;return <lineSegments geometry={geometry}><lineBasicMaterial color="#ffd18c" transparent opacity={.9}/></lineSegments>;
}

function ReferenceOcean(){return <group>{[2,4].map(radius=><mesh key={radius} rotation={[-Math.PI/2,0,0]} position={[0,-.112,0]}><ringGeometry args={[radius-.008,radius+.008,128]}/><meshBasicMaterial color="#6d7681" transparent opacity={.12} side={THREE.DoubleSide}/></mesh>)}</group>}
function CameraRig({view,autoOrbit,resetKey}:{view:View;autoOrbit:boolean;resetKey:number}){const {camera}=useThree();useEffect(()=>{const pose:Record<View,[number,number,number]>={TOP:[0,16,.01],OBLIQUE:[8,10,13],LOW:[0,4.6,15]};camera.position.set(...pose[view]);camera.up.set(0,1,0);camera.lookAt(0,0,0);camera.updateProjectionMatrix()},[camera,view,resetKey]);return <OrbitControls makeDefault enableDamping dampingFactor={.08} enablePan enableZoom minDistance={7} maxDistance={22} maxPolarAngle={Math.PI/2.015} autoRotate={autoOrbit} autoRotateSpeed={.13}/>}
function CenterMarker(){return <group position={[0,.035,0]}><mesh rotation={[-Math.PI/2,0,0]}><ringGeometry args={[.14,.18,48]}/><meshBasicMaterial color="#eceef1" transparent opacity={.9} side={THREE.DoubleSide}/></mesh><mesh><sphereGeometry args={[.055,16,12]}/><meshBasicMaterial color="#ffffff"/></mesh></group>}
function Scene({scene,center,style,view,autoOrbit,resetKey,showFlow,flow,onHover}:{scene:NrtStructure;center:Center;style:'SCIENTIFIC'|'IMMERSIVE';view:View;autoOrbit:boolean;resetKey:number;showFlow:boolean;flow:Flow;onHover:(hover:Hover|null)=>void}){return <><color attach="background" args={[style==='IMMERSIVE'?'#07090c':'#0b0d10']}/><fog attach="fog" args={[style==='IMMERSIVE'?'#07090c':'#0b0d10',18,38]}/><hemisphereLight intensity={style==='IMMERSIVE'?.72:.88} color="#f2f5f8" groundColor="#12161b"/><ambientLight intensity={.46}/><directionalLight position={[-5,10,7]} intensity={style==='IMMERSIVE'?1.65:1.05} color="#ffffff"/><pointLight position={[4,4,-5]} intensity={.5} color="#8ab4ff"/><ReferenceOcean/>{[0,1,2,3].map(layer=><CloudLayer key={layer} scene={scene} center={center} layer={layer} style={style} onHover={onHover}/>)}<CenterMarker/>{showFlow&&<WindGuidance flow={flow} center={center}/>}<CameraRig view={view} autoOrbit={autoOrbit} resetKey={resetKey}/></>}

export default function NrtStructureView({scene,center,name,frames=[],frameIndex,onFrameChange,onClose,flow,showFlow,onToggleFlow}:{scene:NrtStructure;center:Center;name?:string;frames?:NrtStructure[];frameIndex:number;onFrameChange:(index:number)=>void;onClose:()=>void;flow:Flow;showFlow:boolean;onToggleFlow:(enabled:boolean)=>void}){
 const [style,setStyle]=useState<'SCIENTIFIC'|'IMMERSIVE'>('IMMERSIVE'),[view,setView]=useState<View>('OBLIQUE'),[autoOrbit,setAutoOrbit]=useState(false),[resetKey,setResetKey]=useState(0),[showDetails,setShowDetails]=useState(false),[hover,setHover]=useState<Hover|null>(null),[playing,setPlaying]=useState(false),[showCgiReference,setShowCgiReference]=useState(false);
 const sequenceCount=frames.length,canPlay=sequenceCount>1;useEffect(()=>{if(!playing||!canPlay)return;const timer=window.setInterval(()=>{if(frameIndex>=sequenceCount-1){setPlaying(false);return}onFrameChange(frameIndex+1)},1250);return()=>clearInterval(timer)},[playing,canPlay,frameIndex,sequenceCount,onFrameChange]);
 const previous=()=>{setPlaying(false);onFrameChange(Math.max(0,frameIndex-1))},next=()=>{setPlaying(false);onFrameChange(Math.min(sequenceCount-1,frameIndex+1))};
 const himawari=scene.provider.includes('Himawari'),source=himawari?'Himawari-9 · Band 13 infrared':'INSAT-3DS · TIR1 infrared',title=name?`${name.charAt(0)}${name.slice(1).toLowerCase()}`:'Cyclone';
 const when=(t:string)=>formatUtc(t,{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'});
 if(showCgiReference)return <CycloneReferenceCGI onClose={()=>setShowCgiReference(false)}/>;
 return <div className="nrt-structure-view s3d" aria-label="Satellite infrared 3D structure">
  <Canvas camera={{position:[8,10,13],fov:39,near:.1,far:60}} dpr={[1,1.5]} gl={{antialias:true,alpha:false,powerPreference:'high-performance'}}><Scene scene={scene} center={center} style={style} view={view} autoOrbit={autoOrbit} resetKey={resetKey} showFlow={showFlow} flow={flow} onHover={setHover}/></Canvas>
  <header className="s3d-title"><button className="s3d-back" onClick={onClose}>← Back to map</button><h2>{title} · 3D infrared structure</h2><p>{source} · {when(scene.source_time)}</p><small>Height shows how cold the cloud tops are. Colder tops are drawn taller; this is not a measured cloud height.</small></header>
  <div className="s3d-tools">
   <div className="s3d-seg" role="group" aria-label="Camera">{(['TOP','OBLIQUE','LOW'] as View[]).map(preset=><button key={preset} aria-pressed={view===preset&&!autoOrbit} onClick={()=>{setAutoOrbit(false);setView(preset)}}>{preset==='TOP'?'Top':preset==='OBLIQUE'?'Oblique':'Low'}</button>)}<button aria-pressed={autoOrbit} onClick={()=>{setView('OBLIQUE');setAutoOrbit(v=>!v)}}>Orbit</button></div>
   <div className="s3d-seg" role="group" aria-label="Style"><button aria-pressed={style==='IMMERSIVE'} onClick={()=>setStyle('IMMERSIVE')}>Immersive</button><button aria-pressed={style==='SCIENTIFIC'} onClick={()=>setStyle('SCIENTIFIC')}>Scientific</button></div>
   <button className="s3d-btn" aria-pressed={showFlow} disabled={!flow} onClick={()=>onToggleFlow(!showFlow)}>Low-level wind</button>
   <button className="s3d-btn" aria-pressed={showDetails} onClick={()=>setShowDetails(v=>!v)}>Source</button>
   <button className="s3d-btn" onClick={()=>setResetKey(v=>v+1)}>Reset view</button>
   <button className="s3d-btn" onClick={()=>setShowCgiReference(true)}>Cyclone anatomy</button>
  </div>
  <div className="s3d-legend" aria-label="Cloud-top temperature"><b>Cloud-top temperature</b><i/><span><em>-80°C</em><em>-60°C</em><em>-40°C</em><em>-20°C</em><em>+20°C</em></span></div>
  {showDetails&&<aside className="s3d-details"><b>{scene.provider}</b><span>{scene.product}</span><span>Observed {when(scene.source_time)}</span><span>{scene.valid_pixels.toLocaleString()} pixels</span><small>{himawari?'Temperatures are decoded from NASA GIBS\'s colour-enhanced image (about ±5 K). Not a calibrated retrieval.':'Calibrated INSAT-3DS TIR1 brightness temperature from MOSDAC.'}</small></aside>}
  {hover&&<aside className="s3d-hover" style={{left:Math.min(window.innerWidth-220,Math.max(8,hover.x+14)),top:Math.min(window.innerHeight-120,Math.max(8,hover.y+14))}}><b>{(hover.bt-273.15).toFixed(0)}°C <small>{hover.bt.toFixed(0)} K</small></b><span>{Math.abs(hover.lat).toFixed(2)}°{hover.lat>=0?'N':'S'} · {Math.abs(hover.lon).toFixed(2)}°{hover.lon>=0?'E':'W'}</span><small>{hover.bt<203?'Very deep convection':hover.bt<223?'Deep convection':hover.bt<243?'Cloud':'Low cloud or clear sky'}</small></aside>}
  <footer className="s3d-timeline">
   <div className="s3d-play"><button aria-label="Previous frame" disabled={!canPlay||frameIndex<=0} onClick={previous}>‹</button><button className="primary" disabled={!canPlay} onClick={()=>{if(playing){setPlaying(false);return}if(frameIndex>=sequenceCount-1)onFrameChange(0);setPlaying(true)}}>{playing?'Pause':'Play'}</button><button aria-label="Next frame" disabled={!canPlay||frameIndex>=sequenceCount-1} onClick={next}>›</button></div>
   <div className="s3d-track"><input aria-label="Satellite frame" type="range" min="0" max={Math.max(0,sequenceCount-1)} value={Math.max(0,frameIndex)} disabled={!canPlay} onChange={e=>{setPlaying(false);onFrameChange(Number(e.target.value))}}/><div>{frames.map((f,i)=><span key={f.source_time} className={i===frameIndex?'on':''}>{f.source_time.slice(11,16)}</span>)}</div></div>
   <small>{sequenceCount>1?`${sequenceCount} real frames · ${himawari?'1 hour apart':'verified observations'} · no invented frames in between`:'One frame available'}</small>
  </footer>
 </div>;
}
