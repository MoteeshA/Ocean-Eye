import { describe, expect, it } from 'vitest';
import { categoryCode, compass, formatLatLon, unwrapLongitudes, warningSchedule, windRadiiRing } from './liveCyclones';
import { toLiveGlobeStorms } from './useLiveGlobeStorms';
import type { LiveFeed, LiveStorm } from './liveCyclones';

describe('live cyclone helpers', () => {
  it('maps one-minute winds to Saffir-Simpson categories', () => {
    expect(categoryCode(null)).toBe('UNK');
    expect(categoryCode(30)).toBe('TD');
    expect(categoryCode(34)).toBe('TS');
    expect(categoryCode(80)).toBe('C1');
    expect(categoryCode(96)).toBe('C3');
    expect(categoryCode(140)).toBe('C5');
  });

  it('unwraps longitudes so dateline tracks stay continuous', () => {
    expect(unwrapLongitudes([179.9, -179.6, -178.0])).toEqual([179.9, 180.4, 182]);
    expect(unwrapLongitudes([-179.6], 169)).toEqual([180.4]);
  });

  it('formats positions and compass directions', () => {
    expect(formatLatLon(-5.2, 87.1)).toBe('5.2°S 87.1°E');
    expect(formatLatLon(10, 190)).toBe('10.0°N 170.0°W');
    expect(compass(295)).toBe('WNW');
    expect(compass(null)).toBe('—');
  });

  it('builds a closed wind-radii ring and skips empty radii', () => {
    const ring = windRadiiRing(-5.2, 87.1, { ne: 35, se: 35, sw: 35, nw: 30 });
    expect(ring).not.toBeNull();
    expect(ring![0]).toEqual(ring![ring!.length - 1]);
    expect(windRadiiRing(0, 0, { ne: 0, se: 0, sw: 0, nw: 0 })).toBeNull();
  });

  it('turns active storms into globe markers and drops final warnings', () => {
    const storm = {
      id: 'jtwc-05s-2026', name: 'BERTRAND', code: '05S', final_warning: false,
      basin: { code: 'SH', label: 'South Indian Ocean' },
      agency: { code: 'JTWC', name: 'Joint Typhoon Warning Center', url: '' },
      current: { time: '2026-12-04T18:00:00Z', latitude: -5.2, longitude: 87.1, wind_kt: 80 },
      track: [{ time: '2026-12-04T12:00:00Z', latitude: -5.4, longitude: 87.5, wind_kt: 85 }],
      category: { code: 'C1', label: 'Category 1 cyclone', rank: 1, term: 'Cyclone' },
      freshness: { status: 'FRESH', age_hours: 3 },
    } as unknown as LiveStorm;
    const feed = { storms: [storm, { ...storm, id: 'x', final_warning: true }] } as unknown as LiveFeed;
    const markers = toLiveGlobeStorms(feed);
    expect(markers).toHaveLength(1);
    expect(markers[0].id).toBe('live:jtwc-05s-2026');
    expect(markers[0].category).toBe('TROPICAL_CYCLONE');
    expect(markers[0].track).toHaveLength(1);
    expect(markers[0].wind_kt).toBe(80);
    expect(markers[0].region).toBe('South Indian Ocean');
  });
});

describe('warning schedule', () => {
  const base = { agency: { code: 'JTWC', name: '', url: '' }, basin: { code: 'S', label: '' }, current: { time: '2026-12-06T06:00:00Z' } };
  it('reads the JTWC issue time and expects the next one 12 h later outside the West Pacific', () => {
    const s = warningSchedule({ ...base, issued: '06/0900Z' } as unknown as LiveStorm, new Date('2026-12-06T10:00:00Z'));
    expect(s.issued?.toISOString()).toBe('2026-12-06T09:00:00.000Z');
    expect(s.next.toISOString()).toBe('2026-12-06T21:00:00.000Z');
  });
  it('uses 6 h for the West Pacific and NHC, and handles a month boundary', () => {
    const wp = warningSchedule({ ...base, basin: { code: 'W', label: '' }, issued: '31/2100Z', current: { time: '2027-01-01T18:00:00Z' } } as unknown as LiveStorm, new Date('2026-12-31T22:00:00Z'));
    expect(wp.issued?.toISOString()).toBe('2026-12-31T21:00:00.000Z');
    expect(wp.next.toISOString()).toBe('2027-01-01T03:00:00.000Z');
    const nhc = warningSchedule({ ...base, agency: { code: 'NHC', name: '', url: '' }, issued: null } as unknown as LiveStorm, new Date('2026-12-06T10:00:00Z'));
    expect(nhc.issued?.toISOString()).toBe('2026-12-06T09:00:00.000Z');
    expect(nhc.next.toISOString()).toBe('2026-12-06T15:00:00.000Z');
  });
});
