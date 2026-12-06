import type { GeoJSONSource, Map as MapLibreMap } from 'maplibre-gl';
import { categoryCode, categoryColor, CATEGORY_COLORS, unwrapLongitudes, type LiveStorm } from './liveCyclones';
import { cycloneSymbol } from './cycloneSymbol';

/** Region box as [west, south, east, north]. */
export type Bounds = [number, number, number, number];

export const NORTH_INDIAN_OCEAN_VIEW: Bounds = [-20, -15, 125, 40];

export function stormsInBounds(storms: LiveStorm[], [west, south, east, north]: Bounds): LiveStorm[] {
  return storms.filter(storm => {
    const { latitude, longitude } = storm.current;
    return latitude >= south && latitude <= north && longitude >= west && longitude <= east;
  });
}

const SOURCE = 'oe-live-storms';
const LINES = 'oe-live-storm-lines';
const LAYERS = ['oe-live-track', 'oe-live-official', 'oe-live-ai', 'oe-live-centers'];

type Feature = GeoJSON.Feature<GeoJSON.Geometry, Record<string, unknown>>;

function line(points: { latitude: number; longitude: number }[], kind: string, color: string): Feature | null {
  if (points.length < 2) return null;
  const lons = unwrapLongitudes(points.map(p => p.longitude));
  return {
    type: 'Feature',
    properties: { kind, color },
    geometry: { type: 'LineString', coordinates: points.map((p, i) => [lons[i], p.latitude]) },
  };
}

function features(storms: LiveStorm[]) {
  const lines: Feature[] = [];
  const centers: Feature[] = [];
  for (const storm of storms) {
    const color = categoryColor(storm.current.wind_kt);
    const here = { latitude: storm.current.latitude, longitude: storm.current.longitude };
    const track = line(storm.track, 'track', color);
    if (track) lines.push(track);
    const official = line([here, ...storm.forecast], 'official', '#eceef1');
    if (official) lines.push(official);
    if (storm.ai_track.status === 'AVAILABLE' && storm.ai_track.points?.length) {
      const ai = line([here, ...(storm.ai_track.points ?? [])], 'ai', '#c58bff');
      if (ai) lines.push(ai);
    }
    const code = categoryCode(storm.current.wind_kt);
    centers.push({
      type: 'Feature',
      properties: {
        id: storm.id,
        icon: `oe-cyclone-${code}-${storm.current.latitude < 0 ? 's' : 'n'}`,
        label: `${storm.name.charAt(0)}${storm.name.slice(1).toLowerCase()}`,
        detail: `${storm.current.wind_kt ?? '—'} kt · ${storm.agency.code}`,
      },
      geometry: { type: 'Point', coordinates: [here.longitude, here.latitude] },
    });
  }
  return {
    lines: { type: 'FeatureCollection', features: lines } as GeoJSON.FeatureCollection,
    centers: { type: 'FeatureCollection', features: centers } as GeoJSON.FeatureCollection,
  };
}

function ensureIcons(map: MapLibreMap) {
  for (const code of Object.keys(CATEGORY_COLORS)) {
    for (const hemi of ['n', 's'] as const) {
      const id = `oe-cyclone-${code}-${hemi}`;
      if (map.hasImage(id)) continue;
      const image = cycloneSymbol(CATEGORY_COLORS[code], hemi === 's', 64);
      if (image) map.addImage(id, image, { pixelRatio: 2 });
    }
  }
}

/**
 * Draw live agency storms (observed track, official forecast, Ocean-Eye AI
 * track and a category-coloured cyclone symbol) on any MapLibre map.
 * Idempotent: safe to call again with new data. Call once the style has loaded.
 */
const drawn = new WeakSet<MapLibreMap>();

export function drawLiveStorms(map: MapLibreMap, storms: LiveStorm[], glyphs = true) {
  if (!storms.length && !drawn.has(map)) return;
  ensureIcons(map);
  const data = features(storms);
  const lineSource = map.getSource(LINES) as GeoJSONSource | undefined;
  const centerSource = map.getSource(SOURCE) as GeoJSONSource | undefined;
  if (lineSource && centerSource) {
    lineSource.setData(data.lines);
    centerSource.setData(data.centers);
    for (const id of LAYERS) if (map.getLayer(id)) map.moveLayer(id);
    return;
  }
  drawn.add(map);
  map.addSource(LINES, { type: 'geojson', data: data.lines });
  map.addSource(SOURCE, { type: 'geojson', data: data.centers });
  map.addLayer({
    id: 'oe-live-track', type: 'line', source: LINES, filter: ['==', ['get', 'kind'], 'track'],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': ['get', 'color'], 'line-width': 2.5 },
  });
  map.addLayer({
    id: 'oe-live-official', type: 'line', source: LINES, filter: ['==', ['get', 'kind'], 'official'],
    paint: { 'line-color': '#eceef1', 'line-width': 1.6, 'line-dasharray': [2, 2] },
  });
  map.addLayer({
    id: 'oe-live-ai', type: 'line', source: LINES, filter: ['==', ['get', 'kind'], 'ai'],
    paint: { 'line-color': '#c58bff', 'line-width': 1.8, 'line-dasharray': [1, 1.5] },
  });
  map.addLayer({
    id: 'oe-live-centers', type: 'symbol', source: SOURCE,
    layout: {
      'icon-image': ['get', 'icon'],
      'icon-size': 0.75,
      'icon-allow-overlap': true,
      ...(glyphs ? {
        'text-field': ['format', ['get', 'label'], { 'font-scale': 1 }, '\n', {}, ['get', 'detail'], { 'font-scale': 0.82 }],
        'text-font': ['Noto Sans Bold'],
        'text-size': 12,
        'text-offset': [1.6, 0],
        'text-anchor': 'left',
        'text-justify': 'left',
        'text-allow-overlap': true,
      } : {}),
    },
    paint: { 'text-color': '#eceef1', 'text-halo-color': 'rgba(11,13,16,0.9)', 'text-halo-width': 1.4 },
  });
}

export const LIVE_STORM_CLICK_LAYER = 'oe-live-centers';
