import { describe, expect, it } from 'vitest';
import type { CatalogDetail, CatalogPoint } from '../components/HistoricalCatalog';
import { buildHistoricalComparison, calculateComparisonMetrics, formatMetric } from './historicalComparison';

const point = (latitude: number, longitude: number, timestamp: string, windKt: number | null = null, pressureHpa: number | null = null): CatalogPoint => ({
  timestamp, latitude, longitude, windKt, pressureHpa, basin: 'NI', subbasin: null, nature: null, reportingAgency: 'WMO', windAveragingPeriod: '10-minute',
});
const storm = (track: CatalogPoint[]): CatalogDetail => ({
  id: '2019116N02090', name: 'FANI', season: 2019, basin: 'NI', basinName: 'North Indian Ocean', basins: ['NI'],
  startTime: track[0]?.timestamp ?? '', endTime: track.at(-1)?.timestamp ?? '', peakWindKt: null, minimumPressureHpa: null,
  pointCount: track.length, domain: 'catalog_historical', source: { provider: 'NOAA/NCEI', dataset: 'IBTrACS', version: 'v04r01', url: 'https://example.invalid' }, track,
});

describe('historical comparison metrics', () => {
  it('calculates observed duration, count and geodesic distance for a normal track', () => {
    const metrics = calculateComparisonMetrics(storm([
      point(0, 0, '2020-01-01T00:00:00Z', 40, 1000),
      point(0, 1, '2020-01-01T06:00:00Z', 55, 990),
    ]));
    expect(metrics.observedDurationHours).toBe(6);
    expect(metrics.observationCount).toBe(2);
    expect(metrics.observedTrackDistanceKm).toBeGreaterThan(110);
    expect(metrics.observedTrackDistanceKm).toBeLessThan(112);
    expect(metrics.peakAvailableWmoWindKt).toBe(55);
    expect(metrics.minimumAvailableWmoPressureHpa).toBe(990);
  });

  it('uses the short dateline arc instead of a near-circumference segment', () => {
    const distance = calculateComparisonMetrics(storm([
      point(0, 179, '2020-01-01T00:00:00Z'),
      point(0, -179, '2020-01-01T06:00:00Z'),
    ])).observedTrackDistanceKm;
    expect(distance).toBeGreaterThan(220);
    expect(distance).toBeLessThan(225);
  });

  it('leaves unavailable metrics null and ignores invalid positions', () => {
    const metrics = calculateComparisonMetrics(storm([
      point(10, 10, '2020-01-01T00:00:00Z'),
      point(100, 10, '2020-01-01T03:00:00Z', 0, 0),
    ]));
    expect(metrics.observedTrackDistanceKm).toBeNull();
    expect(metrics.peakAvailableWmoWindKt).toBe(0);
    expect(metrics.minimumAvailableWmoPressureHpa).toBeNull();
    expect(formatMetric(null, 'km')).toBe('Not available');
  });

  it('stamps an observational source and methodology version without ranking storms', () => {
    const result = buildHistoricalComparison([storm([point(-20, 80, '2020-01-01T00:00:00Z')])]);
    expect(result).toMatchObject({ domain: 'catalog_historical', source: 'IBTrACS', version: 'v04r01', methodologyVersion: '1' });
    expect(result.storms[0].metrics.observedTrackDistanceKm).toBeNull();
    expect(result).not.toHaveProperty('winner');
  });
});
