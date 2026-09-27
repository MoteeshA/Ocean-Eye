import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { shortestLongitude } from '../lib/catalogTrack';
import { catalogVector, globeTrackVectors } from '../lib/catalogGlobe';
import type { CatalogDetail } from './HistoricalCatalog';

export default function CatalogGlobe({storm,selectedIndex,showFullTrack,speed}:{storm:CatalogDetail|null;selectedIndex:number;showFullTrack:boolean;speed:number}){
  const host=useRef<HTMLDivElement>(null);
  const sceneRef=useRef<{scene:THREE.Scene;camera:THREE.PerspectiveCamera;renderer:THREE.WebGLRenderer;group:THREE.Group;marker:THREE.Mesh;line:THREE.Line;controls:OrbitControls}|null>(null);
  const previous=useRef({storm:'',index:0});
  useEffect(()=>{
    const hostElement=host.current;if(!hostElement)return;
    const scene=new THREE.Scene();scene.background=new THREE.Color('#07131b');const group=new THREE.Group();scene.add(group);
    const camera=new THREE.PerspectiveCamera(38,1,.1,100);camera.position.set(0,0,3.5);
    const renderer=new THREE.WebGLRenderer({antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,1.7));renderer.outputColorSpace=THREE.SRGBColorSpace;hostElement.appendChild(renderer.domElement);
    scene.add(new THREE.AmbientLight(0x9cb8c8,1.7));const sun=new THREE.DirectionalLight(0xffe6c4,2);sun.position.set(-2,2,4);scene.add(sun);
    const texture=new THREE.TextureLoader().load('/assets/earth-texture.jpg');texture.colorSpace=THREE.SRGBColorSpace;
    const earth=new THREE.Mesh(new THREE.SphereGeometry(1,72,48),new THREE.MeshPhongMaterial({map:texture,shininess:8}));group.add(earth);
    const line=new THREE.Line(new THREE.BufferGeometry(),new THREE.LineBasicMaterial({color:'#77ddcc',transparent:true,opacity:.96}));group.add(line);
    const marker=new THREE.Mesh(new THREE.SphereGeometry(.033,18,14),new THREE.MeshBasicMaterial({color:'#ffca79'}));marker.visible=false;group.add(marker);
    const controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=true;controls.enablePan=false;controls.enableZoom=true;controls.minDistance=1.5;controls.maxDistance=6;
    const resize=()=>{const width=hostElement.clientWidth,height=hostElement.clientHeight;camera.aspect=width/Math.max(1,height);camera.updateProjectionMatrix();renderer.setSize(width,height)};resize();const observer=new ResizeObserver(resize);observer.observe(hostElement);
    sceneRef.current={scene,camera,renderer,group,marker,line,controls};previous.current.storm='';let frame=0;const draw=()=>{frame=requestAnimationFrame(draw);controls.update();renderer.render(scene,camera)};draw();
    return()=>{cancelAnimationFrame(frame);observer.disconnect();controls.dispose();sceneRef.current=null;line.geometry.dispose();(line.material as THREE.Material).dispose();marker.geometry.dispose();(marker.material as THREE.Material).dispose();earth.geometry.dispose();(earth.material as THREE.Material).dispose();texture.dispose();renderer.dispose();renderer.domElement.remove()};
  },[]);
  useEffect(()=>{
    const objects=sceneRef.current;if(!objects)return;const {line,marker,group,camera,controls}=objects;
    if(!storm?.track.length){marker.visible=false;line.geometry.dispose();line.geometry=new THREE.BufferGeometry();return}
    const selected=storm.track[Math.min(selectedIndex,storm.track.length-1)];
    const changed=previous.current.storm!==storm.id;const fromIndex=previous.current.index;
    previous.current={storm:storm.id,index:selectedIndex};
    const draw=(position:{latitude:number;longitude:number},count:number,updateLine=true)=>{
      if(updateLine){const points=showFullTrack?storm.track:storm.track.slice(0,count);const geometry=new THREE.BufferGeometry().setFromPoints(globeTrackVectors(points));line.geometry.dispose();line.geometry=geometry}
      marker.visible=true;marker.position.copy(catalogVector(position,1.045));
    };
    if(changed){group.quaternion.setFromUnitVectors(catalogVector(selected).normalize(),new THREE.Vector3(0,0,1));camera.position.set(0,0,3.15);camera.lookAt(0,0,0);controls.update()}
    const reduced=window.matchMedia?.('(prefers-reduced-motion: reduce)').matches??false;
    if(changed||reduced||selectedIndex!==fromIndex+1||showFullTrack){draw(selected,selectedIndex+1);return}
    const from=storm.track[fromIndex],start=performance.now(),duration=Math.max(110,550/speed);let animation=0;
    draw(from,fromIndex+1);
    const animate=(now:number)=>{const t=Math.min(1,(now-start)/duration);draw({latitude:from.latitude+(selected.latitude-from.latitude)*t,longitude:shortestLongitude(from.longitude,selected.longitude,t)},fromIndex+1,false);if(t<1)animation=requestAnimationFrame(animate);else draw(selected,selectedIndex+1)};
    animation=requestAnimationFrame(animate);return()=>cancelAnimationFrame(animation);
  },[storm,selectedIndex,showFullTrack,speed]);
  return <div className="catalog-map catalog-globe" ref={host} role="img" aria-label={storm?`Historical globe replay for ${storm.name??'unnamed storm'}`:'Historical globe'}><span>Drag to rotate · Scroll to zoom · Archived IBTrACS positions</span></div>;
}
