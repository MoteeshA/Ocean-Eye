import { Canvas, useFrame, useLoader } from '@react-three/fiber';
import { OrbitControls } from '@react-three/drei';
import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';

const FRAME_COUNT=36;
const ATLAS_COLUMNS=6;
const FRAME_RATE=12.5;

function CloudCanopy({playing,speed,onFrame}:{playing:boolean;speed:number;onFrame:(frame:number)=>void}){
 const texture=useLoader(THREE.TextureLoader,'/assets/cyclone-reference-atlas.webp');
 const elapsed=useRef(0),lastFrame=useRef(-1);
 const frameScale=(384-2)/(384*ATLAS_COLUMNS);
 useEffect(()=>{texture.colorSpace=THREE.SRGBColorSpace;texture.minFilter=THREE.LinearFilter;texture.magFilter=THREE.LinearFilter;texture.generateMipmaps=false;texture.needsUpdate=true;return undefined},[texture]);
 const geometry=useMemo(()=>new THREE.PlaneGeometry(12,12,192,192),[]);
 useEffect(()=>()=>geometry.dispose(),[geometry]);
 const configure=useMemo(()=>{
  const mat=new THREE.MeshStandardMaterial({map:texture,color:'#d7e2e9',transparent:true,opacity:.97,alphaTest:.035,side:THREE.DoubleSide,roughness:.92,metalness:0,depthWrite:false});
  mat.onBeforeCompile=shader=>{
   shader.uniforms.uFrameScale={value:new THREE.Vector2(frameScale,frameScale)};
   shader.uniforms.uFrameOffset={value:new THREE.Vector2(1/(384*6),(5*384+1)/(384*6))};
   shader.vertexShader=shader.vertexShader
    .replace('#include <common>','#include <common>\nuniform sampler2D map;\nuniform vec2 uFrameScale;\nuniform vec2 uFrameOffset;')
    .replace('#include <uv_vertex>','#include <uv_vertex>\nvMapUv = uv * uFrameScale + uFrameOffset;')
    .replace('#include <begin_vertex>','#include <begin_vertex>\nfloat cloudDensity = texture2D(map, vMapUv).r;\nfloat cloudRelief = smoothstep(0.13, 0.74, cloudDensity);\ntransformed.z += pow(cloudRelief, 1.25) * 1.65;');
   mat.userData.shader=shader;
  };
  mat.customProgramCacheKey=()=>`cyclone-reference-relief-v2`;
  return mat;
 },[texture,frameScale]);
 useEffect(()=>()=>configure.dispose(),[configure]);
 useFrame((_,delta)=>{
  if(playing)elapsed.current+=delta*speed;
  const frame=Math.floor(elapsed.current*FRAME_RATE)%FRAME_COUNT;
  if(frame===lastFrame.current)return;
  lastFrame.current=frame;
  const column=frame%ATLAS_COLUMNS,row=Math.floor(frame/ATLAS_COLUMNS);
  const shader=configure.userData.shader;
  if(shader){shader.uniforms.uFrameOffset.value.set((column*384+1)/(384*6),((5-row)*384+1)/(384*6));shader.uniformsNeedUpdate=true}
  onFrame(frame);
 });
 return <mesh geometry={geometry} rotation={[-Math.PI/2,0,0]} position={[0,-.12,0]} renderOrder={2}>
  <primitive object={configure} attach="material"/>
 </mesh>;
}

function ReferenceScene({playing,speed,onFrame}:{playing:boolean;speed:number;onFrame:(frame:number)=>void}){
 return <>
  <color attach="background" args={['#030d17']}/>
  <fog attach="fog" args={['#030d17',16,34]}/>
  <ambientLight intensity={.8}/>
  <hemisphereLight intensity={1.05} color="#e9f3ff" groundColor="#071018"/>
  <directionalLight position={[-6,10,7]} intensity={2.2} color="#d8e8ff"/>
  <pointLight position={[2,4,-6]} intensity={.8} color="#7abbd4"/>
  <mesh rotation={[-Math.PI/2,0,0]} position={[0,-.18,0]}><planeGeometry args={[18,18,1,1]}/><meshStandardMaterial color="#071b2a" roughness={.85} metalness={.12}/></mesh>
  <gridHelper args={[18,24,'#244150','#122633']} position={[0,-.16,0]}/>
  <CloudCanopy playing={playing} speed={speed} onFrame={onFrame}/>
  <OrbitControls makeDefault enableDamping dampingFactor={.08} enablePan enableZoom minDistance={7} maxDistance={22} maxPolarAngle={Math.PI/2.05} target={[0,.2,0]}/>
 </>;
}

export default function CycloneReferenceCGI({onClose}:{onClose:()=>void}){
 const [frame,setFrame]=useState(0);
 const [playing,setPlaying]=useState(true);
 const [speed,setSpeed]=useState(1);
 return <div className="cyclone-cgi-view" aria-label="3D CGI reference from supplied cyclone satellite timelapse">
  <Canvas camera={{position:[9,8,10],fov:38,near:.1,far:60}} dpr={[1,1.5]} gl={{antialias:true,alpha:false,powerPreference:'high-performance'}}><ReferenceScene playing={playing} speed={speed} onFrame={setFrame}/></Canvas>
  <header className="cyclone-cgi-heading"><span>OPTIONAL 3D CGI REFERENCE</span><strong>Satellite cloud spiral</strong><small>36 frames · frame {String(frame+1).padStart(2,'0')} / 36 · {playing?'PLAYING':'PAUSED'}</small></header>
  <aside className="cyclone-cgi-note"><b>USER-SUPPLIED TIMELAPSE · SOURCE / DATE NOT VERIFIED</b><span>Cloud texture follows the supplied 2.88-second clip. Relief is exaggerated for display; it is not cloud-height data or the selected NRT storm.</span></aside>
  <nav className="cyclone-cgi-controls"><button onClick={onClose}>BACK TO INSAT 3D</button><button onClick={()=>setPlaying(value=>!value)}>{playing?'PAUSE CLIP':'PLAY CLIP'}</button><label>SPEED <input aria-label="Reference clip playback speed" type="range" min="0.5" max="2" step="0.1" value={speed} onChange={event=>setSpeed(Number(event.target.value))}/><output>{speed.toFixed(1)}×</output></label></nav>
 </div>;
}
