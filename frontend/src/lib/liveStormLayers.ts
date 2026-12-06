import type { GeoJSONSource, Map as MapLibreMap, Marker } from 'maplibre-gl';
import { addCometTrack, addDottedForecast, categoryShort, stormMarker } from './oceanStyle';
import { categoryCode, categoryColor, unwrapLongitudes, type LiveStorm } from './liveCyclones';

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
const LAYERS = ['oe-live-track-glow', 'oe-live-track', 'oe-live-official-glow', 'oe-live-official', 'oe-live-ai', 'oe-live-centers'];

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
    const track = line([...storm.track, here], 'track', color);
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

/**
 * Draw live agency storms (observed track, official forecast, Ocean-Eye AI
 * track and a spinning eye-ring marker) on any MapLibre map, in the shared ocean style.
 * Idempotent: safe to call again with new data. Call once the style has loaded.
 */
const drawn = new WeakSet<MapLibreMap>();

export function drawLiveStorms(map: MapLibreMap, storms: LiveStorm[], glyphs = true) {
  if (!storms.length && !drawn.has(map)) return;
  const data = features(storms);
  const lineSource = map.getSource(LINES) as GeoJSONSource | undefined;
  const centerSource = map.getSource(SOURCE) as GeoJSONSource | undefined;
  if (lineSource && centerSource) {
    lineSource.setData(data.lines);
    centerSource.setData(data.centers);
    for (const id of LAYERS) if (map.getLayer(id)) map.moveLayer(id);
    placeMarkers(map, storms, glyphs);
    return;
  }
  drawn.add(map);
  map.addSource(LINES, { type: 'geojson', data: data.lines, lineMetrics: true });
  map.addSource(SOURCE, { type: 'geojson', data: data.centers });
  addCometTrack(map, 'oe-live-track', LINES, ['==', ['get', 'kind'], 'track'], 2.8);
  addDottedForecast(map, 'oe-live-official', LINES, ['==', ['get', 'kind'], 'official'], 2.8);
  map.addLayer({
    id: 'oe-live-ai', type: 'line', source: LINES, filter: ['==', ['get', 'kind'], 'ai'],
    paint: { 'line-color': '#c58bff', 'line-width': 1.6, 'line-opacity': 0.85 },
  });
  // Invisible hit target for clicks; the visible symbol is the eye-ring marker.
  map.addLayer({
    id: 'oe-live-centers', type: 'circle', source: SOURCE,
    paint: { 'circle-radius': 14, 'circle-opacity': 0 },
  });
  placeMarkers(map, storms, glyphs);
}

const markersOn = new WeakMap<MapLibreMap, (Marker | null)[]>();

function placeMarkers(map: MapLibreMap, storms: LiveStorm[], labels: boolean) {
  for (const m of markersOn.get(map) ?? []) m?.remove();
  markersOn.set(map, storms.map(storm => stormMarker(map, {
    latitude: storm.current.latitude, longitude: storm.current.longitude, windKt: storm.current.wind_kt,
    title: labels ? `${storm.name.charAt(0)}${storm.name.slice(1).toLowerCase()}` : undefined,
    subtitle: `${categoryShort(storm.current.wind_kt)} · ${storm.current.wind_kt ?? '–'} kt · ${storm.agency.code}`,
    faded: storm.final_warning, pulse: !storm.final_warning,
  })));
}

export const LIVE_STORM_CLICK_LAYER = 'oe-live-centers';
