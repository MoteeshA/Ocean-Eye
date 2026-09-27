import * as THREE from 'three';
import { shortestLongitude } from './catalogTrack';

export type GlobeCoordinate={latitude:number;longitude:number};

export function catalogVector(point:GlobeCoordinate,radius=1):THREE.Vector3{
  const phi=(90-point.latitude)*Math.PI/180;
  const theta=(point.longitude+180)*Math.PI/180;
  return new THREE.Vector3(-radius*Math.sin(phi)*Math.cos(theta),radius*Math.cos(phi),radius*Math.sin(phi)*Math.sin(theta));
}

/** Extra display vertices keep widely spaced fixes on the sphere's short arc. */
export function globeTrackVectors(points:readonly GlobeCoordinate[],radius=1.012):THREE.Vector3[]{
  if(!points.length)return [];
  const result=[catalogVector(points[0],radius)];
  for(let index=1;index<points.length;index++){
    const from=points[index-1],to=points[index];
    const angular=Math.max(Math.abs(to.latitude-from.latitude),Math.abs(((to.longitude-from.longitude+540)%360)-180));
    const steps=Math.max(1,Math.ceil(angular/2));
    for(let step=1;step<=steps;step++){
      const t=step/steps;
      result.push(catalogVector({latitude:from.latitude+(to.latitude-from.latitude)*t,longitude:shortestLongitude(from.longitude,to.longitude,t)},radius));
    }
  }
  return result;
}
