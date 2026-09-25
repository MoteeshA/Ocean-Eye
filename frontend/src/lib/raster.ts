import { unzlibSync } from 'fflate';
import type { Satellite, Structure } from './api';

export type DecodedGrid = { values: Float32Array; valid: Uint8Array; width: number; height: number };
function decode(product: Satellite['data'] | Structure['structure_index']): DecodedGrid {
  const [height, width] = product.shape;
  const raw = unzlibSync(Uint8Array.from(atob(product.values), c => c.charCodeAt(0)));
  const packed = Uint8Array.from(atob(product.valid_mask), c => c.charCodeAt(0));
  const values = new Float32Array(height * width);
  const view = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
  for (let i = 0; i < values.length; i++) values[i] = view.getFloat32(i * 4, true);
  const valid = new Uint8Array(height * width);
  for (let i = 0; i < valid.length; i++) valid[i] = (packed[i >> 3] >> (i & 7)) & 1;
  return { values, valid, width, height };
}
export function decodeSatellite(product: Satellite['data']): DecodedGrid { return decode(product); }
export function decodeStructure(product: Structure['structure_index']): DecodedGrid { return decode(product); }

const palettes: Record<string, [number, number, number][]> = {
  thermal: [[19, 29, 64], [45, 128, 157], [119, 208, 190], [236, 214, 145], [239, 126, 83], [247, 240, 220]],
  water_vapour: [[25, 22, 71], [79, 56, 137], [181, 89, 123], [237, 163, 91], [250, 223, 157]],
  gray: [[8, 12, 16], [246, 248, 243]],
  structure: [[11, 30, 45], [14, 88, 112], [43, 190, 177], [247, 198, 105], [248, 244, 226]],
};
function colorAt(t: number, palette: [number, number, number][]) {
  const p = Math.max(0, Math.min(0.999999, t)) * (palette.length - 1);
  const i = Math.floor(p), f = p - i;
  return [0, 1, 2].map(c => Math.round(palette[i][c] * (1 - f) + palette[i + 1][c] * f));
}
export function gridDataUrl(grid: DecodedGrid, min: number, max: number, palette: string, coords: {lat:number[];lon:number[]}, options:{displayMode?:'scientific'|'immersive'}={}) {
  const canvas = document.createElement('canvas'); canvas.width = grid.width; canvas.height = grid.height;
  const ctx = canvas.getContext('2d')!; const image = ctx.createImageData(grid.width, grid.height);
  const colors = palettes[palette] ?? palettes.thermal;
  const latAscending = coords.lat[0] < coords.lat[coords.lat.length - 1];
  const lonDescending = coords.lon[0] > coords.lon[coords.lon.length - 1];
  // These options affect only PNG compositing. Values and validity are untouched.
  const immersive=options.displayMode==='immersive',feather=immersive?Math.max(12,Math.round(Math.min(grid.width,grid.height)*0.16)):0;
  const distance=feather?new Uint8Array(grid.width*grid.height):null;
  if(distance){distance.fill(feather);
    for(let y=0;y<grid.height;y++)for(let x=0;x<grid.width;x++){
      const i=y*grid.width+x;if(!grid.valid[i]){distance[i]=0;continue;}
      let d=Math.min(x+1,y+1,grid.width-x,grid.height-y,feather);if(x>0)d=Math.min(d,distance[i-1]+1);if(y>0)d=Math.min(d,distance[i-grid.width]+1);distance[i]=d;
    }
    for(let y=grid.height-1;y>=0;y--)for(let x=grid.width-1;x>=0;x--){
      const i=y*grid.width+x;if(!grid.valid[i])continue;let d=distance[i];if(x+1<grid.width)d=Math.min(d,distance[i+1]+1);if(y+1<grid.height)d=Math.min(d,distance[i+grid.width]+1);distance[i]=d;
    }
  }
  for (let y = 0; y < grid.height; y++) for (let x = 0; x < grid.width; x++) {
    const srcX = lonDescending ? grid.width - 1 - x : x;
    const srcY = latAscending ? grid.height - 1 - y : y;
    const src = srcY * grid.width + srcX; const dst = (y * grid.width + x) * 4;
    if (!grid.valid[src]) { image.data[dst + 3] = 0; continue; }
    const rawT=(grid.values[src]-min)/(max-min);
    const displayT=immersive?0.5+(rawT-0.5)*1.08:rawT;
    const rgb = colorAt(displayT, colors);
    image.data[dst] = rgb[0]; image.data[dst + 1] = rgb[1]; image.data[dst + 2] = rgb[2];
    const edgeDistance=distance?distance[src]:feather,t=feather?Math.min(1,edgeDistance/feather):1;
    const edgeFade=t*t*(3-2*t);
    const nx=(x-(grid.width-1)/2)/Math.max(1,grid.width/2),ny=(y-(grid.height-1)/2)/Math.max(1,grid.height/2);
    const radius=Math.hypot(nx,ny),radialT=Math.max(0,Math.min(1,(1.38-radius)/(1.38-0.76)));
    const radialFade=radialT*radialT*(3-2*radialT);
    image.data[dst + 3] = Math.round((immersive?238:216)*edgeFade*(immersive?radialFade:1));
  }
  ctx.putImageData(image, 0, 0);
  const dlat = Math.abs(coords.lat[1] - coords.lat[0]) / 2;
  const dlon = Math.abs(coords.lon[1] - coords.lon[0]) / 2;
  const north = Math.max(coords.lat[0], coords.lat[coords.lat.length - 1]) + dlat;
  const south = Math.min(coords.lat[0], coords.lat[coords.lat.length - 1]) - dlat;
  const west = Math.min(coords.lon[0], coords.lon[coords.lon.length - 1]) - dlon;
  const east = Math.max(coords.lon[0], coords.lon[coords.lon.length - 1]) + dlon;
  return {url: canvas.toDataURL('image/png'), coordinates: [[west,north],[east,north],[east,south],[west,south]] as [[number,number],[number,number],[number,number],[number,number]]};
}
export function structureDataUrl(grid: DecodedGrid, coords: {lat:number[];lon:number[]}) {
  return gridDataUrl(grid, 0, 1, 'structure', coords);
}
export function formatUtc(value: string, options: Intl.DateTimeFormatOptions = {}) {
  return new Intl.DateTimeFormat('en-GB', {timeZone:'UTC', day:'2-digit', month:'short', hour:'2-digit', minute:'2-digit', ...options}).format(new Date(value)) + ' UTC';
}
export function formatAge(value:string,now=Date.now()) {
  if(!value||!Number.isFinite(Date.parse(value)))return '—';
  const minutes=Math.max(0,Math.floor((now-Date.parse(value))/60000));
  if(minutes<60)return `${minutes} min`;
  if(minutes<1440)return `${Math.floor(minutes/60)} h ${minutes%60} min`;
  const days=Math.floor(minutes/1440),hours=Math.floor((minutes%1440)/60);
  return `${days} d ${hours} h`;
}
export function localSolarDaylight(timestamp: string, longitude: number) {
  const utcHour = new Date(timestamp).getUTCHours() + new Date(timestamp).getUTCMinutes()/60;
  const localSolarHour = ((utcHour + longitude/15) % 24 + 24) % 24;
  return localSolarHour >= 6 && localSolarHour < 18;
}
