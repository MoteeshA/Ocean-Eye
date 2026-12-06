import { useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { CatalogPoint } from './HistoricalCatalog';
import './HindcastPanel.css';

type LatLon = { latitude: number; longitude: number };
export type Hindcast = {
  storm_id: string;
  anchor_index: number;
  anchor_time: string;
  eligible_anchors: number[];
  input_fixes: { observation_time: string; latitude: number; longitude: number }[];
  leads: { horizon_hours: number; valid_time: string; ai: LatLon; baseline: LatLon; actual: LatLon | null; p80_radius_km: number; ai_error_km: number | null; baseline_error_km: number | null; inside_p80: boolean | null }[];
  summary: { scored_leads: number; ai_beats_baseline: number; mean_ai_error_km: number | null; mean_baseline_error_km: number | null };
  model_version: string;
  caveat: string;
};

const km = (v: number | null) => (v == null ? '—' : `${Math.round(v)} km`);

/** Run the AI track model from the replay's current moment and score it against the archived track. */
export function HindcastPanel({ stormId, index, onResult, onSeek }: { stormId: string; index: number; onResult: (h: Hindcast | null) => void; onSeek: (i: number) => void }) {
  const [result, setResult] = useState<Hindcast | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => { setResult(null); setError(''); onResult(null); }, [stormId]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (at: number) => {
    setBusy(true); setError('');
    try {
      const h = await api<Hindcast>(`/api/catalog/storms/${encodeURIComponent(stormId)}/hindcast?index=${at}`);
      setResult(h); onResult(h);
      if (h.anchor_index !== index) onSeek(h.anchor_index);
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err).replace(/^.*?:\s*/, ''));
      setResult(null); onResult(null);
    } finally { setBusy(false); }
  };

  const stale = result && result.anchor_index !== index;
  const best = result?.leads.filter(l => l.ai_error_km != null) ?? [];
  const maxErr = Math.max(1, ...best.flatMap(l => [l.ai_error_km ?? 0, l.baseline_error_km ?? 0]));

  return (
    <section className="hc" aria-label="AI versus reality hindcast">
      <header>
        <div>
          <span className="hc-eyebrow">AI vs reality</span>
          <h3>Could the AI have called this track?</h3>
        </div>
        <button className="hc-run" disabled={busy} onClick={() => void run(index)}>{busy ? 'Running…' : stale ? 'Re-run from here' : result ? 'Run again' : 'Forecast from this moment'}</button>
      </header>
      {!result && !error && <p className="hc-intro">Pause the replay anywhere and run the track model. It sees only the last four six-hourly positions, then we reveal where the storm actually went.</p>}
      {error && <p className="hc-error" role="alert">{error}</p>}
      {result && (
        <>
          <div className="hc-score">
            <div><b>{km(result.summary.mean_ai_error_km)}</b><small>AI mean error</small></div>
            <div><b>{km(result.summary.mean_baseline_error_km)}</b><small>Straight-line guess</small></div>
            <div><b>{result.summary.ai_beats_baseline}/{result.summary.scored_leads}</b><small>Leads AI won</small></div>
          </div>
          <div className="hc-bars" role="table" aria-label="Error by forecast lead">
            {result.leads.map(l => (
              <div className="hc-row" role="row" key={l.horizon_hours}>
                <span role="cell">+{l.horizon_hours}h</span>
                <span role="cell" className="hc-bar">
                  {l.ai_error_km == null ? <em>storm ended</em> : <>
                    <i className="ai" style={{ width: `${(l.ai_error_km / maxErr) * 100}%` }} />
                    <i className="cv" style={{ width: `${((l.baseline_error_km ?? 0) / maxErr) * 100}%` }} />
                  </>}
                </span>
                <span role="cell" className={l.ai_error_km != null && l.baseline_error_km != null && l.ai_error_km < l.baseline_error_km ? 'win' : ''}>{km(l.ai_error_km)}</span>
                <span role="cell" title="Was the real position inside the 80% error circle?">{l.inside_p80 == null ? '' : l.inside_p80 ? 'in circle' : 'outside'}</span>
              </div>
            ))}
          </div>
          <div className="hc-legend"><span><i className="ai" />AI forecast</span><span><i className="cv" />Straight-line</span><span><i className="obs" />What happened</span></div>
          {stale && <p className="hc-note">Showing the forecast from fix {result.anchor_index + 1}. Move back there or re-run from here.</p>}
          <p className="hc-note">{result.caveat}</p>
        </>
      )}
    </section>
  );
}

