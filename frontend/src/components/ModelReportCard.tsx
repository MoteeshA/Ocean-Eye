import { useEffect, useState } from 'react';
import { api } from '../lib/api';
import './HindcastPanel.css';

type Lead = { horizon_hours: number; cases: number; ai_mean_km: number; baseline_mean_km: number; ai_median_km: number; ai_better_share: number; inside_p80_share: number };
type Bench = { storms: { storm_id: string; name: string; season: number; forecasts: number; ai_24h_mean_km: number | null; baseline_24h_mean_km: number | null }[]; leads: Lead[]; forecast_count: number; method: string };

/** Measured track-model skill on landmark cyclones, with the straight-line baseline beside it. */
export default function ModelReportCard({ onOpenStorm }: { onOpenStorm?: (id: string) => void }) {
  const [data, setData] = useState<Bench | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const c = new AbortController();
    api<Bench>('/api/catalog/hindcast/benchmark', c.signal).then(d => { if (Array.isArray(d?.leads) && Array.isArray(d?.storms)) setData(d); else setError('unexpected response'); }).catch(e => { if (!c.signal.aborted) setError(String(e)); });
    return () => c.abort();
  }, []);
  if (error) return <section className="mrc"><p className="hc-error">Report card unavailable: {error}</p></section>;
  if (!data) return <section className="mrc" aria-busy="true"><header><span className="hc-eyebrow">Model report card</span><h3>Scoring the AI on 12 landmark cyclones…</h3></header><p className="hc-intro">Running a forecast from every six-hourly point of each storm. The first run takes about half a minute.</p></section>;
  const max = Math.max(...data.leads.map(l => Math.max(l.ai_mean_km, l.baseline_mean_km)));
  const d24 = data.leads.find(l => l.horizon_hours === 24);
  return (
    <section className="mrc" aria-label="Model report card">
      <header>
        <span className="hc-eyebrow">Model report card</span>
        <h3>{data.forecast_count} hindcasts on 12 landmark cyclones</h3>
        {d24 && <p className="hc-intro">At 24 hours the AI track is off by {Math.round(d24.ai_mean_km)} km on average, against {Math.round(d24.baseline_mean_km)} km for a straight-line guess. It wins {Math.round(d24.ai_better_share * 100)}% of cases: close to the baseline, not yet clearly better.</p>}
      </header>
      <div className="mrc-chart" role="table" aria-label="Mean track error by lead time">
        {data.leads.map(l => (
          <div className="mrc-row" role="row" key={l.horizon_hours}>
            <span role="cell">+{l.horizon_hours}h</span>
            <span role="cell" className="hc-bar">
              <i className="ai" style={{ width: `${(l.ai_mean_km / max) * 100}%` }} />
              <i className="cv" style={{ width: `${(l.baseline_mean_km / max) * 100}%` }} />
            </span>
            <span role="cell">{Math.round(l.ai_mean_km)} <small>vs {Math.round(l.baseline_mean_km)} km</small></span>
            <span role="cell" title="Share of cases where the real position fell inside the 80% error circle">{Math.round(l.inside_p80_share * 100)}% in circle</span>
          </div>
        ))}
      </div>
      <div className="hc-legend"><span><i className="ai" />AI mean error</span><span><i className="cv" />Straight-line mean error</span></div>
      <div className="mrc-storms">
        {data.storms.map(s => {
          const better = s.ai_24h_mean_km != null && s.baseline_24h_mean_km != null && s.ai_24h_mean_km < s.baseline_24h_mean_km;
          return (
            <button key={s.storm_id} onClick={() => onOpenStorm?.(s.storm_id)} disabled={!onOpenStorm} title={`${s.forecasts} forecasts`}>
              <b>{s.name} <small>{s.season}</small></b>
              <span className={better ? 'win' : ''}>{s.ai_24h_mean_km == null ? '—' : `${Math.round(s.ai_24h_mean_km)} km`}</span>
              <small>24 h · baseline {s.baseline_24h_mean_km == null ? '—' : Math.round(s.baseline_24h_mean_km)}</small>
            </button>
          );
        })}
      </div>
      <p className="hc-note">{(() => { const c = data.leads.map(l => l.inside_p80_share); const avg = c.reduce((a, b) => a + b, 0) / Math.max(1, c.length); return avg > 0.95 ? 'Almost every real position fell inside the 80% circles, so they are wider than they need to be.' : avg < 0.7 ? 'Fewer real positions fell inside the 80% circles than promised, so treat them as too narrow.' : `On average ${Math.round(avg * 100)}% of real positions fell inside the 80% circles, close to what they promise.`; })()} {data.method}</p>
    </section>
  );
}
