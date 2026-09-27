import { describe, expect, it } from 'vitest';
import { toCurrentGlobeStorms, toStaleGlobeStorms, type ValidatedCurrentStorm } from './EarthExplorer';

const fix: ValidatedCurrentStorm = {
  id: 'imd-1', name: 'Test system', latitude: 18, longitude: 86,
  pressure_hpa: null, basin: 'North Indian Ocean', source_status: 'VALIDATED',
  status: 'CURRENT', observation_time: '2026-09-25T06:00:00Z',
};

describe('globe evidence domains', () => {
  it('shows only validated fresh fixes as current observations', () => {
    expect(toCurrentGlobeStorms([fix])[0]).toMatchObject({
      domain: 'OFFICIAL_CURRENT_FIX', kind: 'current', timestamp: fix.observation_time,
    });
    expect(toCurrentGlobeStorms([{ ...fix, source_status: 'CHECKING' }])).toEqual([]);
    expect(toCurrentGlobeStorms([{ ...fix, status: 'STALE' }])).toEqual([]);
  });

  it('labels last-known positions separately from current fixes', () => {
    expect(toStaleGlobeStorms([fix])[0]).toMatchObject({
      domain: 'LAST_KNOWN_OFFICIAL_FIX', status: 'STALE',
    });
  });
});
