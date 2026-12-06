import { Canvas, type ThreeEvent, useFrame, useThree } from '@react-three/fiber';
import { Html, OrbitControls } from '@react-three/drei';
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib';
import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import type { Structure } from '../lib/api';
import { decodeStructure } from '../lib/raster';

type Emphasis='subtle'|'standard'|'enhanced';
type RenderStyle='scientific'|'immersive';
export type CameraView='top'|'perspective'|'low';
type Center={latitude:number;longitude:number};
type Hover={x:number;y:number;lat:number;lon:number;bt:number;index:number};
const IR_PALETTE=['#effcff','#b9edf6','#74c8df','#478ca6','#355c70','#263f4d','#152832'].map(c=>new THREE.Color(c));
const HEIGHT:Record<Emphasis,number>={subtle:.14,standard:.29,enhanced:.48};

export function smoothRelativeField(values:Float32Array,valid:Uint8Array,width:number,height:number,sigma=2){
  const radius=Math.ceil(sigma*3),kernel:number[]=[];let kernelSum=0;
  for(let i=-radius;i<=radius;i++){const weight=Math.exp(-(i*i)/(2*sigma*sigma));kernel.push(weight);kernelSum+=weight;}
  for(let i=0;i<kernel.length;i++)kernel[i]/=kernelSum;
  const horizontal=new Float32Array(values.length),result=new Float32Array(values.length);
  const pass=(source:Float32Array,target:Float32Array,horizontalPass:boolean)=>{
    for(let y=0;y<height;y++)for(let x=0;x<width;x++){const i=y*width+x;if(!valid[i])continue;let sum=0,weightSum=0;
      for(let o=-radius;o<=radius;o++){const xx=horizontalPass?x+o:x,yy=horizontalPass?y:y+o;if(xx<0||xx>=width||yy<0||yy>=height)continue;const j=yy*width+xx;if(!valid[j])continue;const weight=kernel[o+radius];sum+=source[j]*weight;weightSum+=weight;}
      if(weightSum)target[i]=sum/weightSum;
    }
  };
  pass(values,horizontal,true);pass(horizontal,result,false);return result;
}

function boundaryDistance(valid:Uint8Array,width:number,height:number,limit:number){
  const distance=new Uint8Array(valid.length);distance.fill(limit);
  for(let y=0;y<height;y++)for(let x=0;x<width;x++){const i=y*width+x;if(!valid[i]){distance[i]=0;continue;}distance[i]=Math.min(x+1,y+1,width-x,height-y,limit);if(x)distance[i]=Math.min(distance[i],distance[i-1]+1);if(y)distance[i]=Math.min(distance[i],distance[i-width]+1);}
  for(let y=height-1;y>=0;y--)for(let x=width-1;x>=0;x--){const i=y*width+x;if(!valid[i])continue;if(x+1<width)distance[i]=Math.min(distance[i],distance[i+1]+1);if(y+1<height)distance[i]=Math.min(distance[i],distance[i+width]+1);}
  return distance;
}
function smoothstep(a:number,b:number,x:number){const t=THREE.MathUtils.clamp((x-a)/(b-a),0,1);return t*t*(3-2*t);}
function makeAlphaMaterial(style:RenderStyle,layer:number){
  const material=new THREE.MeshStandardMaterial({vertexColors:true,roughness:.92,metalness:0,side:THREE.DoubleSide,transparent:true,opacity:style==='scientific'?.96:(layer===0?.9:.13),depthWrite:false});
  const displayTime={value:0},displayMotion={value:0},frameOpacity={value:1};
  material.userData.displayTime=displayTime;material.userData.displayMotion=displayMotion;material.userData.frameOpacity=frameOpacity;
  material.onBeforeCompile=shader=>{
    shader.vertexShader=`attribute float aFieldAlpha; varying float vFieldAlpha;\n${shader.vertexShader}`.replace('#include <begin_vertex>','#include <begin_vertex>\nvFieldAlpha=aFieldAlpha;');
    shader.uniforms.uDisplayTime=displayTime;shader.uniforms.uDisplayMotion=displayMotion;shader.uniforms.uFrameOpacity=frameOpacity;
    shader.fragmentShader=`uniform float uDisplayTime; uniform float uDisplayMotion; uniform float uFrameOpacity; varying float vFieldAlpha; varying vec2 vFieldUv;\n${shader.fragmentShader}`.replace('#include <color_fragment>','#include <color_fragment>\ndiffuseColor.rgb *= 1.0 + uDisplayMotion * 0.018 * sin(uDisplayTime + vFieldUv.x * 5.0 + vFieldUv.y * 4.0);\ndiffuseColor.a *= vFieldAlpha * uFrameOpacity;');
    shader.vertexShader=shader.vertexShader.replace('varying float vFieldAlpha;','varying float vFieldAlpha; varying vec2 vFieldUv;').replace('vFieldAlpha=aFieldAlpha;','vFieldAlpha=aFieldAlpha; vFieldUv=uv;');
    shader.fragmentShader=shader.fragmentShader.replace('varying vec2 vFieldUv;','varying vec2 vFieldUv;');
  };
  material.customProgramCacheKey=()=>`sih-ir-structure-alpha-v1-${layer}`;
  return material;
}

