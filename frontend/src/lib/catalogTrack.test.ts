import { describe, expect, it } from 'vitest';
import { longitudeNear, mapTrackSegments, shortestLongitude, wrappedLongitude } from './catalogTrack';

describe('IBTrACS catalog display geometry', () => {
  it('normalizes the source 0–360 longitude convention without changing source values', () => {
    expect(wrappedLongitude(180.7)).toBeCloseTo(-179.3);
    expect(wrappedLongitude(90.7)).toBeCloseTo(90.7);
  });

  it('splits a real Peni-style dateline crossing instead of drawing across the world', () => {
    const points = [
      {longitude:178.9,latitude:-13}, {longitude:179.9,latitude:-13.5},
      {longitude:180.7,latitude:-14}, {longitude:181.2,latitude:-14.5},
    ];
    const segments = mapTrackSegments(points);
    expect(segments).toHaveLength(2);
    expect(segments.flatMap(segment=>segment.slice(1).map((point,i)=>Math.abs(point[0]-segment[i][0]))).every(delta=>delta<=180)).toBe(true);
    expect(segments[1][0][0]).toBeCloseTo(-179.3);
  });

  it('interpolates along the short arc in both dateline directions', () => {
    expect(shortestLongitude(170,175,.5)).toBeCloseTo(172.5);
    expect(Math.abs(shortestLongitude(179,-179,.5))).toBeCloseTo(180);
    expect(Math.abs(shortestLongitude(-179,179,.5))).toBeCloseTo(180);
  });

  it('fits a dateline storm to a short geographic extent', () => {
    const near = [179.9,180.7,189.5].map(lon=>longitudeNear(-170.5,lon));
    expect(Math.max(...near)-Math.min(...near)).toBeLessThan(20);
  });
});
