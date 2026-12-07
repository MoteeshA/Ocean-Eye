// Coast coloured by estimated storm-surge height (light blue = small, violet / pink = deadly).

import type { ExpressionSpecification, GeoJSONSource, Map as MapLibreMap } from 'maplibre-gl';

export type SurgeCoastPoint = { latitude: number; longitude: number; surge_m: number };

const COLOR = ['step', ['get', 'm'], '#9fe8ff', 0.5, '#3fc6ff', 1, '#4f7dff', 2, '#b05cff', 3, '#ff4fa3'] as unknown as ExpressionSpecification;

/** Draw (or clear, with an empty list) the surge coast. Call once the map style has loaded. */
export function setSurgeCoast(map: MapLibreMap, points: SurgeCoastPoint[], before?: string) {
  if (typeof map.getSource !== 'function') return;
  const data = {
    type: 'FeatureCollection' as const,
    features: points.map(p => ({ type: 'Feature' as const, properties: { m: p.surge_m }, geometry: { type: 'Point' as const, coordinates: [p.longitude, p.latitude] } })),
  };
  const src = map.getSource('surge-coast') as GeoJSONSource | undefined;
  if (src) { src.setData(data); return; }
  if (!points.length) return;
  const at = before && map.getLayer(before) ? before : undefined;
  map.addSource('surge-coast', { type: 'geojson', data });
  // Zoom may only sit at the top of an expression, so the glow gets its own (wider) curve.
  const m = ['min', ['get', 'm'], 5];
  const size = (k: number) => ['interpolate', ['linear'], ['zoom'], 3, ['*', k, ['+', 1.6, ['*', 0.35, m]]], 6, ['*', k, ['+', 3, ['*', 0.7, m]]], 9, ['*', k, ['+', 6, ['*', 1.4, m]]]] as unknown as ExpressionSpecification;
  const radius = size(1);
  map.addLayer({ id: 'surge-coast-glow', type: 'circle', source: 'surge-coast', paint: { 'circle-color': COLOR, 'circle-radius': size(2.2), 'circle-blur': 1, 'circle-opacity': 0.35 } }, at);
  map.addLayer({ id: 'surge-coast', type: 'circle', source: 'surge-coast', layout: { 'circle-sort-key': ['get', 'm'] }, paint: { 'circle-color': COLOR, 'circle-radius': radius, 'circle-opacity': 0.95, 'circle-stroke-color': 'rgba(6,20,40,0.6)', 'circle-stroke-width': 0.6 } }, at);
}
