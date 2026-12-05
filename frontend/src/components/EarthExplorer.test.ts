import { describe, expect, it } from 'vitest';
import * as THREE_ from 'three';
import { facing, toCurrentGlobeStorms, toStaleGlobeStorms, type ValidatedCurrentStorm } from './EarthExplorer';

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

describe('globe orientation', () => {
  it('turns a location toward the camera with north up', () => {
    const toV = (lat: number, lon: number) => { const phi = (90 - lat) * Math.PI / 180, theta = (lon + 180) * Math.PI / 180; return new THREE_.Vector3(-Math.sin(phi) * Math.cos(theta), Math.cos(phi), Math.sin(phi) * Math.sin(theta)); };
    const q = facing(18, 82);
    const centre = toV(18, 82).applyQuaternion(q);
    expect(centre.z).toBeCloseTo(1, 6);
    const north = toV(28, 82).applyQuaternion(q);
    expect(north.y).toBeGreaterThan(0);
    expect(Math.abs(north.x)).toBeLessThan(1e-6);
  });
});
