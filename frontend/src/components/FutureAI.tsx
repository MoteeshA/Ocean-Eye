import { useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { LiveStorm } from '../lib/liveCyclones';
import { useIrAnalysis } from './IrInsight';
import './FutureAI.css';

/* ---------------- Types ---------------- */
export type CloudEstimate = {
  status: string; reason?: string; wind_kt: number; range_kt: [number, number]; category: string; reasons: string[];
  skill: { mae_kt: number; samples: number; storms: number; category_match: number };
  history?: { time: string; wind_kt: number }[]; note: string; frames_averaged?: number; latest_frame_kt?: number;
};
export type ImpactOverlay = { image: string; coordinates: [number, number][] };
export type ImpactTown = {
  name: string; country: string; population: number; latitude: number; longitude: number; zone: string; zone_code: string;
  first_gales: string | null; hours_until_gales: number | null;
};
export type Impact = {
  status: string; message?: string; total_people: number; total_people_text: string; estimated_radii: boolean;
  zones: { code: string; name: string; effect: string; people: number; people_text: string; towns: number }[];
  towns: ImpactTown[]; countries: { country: string; people: number }[]; overlay: ImpactOverlay | null; method: string;
  track_window: [string, string];
};
export type Hospital = { name: string; latitude: number; longitude: number; beds?: string | null };
export type SteerPoint = { tau_hours: number; valid_time: string; latitude: number; longitude: number; p80_radius_km: number; ai: { latitude: number; longitude: number } };
export type Steering = {
  status: string; reason?: string; points: SteerPoint[];
  steering: { valid_time: string; deep_kmh: number; deep_toward_deg: number; shallow_kmh: number; ring: { latitude: number; longitude: number; u: number; v: number }[] };
  skill: { lead_24h: { steering_mean_km: number; ai_mean_km: number; line_mean_km: number; improvement_vs_line_pct: number; beats_line_share: number } | null; cases: number; storms: number };
  note: string;
};

const ZONE_COLORS: Record<string, string> = { '64': '#ff465a', '50': '#ff7846', '34': '#ffbe55' };
const compass = (deg: number) => ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'][Math.round(deg / 45) % 8];
const km = (a: { latitude: number; longitude: number }, b: { latitude: number; longitude: number }) => {
  const r = Math.PI / 180, dLat = (b.latitude - a.latitude) * r, dLon = (b.longitude - a.longitude) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.latitude * r) * Math.cos(b.latitude * r) * Math.sin(dLon / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
};
const people = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : `${n}`);

/* ---------------- 1. The AI that reads the clouds ---------------- */
export function CloudReader({ latitude, longitude, officialKt, agency }: { latitude: number; longitude: number; officialKt: number | null; agency: string }) {
  const { data, error } = useIrAnalysis(latitude, longitude);
  const est = (data as unknown as { ai_intensity?: CloudEstimate } | null)?.ai_intensity;
  if (error) return <p className="li-muted">No satellite picture right now, so the cloud reader can't run.</p>;
  if (!data) return <p className="li-muted">Reading the latest infrared picture…</p>;
  if (!est || est.status !== 'OK') return <p className="li-muted">{est?.reason ?? 'The cloud reader has no estimate for this picture.'}</p>;
  const lo = 20, hi = 160;
  const pos = (kt: number) => `${Math.max(0, Math.min(100, ((kt - lo) / (hi - lo)) * 100))}%`;
  const diff = officialKt == null ? null : est.wind_kt - officialKt;
  const agree = diff == null ? '' : Math.abs(diff) <= 15 ? 'agrees with' : diff > 0 ? 'reads it stronger than' : 'reads it weaker than';
  const hist = est.history ?? [];
  return (
    <div className="fa-cloud">
      <div className="fa-cloud-head">
        <div>
          <small>AI estimate from the picture</small>
          <b>{est.wind_kt} kt</b>
          <span>{est.category} · likely {est.range_kt[0]}–{est.range_kt[1]} kt</span>
        </div>
        {officialKt != null && (
          <div className="fa-official">
            <small>{agency} official</small>
            <b>{officialKt} kt</b>
            <span>{Math.abs(diff!) <= 15 ? 'close match' : `${diff! > 0 ? '+' : ''}${diff} kt gap`}</span>
          </div>
        )}
      </div>
      <div className="fa-scale" aria-hidden>
        <i className="fa-band" style={{ left: pos(est.range_kt[0]), width: `calc(${pos(est.range_kt[1])} - ${pos(est.range_kt[0])})` }} />
        <i className="fa-ai" style={{ left: pos(est.wind_kt) }} />
        {officialKt != null && <i className="fa-off" style={{ left: pos(officialKt) }} />}
        <span style={{ left: pos(34) }}>TS</span><span style={{ left: pos(64) }}>Cat 1</span><span style={{ left: pos(96) }}>Cat 3</span><span style={{ left: pos(137) }}>Cat 5</span>
      </div>
      <p className="li-lead">The model {agree || 'reads'} the official wind. It sees {est.reasons.slice(0, 3).join(', ')}.</p>
      {hist.length >= 2 && <CloudTrend hist={hist} average={est.wind_kt} officialKt={officialKt} />}
      <small className="li-note">
        Trained on {est.skill.samples.toLocaleString()} satellite pictures of {est.skill.storms} recent storms; on storms it never saw it is off by {est.skill.mae_kt} kt on average.
        It tends to under-read the very strongest storms. {est.note}
      </small>
    </div>
  );
}