export function cameraPresetPose(view:CameraView){
  const radius=view==='low'?18:view==='top'?18:17;
  const azimuth=view==='perspective'?THREE.MathUtils.degToRad(32):view==='low'?THREE.MathUtils.degToRad(32):0;
  const elevation=view==='top'?Math.PI/2-.002:view==='low'?THREE.MathUtils.degToRad(27):THREE.MathUtils.degToRad(53);
  const position=view==='top'?[0,radius,.01] as const:[radius*Math.cos(elevation)*Math.sin(azimuth),radius*Math.sin(elevation),radius*Math.cos(elevation)*Math.cos(azimuth)] as const;
  const up=view==='top'?[0,0,1] as const:[0,1,0] as const;
  return {position,up,azimuth,elevation};
}

function ReferencePlane(){
  const geometry=useMemo(()=>{const points:THREE.Vector3[]=[];const half=16,steps=16;
    for(let i=1;i<steps;i++){const p=-half+2*half*i/steps;points.push(new THREE.Vector3(p,-.035,-half),new THREE.Vector3(p,-.035,half));points.push(new THREE.Vector3(-half,-.035,p),new THREE.Vector3(half,-.035,p));}
    const g=new THREE.BufferGeometry().setFromPoints(points);return g;},[]);
  useEffect(()=>()=>geometry.dispose(),[geometry]);
  return <group><mesh rotation={[-Math.PI/2,0,0]} position={[0,-.06,0]}><planeGeometry args={[40,40]}/><meshBasicMaterial color="#06121a"/></mesh><lineSegments geometry={geometry}><lineBasicMaterial color="#41616a" transparent opacity={.27}/></lineSegments><arrowHelper args={[new THREE.Vector3(0,0,1),new THREE.Vector3(-5.7,-.02,-5.65),.8,'#83aaa3',.2,.13]}/></group>;
}