/** Wind-speed trace of the whole storm; click or drag to scrub the replay. */
export function IntensityStrip({ track, index, onSeek, anchors }: { track: CatalogPoint[]; index: number; onSeek: (i: number) => void; anchors?: number | null }) {
  const winds = track.map(p => p.windKt);
  const known = winds.filter((w): w is number => w != null);
  if (known.length < 2) return null;
  const W = 320, H = 72, top = Math.max(64, ...known) + 10;
  const x = (i: number) => (i / Math.max(1, track.length - 1)) * W;
  const y = (w: number) => H - (w / top) * H;
  let d = '';
  winds.forEach((w, i) => { if (w == null) return; d += `${d ? 'L' : 'M'}${x(i).toFixed(1)},${y(w).toFixed(1)}`; });
  const bands = [[34, 'Tropical storm'], [64, 'Cyclone / hurricane'], [96, 'Major']] as const;
  const seek = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    onSeek(Math.round(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * (track.length - 1)));
  };
  const cur = winds[index];
  return (
    <figure className="hc-strip">
      <figcaption><span>Wind through the storm's life</span><b>{cur == null ? 'no wind report' : `${cur} kt`}</b></figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="slider" aria-label="Scrub replay by intensity" aria-valuemin={0} aria-valuemax={track.length - 1} aria-valuenow={index} tabIndex={0}
        onPointerDown={e => { e.currentTarget.setPointerCapture(e.pointerId); seek(e); }} onPointerMove={e => { if (e.buttons) seek(e); }}>
        {bands.filter(([v]) => v < top).map(([v, label]) => <g key={v}><line x1={0} x2={W} y1={y(v)} y2={y(v)} /><text x={4} y={y(v) - 3}>{label}</text></g>)}
        <path d={`${d}L${x(track.length - 1)},${H}L0,${H}Z`} className="area" />
        <path d={d} className="line" />
        {anchors != null && <line className="anchor" x1={x(anchors)} x2={x(anchors)} y1={0} y2={H} />}
        <line className="cursor" x1={x(index)} x2={x(index)} y1={0} y2={H} />
      </svg>
    </figure>
  );
}

export const FAMOUS_STORMS: { id: string; name: string; note: string }[] = [
  { id: '2020136N10088', name: 'Amphan', note: '2020 · Bay of Bengal super cyclone' },
  { id: '2019116N02090', name: 'Fani', note: '2019 · Odisha landfall' },
  { id: '2013281N12098', name: 'Phailin', note: '2013 · Odisha, record evacuation' },
  { id: '2014279N11096', name: 'Hudhud', note: '2014 · Visakhapatnam' },
  { id: '2007314N10093', name: 'Sidr', note: '2007 · Bangladesh' },
  { id: '2008117N11090', name: 'Nargis', note: '2008 · Myanmar' },
  { id: '2007151N14072', name: 'Gonu', note: '2007 · Arabian Sea record' },
  { id: '2021133N10071', name: 'Tauktae', note: '2021 · Gujarat' },
  { id: '2023129N08091', name: 'Mocha', note: '2023 · Myanmar / Bangladesh' },
  { id: '2013306N07162', name: 'Haiyan', note: '2013 · Philippines' },
  { id: '2005236N23285', name: 'Katrina', note: '2005 · US Gulf Coast' },
  { id: '2019063S18038', name: 'Idai', note: '2019 · Mozambique' },
];
