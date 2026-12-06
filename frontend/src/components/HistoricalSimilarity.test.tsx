import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import HistoricalSimilarity from './HistoricalSimilarity';
import type { ValidatedCurrentStorm } from './EarthExplorer';

const { apiMock } = vi.hoisted(() => ({ apiMock: vi.fn() }));
vi.mock('../lib/api', () => ({ api: apiMock, pathPart: (value: string) => encodeURIComponent(value) }));
vi.mock('maplibre-gl', () => ({
  Map: class {
    sources = new globalThis.Map<string, { setData: ReturnType<typeof vi.fn> }>();
    addControl() {}
    addSource(id: string) { this.sources.set(id, { setData: vi.fn() }); }
    addLayer() {}
    once(_event: string, callback: () => void) { callback(); }
    getSource(id: string) { return this.sources.get(id); }
    fitBounds() {}
    remove() {}
  },
  NavigationControl: class {},
  AttributionControl: class {},
  LngLatBounds: class { extend() { return this; } },
}));

afterEach(() => { cleanup(); apiMock.mockReset(); });

const storm = { id: 'imd:fix-1', name: 'Depression', classification: 'DEPRESSION', basin: 'Bay of Bengal',
  latitude: 18, longitude: 85, status: 'CURRENT', source_status: 'VALIDATED' } as ValidatedCurrentStorm;
const result = { historicalStormId: '2019116N02090', historicalStormName: 'FANI', season: 2019, basin: 'North Indian Ocean',
  matchedObservationIndex: 12, matchedObservationTime: '2019-04-28T00:00:00Z', latitude: 18.4, longitude: 84.8,
  windKt: null, pressureHpa: null, reportingAgency: 'IMD', windAveragingPeriod: null,
  evidence: { sameBasin: true, positionDistanceKm: 61, seasonalDifferenceDays: 3, windDifferenceKt: null, headingDifferenceDeg: null },
  featuresUsed: ['same basin', 'geographic position', 'seasonal timing'], methodologyVersion: '1' };
const available = { status: 'AVAILABLE', reason: null, current: { stormName: 'Depression', classification: 'DEPRESSION', basin: 'Bay of Bengal',
  observationTime: '2026-09-25T06:00:00Z', latitude: 18, longitude: 85, wind: null,
  sourceAgency: 'India Meteorological Department / RSMC New Delhi', sourceUrl: 'https://rsmcnewdelhi.imd.gov.in/', ageSeconds: 1200, freshness: 'CURRENT' },
  results: [result], methodologyVersion: '1', queryDurationMs: 20,
  disclaimer: 'Historical similarity is not a forecast. Similar past observations do not mean the current cyclone will follow the same track, intensity evolution, or impacts.' };

describe('historical observation similarity', () => {
  it('shows official evidence, a non-forecast disclaimer, and the matched replay link', async () => {
    apiMock.mockResolvedValueOnce(available).mockResolvedValueOnce({ track: [
      { timestamp: '2019-04-27T18:00:00Z', latitude: 18, longitude: 84 },
      { timestamp: result.matchedObservationTime, latitude: result.latitude, longitude: result.longitude },
    ] });
    render(<HistoricalSimilarity storm={storm} onClose={() => {}}/>);
    expect(await screen.findByText('FANI · 2019')).toBeInTheDocument();
    expect(screen.getByText(/Based on latest validated official observation/)).toBeInTheDocument();
    expect(screen.getByText(/Historical similarity is not a forecast/)).toBeInTheDocument();
    expect(screen.getByText(/61 km away · 3 days apart/)).toBeInTheDocument();
    expect(screen.getByText(/wind not reported · pressure not reported/)).toBeInTheDocument();
    const replay = screen.getByRole('link', { name: /Open Historical Replay/ });
    expect(replay.getAttribute('href')).toBe('/?catalog=2019116N02090&fix=12');
    await waitFor(() => expect(apiMock).toHaveBeenCalledTimes(2));
    expect(apiMock.mock.calls[0][0]).toContain('system_id=imd%3Afix-1');
  });

  it('keeps unavailable states empty and explicit', async () => {
    apiMock.mockResolvedValueOnce({ status: 'UNAVAILABLE', reason: 'Observation is stale.', current: null, results: [], methodologyVersion: '1', disclaimer: 'Historical similarity is not a forecast.' });
    render(<HistoricalSimilarity storm={storm} onClose={() => {}}/>);
    expect(await screen.findByText('Observation is stale.')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Open Historical Replay/ })).toBeNull();
  });

  it('closes with Escape', async () => {
    apiMock.mockResolvedValueOnce({ status: 'UNAVAILABLE', reason: 'No current official fix.', current: null, results: [], methodologyVersion: '1', disclaimer: 'Historical similarity is not a forecast.' });
    const onClose = vi.fn();
    render(<HistoricalSimilarity storm={storm} onClose={onClose}/>);
    await screen.findByText('No current official fix.');
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledOnce();
  });
});