function StormSurface({structure,emphasis,style,center,motionEnabled,centerMarker,onHover}:{structure:Structure;emphasis:Emphasis;style:RenderStyle;center:Center;motionEnabled:boolean;centerMarker:boolean;onHover:(h:Hover|null)=>void}){
  const built=useMemo(()=>{
    const index=decodeStructure(structure.structure_index),raw=decodeStructure(structure.raw_brightness_temperature),{width,height}=index;
    const smoothed=smoothRelativeField(index.values,index.valid,width,height,2),edge=boundaryDistance(index.valid,width,height,22);
    const lats=structure.coordinates.lat,lons=structure.coordinates.lon,latMin=Math.min(...lats),latMax=Math.max(...lats),lonMin=Math.min(...lons),lonMax=Math.max(...lons),latMid=(latMin+latMax)/2,lonMid=(lonMin+lonMax)/2,cosLat=Math.cos(latMid*Math.PI/180);
    let min=Infinity,max=-Infinity,sum=0,count=0;
    for(let i=0;i<raw.values.length;i++)if(raw.valid[i]&&Number.isFinite(raw.values[i])){min=Math.min(min,raw.values[i]);max=Math.max(max,raw.values[i]);sum+=raw.values[i];count++;}
    const centerRow=Math.max(0,Math.min(height-1,Math.round((center.latitude-latMin)/(latMax-latMin)*(height-1))));
    const centerCol=Math.max(0,Math.min(width-1,Math.round((center.longitude-lonMin)/(lonMax-lonMin)*(width-1))));
    const positions:number[]=[],colors:number[]=[],alphas:number[]=[],uvs:number[]=[],indices:number[]=[],color=new THREE.Color(),amp=HEIGHT[emphasis],boundaryWidth=36;
    const centerIndex=centerRow*width+centerCol;
    let centerXYZ:[number,number,number]=[0,0,0];
    for(let y=0;y<height;y++)for(let x=0;x<width;x++){
      const i=y*width+x,valid=Boolean(index.valid[i]&&raw.valid[i]),lat=lats[y],lon=lons[x],bt=raw.values[i],field=valid?THREE.MathUtils.clamp(smoothed[i],0,1):0;
      const edgeFade=valid?smoothstep(0,boundaryWidth,edge[i]):0;
      const radius=Math.hypot((x-(width-1)/2)/Math.max(1,width/2),(y-(height-1)/2)/Math.max(1,height/2));
      const radialFade=1-smoothstep(.72,1.34,radius),displayFade=edgeFade*radialFade;
      const relief=field*amp*displayFade;
      const worldX=(lon-lonMid)*cosLat/Math.max((lonMax-lonMin)*cosLat,.001)*12,worldZ=(lat-latMid)/Math.max(latMax-latMin,.001)*12;
      positions.push(worldX,relief,worldZ);
      if(i===centerIndex)centerXYZ=[worldX,relief+.035,worldZ];
      const t=count&&max>min?THREE.MathUtils.clamp((bt-min)/(max-min),0,1):.5;
      const p=(1-t)*(IR_PALETTE.length-1),lo=Math.floor(p),hi=Math.min(IR_PALETTE.length-1,lo+1);color.copy(IR_PALETTE[lo]).lerp(IR_PALETTE[hi],p-lo);colors.push(color.r,color.g,color.b);
      alphas.push(valid?displayFade*(style==='scientific'?1:(.38+.62*Math.sqrt(field))):0);uvs.push(x/(width-1),1-y/(height-1));
    }
    for(let y=0;y<height-1;y++)for(let x=0;x<width-1;x++){const a=y*width+x,b=a+1,c=a+width,d=c+1;if(index.valid[a]&&index.valid[b]&&index.valid[c]&&raw.valid[a]&&raw.valid[b]&&raw.valid[c])indices.push(a,c,b);if(index.valid[b]&&index.valid[c]&&index.valid[d]&&raw.valid[b]&&raw.valid[c]&&raw.valid[d])indices.push(b,c,d);}
    const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));geometry.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));geometry.setAttribute('aFieldAlpha',new THREE.Float32BufferAttribute(alphas,1));geometry.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));geometry.setIndex(indices);geometry.computeVertexNormals();
    return {geometry,index,raw,smoothed,stats:{min,max,mean:count?sum/count:NaN,count},centerXYZ,extent:{latMin,latMax,lonMin,lonMax}};
  },[structure,emphasis,style,center.latitude,center.longitude]);
  const [previousBuilt,setPreviousBuilt]=useState<typeof built|null>(null);
  const lastBuilt=useRef(built);
  const transitionStart=useRef(0);
  useEffect(()=>{if(lastBuilt.current===built)return;setPreviousBuilt(lastBuilt.current);lastBuilt.current=built;transitionStart.current=performance.now();const timer=window.setTimeout(()=>setPreviousBuilt(null),440);return()=>window.clearTimeout(timer)},[built]);
  const mainMaterial=useMemo(()=>makeAlphaMaterial(style,0),[style]);
  const previousMaterial=useMemo(()=>previousBuilt?makeAlphaMaterial(style,0):null,[previousBuilt,style]);
  useFrame(({clock})=>{
    const progress=previousBuilt?THREE.MathUtils.clamp((performance.now()-transitionStart.current)/420,0,1):1;
    mainMaterial.userData.displayTime.value=clock.elapsedTime;mainMaterial.userData.displayMotion.value=motionEnabled?1:0;mainMaterial.userData.frameOpacity.value=progress;
    if(previousMaterial){previousMaterial.userData.frameOpacity.value=1-progress;previousMaterial.userData.displayTime.value=clock.elapsedTime;previousMaterial.userData.displayMotion.value=motionEnabled?1:0;}
  });
  useEffect(()=>()=>{window.setTimeout(()=>built.geometry.dispose(),500)},[built]);
  useEffect(()=>()=>{mainMaterial.dispose()},[mainMaterial]);
  useEffect(()=>()=>{previousMaterial?.dispose()},[previousMaterial]);
  const handle=(e:ThreeEvent<PointerEvent>)=>{e.stopPropagation();const uv=e.uv;if(!uv)return;const {index,raw}=built;const col=Math.max(0,Math.min(index.width-1,Math.round(uv.x*(index.width-1)))),row=Math.max(0,Math.min(index.height-1,Math.round((1-uv.y)*(index.height-1)))),i=row*index.width+col;if(!index.valid[i]||!raw.valid[i]){onHover(null);return;}onHover({x:e.nativeEvent.clientX,y:e.nativeEvent.clientY,lat:structure.coordinates.lat[row],lon:structure.coordinates.lon[col],bt:raw.values[i],index:index.values[i]});};
  return <group>
    {previousBuilt&&previousMaterial&&<mesh geometry={previousBuilt.geometry} material={previousMaterial} renderOrder={1}/>}
    <mesh geometry={built.geometry} material={mainMaterial} onPointerMove={handle} onPointerOut={()=>onHover(null)}/>
    {centerMarker&&center.latitude>=built.extent.latMin&&center.latitude<=built.extent.latMax&&center.longitude>=built.extent.lonMin&&center.longitude<=built.extent.lonMax&&<group position={built.centerXYZ}><mesh rotation={[-Math.PI/2,0,0]}><ringGeometry args={[.10,.135,40]}/><meshBasicMaterial color="#77dfcf" transparent opacity={.95} side={THREE.DoubleSide}/></mesh><Html position={[.2,.12,.2]} center distanceFactor={12} style={{pointerEvents:'none'}}><span className="storm-center-world-label">Storm center</span></Html></group>}
  </group>;
}

