/** Keep source observations intact; only wrap longitude for map display. */
export function wrappedLongitude(longitude:number):number{
  return ((longitude+180)%360+360)%360-180;
}

/** MapLibre line segments must stop at the dateline instead of crossing the whole map. */
export function mapTrackSegments(points:readonly {longitude:number;latitude:number}[]):number[][][]{
  const segments:number[][][]=[];
  let segment:number[][]=[];
  for(const point of points){
    const coordinate=[wrappedLongitude(point.longitude),point.latitude];
    if(segment.length&&Math.abs(coordinate[0]-segment[segment.length-1][0])>180){
      if(segment.length>1)segments.push(segment);
      segment=[];
    }
    segment.push(coordinate);
  }
  if(segment.length>1)segments.push(segment);
  return segments;
}

/** This angular path also works when the coordinate is converted to a globe vector. */
export function shortestLongitude(a:number,b:number,t:number):number{
  const delta=((b-a+540)%360)-180;
  return wrappedLongitude(a+delta*t);
}

/** A map camera near ±180° needs adjacent wrapped copies in one short extent. */
export function longitudeNear(reference:number,longitude:number):number{
  return reference+((longitude-reference+540)%360)-180;
}
