import { describe, expect, it } from 'vitest';
import { catalogVector, globeTrackVectors } from './catalogGlobe';

describe('catalog globe geometry',()=>{
  it('aligns east longitudes with the SphereGeometry texture coordinates',()=>{
    expect(catalogVector({latitude:0,longitude:90}).z).toBeCloseTo(-1);
    expect(catalogVector({latitude:0,longitude:-90}).z).toBeCloseTo(1);
  });
  it('draws both dateline directions as short arcs on the sphere',()=>{
    for(const [a,b] of [[179,-179],[-179,179]]){
      const vectors=globeTrackVectors([{latitude:12,longitude:a},{latitude:12,longitude:b}]);
      expect(vectors.length).toBe(2);
      expect(vectors[0].distanceTo(vectors[1])).toBeLessThan(.05);
    }
  });
  it('subdivides longer paths without leaving the globe surface',()=>{
    const vectors=globeTrackVectors([{latitude:0,longitude:170},{latitude:2,longitude:-170}]);
    expect(vectors.length).toBeGreaterThan(2);
    expect(vectors.every(vector=>Math.abs(vector.length()-1.012)<.0001)).toBe(true);
  });
});