function Scene({structure,emphasis,style,center,cameraView,motionEnabled,autoOrbit,centerMarker,resetKey,onHover,compassRef}:{structure:Structure;emphasis:Emphasis;style:RenderStyle;center:Center;cameraView:CameraView;motionEnabled:boolean;autoOrbit:boolean;centerMarker:boolean;resetKey:number;onHover:(h:Hover|null)=>void;compassRef:React.RefObject<HTMLDivElement|null>}){
  const controls=useRef<OrbitControlsImpl>(null);const {camera}=useThree();
  const goal=useRef<{position:THREE.Vector3;up:THREE.Vector3}|null>(null);
  const transitioning=useRef(false);
  const origin=useRef(new THREE.Vector3(0,0,0));
  const [orbitActive,setOrbitActive]=useState(false);
  const idleTimer=useRef<number|undefined>(undefined);
  const [reducedMotion,setReducedMotion]=useState(()=>typeof window!=='undefined'&&window.matchMedia?.('(prefers-reduced-motion: reduce)').matches===true);
  useEffect(()=>{const media=window.matchMedia?.('(prefers-reduced-motion: reduce)');if(!media)return;const update=()=>setReducedMotion(media.matches);update();media.addEventListener?.('change',update);return()=>media.removeEventListener?.('change',update)},[]);
  const makeGoal=()=>{
    const pose=cameraPresetPose(cameraView);
    return {position:new THREE.Vector3(...pose.position),up:new THREE.Vector3(...pose.up)};
  };
  useEffect(()=>{goal.current=makeGoal();transitioning.current=true;},[camera,cameraView,resetKey]);
  useEffect(()=>{if(!autoOrbit||reducedMotion){setOrbitActive(false);if(idleTimer.current)window.clearTimeout(idleTimer.current);return;}setOrbitActive(false);idleTimer.current=window.setTimeout(()=>setOrbitActive(true),1800);return()=>{if(idleTimer.current)window.clearTimeout(idleTimer.current)}},[autoOrbit,reducedMotion]);
  const interactionStart=()=>{transitioning.current=false;if(idleTimer.current)window.clearTimeout(idleTimer.current);setOrbitActive(false)};
  const interactionEnd=()=>{if(!autoOrbit||reducedMotion)return;if(idleTimer.current)window.clearTimeout(idleTimer.current);idleTimer.current=window.setTimeout(()=>setOrbitActive(true),1800)};
  useFrame((_,delta)=>{if(compassRef.current){const azimuth=Math.atan2(camera.position.x,camera.position.z);compassRef.current.style.setProperty('--compass-rotation',`${-THREE.MathUtils.radToDeg(azimuth)}deg`)}if(!transitioning.current||!goal.current||!controls.current)return;const ease=1-Math.exp(-Math.min(delta,.05)*4.5);camera.position.lerp(goal.current.position,ease);camera.up.lerp(goal.current.up,ease).normalize();controls.current.target.lerp(origin.current,ease);if(camera.position.distanceTo(goal.current.position)<.015)transitioning.current=false;});
  return <>
    <color attach="background" args={[style==='immersive'?'#03111a':'#061923']}/><fog attach="fog" args={[style==='immersive'?'#03111a':'#061923',24,48]}/>
    <hemisphereLight intensity={style==='immersive'?.82:1.0} color="#e7faff" groundColor="#14232b"/><ambientLight intensity={.38}/><directionalLight position={[-6,11,7]} intensity={style==='immersive'?1.8:1.25} color="#f1fbff"/><directionalLight position={[4,4,-8]} intensity={.72} color="#67c9dc"/><pointLight position={[2,8,5]} intensity={.42} color="#a6f1e3"/>
    <ReferencePlane/><StormSurface structure={structure} emphasis={emphasis} style={style} center={center} motionEnabled={motionEnabled} centerMarker={centerMarker} onHover={onHover}/>
    <OrbitControls ref={controls} makeDefault enableDamping dampingFactor={.075} enablePan screenSpacePanning={false} enableZoom minDistance={8} maxDistance={25} maxPolarAngle={Math.PI/2.02} autoRotate={orbitActive} autoRotateSpeed={.16} onStart={interactionStart} onEnd={interactionEnd} target={[0,0,0]}/>
  </>;
}

