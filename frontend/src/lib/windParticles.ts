// Flowing wind streaks around live cyclones, drawn on a canvas laid over the map.
//
// The wind field is a simple modelled vortex per storm (not measured winds): it spins the right
// way for the hemisphere (anticlockwise north, clockwise south), peaks near the centre at the
// storm's reported maximum wind, falls off outward, spirals slightly inward, and drifts with the
// storm's motion. Good enough to show how a cyclone's winds circulate; not a wind forecast.

import type { Map as MapLibreMap } from 'maplibre-gl';

export type VortexStorm = {
  latitude: number;
  longitude: number;
  wind_kt: number | null;
  movement_dir_deg?: number | null;
  movement_speed_kt?: number | null;
};

type Particle = { lon: number; lat: number; age: number; life: number; storm: number };

const KT = 0.5144;
const INFLOW = (20 * Math.PI) / 180;
const PER_STORM = 1100;

/** Wind (m/s, east and north) at a point from one modelled vortex. */
export function vortexWind(storm: VortexStorm, lat: number, lon: number): [number, number] {
  const k = 111.2 * Math.cos((storm.latitude * Math.PI) / 180);
  const dx = (((lon - storm.longitude + 540) % 360) - 180) * k;
  const dy = (lat - storm.latitude) * 111.2;
  const r = Math.hypot(dx, dy) || 1e-6;
  const vmax = Math.max(15, (storm.wind_kt ?? 35) * KT);
  const rm = (storm.wind_kt ?? 35) >= 64 ? 35 : 60;
  const vt = r < rm ? vmax * (r / rm) : vmax * Math.pow(rm / r, 0.55);
  const sign = storm.latitude >= 0 ? 1 : -1; // anticlockwise north, clockwise south
  const tx = (-dy / r) * sign, ty = (dx / r) * sign;
  const rx = dx / r, ry = dy / r;
  let u = vt * (Math.cos(INFLOW) * tx - Math.sin(INFLOW) * rx);
  let v = vt * (Math.cos(INFLOW) * ty - Math.sin(INFLOW) * ry);
  if (storm.movement_dir_deg != null && storm.movement_speed_kt) {
    const a = (storm.movement_dir_deg * Math.PI) / 180, s = storm.movement_speed_kt * KT;
    u += s * Math.sin(a);
    v += s * Math.cos(a);
  }
  return [u, v];
}

function outerKm(storm: VortexStorm) {
  return Math.min(900, 380 + (storm.wind_kt ?? 35) * 3.5);
}

function spawn(storm: VortexStorm, index: number): Particle {
  const R = outerKm(storm);
  const r = R * Math.sqrt(Math.random()) + 8;
  const a = Math.random() * Math.PI * 2;
  const k = 111.2 * Math.cos((storm.latitude * Math.PI) / 180);
  return {
    lon: storm.longitude + (r * Math.cos(a)) / k,
    lat: storm.latitude + (r * Math.sin(a)) / 111.2,
    age: Math.floor(Math.random() * 80),
    life: 70 + Math.floor(Math.random() * 90),
    storm: index,
  };
}

/** Starts the animation; returns a function that stops it and removes the canvas. */
export function startWindParticles(map: MapLibreMap, storms: VortexStorm[]): () => void {
  if (!storms.length || typeof map.getCanvasContainer !== 'function') return () => {};
  const host = map.getCanvasContainer();
  const canvas = document.createElement('canvas');
  canvas.className = 'lc-wind-canvas';
  Object.assign(canvas.style, { position: 'absolute', inset: '0', pointerEvents: 'none' });
  host.insertBefore(canvas, map.getCanvas().nextSibling);
  const ctx = canvas.getContext('2d');
  if (!ctx) { canvas.remove(); return () => {}; }

  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const resize = () => {
    const { clientWidth: w, clientHeight: h } = map.getContainer();
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    canvas.style.width = `${w}px`;
    canvas.style.height = `${h}px`;
  };
  resize();
  const clear = () => ctx.clearRect(0, 0, canvas.width, canvas.height);
  map.on('resize', resize);
  map.on('move', clear);

  const particles: Particle[] = [];
  storms.slice(0, 4).forEach((s, i) => { for (let n = 0; n < PER_STORM; n++) particles.push(spawn(s, i)); });

  let raf = 0;
  const frame = () => {
    raf = requestAnimationFrame(frame);
    const zoom = map.getZoom();
    // Fade old trails a little each frame so the streaks leave soft tails.
    ctx.globalCompositeOperation = 'destination-in';
    ctx.fillStyle = 'rgba(0,0,0,0.93)';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.globalCompositeOperation = 'source-over';
    if (zoom < 2.2) return;

    const degPerPx = 360 / (512 * 2 ** zoom);
    const buckets: number[][] = [[], [], [], []];
    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      const storm = storms[p.storm];
      const [u, v] = vortexWind(storm, p.lat, p.lon);
      const speed = Math.hypot(u, v);
      const stepPx = 0.07; // pixels per frame per m/s
      const nlon = p.lon + u * stepPx * degPerPx;
      const nlat = p.lat + v * stepPx * degPerPx * Math.cos((p.lat * Math.PI) / 180);
      const a = map.project([p.lon, p.lat]);
      const b = map.project([nlon, nlat]);
      p.lon = nlon; p.lat = nlat; p.age++;
      const k = 111.2 * Math.cos((storm.latitude * Math.PI) / 180);
      const dist = Math.hypot((p.lon - storm.longitude) * k, (p.lat - storm.latitude) * 111.2) / outerKm(storm);
      const far = dist > 1;
      if (p.age > p.life || far) { particles[i] = spawn(storm, p.storm); particles[i].age = 0; continue; }
      const fadeIn = Math.min(1, p.age / 12);
      // Soft outer edge: streaks thin out over the outer 45% of the swirl instead of stopping at a hard circle.
      const e = Math.min(1, Math.max(0, (dist - 0.55) / 0.45));
      const edge = 1 - e * e * (3 - 2 * e);
      if (edge < 0.08) continue;
      const level = Math.min(3, Math.floor((speed / Math.max(15, (storm.wind_kt ?? 35) * KT)) * 4 * fadeIn * edge));
      buckets[level].push(a.x * dpr, a.y * dpr, b.x * dpr, b.y * dpr);
    }
    ctx.lineCap = 'round';
    const path = (seg: number[]) => {
      ctx.beginPath();
      for (let j = 0; j < seg.length; j += 4) { ctx.moveTo(seg[j], seg[j + 1]); ctx.lineTo(seg[j + 2], seg[j + 3]); }
    };
    // A dark edge under each streak keeps it visible over bright white cloud.
    buckets.forEach((seg, level) => {
      if (!seg.length) return;
      path(seg);
      ctx.lineWidth = 3.4 * dpr;
      ctx.strokeStyle = `rgba(6, 28, 58, ${[0.1, 0.16, 0.22, 0.28][level]})`;
      ctx.stroke();
      ctx.lineWidth = 1.5 * dpr;
      ctx.strokeStyle = `rgba(120, 220, 255, ${[0.3, 0.5, 0.72, 0.95][level]})`;
      ctx.stroke();
    });
  };
  raf = requestAnimationFrame(frame);

  return () => {
    cancelAnimationFrame(raf);
    map.off('resize', resize);
    map.off('move', clear);
    canvas.remove();
  };
}
