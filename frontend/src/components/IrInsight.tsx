import { lazy, Suspense, useEffect, useState } from 'react';
import { api, type NrtStructure, type NrtStructureSequence } from '../lib/api';
import './IrInsight.css';

const NrtStructureView = lazy(() => import('./NrtStructureView'));

type Profile = { radius_km: number; mean_k: number | null; min_k: number | null };
export type IrSnapshot = {
  status: 'OK' | 'NO_COVERAGE'; time: string; pattern?: string; coldest_k?: number; eye_k?: number | null;
  eyewall_k?: number | null; eye_contrast_k?: number | null; cold_cloud_km2_below_minus60c?: number;
  cold_cloud_km2_below_minus70c?: number; cold_fraction_200km_below_minus40c?: number; symmetry?: number | null;
  radial_profile?: Profile[];
  eye?: { latitude: number; longitude: number; radius_km: number | null; contrast_k: number; offset_km: number } | null;
};
export type IrAnalysis = {
  provider: string; product: string; satellite: string; center: { latitude: number; longitude: number };
  latest: IrSnapshot; history: IrSnapshot[];
  trend: { hours: number; cold_cloud_change_km2: number; coldest_change_k: number; reading: string } | null; method: string;
};

const c = (k?: number | null) => (k == null ? '–' : `${Math.round(k - 273.15)}°C`);
const hhmm = (t: string) => t.slice(11, 16);

const irCache = new Map<string, { at: number; p: Promise<IrAnalysis> }>();

/** Infrared structure of a storm from the nearest geostationary satellite (NASA GIBS). */
export function useIrAnalysis(latitude: number, longitude: number) {
  const [data, setData] = useState<IrAnalysis | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    setData(null);
    setError('');
    const key = `${latitude.toFixed(2)},${longitude.toFixed(2)}`;
    let request = irCache.get(key);
    if (!request || Date.now() - request.at > 9 * 60e3) { request = { at: Date.now(), p: api<IrAnalysis>(`/api/nrt/ir/analysis?center_lat=${latitude}&center_lon=${longitude}`) }; irCache.set(key, request); request.p.catch(() => irCache.delete(key)); }
    request.p
      .then(d => { if (live) setData(d); })
      .catch(e => { if (live) setError(String(e).replace(/^Error: \d+ [^—]*— ?/, '')); });
    return () => { live = false; };
  }, [latitude, longitude]);
  return { data, error };
}

function Profile({ profile }: { profile: Profile[] }) {
  const pts = profile.filter(p => p.mean_k != null);
  if (pts.length < 2) return null;
  const w = 220, h = 54, lo = 190, hi = 300;
  const x = (i: number) => (i / (pts.length - 1)) * (w - 8) + 4;
  const y = (k: number) => 4 + ((k - lo) / (hi - lo)) * (h - 8);
  const d = pts.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.mean_k!).toFixed(1)}`).join(' ');
  return (
    <figure className="ir-profile">
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Mean cloud-top temperature by distance from the centre">
        <line x1="4" x2={w - 4} y1={y(213.15)} y2={y(213.15)} className="ref" />
        <path d={d} />
        {pts.map((p, i) => <circle key={p.radius_km} cx={x(i)} cy={y(p.mean_k!)} r="2.5" />)}
      </svg>
      <figcaption><span>Centre</span><span>-60°C line</span><span>{pts[pts.length - 1].radius_km} km</span></figcaption>
    </figure>
  );
}

export function IrAnalysisCard({ latitude, longitude, onOpen3d }: { latitude: number; longitude: number; onOpen3d?: () => void }) {
  const { data, error } = useIrAnalysis(latitude, longitude);
  if (error) return <div className="ir-card off"><b>Infrared structure</b><p>{error}</p></div>;
  if (!data) return <div className="ir-card"><b>Infrared structure</b><p className="ir-loading">Reading the latest satellite frames…</p></div>;
  const s = data.latest;
  if (s.status !== 'OK') return <div className="ir-card off"><b>Infrared structure</b><p>The latest {data.satellite} frame has no data at this position.</p></div>;
  const trend = data.trend;
  const tone = trend?.reading.startsWith('Deepening') ? 'up' : trend?.reading.startsWith('Weakening') ? 'down' : '';
  return (
    <div className="ir-card">
      <header>
        <b>Infrared structure</b>
        <span>{data.satellite} · {hhmm(s.time)} UTC</span>
      </header>
      <div className="ir-pattern">
        <strong>{s.pattern}</strong>
        {trend && <em className={tone}>{trend.reading} · last {trend.hours} h</em>}
      </div>
      <dl>
        <div><dt>Coldest cloud top</dt><dd>{c(s.coldest_k)}</dd></div>
        <div><dt>Cloud below -60°C</dt><dd>{Math.round((s.cold_cloud_km2_below_minus60c ?? 0) / 1000).toLocaleString()}k km²</dd></div>
        <div><dt>Core covered (&lt;-40°C)</dt><dd>{Math.round((s.cold_fraction_200km_below_minus40c ?? 0) * 100)}%</dd></div>
        <div><dt>Symmetry</dt><dd>{s.symmetry == null ? '–' : `${Math.round(s.symmetry * 100)}%`}</dd></div>
        {s.eye_contrast_k != null && <div><dt>Eye vs eyewall</dt><dd>{s.eye_contrast_k > 0 ? '+' : ''}{Math.round(s.eye_contrast_k)} K</dd></div>}
        {trend && <div><dt>Cold-cloud change</dt><dd className={tone}>{trend.cold_cloud_change_km2 > 0 ? '+' : ''}{Math.round(trend.cold_cloud_change_km2 / 1000)}k km²</dd></div>}
      </dl>
      {s.radial_profile && <Profile profile={s.radial_profile} />}
      {onOpen3d && <button className="ir-open3d" onClick={onOpen3d}>Open 3D infrared view</button>}
      <small>Temperatures decoded from NASA's enhanced Band 13 image (about ±5 K), centred on the last official fix.</small>
    </div>
  );
}

/** Full-screen 3D cloud-top view for any storm inside geostationary IR coverage. */
export function Storm3D({ name, latitude, longitude, onClose }: { name: string; latitude: number; longitude: number; onClose: () => void }) {
  const [frames, setFrames] = useState<NrtStructure[]>([]);
  const [index, setIndex] = useState(-1);
  const [error, setError] = useState('');
  useEffect(() => {
    let live = true;
    api<NrtStructureSequence>(`/api/nrt/ir/sequence?center_lat=${latitude}&center_lon=${longitude}&limit=6&step_minutes=60`)
      .then(seq => { if (!live) return; setFrames(seq.frames ?? []); setIndex((seq.frames?.length ?? 0) - 1); })
      .catch(e => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [latitude, longitude]);
  if (error) return <div className="ir-3d-wait"><b>3D view unavailable</b><span>{error}</span><button onClick={onClose}>Back</button></div>;
  if (!frames.length || index < 0) return <div className="ir-3d-wait"><span className="ir-spin" /><b>Building the 3D view</b><span>Fetching six hourly infrared frames around {name}…</span><button onClick={onClose}>Cancel</button></div>;
  return (
    <Suspense fallback={<div className="ir-3d-wait"><span className="ir-spin" /><b>Loading 3D</b></div>}>
      <NrtStructureView scene={frames[index]} name={name} center={{ latitude, longitude }} frames={frames} frameIndex={index}
        onFrameChange={setIndex} onClose={onClose} flow={null} showFlow={false} onToggleFlow={() => {}} />
    </Suspense>
  );
}