export default function StructureView({structure,stormName,emphasis,style,center,cameraView,motionEnabled,autoOrbit=true,centerMarker=true,resetKey=0,onResetView}:{structure:Structure;stormName:string;emphasis:Emphasis;style:RenderStyle;center:Center;cameraView:CameraView;motionEnabled:boolean;autoOrbit?:boolean;centerMarker?:boolean;resetKey?:number;onResetView?:()=>void}){
  const [hover,setHover]=useState<Hover|null>(null);
  const compassRef=useRef<HTMLDivElement>(null);
  const [frameChanging,setFrameChanging]=useState(false);
  const [tabVisible,setTabVisible]=useState(()=>typeof document==='undefined'||document.visibilityState!=='hidden');
  const previousTimestamp=useRef(structure.timestamp);
  useEffect(()=>{if(previousTimestamp.current===structure.timestamp)return;previousTimestamp.current=structure.timestamp;setFrameChanging(true);const timer=window.setTimeout(()=>setFrameChanging(false),420);return()=>window.clearTimeout(timer)},[structure.timestamp]);
  useEffect(()=>{const onVisibility=()=>setTabVisible(document.visibilityState!=='hidden');document.addEventListener('visibilitychange',onVisibility);return()=>document.removeEventListener('visibilitychange',onVisibility)},[]);
  const summary=useMemo(()=>{const ir=decodeStructure(structure.raw_brightness_temperature);let min=Infinity,max=-Infinity,sum=0,count=0;for(let i=0;i<ir.values.length;i++)if(ir.valid[i]&&Number.isFinite(ir.values[i])){const v=ir.values[i];min=Math.min(min,v);max=Math.max(max,v);sum+=v;count++;}return count?{min,max,mean:sum/count}:null;},[structure]);
  const time=new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(structure.timestamp)).toUpperCase()+' UTC';
  return <div className="structure-canvas" onDoubleClick={event=>{if((event.target as HTMLElement).closest('.structure-presentation-controls,.structure-observation-card,.structure-compass,.hover-readout'))return;onResetView?.()}}>
    <Canvas frameloop={tabVisible?'always':'never'} camera={{position:[8.8,13.5,13.8],fov:38,near:.1,far:100}} dpr={[1,1.5]} gl={{antialias:true,alpha:false}}><Scene structure={structure} emphasis={emphasis} style={style} center={center} cameraView={cameraView} motionEnabled={motionEnabled} autoOrbit={autoOrbit} centerMarker={centerMarker} resetKey={resetKey} onHover={setHover} compassRef={compassRef}/></Canvas>
    <div className="structure-annotations" aria-label="Satellite-derived relative IR structure notes">
      <section className="structure-observation-card"><span className="eyebrow">Satellite-derived relative IR structure</span><strong>{stormName} <small>· {time}</small></strong><span>NOAA HURSAT-B1 v06 · IRWIN</span><div className="structure-kelvin-scale"><span>{summary?`${summary.min.toFixed(1)} K · COLD`: 'Cold IR'}</span><i/><span>{summary?`${summary.max.toFixed(1)} K · WARM`: 'Warm IR'}</span></div><small>{summary?`Scene mean ${summary.mean.toFixed(1)} K · scene-scaled BT color ramp`:'IR temperature summary unavailable'}</small><small className="structure-honesty">RELATIVE VISUALIZATION · NOT PHYSICAL CLOUD HEIGHT. Display animation is illustrative and does not represent measured cloud-motion vectors.</small></section>
    </div>
    {hover&&<div className="hover-readout" style={{left:Math.min(hover.x+16,window.innerWidth-265),top:Math.max(hover.y-130,76)}}>
      <span className="eyebrow">Source pixel inspection</span><div>{Math.abs(hover.lat).toFixed(3)}°{hover.lat>=0?'N':'S'} · {Math.abs(hover.lon).toFixed(3)}°{hover.lon>=0?'E':'W'}</div><small>IRWIN · {hover.bt.toFixed(1)} K</small><small>Relative index · {hover.index.toFixed(3)}</small><small>{time}</small>
    </div>}
    {frameChanging&&<div className="structure-frame-transition" aria-live="polite">Observation updated · Source frame {time}</div>}
    <div className="structure-compass" ref={compassRef} aria-label="Geographic orientation compass"><span className="compass-n">N</span><span className="compass-e">E</span><span className="compass-s">S</span><span className="compass-w">W</span><i/><b/></div>
  </div>;
}
