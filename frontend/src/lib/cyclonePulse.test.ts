import { describe, expect, it } from 'vitest';
import { buildCyclonePulse } from './cyclonePulse';
import type { ValidatedCurrentStorm } from '../components/EarthExplorer';

const fix: ValidatedCurrentStorm = {
  id: 'imd:one', name: 'Example', classification: 'DEPRESSION', category: 'TROPICAL_DEPRESSION',
  latitude: 18, longitude: 86, observation_time: '2026-09-25T06:00:00Z',
  pressure_hpa: null, max_wind: null, basin: 'Bay of Bengal', source_status: 'VALIDATED', status: 'CURRENT',
};

describe('Cyclone Pulse view model', () => {
  it('counts one or multiple validated current fixes and keeps source times distinct', () => {
    const model = buildCyclonePulse({ status: 'AVAILABLE', systems: [fix, { ...fix, id: 'imd:two', observation_time: '2026-09-25T09:00:00Z' }], lastSuccessfulRetrieval: '2026-09-25T09:10:00Z', lastCheck: '2026-09-25T09:11:00Z' });
    expect(model.providerState).toBe('current');
    expect(model.activeSystems).toHaveLength(2);
    expect(model.latestOfficialObservation).toBe('2026-09-25T09:00:00Z');
    expect(model.lastSuccessfulRetrieval).toBe('2026-09-25T09:10:00Z');
    expect(model.lastCheck).toBe('2026-09-25T09:11:00Z');
  });

  it('excludes stale fixes from the active count and says last-known', () => {
    const stale = { ...fix, status: 'STALE' as const };
    const model = buildCyclonePulse({ status: 'STALE', systems: [], lastKnownSystems: [stale] });
    expect(model.providerState).toBe('stale');
    expect(model.activeSystems).toEqual([]);
    expect(model.staleSystems).toEqual([stale]);
    expect(model.latestOfficialObservation).toBe(stale.observation_time);
  });

  it('only reports no active when the provider successfully confirms an empty result', () => {
    expect(buildCyclonePulse({ status: 'AVAILABLE', systems: [] }).providerState).toBe('no_active');
    const unavailable = buildCyclonePulse({ status: 'PROVIDER_UNAVAILABLE', systems: [] });
    expect(unavailable.providerState).toBe('unavailable');
    expect(unavailable.activeSystems).toEqual([]);
  });

  it('does not keep an old current state active after a provider failure', () => {
    const unavailable = buildCyclonePulse({ status: 'PROVIDER_UNAVAILABLE', systems: [fix], lastSuccessfulRetrieval: '2026-09-25T06:05:00Z', latestOfficialObservation: fix.observation_time });
    expect(unavailable.providerState).toBe('unavailable');
    expect(unavailable.activeSystems).toEqual([]);
    expect(unavailable.lastSuccessfulRetrieval).toBe('2026-09-25T06:05:00Z');
    expect(unavailable.latestOfficialObservation).toBe(fix.observation_time);
  });

  it('uses cached active fixes only when their source freshness remains CURRENT or AGING', () => {
    const model = buildCyclonePulse({ status: 'AVAILABLE', cacheStatus: 'CACHED', systems: [{ ...fix, status: 'AGING' }] });
    expect(model.providerState).toBe('cached');
    expect(model.activeSystems).toEqual([{ ...fix, status: 'AGING' }]);
    const unknownAge = buildCyclonePulse({ status: 'AVAILABLE', cacheStatus: 'CACHED', systems: [{ ...fix, status: undefined }] });
    expect(unknownAge.activeSystems).toEqual([]);
    const staleFeed = buildCyclonePulse({ status: 'STALE', cacheStatus: 'STALE_CACHE', systems: [{ ...fix, status: 'AGING' }] });
    expect(staleFeed.activeSystems).toEqual([]);
  });

  it('preserves cached state without converting stale observations into current fixes', () => {
    const stale = { ...fix, status: 'STALE' as const };
    const model = buildCyclonePulse({ status: 'STALE', systems: [], lastKnownSystems: [stale], cacheStatus: 'STALE_CACHE', lastSuccessfulRetrieval: '2026-09-25T06:05:00Z' });
    expect(model.providerState).toBe('cached');
    expect(model.activeSystems).toEqual([]);
    expect(model.staleSystems).toHaveLength(1);
    expect(model.lastSuccessfulRetrieval).toBe('2026-09-25T06:05:00Z');
  });

  it('does not count unvalidated systems or fill missing measurements with zero', () => {
    const model = buildCyclonePulse({ status: 'AVAILABLE', systems: [{ ...fix, source_status: 'EXPERIMENTAL' }] });
    expect(model.providerState).toBe('no_active');
    expect(model.activeSystems).toEqual([]);
    expect(fix.max_wind).toBeNull();
    expect(fix.pressure_hpa).toBeNull();
  });

  it('keeps the monitored scope and provider authority explicit', () => {
    expect(buildCyclonePulse({ status: 'CHECKING', systems: [] })).toMatchObject({ scope: { label: 'North Indian Ocean', authority: 'IMD / RSMC New Delhi' }, providerState: 'checking' });
  });
});
