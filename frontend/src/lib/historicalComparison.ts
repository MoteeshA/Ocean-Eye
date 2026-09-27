import type { CatalogDetail, CatalogPoint } from '../components/HistoricalCatalog';

export const COMPARISON_METHODOLOGY_VERSION = '1';
const EARTH_RADIUS_KM = 6371.0088;

export type ComparisonMetrics = {
  firstTime: string | null;
  lastTime: string | null;
  observedDurationHours: number | null;
  observedTrackDistanceKm: number | null;
  peakAvailableWmoWindKt: number | null;
  minimumAvailableWmoPressureHpa: number | null;
  observationCount: number;
};

const validPosition = (point: CatalogPoint) =>
  Number.isFinite(point.latitude) && Math.abs(point.latitude) <= 90 &&
  Number.isFinite(point.longitude) && Math.abs(point.longitude) <= 180;

function haversine(a: CatalogPoint, b: CatalogPoint): number {
  const radians = (degrees: number) => degrees * Math.PI / 180;
  const lat1 = radians(a.latitude), lat2 = radians(b.latitude);
  const dLat = lat2 - lat1;
  // Normalize the angular difference so a dateline crossing uses the short arc.
  const dLon = radians((((b.longitude - a.longitude) + 540) % 360) - 180);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(Math.min(1, h)));
}

export function calculateComparisonMetrics(storm: CatalogDetail): ComparisonMetrics {
  const track = storm.track;
  const firstTime = Number.isFinite(Date.parse(track[0]?.timestamp ?? '')) ? track[0].timestamp : null;
  const last = track.at(-1);
  const lastTime = last && Number.isFinite(Date.parse(last.timestamp)) ? last.timestamp : null;
  const elapsed = firstTime && lastTime ? (Date.parse(lastTime) - Date.parse(firstTime)) / 3_600_000 : NaN;
  const validPoints = track.filter(validPosition);
  const distance = validPoints.length >= 2
    ? validPoints.slice(1).reduce((sum, point, index) => sum + haversine(validPoints[index], point), 0)
    : null;
  const winds = track.map(point => point.windKt).filter((value): value is number => value !== null && Number.isFinite(value) && value >= 0);
  const pressures = track.map(point => point.pressureHpa).filter((value): value is number => value !== null && Number.isFinite(value) && value > 0);
  return {
    firstTime,
    lastTime,
    observedDurationHours: Number.isFinite(elapsed) && elapsed >= 0 ? elapsed : null,
    observedTrackDistanceKm: distance,
    peakAvailableWmoWindKt: winds.length ? Math.max(...winds) : null,
    minimumAvailableWmoPressureHpa: pressures.length ? Math.min(...pressures) : null,
    observationCount: track.length,
  };
}

export function buildHistoricalComparison(storms: CatalogDetail[]) {
  return {
    domain: 'catalog_historical' as const,
    source: 'IBTrACS',
    version: 'v04r01',
    methodologyVersion: COMPARISON_METHODOLOGY_VERSION,
    storms: storms.map(storm => ({ ...storm, metrics: calculateComparisonMetrics(storm) })),
  };
}

export const formatMetric = (value: number | null, unit = '') =>
  value === null || !Number.isFinite(value) ? 'Not available' : `${Number.isInteger(value) ? value : value.toFixed(1)}${unit ? ` ${unit}` : ''}`;
