import { describe, expect, it } from 'vitest';
import { closestApproaches } from './landThreat';
import type { LiveStorm } from './liveCyclones';

const storm = (forecast: [number, number, number][]): LiveStorm => ({
  current: { time: '2026-12-06T00:00:00Z', latitude: 15, longitude: 87, wind_kt: 80 },
  forecast: forecast.map(([tau_hours, latitude, longitude]) => ({ tau_hours, latitude, longitude, valid_time: '', wind_kt: 100 })),
} as unknown as LiveStorm);

describe('closestApproaches', () => {
  it('finds coastal places on the forecast track, nearest first, with timing', () => {
    const { hits } = closestApproaches(storm([[24, 18, 86], [48, 20.3, 85.8]]));
    expect(hits[0].name).toMatch(/Bhubaneswar|Puri/);
    expect(hits[0].distance_km).toBeLessThan(60);
    expect(hits[0].hours).toBeGreaterThan(36);
    expect(hits[0].wind_kt).toBe(100);
    expect(hits.map(h => h.distance_km)).toEqual([...hits.map(h => h.distance_km)].sort((a, b) => a - b));
  });

  it('reports the nearest place when nothing is close', () => {
    const far = { ...storm([[24, -40, 90]]), current: { time: '2026-12-06T00:00:00Z', latitude: -38, longitude: 90, wind_kt: 40 } } as unknown as LiveStorm;
    const { hits, nearest } = closestApproaches(far);
    expect(hits).toHaveLength(0);
    expect(nearest?.distance_km).toBeGreaterThan(600);
  });

  it('handles tracks crossing the antimeridian', () => {
    const s = { ...storm([[24, -18, -179.5]]), current: { time: '2026-12-06T00:00:00Z', latitude: -18, longitude: 178.6, wind_kt: 60 } } as unknown as LiveStorm;
    expect(closestApproaches(s).hits[0].name).toMatch(/Suva|Nadi/);
  });
});

import { impactAt } from './landThreat';

describe('impactAt', () => {
  it('reports arrival of gale winds and a high surge risk for a direct hit', () => {
    const s = { current: { time: '2026-12-06T00:00:00Z', latitude: 17, longitude: 86.5, wind_kt: 110, wind_radii_nm: { '34': { ne: 100, se: 100, sw: 80, nw: 80 }, '64': { ne: 30, se: 30, sw: 25, nw: 25 } } },
      forecast: [{ tau_hours: 24, latitude: 19.81, longitude: 85.83, wind_kt: 105, valid_time: '' }] } as unknown as LiveStorm;
    const im = impactAt(s, 19.81, 85.83);
    expect(im.closest_km).toBeLessThan(5);
    expect(im.closest_hours).toBe(24);
    expect(im.gale_hours).not.toBeNull();
    expect(im.gale_hours!).toBeLessThan(24);
    expect(im.surge).toBe('Extreme');
  });
});
