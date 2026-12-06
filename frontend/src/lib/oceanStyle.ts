// Ocean-Eye's shared map look, used by the Live, Historical and Indian Ocean maps:
// NASA Blue Marble sea floor under everything, a glowing comet-tail past track, a glowing
// line of round dots for forecasts (that can flow forward), and a spinning eye-ring marker
// with a name pill in place of the old coloured cyclone icon.

import { Marker, type ExpressionSpecification, type FilterSpecification, type Map as MapLibreMap } from 'maplibre-gl';
import { categoryCode } from './liveCyclones';
import './oceanStyle.css';

export const RELIEF_TILES =
  'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/2004-08-01/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg';

export const RELIEF_PAINT = { 'raster-brightness-max': 0.9, 'raster-saturation': 0.25, 'raster-contrast': 0.05 } as const;

/** True unless the person switched animations off (Live page Layers menu) or asked their device for less motion. */
export function motionOn(): boolean {
  try {
    const saved = localStorage.getItem('oe-motion');
    if (saved != null) return saved === '1';
    return !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return true;
  }
}

/** Lay the Blue Marble ocean under a vector basemap and hide its flat water and land fills. */
export function addOceanRelief(map: MapLibreMap) {
  if (map.getSource('ocean-relief')) return;
  const layers = map.getStyle().layers ?? [];
  const first = layers.find(l => l.type !== 'background')?.id;
  map.addSource('ocean-relief', { type: 'raster', tiles: [RELIEF_TILES], tileSize: 256, maxzoom: 8, attribution: 'NASA Blue Marble' });
  map.addLayer({ id: 'ocean-relief', type: 'raster', source: 'ocean-relief', paint: { ...RELIEF_PAINT } }, first);
  for (const layer of layers) {
    if (layer.type === 'fill') map.setLayoutProperty(layer.id, 'visibility', 'none');
    if (layer.type === 'symbol' && /road|highway|poi|aeroway|oneway|place_(other|suburb|village|town)/.test(layer.id)) {
      map.setLayoutProperty(layer.id, 'visibility', 'none');
    }
  }
}

/** Ice-blue comet tail along a line (needs a GeoJSON source with lineMetrics: true; oldest point first). */
export const COMET_TAIL = [
  'interpolate', ['linear'], ['line-progress'],
  0, 'rgba(95,212,255,0)', 0.3, 'rgba(95,212,255,0.35)', 0.8, 'rgba(95,212,255,0.95)', 1, '#eafbff',
] as unknown as ExpressionSpecification;

export function addCometTrack(map: MapLibreMap, id: string, source: string, filter?: FilterSpecification, width = 3.2, before?: string) {
  const f = filter ? { filter } : {};
  map.addLayer({ id: `${id}-glow`, type: 'line', source, ...f, layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-gradient': COMET_TAIL, 'line-width': width * 4.2, 'line-blur': 9, 'line-opacity': 0.45 } }, before);
  map.addLayer({ id, type: 'line', source, ...f, layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-gradient': COMET_TAIL, 'line-width': width } }, before);
}

export const DOTS = [0, 2.2];

/** White glowing dotted forecast line. */
export function addDottedForecast(map: MapLibreMap, id: string, source: string, filter?: FilterSpecification, width = 3.2, color = '#ffffff') {
  const f = filter ? { filter } : {};
  map.addLayer({ id: `${id}-glow`, type: 'line', source, ...f, layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': color, 'line-width': width * 2.6, 'line-blur': 7, 'line-opacity': 0.22 } });
  map.addLayer({ id, type: 'line', source, ...f, layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': color, 'line-width': width, 'line-dasharray': DOTS, 'line-opacity': 0.95 } });
}

/** Make dotted lines' dots flow forward. Returns a stop function. */
export function flowDots(map: MapLibreMap, layerIds: string[]): () => void {
  const steps = Array.from({ length: 11 }, (_, i) => { const s = (i / 11) * 2.2; return s === 0 ? DOTS : [0, s, 0, 2.2 - s]; });
  let i = 0;
  const t = window.setInterval(() => {
    i = (i + 1) % steps.length;
    for (const id of layerIds) if (map.getLayer(id)) map.setPaintProperty(id, 'line-dasharray', steps[i]);
  }, 90);
  return () => {
    window.clearInterval(t);
    for (const id of layerIds) if (map.getLayer(id)) map.setPaintProperty(id, 'line-dasharray', DOTS);
  };
}

export type StormMarkerOptions = {
  latitude: number;
  longitude: number;
  windKt: number | null;
  title?: string;
  subtitle?: string;
  selected?: boolean;
  dim?: boolean;
  faded?: boolean;
  pulse?: boolean;
  still?: boolean;
  onClick?: () => void;
};

export function categoryShort(windKt: number | null): string {
  const code = categoryCode(windKt);
  return code.startsWith('C') ? `Cat ${code.slice(1)}` : code;
}

/** Spinning eye ring (turns the storm's own way for its hemisphere) with an optional name pill. */
export function stormMarker(map: MapLibreMap, o: StormMarkerOptions): Marker | null {
  if (typeof map.getCanvasContainer !== 'function') return null; // test doubles without a DOM map
  const el = document.createElement('div');
  el.className = ['lc-storm', o.selected && 'selected', o.dim && 'dim', o.faded && 'final', (o.still ?? !motionOn()) && 'still'].filter(Boolean).join(' ');
  el.style.setProperty('--spin', `${Math.max(1.4, 6 - (o.windKt ?? 30) / 30).toFixed(2)}s`);
  el.style.setProperty('--dir', o.latitude < 0 ? 'normal' : 'reverse');
  el.innerHTML = `${o.pulse ? '<i class="lc-storm-pulse"></i>' : ''}<span class="lc-storm-ring"></span><span class="lc-storm-eye"></span>`;
  if (o.title) {
    const label = document.createElement('span');
    label.className = 'lc-storm-label';
    const b = document.createElement('b');
    b.textContent = o.title;
    label.appendChild(b);
    if (o.subtitle) {
      const small = document.createElement('small');
      small.textContent = o.subtitle;
      label.appendChild(small);
    }
    el.appendChild(label);
  }
  el.setAttribute('aria-hidden', 'true');
  if (o.onClick) el.addEventListener('click', e => { e.stopPropagation(); o.onClick!(); });
  return new Marker({ element: el }).setLngLat([o.longitude, o.latitude]).addTo(map);
}

/** Fold MapLibre's credits into its small "i" button instead of a bar across the map. */
export function collapseAttribution(map: MapLibreMap) {
  if (typeof map.getContainer !== 'function') return;
  map.getContainer().querySelectorAll('.maplibregl-ctrl-attrib.maplibregl-compact-show').forEach(el => el.classList.remove('maplibregl-compact-show'));
  map.getContainer().querySelectorAll('.maplibregl-ctrl-attrib[open]').forEach(el => el.removeAttribute('open'));
}
