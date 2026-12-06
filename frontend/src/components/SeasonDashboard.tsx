import { useEffect, useMemo, useRef, useState } from 'react';
import { Map as MapLibreMap, type StyleSpecification } from 'maplibre-gl';
import { api } from '../lib/api';
import './SeasonDashboard.css';

type Season = { season: number; storms: number; cyclones: number; major: number; NI: number | null; NI_cyclones: number | null; partial?: boolean };
type Clim = { seasons: Season[]; average: Record<string, number>; genesis: { lat: number; lon: number; count: number }[]; months: number[]; ni_months: number[]; note: string };
const MONTHS = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'];
const STYLE: StyleSpecification = {
  version: 8,
  sources: { base: { type: 'raster', tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}'], tileSize: 256, attribution: 'Esri' } },
  layers: [{ id: 'base', type: 'raster', source: 'base' }],
};

function GenesisMap({ points }: { points: Clim['genesis'] }) {
  const node = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!node.current) return;
    const m = new MapLibreMap({ container: node.current, style: STYLE, center: [60, 5], zoom: 0.35, attributionControl: false, interactive: true, renderWorldCopies: false });
    m.on('load', () => {
      m.addSource('g', { type: 'geojson', data: { type: 'FeatureCollection', features: points.map(p => ({ type: 'Feature', properties: { n: p.count }, geometry: { type: 'Point', coordinates: [p.lon, p.lat] } })) } });
      m.addLayer({ id: 'heat', type: 'heatmap', source: 'g', paint: {
        'heatmap-weight': ['interpolate', ['linear'], ['get', 'n'], 0, 0, 60, 1],
        'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 0, 14, 3, 40],
        'heatmap-intensity': 1.1,
        'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'], 0, 'rgba(0,0,0,0)', 0.2, 'rgba(138,180,255,0.35)', 0.5, 'rgba(197,139,255,0.6)', 0.8, 'rgba(255,90,78,0.8)', 1, 'rgba(255,220,150,0.95)'],
      } });
    });
    return () => m.remove();
  }, [points]);
  return <div className="sd-map" ref={node} role="img" aria-label="Where tropical storms form, 1980 to 2025" />;
}

/** Storm counts by year and month, and where storms are born, from the IBTrACS archive. */
export default function SeasonDashboard() {
  const [data, setData] = useState<Clim | null>(null);
  const [error, setError] = useState('');
  const [scope, setScope] = useState<'world' | 'ni'>('world');
  const [hover, setHover] = useState<Season | null>(null);
  useEffect(() => {
    const c = new AbortController();
    api<Clim>('/api/catalog/climatology', c.signal).then(d => { if (Array.isArray(d?.seasons)) setData(d); else setError('unexpected response'); }).catch(e => { if (!c.signal.aborted) setError(String(e)); });
    return () => c.abort();
  }, []);
  const view = useMemo(() => {
    if (!data) return null;
    const key = scope === 'world' ? 'storms' : 'NI', sub = scope === 'world' ? 'cyclones' : 'NI_cyclones';
    const max = Math.max(1, ...data.seasons.map(s => s[key] ?? 0));
    const busiest = [...data.seasons].filter(s => !s.partial && s[key] != null).sort((a, b) => (b[key] ?? 0) - (a[key] ?? 0))[0];
    const recent = data.seasons.filter(s => s.season >= 2015 && !s.partial && s[key] != null);
    const recentAvg = recent.reduce((a, s) => a + (s[key] ?? 0), 0) / Math.max(1, recent.length);
    return { key, sub, max, busiest, recentAvg, months: scope === 'world' ? data.months : data.ni_months };
  }, [data, scope]);
  if (error) return <section className="sd"><p className="sd-muted">Season statistics unavailable: {error}</p></section>;
  if (!data || !view) return <section className="sd"><p className="sd-muted">Counting 45 seasons of storms…</p></section>;
  const avg = scope === 'world' ? data.average.storms : data.average.NI;
  const mMax = Math.max(...view.months);
  const k = view.key as keyof Season, sk = view.sub as keyof Season;
  const show = hover ?? [...data.seasons].reverse().find(s => !s.partial) ?? data.seasons[data.seasons.length - 1];
  return (
    <section className="sd" aria-label="Cyclone seasons since 1980">
      <header>
        <div><span className="sd-eyebrow">Cyclone seasons, 1980–2025</span><h3>{scope === 'world' ? 'Every ocean' : 'North Indian Ocean'}</h3></div>
        <div className="sd-seg" role="group" aria-label="Region">
          <button aria-pressed={scope === 'world'} onClick={() => setScope('world')}>World</button>
          <button aria-pressed={scope === 'ni'} onClick={() => setScope('ni')}>North Indian Ocean</button>
        </div>
      </header>
      <div className="sd-stats">
        <div><b>{avg}</b><small>named storms a year on average</small></div>
        <div><b>{view.recentAvg.toFixed(1)}</b><small>a year in 2015–2024</small></div>
        <div><b>{view.busiest?.season ?? '–'}</b><small>busiest season ({view.busiest?.[k] ?? '–'} storms)</small></div>
        <div><b>{show.season}</b><small>{show[k] == null ? 'no wind reports this season' : `${show[k]} storms · ${show[sk]} cyclone strength${show.partial ? ' (partial year)' : ''}`}</small></div>
      </div>
      <div className="sd-years" onMouseLeave={() => setHover(null)}>
        <svg viewBox={`0 0 ${data.seasons.length * 10} 100`} preserveAspectRatio="none" aria-label="Storms per season">
          <line x1="0" x2={data.seasons.length * 10} y1={100 - (avg / view.max) * 96} y2={100 - (avg / view.max) * 96} className="avg" />
          {data.seasons.map((s, i) => {
            const total = (Number(s[k]) / view.max) * 96, strong = (Number(s[sk]) / view.max) * 96;
            return <g key={s.season} onMouseEnter={() => setHover(s)} className={hover?.season === s.season ? 'on' : ''}>
              <rect x={i * 10 + 1} y={100 - total} width="8" height={total} className="all" />
              <rect x={i * 10 + 1} y={100 - strong} width="8" height={strong} className="strong" />
              <rect x={i * 10} y="0" width="10" height="100" className="hit" />
            </g>;
          })}
        </svg>
        <div className="sd-axis"><span>1980</span><span>2000</span><span>2025 (partial)</span></div>
        <div className="sd-key"><span><i className="all" />Named storms</span><span><i className="strong" />Reached cyclone strength</span><span><i className="avg" />Average</span></div>
      </div>
      <div className="sd-lower">
        <div>
          <h4>When storms form</h4>
          <div className="sd-months">{view.months.map((n, i) => <span key={i} title={`${n} storms`}><i style={{ height: `${(n / mMax) * 100}%` }} /><small>{MONTHS[i]}</small></span>)}</div>
          {scope === 'ni' && <p className="sd-muted">Two seasons: before the monsoon (May) and after it (October–November).</p>}
        </div>
        <div>
          <h4>Where storms are born</h4>
          <GenesisMap points={data.genesis} />
        </div>
      </div>
      <small className="sd-note">{data.note}</small>
    </section>
  );
}
