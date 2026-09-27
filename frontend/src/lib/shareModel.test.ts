import { describe, expect, it } from 'vitest';
import type { CatalogDetail, CatalogPoint } from '../components/HistoricalCatalog';
import type { ValidatedCurrentStorm } from '../components/EarthExplorer';
import { catalogShareModel, forecastShareModel, officialAdvisoryUrl, officialShareModel, researchShareModel, shareSummary } from './shareModel';

const base='https://cyclora.example/?old=1#fragment';
const official:ValidatedCurrentStorm={id:'imd:one',name:null,classification:'Depression',latitude:20.1,longitude:82.2,pressure_hpa:null,basin:'North Indian Ocean',source_status:'VALIDATED',provider:'IMD / RSMC New Delhi',source_url:'https://mausam.imd.gov.in/advisory.pdf',status:'CURRENT',observation_time:'2026-09-25T06:00:00Z'};

describe('provenance-safe sharing',()=>{
  it('builds a historical permalink with missing values left unavailable',()=>{
    const storm={id:'2019116N02090',name:'FANI',source:{version:'v04r01',url:'https://www.ncei.noaa.gov/products/international-best-track-archive'}} as CatalogDetail;
    const point={timestamp:'2019-04-28T00:00:00Z',latitude:4.2,longitude:88.4,windKt:null,pressureHpa:null,reportingAgency:'IMD'} as CatalogPoint;
    const model=catalogShareModel(storm,point,3,base);
    expect(model.canonicalUrl).toBe('https://cyclora.example/?catalog=2019116N02090&fix=3');
    expect(model.windText).toBe('Not available');
    expect(model.pressureText).toBe('Not available');
    expect(model.statusLabel).toBe('HISTORICAL ARCHIVE');
    expect(model.sourceLabel).toContain('IMD');
  });
  it('distinguishes current from last-known and preserves official source',()=>{
    const current=officialShareModel(official,base);
    expect(current.domain).toBe('OFFICIAL_CURRENT');
    expect(current.canonicalUrl).toBe('https://cyclora.example/?nrt=imd%3Aone');
    expect(current.windText).toBe('Not available');
    expect(current.sourceUrl).toBe(official.source_url);
    const stale=officialShareModel({...official,status:'STALE'},base);
    expect(stale.domain).toBe('OFFICIAL_LAST_KNOWN');
    expect(stale.disclaimer).toContain('current position');
    expect(stale.timeLabel).toBe('Last official observation');
  });
  it('keeps official forecast valid time separate from the observed time',()=>{
    const model=forecastShareModel(official,{valid_time:'2026-09-25T12:00:00Z',latitude:21,longitude:83,classification:'Depression'},base);
    expect(model.domain).toBe('OFFICIAL_FORECAST');
    expect(model.timeLabel).toBe('Forecast valid');
    expect(model.time).toBe('2026-09-25T12:00:00Z');
    expect(model.canonicalUrl).toContain('forecast=2026-09-25T12%3A00%3A00Z');
    expect(model.pressureText).toBe('Not available');
  });
  it('labels research separately and keeps the anchor in its link',()=>{
    const model=researchShareModel({id:'HUDHUD',name:'HUDHUD',anchorTime:'2014-10-11T06:00:00Z',latitude:16.1,longitude:85.1,windKt:90,pressureHpa:966},base);
    expect(model.domain).toBe('HISTORICAL_RESEARCH');
    expect(model.canonicalUrl).toContain('research=HUDHUD&time=2014-10-11T06%3A00%3A00Z');
    expect(model.disclaimer).toContain('not an official forecast');
    expect(shareSummary(model)).toContain(model.canonicalUrl);
    expect(shareSummary(model,false)).not.toContain(model.canonicalUrl);
  });
  it('links only to HTTPS IMD advisory hosts',()=>{
    expect(officialAdvisoryUrl('https://mausam.imd.gov.in/advisory.pdf')).toBe('https://mausam.imd.gov.in/advisory.pdf');
    expect(officialAdvisoryUrl('https://imd.gov.in.evil.example/advisory')).toBeNull();
    expect(officialAdvisoryUrl('javascript:alert(1)')).toBeNull();
  });
});
