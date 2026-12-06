import { useEffect, useRef } from 'react';
import { Map as MapLibreMap, type GeoJSONSource, type StyleSpecification } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';

type Fix = { latitude: number; longitude: number };
type Horizon = { horizon_hours: number; predicted_latitude: number; predicted_longitude: number; uncertainty?: { p80_radius_km?: number | null } | null };

const STYLE: StyleSpecification = {
  version: 8,
  glyphs: 'https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf',
  sources: {
    base: { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, attribution: 'Esri' },
  },
  layers: [{ id: 'base', type: 'raster', source: 'base' }],
};

function ring(lon: number, lat: number, km: number): [number, number][] {
  const pts: [number, number][] = [];
  for (let i = 0; i <= 48; i++) {
    const a = (i / 48) * Math.PI * 2;
    pts.push([lon + (km / (111.2 * Math.cos((lat * Math.PI) / 180))) * Math.cos(a), lat + (km / 111.2) * Math.sin(a)]);
  }
  return pts;
}

function data(fixes: Fix[], horizons: Horizon[]): GeoJSON.FeatureCollection {
  const sorted = [...horizons].sort((a, b) => a.horizon_hours - b.horizon_hours);
  const last = fixes[fixes.length - 1];
  const features: GeoJSON.Feature[] = [];
  for (const h of sorted) {
    const r = h.uncertainty?.p80_radius_km;
    if (r) features.push({ type: 'Feature', properties: { kind: 'cone' }, geometry: { type: 'Polygon', coordinates: [ring(h.predicted_longitude, h.predicted_latitude, r)] } });
  }
  if (fixes.length > 1) features.push({ type: 'Feature', properties: { kind: 'observed' }, geometry: { type: 'LineString', coordinates: fixes.map(f => [f.longitude, f.latitude]) } });
  if (last && sorted.length) features.push({ type: 'Feature', properties: { kind: 'forecast' }, geometry: { type: 'LineString', coordinates: [[last.longitude, last.latitude], ...sorted.map(h => [h.predicted_longitude, h.predicted_latitude])] } });
  for (const f of fixes) features.push({ type: 'Feature', properties: { kind: 'fix' }, geometry: { type: 'Point', coordinates: [f.longitude, f.latitude] } });
  for (const h of sorted) features.push({ type: 'Feature', properties: { kind: 'point', label: `+${h.horizon_hours}h` }, geometry: { type: 'Point', coordinates: [h.predicted_longitude, h.predicted_latitude] } });
  return { type: 'FeatureCollection', features };
}

function bounds(fixes: Fix[], horizons: Horizon[]): [[number, number], [number, number]] {
  const lons = [...fixes.map(f => f.longitude), ...horizons.map(h => h.predicted_longitude)];
  const lats = [...fixes.map(f => f.latitude), ...horizons.map(h => h.predicted_latitude)];
  return [[Math.min(...lons) - 3, Math.min(...lats) - 3], [Math.max(...lons) + 3, Math.max(...lats) + 3]];
}

/** Input fixes, the AI forecast track and its 80% error circles on a real map. */
export default function TrackForecastMap({ fixes, horizons }: { fixes: Fix[]; horizons: Horizon[] }) {
  const node = useRef<HTMLDivElement | null>(null);
  const map = useRef<MapLibreMap | null>(null);
  const latest = useRef({ fixes, horizons });
  latest.current = { fixes, horizons };

  useEffect(() => {
    if (!node.current) return;
    const m = new MapLibreMap({ container: node.current, style: STYLE, bounds: bounds(fixes, horizons), attributionControl: false, renderWorldCopies: false });
    map.current = m;
    m.on('load', () => {
      const { fixes: f, horizons: h } = latest.current;
      m.addSource('t', { type: 'geojson', data: data(f, h) });
      m.addLayer({ id: 'cone', type: 'fill', source: 't', filter: ['==', ['get', 'kind'], 'cone'], paint: { 'fill-color': '#c58bff', 'fill-opacity': 0.07 } });
      m.addLayer({ id: 'cone-line', type: 'line', source: 't', filter: ['==', ['get', 'kind'], 'cone'], paint: { 'line-color': '#c58bff', 'line-opacity': 0.35, 'line-width': 1 } });
      m.addLayer({ id: 'obs', type: 'line', source: 't', filter: ['==', ['get', 'kind'], 'observed'], paint: { 'line-color': '#eceef1', 'line-width': 2.5 } });
      m.addLayer({ id: 'fc', type: 'line', source: 't', filter: ['==', ['get', 'kind'], 'forecast'], paint: { 'line-color': '#c58bff', 'line-width': 2.2, 'line-dasharray': [1.5, 1.2] } });
      m.addLayer({ id: 'fix', type: 'circle', source: 't', filter: ['==', ['get', 'kind'], 'fix'], paint: { 'circle-radius': 4, 'circle-color': '#eceef1' } });
      m.addLayer({ id: 'pt', type: 'circle', source: 't', filter: ['==', ['get', 'kind'], 'point'], paint: { 'circle-radius': 4.5, 'circle-color': '#c58bff', 'circle-stroke-color': '#0b0d10', 'circle-stroke-width': 1.5 } });
      m.addLayer({ id: 'lbl', type: 'symbol', source: 't', filter: ['==', ['get', 'kind'], 'point'], layout: { 'text-field': ['get', 'label'], 'text-font': ['Noto Sans Regular'], 'text-size': 11, 'text-offset': [0, 1.2], 'text-anchor': 'top' }, paint: { 'text-color': '#eceef1', 'text-halo-color': '#0b0d10', 'text-halo-width': 1.4 } });
    });
    return () => { map.current = null; m.remove(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const m = map.current;
    if (!m || !m.isStyleLoaded()) return;
    (m.getSource('t') as GeoJSONSource | undefined)?.setData(data(fixes, horizons));
    m.fitBounds(bounds(fixes, horizons), { duration: 600 });
  }, [fixes, horizons]);

  return (
    <figure className="track-map">
      <div ref={node} className="track-map-canvas" />
      <figcaption><span><i className="obs" />Input fixes</span><span><i className="fc" />AI forecast</span><span><i className="cone" />80% error circle</span></figcaption>
    </figure>
  );
}