/** Hourly AI readings (dots), their average (purple line) and the official wind (white dashes). */
function CloudTrend({ hist, average, officialKt }: { hist: { time: string; wind_kt: number }[]; average: number; officialKt: number | null }) {
  const W = 300, H = 92, L = 30, R = 20, T = 8, B = 18;
  const vals = [...hist.map(h => h.wind_kt), average, ...(officialKt != null ? [officialKt] : [])];
  const lo = Math.max(0, Math.floor((Math.min(...vals) - 10) / 10) * 10), hi = Math.ceil((Math.max(...vals) + 10) / 10) * 10;
  const x = (i: number) => L + (hist.length === 1 ? 0 : (i / (hist.length - 1)) * (W - L - R));
  const y = (kt: number) => T + (1 - (kt - lo) / (hi - lo)) * (H - T - B);
  const ticks = [lo, Math.round((lo + hi) / 2 / 10) * 10, hi];
  return (
    <figure className="fa-trend">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`AI readings over the last ${hist.length} hours: ${hist.map(h => h.wind_kt).join(', ')} knots`}>
        {ticks.map(t => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" /><text x={L - 5} y={y(t) + 3.5} textAnchor="end">{t}</text></g>)}
        {officialKt != null && <line x1={L} x2={W - R} y1={y(officialKt)} y2={y(officialKt)} className="official" />}
        <line x1={L} x2={W - R} y1={y(average)} y2={y(average)} className="avg" />
        <polyline points={hist.map((h, i) => `${x(i)},${y(h.wind_kt)}`).join(' ')} className="path" />
        {hist.map((h, i) => <g key={h.time}><circle cx={x(i)} cy={y(h.wind_kt)} r="3.5" /><text x={x(i)} y={H - 4} textAnchor="middle">{h.time.slice(11, 16)}</text></g>)}
      </svg>
      <figcaption><span><i className="dot" />Hourly reading</span><span><i className="avg" />Average {average} kt</span>{officialKt != null && <span><i className="off" />Official {officialKt} kt</span>}</figcaption>
    </figure>
  );
}

/* ---------------- 2. People at risk ---------------- */
export function PeopleAtRisk({ url, hospitalsUrl, onOverlay, onHospitals, onTowns, what = 'forecast' }: {
  url: string; hospitalsUrl: string; onOverlay: (o: ImpactOverlay | null) => void; onHospitals: (h: Hospital[]) => void;
  onTowns?: (t: ImpactTown[]) => void; what?: 'forecast' | 'track';
}) {
  const [data, setData] = useState<Impact | null>(null);
  const [error, setError] = useState('');
  const [shown, setShown] = useState(true);
  const [hosp, setHosp] = useState<{ state: 'idle' | 'busy' | 'done' | 'error'; count?: number; capped?: boolean; items?: Hospital[] }>({ state: 'idle' });
  useEffect(() => {
    let live = true; setData(null); setError(''); setHosp({ state: 'idle' });
    api<Impact>(url).then(d => { if (live) setData(d); }).catch(e => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [url]);
  useEffect(() => { onOverlay(shown ? data?.overlay ?? null : null); onTowns?.(shown ? data?.towns ?? [] : []); }, [data, shown]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { onOverlay(null); onHospitals([]); onTowns?.([]); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const countHospitals = () => {
    setHosp({ state: 'busy' });
    api<{ count: number; capped: boolean; items: Hospital[] }>(hospitalsUrl)
      .then(d => { setHosp({ state: 'done', count: d.count, capped: d.capped, items: d.items }); onHospitals(d.items); })
      .catch(() => setHosp({ state: 'error' }));
  };
  if (error) return <p className="li-muted">The people-at-risk count is unavailable.</p>;
  if (!data) return <p className="li-muted">Counting the people inside the wind zones…</p>;
  if (data.status !== 'OK') return <p className="li-muted">No track to measure.</p>;
  if (!data.zones.length || data.total_people === 0) {
    return <p className="li-lead">{data.message ?? `No towns lie inside its ${what === 'forecast' ? 'forecast ' : ''}wind zones. It stays over open water.`}</p>;
  }
  const max = Math.max(...data.zones.map(z => z.people), 1);
  const soon = data.towns.filter(t => t.hours_until_gales != null && t.hours_until_gales > 0).sort((a, b) => a.hours_until_gales! - b.hours_until_gales!)[0];
  return (
    <div className="fa-impact">
      <p className="fa-big"><b>{data.total_people_text}</b> {what === 'forecast' ? 'people live where its forecast winds reach gale force or worse.' : 'people lived where its winds reached gale force or worse.'}</p>
      {soon && what === 'forecast' && <p className="li-msg">First gales reach {soon.name} in about {Math.round(soon.hours_until_gales!)} hours.</p>}
      <ul className="fa-zones">
        {data.zones.map(z => (
          <li key={z.code}>
            <span><b>{z.name}</b><small>{z.effect}</small></span>
            <i><s style={{ width: `${(z.people / max) * 100}%`, background: ZONE_COLORS[z.code] }} /></i>
            <em>{z.people_text}</em>
          </li>
        ))}
      </ul>
      <div className="fa-towns">
        {data.towns.slice(0, 6).map(t => (
          <div key={`${t.name}-${t.latitude}`}>
            <i style={{ background: ZONE_COLORS[t.zone_code] }} />
            <b>{t.name}<small> {t.country}</small></b>
            <em>{people(t.population)}</em>
          </div>
        ))}
      </div>
      <div className="li-actions">
        <button onClick={countHospitals} disabled={hosp.state === 'busy'}>
          {hosp.state === 'busy' ? 'Searching OpenStreetMap…' : hosp.state === 'done' ? 'Hospitals shown on map' : 'Find hospitals in the path'}
        </button>
        <label className="li-check" style={{ marginTop: 0 }}><input type="checkbox" checked={shown} onChange={e => setShown(e.target.checked)} /> Wind zones on map</label>
      </div>
      {hosp.state === 'done' && <p className="li-msg">{hosp.count}{hosp.capped ? '+' : ''} hospitals within 80 km of where it nears land (pink dots).</p>}
      {hosp.state === 'error' && <p className="li-msg">OpenStreetMap is busy. Try again in a minute.</p>}
      <small className="li-note">{data.method}</small>
    </div>
  );
}

/* ---------------- 3. Forecast with steering winds ---------------- */
export function SteeringPanel({ storm, onSteer }: { storm: LiveStorm; onSteer: (s: Steering | null) => void }) {
  const [data, setData] = useState<Steering | null>(null);
  const [error, setError] = useState('');
  const [shown, setShown] = useState(true);
  useEffect(() => {
    let live = true; setData(null); setError('');
    api<Steering>(`/api/live/cyclones/${encodeURIComponent(storm.id)}/steering`).then(d => { if (live) setData(d); }).catch(e => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [storm.id]);
  useEffect(() => { onSteer(shown && data?.status === 'AVAILABLE' ? data : null); }, [data, shown]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onSteer(null), []); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <p className="li-muted">The wind-steered forecast is unavailable.</p>;
  if (!data) return <p className="li-muted">Fetching the upper-air winds around the storm…</p>;
  if (data.status !== 'AVAILABLE') return <p className="li-muted">{data.reason}</p>;
  const st = data.steering;
  const official = new Map(storm.forecast.map(p => [p.tau_hours, p]));
  const s24 = data.skill.lead_24h;
  return (
    <div className="fa-steer">
      <div className="fa-steer-head">
        <svg viewBox="-30 -30 60 60" className="fa-arrow" aria-hidden>
          <circle r="27" />
          <g transform={`rotate(${st.deep_toward_deg})`}><path d="M0 18 L0 -16 M-7 -8 L0 -17 L7 -8" /></g>
        </svg>
        <p className="li-lead">The winds 1.5–12 km up are pushing {storm.name.charAt(0) + storm.name.slice(1).toLowerCase()} towards the <b>{compass(st.deep_toward_deg)}</b> at about <b>{st.deep_kmh} km/h</b>.</p>
      </div>
      <table className="lc-table">
        <thead><tr><th>Lead</th><th>Wind-steered</th><th>vs track AI</th><th>vs official</th></tr></thead>
        <tbody>
          {data.points.filter(p => p.tau_hours >= 12).map(p => {
            const o = official.get(p.tau_hours);
            return (
              <tr key={p.tau_hours}>
                <td>+{p.tau_hours}h</td>
                <td>{Math.abs(p.latitude).toFixed(1)}°{p.latitude >= 0 ? 'N' : 'S'} {Math.abs(p.longitude).toFixed(1)}°{p.longitude >= 0 ? 'E' : 'W'}</td>
                <td>{Math.round(km(p, p.ai))} km</td>
                <td>{o ? `${Math.round(km(p, o))} km` : '–'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <label className="li-check"><input type="checkbox" checked={shown} onChange={e => setShown(e.target.checked)} /> Draw it on the map (green), with the steering winds</label>
      {s24 && (
        <small className="li-note">
          Tested on {data.skill.cases.toLocaleString()} past forecasts from {data.skill.storms} storms (2021–2025) it never trained on: 24-hour error {Math.round(s24.steering_mean_km)} km,
          vs {Math.round(s24.line_mean_km)} km for a straight line ({s24.improvement_vs_line_pct > 0 ? `${s24.improvement_vs_line_pct}% better` : 'no better'}) and {Math.round(s24.ai_mean_km)} km for the track AI alone. {data.note}
        </small>
      )}
    </div>
  );
}

/* ---------------- Report cards for the two new models ---------------- */
type IrReport = { samples: number; storms: number; mae_kt: number; climatology_mae_kt: number; within_15kt: number; range_coverage_80: number; scatter: [number, number][]; by_strength: { label: string; count: number; mae_kt: number; bias_kt: number }[] };
type SteerReport = { cases: number; storms: number; years: [string, string]; leads: { lead_hours: number; steering_mean_km: number; ai_mean_km: number; line_mean_km: number; improvement_vs_line_pct: number; beats_line_share: number }[] };

export function NewModelsCard() {
  const [ir, setIr] = useState<IrReport | null | false>(null);
  const [st, setSt] = useState<SteerReport | null | false>(null);
  useEffect(() => {
    api<IrReport>('/api/models/ir-intensity')
      .then(d => setIr(typeof d?.mae_kt === 'number' && typeof d.samples === 'number' && Array.isArray(d.scatter) && Array.isArray(d.by_strength) ? d : false))
      .catch(() => setIr(false));
    api<SteerReport>('/api/models/steering')
      .then(d => setSt(Array.isArray(d?.leads) && d.leads.length > 0 && typeof d.cases === 'number' && Array.isArray(d.years) ? d : false))
      .catch(() => setSt(false));
  }, []);
  const S = 120, lo = 20, hi = 160;
  const xy = (kt: number) => ((Math.min(hi, Math.max(lo, kt)) - lo) / (hi - lo)) * (S - 8) + 4;
  return (
    <div className="fa-models">
      <article>
        <span className="fa-tag">AI reads the clouds</span>
        {ir === null ? <p className="li-muted">Loading…</p> : ir === false ? <p className="li-muted">Not trained yet.</p> : (
          <>
            <b>{ir.mae_kt} kt <small>average error</small></b>
            <p>On {ir.storms} recent storms it never saw ({ir.samples.toLocaleString()} satellite pictures). Guessing the usual wind would be off by {ir.climatology_mae_kt} kt. Its range holds the true wind {Math.round(ir.range_coverage_80 * 100)}% of the time.</p>
            <svg viewBox={`0 0 ${S} ${S}`} className="fa-scatter" role="img" aria-label="AI estimate against official wind">
              <line x1={xy(lo)} y1={S - xy(lo)} x2={xy(hi)} y2={S - xy(hi)} />
              {ir.scatter.map(([t, p], i) => <circle key={i} cx={xy(t)} cy={S - xy(p)} r="1.4" />)}
            </svg>
            <small className="li-note">Dots: official wind (across) vs AI reading (up). On the line = perfect. {ir.by_strength.find(b => b.label === 'Cat 3-5') ? `It under-reads Category 3–5 storms by about ${Math.abs(Math.round(ir.by_strength.find(b => b.label === 'Cat 3-5')!.bias_kt))} kt.` : ''}</small>
          </>
        )}
      </article>
      <article>
        <span className="fa-tag green">Forecast with steering winds</span>
        {st === null ? <p className="li-muted">Loading…</p> : st === false ? <p className="li-muted">Still training on past storms.</p> : (
          <>
            <b>{st.leads.find(l => l.lead_hours === 48)?.improvement_vs_line_pct ?? '–'}% <small>better than a straight line at 48&nbsp;h</small></b>
            <p>Tested on {st.cases.toLocaleString()} past forecasts from {st.storms} storms ({st.years[0].slice(0, 4)}–{st.years[1].slice(0, 4)}) it was not trained on.</p>
            <table className="lc-table">
              <thead><tr><th>Lead</th><th>Winds + AI</th><th>AI alone</th><th>Straight line</th></tr></thead>
              <tbody>{st.leads.filter(l => l.lead_hours >= 12).map(l => (
                <tr key={l.lead_hours}><td>{l.lead_hours} h</td><td><b>{Math.round(l.steering_mean_km)} km</b></td><td>{Math.round(l.ai_mean_km)} km</td><td>{Math.round(l.line_mean_km)} km</td></tr>
              ))}</tbody>
            </table>
            <small className="li-note">Average distance between forecast and real position. Winds frozen at the start time, which is all that was known then.</small>
          </>
        )}
      </article>
    </div>
  );
}
