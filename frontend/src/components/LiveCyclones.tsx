import type React from 'react';
import LandThreat from './LandThreat';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AttributionControl,
  LngLatBounds,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  setWorkerUrl,
  type GeoJSONSource,
  type ExpressionSpecification,
  type ImageSource,
  type MapMouseEvent,
  type RasterTileSource,
} from 'maplibre-gl';
import { BriefingPanel, MyPlacePanel, RiSignal, TwinsPanel, TWIN_COLORS, readWatch, type Place, type Shelter, type Twin } from './LiveInsights';
import { impactAt } from '../lib/landThreat';
import AppBar from './AppBar';
import mapLibreWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { ArrowUpRight, Layers, LoaderCircle, Pause, Play, RefreshCw, X } from 'lucide-react';
import { api } from '../lib/api';
import {
  CATEGORY_COLORS,
  categoryCode,
  categoryColor,
  circleRing,
  compass,
  formatAge,
  formatLatLon,
  formatUtc,
  kmh,
  stormTitle,
  unwrapLongitudes,
  warningSchedule,
  windRadiiRing,
  type ImageryFeed,
  type ImageryLayer,
  type LiveFeed,
  type LiveStorm,
} from '../lib/liveCyclones';
import { cycloneSymbol } from '../lib/cycloneSymbol';
import { startWindParticles } from '../lib/windParticles';
import ExplainCyclone, { type ExplanationContext } from './ExplainCyclone';
import { IrAnalysisCard, Storm3D } from './IrInsight';
import { CloudReader, PeopleAtRisk, SteeringPanel, type Hospital, type ImpactOverlay, type Steering } from './FutureAI';
import './LiveCyclones.css';

setWorkerUrl(mapLibreWorker);

const REFRESH_MS = 10 * 60 * 1000;
const BASEMAP = 'https://tiles.openfreemap.org/styles/dark';
const SCALE = ['TD', 'TS', 'C1', 'C2', 'C3', 'C4', 'C5'] as const;
const SCALE_LABEL: Record<string, string> = { TD: 'TD', TS: 'TS', C1: '1', C2: '2', C3: '3', C4: '4', C5: '5', UNK: '–' };
const SOURCE_SOURCES = ['radii', 'tracks', 'trackPoints', 'official', 'officialPoints', 'ai', 'aiPoints', 'aiCones', 'baseline', 'centers'] as const;

type LayerToggles = {
  ir: boolean;
  truecolor: boolean;
  official: boolean;
  ai: boolean;
  baseline: boolean;
  radii: boolean;
  lowcoast: boolean;
};

type Props = {
  initialStormId?: string;
};

type Feature = GeoJSON.Feature<GeoJSON.Geometry, Record<string, unknown>>;

const emptyCollection = (): GeoJSON.FeatureCollection => ({ type: 'FeatureCollection', features: [] });

function categoryBadge(windKt: number | null | undefined) {
  const code = categoryCode(windKt);
  return <span className="lc-cat" style={{ background: CATEGORY_COLORS[code] }}>{SCALE_LABEL[code]}</span>;
}

/** All map features; longitudes are unwrapped per storm around its current fix so dateline tracks stay continuous. */
function buildFeatures(storms: LiveStorm[], selectedId: string) {
  const out: Record<(typeof SOURCE_SOURCES)[number], Feature[]> = {
    radii: [], tracks: [], trackPoints: [], official: [], officialPoints: [], ai: [], aiPoints: [], aiCones: [], baseline: [], centers: [],
  };

  for (const storm of storms) {
    const selected = storm.id === selectedId;
    const focus = !selectedId || selected ? 1 : 0;
    const ref = storm.current.longitude;
    const props = { id: storm.id, selected: selected ? 1 : 0, focus };

    const past = [...storm.track];
    if (!past.length || past[past.length - 1].time !== storm.current.time) past.push({ ...storm.current });
    const pastLons = unwrapLongitudes(past.map(p => p.longitude).reverse(), ref).reverse();
    // One line per storm, oldest to newest, so it can fade in along its length (a comet tail).
    if (past.length > 1) {
      out.tracks.push({
        type: 'Feature',
        properties: { ...props, color: categoryColor(storm.current.wind_kt) },
        geometry: { type: 'LineString', coordinates: past.map((p, i) => [pastLons[i], p.latitude]) },
      });
    }
    past.slice(0, -1).forEach((p, i) => {
      out.trackPoints.push({ type: 'Feature', properties: { ...props, color: categoryColor(p.wind_kt) }, geometry: { type: 'Point', coordinates: [pastLons[i], p.latitude] } });
    });

    const line = [{ latitude: storm.current.latitude, longitude: storm.current.longitude }, ...storm.forecast];
    const lineLons = unwrapLongitudes(line.map(p => p.longitude), ref);
    if (line.length > 1) {
      out.official.push({ type: 'Feature', properties: props, geometry: { type: 'LineString', coordinates: line.map((p, i) => [lineLons[i], p.latitude]) } });
    }
    storm.forecast.forEach((p, i) => {
      const day = new Date(p.valid_time);
      out.officialPoints.push({
        type: 'Feature',
        properties: { ...props, color: categoryColor(p.wind_kt), label: `${day.toLocaleDateString('en-GB', { weekday: 'short', timeZone: 'UTC' })} ${String(day.getUTCHours()).padStart(2, '0')}Z` },
        geometry: { type: 'Point', coordinates: [lineLons[i + 1], p.latitude] },
      });
    });

    const ai = storm.ai_track;
    if (ai.status === 'AVAILABLE' && ai.points?.length) {
      const aiLine = [{ latitude: storm.current.latitude, longitude: storm.current.longitude }, ...ai.points];
      const lons = unwrapLongitudes(aiLine.map(p => p.longitude), ref);
      out.ai.push({ type: 'Feature', properties: props, geometry: { type: 'LineString', coordinates: aiLine.map((p, i) => [lons[i], p.latitude]) } });
      ai.points.forEach((p, i) => {
        out.aiPoints.push({ type: 'Feature', properties: props, geometry: { type: 'Point', coordinates: [lons[i + 1], p.latitude] } });
        if (selected && p.p80_radius_km) {
          out.aiCones.push({ type: 'Feature', properties: props, geometry: { type: 'Polygon', coordinates: [circleRing(p.latitude, lons[i + 1], p.p80_radius_km)] } });
        }
      });
      if (ai.baseline?.length) {
        const base = [{ latitude: storm.current.latitude, longitude: storm.current.longitude }, ...ai.baseline];
        const baseLons = unwrapLongitudes(base.map(p => p.longitude), ref);
        out.baseline.push({ type: 'Feature', properties: props, geometry: { type: 'LineString', coordinates: base.map((p, i) => [baseLons[i], p.latitude]) } });
      }
    }

    for (const threshold of ['34', '50', '64']) {
      const value = storm.current.wind_radii_nm?.[threshold];
      const ring = value ? windRadiiRing(storm.current.latitude, storm.current.longitude, value) : null;
      if (ring) out.radii.push({ type: 'Feature', properties: { ...props, threshold: Number(threshold) }, geometry: { type: 'Polygon', coordinates: [ring] } });
    }

    const code = categoryCode(storm.current.wind_kt);
    out.centers.push({
      type: 'Feature',
      properties: {
        ...props,
        icon: `cyclone-${code}-${storm.current.latitude < 0 ? 's' : 'n'}`,
        name: stormTitle(storm),
        sub: `${code.startsWith('C') ? `Cat ${code.slice(1)}` : code} · ${storm.current.wind_kt ?? '–'} kt`,
        final: storm.final_warning ? 1 : 0,
      },
      geometry: { type: 'Point', coordinates: [storm.current.longitude, storm.current.latitude] },
    });
  }

  const fc = (features: Feature[]): GeoJSON.FeatureCollection => ({ type: 'FeatureCollection', features });
  return Object.fromEntries(Object.entries(out).map(([k, v]) => [k, fc(v)])) as Record<(typeof SOURCE_SOURCES)[number], GeoJSON.FeatureCollection>;
}

function stormBounds(storm: LiveStorm): LngLatBounds {
  const points = [...storm.track.slice(-12), storm.current, ...storm.forecast, ...(storm.ai_track.points ?? [])];
  const lons = unwrapLongitudes(points.map(p => p.longitude), storm.current.longitude);
  const bounds = new LngLatBounds([lons[0], points[0].latitude], [lons[0], points[0].latitude]);
  points.forEach((p, i) => bounds.extend([lons[i], p.latitude]));
  return bounds;
}

function explanationContext(storm: LiveStorm): ExplanationContext {
  const previous = [...storm.track].reverse().find(p => p.time < storm.current.time);
  const wind = (kt: number | null | undefined) => (kt == null ? null : `${kt} kt (1-minute sustained)`);
  const wrap = (lon: number) => ((lon + 540) % 360) - 180;
  const ai = storm.ai_track.status === 'AVAILABLE' ? storm.ai_track.points ?? [] : [];
  const research = ai.filter(p => [12, 24, 48].includes(p.tau_hours)).map(p => ({
    label: `+${p.tau_hours}h`,
    prediction: { valid_time: p.valid_time, latitude: p.latitude, longitude: wrap(p.longitude) },
  }));
  return {
    domain: research.length ? 'nrt_research_forecast' : 'official_current',
    storm_name: `${stormTitle(storm)} (${storm.code})`,
    source: { label: `${storm.agency.name} warning ${storm.warning_number ?? ''}`.trim().slice(0, 140), url: storm.links.warning_text ?? storm.agency.url },
    observation: {
      time: storm.current.time, latitude: storm.current.latitude, longitude: wrap(storm.current.longitude),
      wind_text: wind(storm.current.wind_kt), pressure_hpa: storm.current.pressure_hpa, classification: storm.category.label.slice(0, 80),
    },
    previous_observation: previous ? {
      time: previous.time, latitude: previous.latitude, longitude: wrap(previous.longitude),
      wind_text: wind(previous.wind_kt), pressure_hpa: previous.pressure_hpa ?? null,
    } : null,
    research_forecast: research.length ? research : null,
    research_model: research.length ? 'Ocean-Eye global track ensemble (research)' : null,
    retrieved_time: storm.current.time,
    live_storm_id: storm.id,
  };
}

function IntensityChart({ storm }: { storm: LiveStorm }) {
  const now = Date.parse(storm.current.time);
  const nowWind = storm.current.wind_kt ?? 0;
  const past = [...storm.track.filter(p => p.wind_kt != null && Date.parse(p.time) < now).map(p => ({ t: Date.parse(p.time), w: p.wind_kt as number })), { t: now, w: nowWind }];
  const future = [{ t: now, w: nowWind }, ...storm.forecast.filter(p => p.wind_kt != null).map(p => ({ t: Date.parse(p.valid_time), w: p.wind_kt as number }))];
  const all = [...past, ...future];
  if (all.length < 3) return null;
  const width = 372;
  const height = 132;
  const pad = { l: 26, r: 6, t: 6, b: 20 };
  const t0 = Math.min(...all.map(p => p.t));
  const t1 = Math.max(...all.map(p => p.t));
  const wMax = Math.max(80, ...all.map(p => p.w)) + 10;
  const x = (t: number) => pad.l + ((t - t0) / Math.max(1, t1 - t0)) * (width - pad.l - pad.r);
  const y = (w: number) => height - pad.b - (w / wMax) * (height - pad.t - pad.b);
  const path = (points: { t: number; w: number }[]) => points.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p.w).toFixed(1)}`).join(' ');
  const thresholds = [34, 64, 83, 96, 113, 137].filter(v => v < wMax);
  const days: number[] = [];
  for (let d = Math.ceil(t0 / 86400000) * 86400000; d <= t1; d += 86400000) days.push(d);
  const step = Math.max(1, Math.ceil(days.length / 6));
  return (
    <div className="lc-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Maximum sustained wind: observed and official forecast">
        {thresholds.map((v, i) => {
          const top = y(Math.min(wMax, thresholds[i + 1] ?? wMax));
          return <rect key={v} x={pad.l} y={top} width={width - pad.l - pad.r} height={y(v) - top} fill={CATEGORY_COLORS[categoryCode(v)]} opacity={0.07} />;
        })}
        {thresholds.map(v => <text key={v} x={pad.l - 5} y={y(v) + 3} textAnchor="end">{v}</text>)}
        <line className="grid" x1={pad.l} x2={width - pad.r} y1={height - pad.b} y2={height - pad.b} />
        {days.filter((_, i) => i % step === 0).map(d => (
          <text key={d} x={x(d)} y={height - 6} textAnchor="middle">{new Date(d).getUTCDate()} {new Date(d).toLocaleString('en-GB', { month: 'short', timeZone: 'UTC' })}</text>
        ))}
        <line className="now" x1={x(now)} x2={x(now)} y1={pad.t} y2={height - pad.b} />
        <path className="past" d={path(past)} />
        {future.length > 1 && <path className="future" d={path(future)} />}
        <circle cx={x(now)} cy={y(nowWind)} r={3.5} fill={categoryColor(nowWind)} stroke="#121519" strokeWidth={1.5} />
      </svg>
      <div className="lc-chart-key"><span><i />Observed</span><span><i className="future" />{storm.agency.code} forecast</span><span>knots, 1-min</span></div>
    </div>
  );
}

function timeSpan(storm: LiveStorm): { min: number; max: number } {
  const t0 = Date.parse(storm.current.time);
  const first = storm.track.length ? Date.parse(storm.track[0].time) : t0;
  return { min: -Math.min(72, Math.max(0, Math.round((t0 - first) / 3600e3))), max: storm.forecast.reduce((m, f) => Math.max(m, f.tau_hours), 0) };
}

function positionAt(storm: LiveStorm, hours: number): { lat: number; lon: number; wind: number | null } | null {
  const t0 = Date.parse(storm.current.time);
  const pts = [...storm.track.map(p => ({ h: (Date.parse(p.time) - t0) / 3600e3, lat: p.latitude, lon: p.longitude, wind: p.wind_kt })),
    { h: 0, lat: storm.current.latitude, lon: storm.current.longitude, wind: storm.current.wind_kt },
    ...storm.forecast.map(f => ({ h: f.tau_hours, lat: f.latitude, lon: f.longitude, wind: f.wind_kt }))]
    .filter((p, i, a) => a.findIndex(q => Math.abs(q.h - p.h) < 0.01) === i).sort((a, b) => a.h - b.h);
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1];
    if (hours >= a.h && hours <= b.h) {
      const f = b.h === a.h ? 0 : (hours - a.h) / (b.h - a.h), dl = ((b.lon - a.lon + 540) % 360) - 180;
      return { lat: a.lat + (b.lat - a.lat) * f, lon: a.lon + dl * f, wind: a.wind == null || b.wind == null ? (a.wind ?? b.wind) : Math.round(a.wind + (b.wind - a.wind) * f) };
    }
  }
  return null;
}

/** Forecast path from "now" onward (official if shown, else the AI track), for the moving dot. */
function forecastPath(storm: LiveStorm, official: boolean): { h: number; lat: number; lon: number }[] {
  const now = { h: 0, lat: storm.current.latitude, lon: storm.current.longitude };
  const pts = official && storm.forecast.length
    ? storm.forecast.map(f => ({ h: f.tau_hours, lat: f.latitude, lon: f.longitude }))
    : (storm.ai_track.points ?? []).map(p => ({ h: p.tau_hours, lat: p.latitude, lon: p.longitude }));
  return [now, ...pts.filter(p => p.h > 0).sort((a, b) => a.h - b.h)];
}

function along(path: { h: number; lat: number; lon: number }[], h: number): [number, number] | null {
  for (let i = 0; i < path.length - 1; i++) {
    const a = path[i], b = path[i + 1];
    if (h >= a.h && h <= b.h) {
      const f = (h - a.h) / (b.h - a.h || 1), dl = ((b.lon - a.lon + 540) % 360) - 180;
      return [a.lon + dl * f, a.lat + (b.lat - a.lat) * f];
    }
  }
  return null;
}

const LOOP_FRAMES = 8;
/** Infrared tiles go through Ocean-Eye's repainting proxy (calm palette, clear sky see-through). */
type CloudStyle = 'natural' | 'enhanced';
const tileUrl = (layer: ImageryLayer, time?: string, style: CloudStyle = 'natural') => layer.group === 'ir'
  ? `${window.location.origin}/api/live/ir-tile/${layer.id}/${time ?? layer.time}/{z}/{y}/{x}.png?style=${style}&p=9`
  : layer.tile_url.replace(layer.time, time ?? layer.time);
const motionDefault = () => {
  try {
    const saved = localStorage.getItem('oe-motion');
    if (saved != null) return saved === '1';
    return !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  } catch { return true; }
};

function TimeSlider({ storm, value, playing, onChange, onPlaying }: { storm: LiveStorm; value: number | null; playing: boolean; onChange: (h: number | null) => void; onPlaying: (p: boolean) => void }) {
  const span = timeSpan(storm);
  const h = value ?? 0;
  const when = new Date(Date.parse(storm.current.time) + h * 3600e3);
  return (
    <div className="lc-time" aria-label="Storm time slider">
      <button onClick={() => { if (!playing && (value == null || value >= span.max)) onChange(span.min); onPlaying(!playing); }}>{playing ? 'Pause' : 'Play'}</button>
      <input type="range" min={span.min} max={span.max} step={1} value={h} aria-label="Hours from the latest fix" onChange={e => { onPlaying(false); const v = Number(e.target.value); onChange(v === 0 ? null : v); }} />
      <span className="lc-time-label"><b>{h === 0 ? 'Now' : `${h > 0 ? '+' : ''}${h} h`}</b><small className={h < 0 ? 'past' : h > 0 ? 'future' : ''}>{h < 0 ? 'observed · infrared then' : h > 0 ? 'forecast' : formatUtc(storm.current.time, false)}{h !== 0 ? ` · ${when.toISOString().slice(5, 16).replace('T', ' ')}` : ''}</small></span>
    </div>
  );
}

type InsightHandlers = { place: Place | null; onPlace: (p: Place | null) => void; onTwins: (t: Twin[]) => void; onShelters: (s: Shelter[]) => void; onEye: (e: { latitude: number; longitude: number; radius_km: number | null } | null) => void;
  onImpact: (o: ImpactOverlay | null) => void; onHospitals: (h: Hospital[]) => void; onSteer: (s: Steering | null) => void };

const clock = (d: Date) => d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', timeZoneName: 'short' });
const dayClock = (d: Date) => {
  const today = new Date();
  const sameDay = d.toDateString() === today.toDateString();
  const tomorrow = new Date(today.getTime() + 864e5).toDateString() === d.toDateString();
  return `${sameDay ? '' : tomorrow ? 'tomorrow ' : d.toLocaleDateString([], { day: 'numeric', month: 'short' }) + ' '}${clock(d)}`;
};

/** "Warning 8 · issued 2:30 pm · next about 2:30 am": answers "is this still updating?". */
function WarningLine({ storm }: { storm: LiveStorm }) {
  if (storm.final_warning) return null;
  const { issued, next } = warningSchedule(storm);
  const overdue = next.getTime() < Date.now();
  return (
    <span className="lc-row-warning">
      {storm.agency.code}{storm.warning_number ? ` warning ${storm.warning_number}` : ''}{issued ? ` · issued ${dayClock(issued)}` : ''}
      {' · '}{overdue ? 'next update due now' : `next about ${dayClock(next)}`}
    </span>
  );
}

type KeyItem = { id: string; label: string; swatch: React.ReactNode };
const line = (color: string, dash?: string, width = 2.5) => <svg width="22" height="8" aria-hidden><line x1="1" y1="4" x2="21" y2="4" stroke={color} strokeWidth={width} strokeDasharray={dash} strokeLinecap="round" /></svg>;
const dot = (color: string) => <svg width="22" height="10" aria-hidden><circle cx="11" cy="5" r="4" fill={color} stroke="#0b0d10" /></svg>;
const patch = (colors: string[]) => <span className="lc-key-patch" aria-hidden>{colors.map(c => <i key={c} style={{ background: c }} />)}</span>;

/** Colour key for the map: lists only what is drawn right now. */
function MapKey({ items }: { items: KeyItem[] }) {
  const [open, setOpen] = useState(() => typeof window === 'undefined' || window.innerWidth > 860);
  if (!items.length) return null;
  return (
    <div className={`lc-key ${open ? 'open' : ''}`}>
      <button className="lc-key-toggle" aria-expanded={open} onClick={() => setOpen(o => !o)}>Map key</button>
      {open && <ul>{items.map(i => <li key={i.id}>{i.swatch}<span>{i.label}</span></li>)}</ul>}
    </div>
  );
}

type DetailTab = 'overview' | 'risk' | 'ai' | 'alerts';
const DETAIL_TABS: [DetailTab, string][] = [['overview', 'Overview'], ['risk', 'Risk'], ['ai', 'AI'], ['alerts', 'Alerts']];

function StormDetail({ storm, onClose, onOpen3d, insight }: { storm: LiveStorm; onClose: () => void; onOpen3d: () => void; insight: InsightHandlers }) {
  const ai = storm.ai_track;
  const aiByLead = new Map((ai.points ?? []).map(p => [p.tau_hours, p]));
  const { change_24h_kt: change, trend, rapid_intensification: rapid } = storm.intensity;
  const days = storm.age_hours == null ? null : storm.age_hours / 24;
  const [tab, setTab] = useState<DetailTab>('overview');
  useEffect(() => { setTab('overview'); }, [storm.id]);
  return (
    <aside className="lc-detail" aria-label={`${stormTitle(storm)} details`}>
      <header className="lc-detail-head">
        <button className="lc-close" onClick={onClose} aria-label="Close storm details"><X size={16} /></button>
        <p>{storm.basin.label} · {storm.agency.code} {storm.code}{storm.warning_number ? ` · warning ${storm.warning_number}` : ''}</p>
        <h2>{categoryBadge(storm.current.wind_kt)}{stormTitle(storm)}</h2>
        <div className="lc-detail-sub">{storm.category.label}</div>
        <div className="lc-notes">
          <span>Fix {formatUtc(storm.current.time)} ({formatAge(storm.freshness.age_hours)})</span>
          {storm.freshness.status === 'STALE' && <span className="warn">Fix is more than a day old</span>}
          {storm.final_warning && <span className="warn">Final warning issued</span>}
          {rapid && <span className="hot">Rapid intensification</span>}
        </div>
      </header>

      <nav className="lc-tabs" role="tablist" aria-label="Storm details sections">
        {DETAIL_TABS.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>)}
      </nav>

      <dl className="lc-facts" hidden={tab !== 'overview'}>
        <div><dt>Max wind</dt><dd>{storm.current.wind_kt ?? '–'} kt<small>{kmh(storm.current.wind_kt)}</small></dd></div>
        <div><dt>Gusts</dt><dd>{storm.current.gust_kt ?? '–'}{storm.current.gust_kt ? ' kt' : ''}<small>{storm.current.gust_kt ? kmh(storm.current.gust_kt) : 'not reported'}</small></dd></div>
        <div><dt>24 h change</dt><dd className={trend === 'INTENSIFYING' ? 'lc-trend-up' : trend === 'WEAKENING' ? 'lc-trend-down' : ''}>{change == null ? '–' : `${change > 0 ? '+' : ''}${change} kt`}<small>{trend === 'UNKNOWN' ? 'not enough data' : trend.toLowerCase()}</small></dd></div>
        <div><dt>Moving</dt><dd>{compass(storm.current.movement_dir_deg)} {storm.current.movement_speed_kt ?? '–'} kt<small>{storm.current.movement_dir_deg ?? '–'}° · {kmh(storm.current.movement_speed_kt)}</small></dd></div>
        <div><dt>Pressure</dt><dd>{storm.current.pressure_hpa ?? '–'}{storm.current.pressure_hpa ? ' hPa' : ''}<small>{storm.current.pressure_hpa ? 'central' : 'not in warning'}</small></dd></div>
        <div><dt>Position</dt><dd style={{ fontSize: 14 }}>{formatLatLon(storm.current.latitude, storm.current.longitude)}<small>at last fix</small></dd></div>
        <div><dt>Peak so far</dt><dd>{storm.peak_wind_kt ?? '–'} kt<small>forecast peak {storm.forecast_peak_wind_kt ?? '–'} kt</small></dd></div>
        <div><dt>Age</dt><dd>{days == null ? '–' : `${days.toFixed(1)} d`}<small>since first fix</small></dd></div>
        <div><dt>Distance</dt><dd>{storm.track_distance_km.toLocaleString()} km<small>travelled</small></dd></div>
      </dl>

      <section hidden={tab !== 'overview'} className="lc-section">
        <h3>Intensity <span>{storm.wind_averaging}</span></h3>
        <IntensityChart storm={storm} />
      </section>

      <section hidden={tab !== 'overview'} className="lc-section">
        <h3>Forecast <span>{storm.agency.code} official · AI gap = distance to Ocean-Eye AI</span></h3>
        {storm.forecast.length === 0 ? (
          <p style={{ margin: 0, color: 'var(--lc-text-2)' }}>No forecast positions in the latest {storm.agency.code} product.</p>
        ) : (
          <table className="lc-table">
            <thead><tr><th>Lead</th><th>Valid (UTC)</th><th>Position</th><th>Wind</th><th>AI gap</th></tr></thead>
            <tbody>
              {storm.forecast.map(p => {
                const gap = aiByLead.get(p.tau_hours)?.distance_from_official_km;
                return (
                  <tr key={p.tau_hours}>
                    <td>+{p.tau_hours}h</td>
                    <td>{formatUtc(p.valid_time).replace(' UTC', '')}</td>
                    <td>{formatLatLon(p.latitude, p.longitude)}</td>
                    <td><span className="lc-swatch" style={{ background: categoryColor(p.wind_kt) }} />{p.wind_kt ?? '–'}</td>
                    <td>{gap != null ? `${Math.round(gap)} km` : '–'}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        <div className={`lc-ai ${ai.status === 'AVAILABLE' ? '' : 'off'}`}>
          <b>Ocean-Eye AI track</b>
          {ai.status === 'AVAILABLE'
            ? <>Research model run on the last {ai.input_fix_count} six-hourly {storm.agency.code} fixes, drawn in purple. Circles show its historical 80% error range. It is not an official forecast.{ai.input_domain === 'OUTSIDE_TRAINING_RANGE' ? ' This storm is outside the conditions the model was trained on.' : ''}</>
            : <>{ai.reason ?? 'Not available for this storm.'}</>}
        </div>
      </section>

      <section hidden={tab !== 'overview'} className="lc-section">
        <h3>Sources</h3>
        <div className="lc-links">
          {storm.links.warning_text && <a href={storm.links.warning_text} target="_blank" rel="noopener noreferrer">Warning text <ArrowUpRight size={12} /></a>}
          {storm.links.warning_graphic && <a href={storm.links.warning_graphic} target="_blank" rel="noopener noreferrer">Warning graphic <ArrowUpRight size={12} /></a>}
          {storm.links.satellite_image && <a href={storm.links.satellite_image} target="_blank" rel="noopener noreferrer">Satellite image <ArrowUpRight size={12} /></a>}
          <a href={storm.agency.url} target="_blank" rel="noopener noreferrer">{storm.agency.name} <ArrowUpRight size={12} /></a>
        </div>
      </section>

      <section hidden={tab !== 'overview'} className="lc-section lc-ask">
        <ExplainCyclone context={explanationContext(storm)} label={`Ask about ${stormTitle(storm)}`} />
      </section>

      <section hidden={tab !== 'risk'} className="lc-section">
        <h3>People at risk <span>inside the forecast wind zones</span></h3>
        <PeopleAtRisk key={storm.id} url={`/api/live/cyclones/${encodeURIComponent(storm.id)}/impact`} hospitalsUrl={`/api/impact/hospitals?storm_id=${encodeURIComponent(storm.id)}`} onOverlay={insight.onImpact} onHospitals={insight.onHospitals} />
      </section>

      <section hidden={tab !== 'risk'} className="lc-section">
        <h3>Who is in the path <span>closest approach on the {storm.agency.code} track</span></h3>
        <LandThreat storm={storm} />
      </section>

      <section hidden={tab !== 'risk'} className="lc-section">
        <h3>What if it hits my place? <span>arrival, strength, shelters</span></h3>
        <MyPlacePanel storm={storm} place={insight.place} onPlace={insight.onPlace} onShelters={insight.onShelters} />
      </section>

      <section hidden={tab !== 'ai'} className="lc-section fa-ai-section">
        <h3>AI reads the clouds <span>wind estimated from the satellite picture alone</span></h3>
        <CloudReader key={storm.id} latitude={storm.current.latitude} longitude={storm.current.longitude} officialKt={storm.current.wind_kt} agency={storm.agency.code} />
      </section>

      <section hidden={tab !== 'ai'} className="lc-section">
        <h3>Forecast with steering winds <span>track AI + GFS upper-air winds</span></h3>
        <SteeringPanel key={storm.id} storm={storm} onSteer={insight.onSteer} />
      </section>

      <section hidden={tab !== 'ai'} className="lc-section">
        <h3>Satellite <span>live infrared · NASA GIBS</span></h3>
        <IrAnalysisCard key={storm.id} latitude={storm.current.latitude} longitude={storm.current.longitude} onOpen3d={onOpen3d} />
      </section>

      <section hidden={tab !== 'ai'} className="lc-section">
        <h3>Rapid strengthening <span>warning-sign checklist</span></h3>
        <RiSignal key={storm.id} storm={storm} onEye={insight.onEye} />
      </section>

      <section hidden={tab !== 'ai'} className="lc-section">
        <h3>Storm twins <span>past storms most like this one</span></h3>
        <TwinsPanel key={storm.id} storm={storm} onTwins={insight.onTwins} />
      </section>

      <section hidden={tab !== 'alerts'} className="lc-section">
        <h3>Briefing and alerts <span>6 languages · voice · WhatsApp</span></h3>
        <BriefingPanel storm={storm} place={insight.place} />
      </section>

      <p className="lc-fine">Positions, winds and forecasts are copied from the {storm.agency.name}. For warnings and safety decisions, follow the issuing agency and your national weather service.</p>
    </aside>
  );
}

export default function LiveCyclones({ initialStormId }: Props) {
  const mapNode = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const autoSelected = useRef(Boolean(initialStormId));
  const [mapReady, setMapReady] = useState(false);
  const [feed, setFeed] = useState<LiveFeed | null>(null);
  const [imagery, setImagery] = useState<ImageryFeed | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedId, setSelectedId] = useState(initialStormId ?? '');
  const [layersOpen, setLayersOpen] = useState(false);
  const [toggles, setToggles] = useState<LayerToggles>({ ir: true, truecolor: false, official: true, ai: true, baseline: false, radii: true, lowcoast: false });
  const [irOpacity, setIrOpacity] = useState(0.9);
  const [show3d, setShow3d] = useState(false);
  const [twins, setTwins] = useState<Twin[]>([]);
  const [place, setPlace] = useState<Place | null>(() => { try { return JSON.parse(localStorage.getItem('oe-my-place') ?? 'null'); } catch { return null; } });
  const [shelters, setShelters] = useState<Shelter[]>([]);
  const [eye, setEye] = useState<{ latitude: number; longitude: number; radius_km: number | null } | null>(null);
  const [scrub, setScrub] = useState<number | null>(null);
  const [impactOverlay, setImpactOverlay] = useState<ImpactOverlay | null>(null);
  const [hospitals, setHospitals] = useState<Hospital[]>([]);
  const [steer, setSteer] = useState<Steering | null>(null);
  const [scrubPlaying, setScrubPlaying] = useState(false);
  const [motion, setMotion] = useState(motionDefault);
  const [cloudStyle, setCloudStyle] = useState<CloudStyle>(() => (localStorage.getItem('oe-cloud-style') === 'enhanced' ? 'enhanced' : 'natural'));
  const [loopOn, setLoopOn] = useState(false);
  const [loopReady, setLoopReady] = useState(false);
  const [loopFrame, setLoopFrame] = useState(LOOP_FRAMES - 1);
  const [, setTick] = useState(0);

  const storms = useMemo(() => feed?.storms ?? [], [feed]);
  const selected = storms.find(s => s.id === selectedId) ?? null;

  const load = useCallback(async (force = false) => {
    setLoading(true);
    try {
      const [nextFeed, nextImagery] = await Promise.all([
        api<LiveFeed>(`/api/live/cyclones${force ? '?refresh=true' : ''}`),
        api<ImageryFeed>('/api/live/imagery').catch(() => null),
      ]);
      setFeed(nextFeed);
      if (nextImagery) setImagery(nextImagery);
      setError('');
    } catch (e) {
      setError((e as Error).message || 'Live feed unavailable');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), REFRESH_MS);
    const clock = window.setInterval(() => setTick(t => t + 1), 60 * 1000);
    return () => { window.clearInterval(timer); window.clearInterval(clock); };
  }, [load]);

  // Open the strongest active storm on first load so its track and details are visible at once.
  useEffect(() => {
    if (autoSelected.current || !feed?.storms.length) return;
    autoSelected.current = true;
    const strongest = feed.storms.find(s => !s.final_warning) ?? feed.storms[0];
    if (window.innerWidth > 860) setSelectedId(strongest.id);
  }, [feed]);

  // Map.
  useEffect(() => {
    if (!mapNode.current) return;
    const map = new MapLibreMap({
      container: mapNode.current,
      style: BASEMAP,
      center: [100, 0],
      zoom: 1.6,
      minZoom: 1,
      maxZoom: 9,
      attributionControl: false,
    });
    mapRef.current = map;
    map.addControl(new NavigationControl({ showCompass: false }), 'bottom-right');
    map.addControl(new AttributionControl({ compact: true }), 'bottom-right');
    map.on('load', () => {
      for (const code of SCALE) {
        for (const hemisphere of ['n', 's'] as const) {
          const image = cycloneSymbol(CATEGORY_COLORS[code], hemisphere === 's');
          if (image) map.addImage(`cyclone-${code}-${hemisphere}`, image, { pixelRatio: 2 });
        }
      }
      const unk = cycloneSymbol(CATEGORY_COLORS.UNK, false);
      const unkS = cycloneSymbol(CATEGORY_COLORS.UNK, true);
      if (unk) map.addImage('cyclone-UNK-n', unk, { pixelRatio: 2 });
      if (unkS) map.addImage('cyclone-UNK-s', unkS, { pixelRatio: 2 });

      // Quieter basemap so storms and clouds carry the picture.
      for (const layer of map.getStyle().layers ?? []) {
        if (layer.type === 'symbol' && /road|highway|poi|aeroway|oneway|place_(other|suburb|village|town)/.test(layer.id)) {
          map.setLayoutProperty(layer.id, 'visibility', 'none');
        }
      }

      // Ocean look: NASA Blue Marble relief with sea-floor depth under everything, in place of
      // the flat dark water and land fills.
      const firstLayer = (map.getStyle().layers ?? []).find(l => l.type !== 'background')?.id;
      map.addSource('relief', {
        type: 'raster', tileSize: 256, maxzoom: 8,
        tiles: ['https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/2004-08-01/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg'],
        attribution: 'NASA Blue Marble',
      });
      map.addLayer({ id: 'relief', type: 'raster', source: 'relief', paint: { 'raster-brightness-max': 0.9, 'raster-saturation': 0.25, 'raster-contrast': 0.05 } }, firstLayer);
      for (const layer of map.getStyle().layers ?? []) {
        if (layer.type === 'fill' && layer.id !== 'relief') map.setLayoutProperty(layer.id, 'visibility', 'none');
      }

      for (const id of SOURCE_SOURCES) map.addSource(id, { type: 'geojson', data: emptyCollection(), lineMetrics: id === 'tracks' });
      const focusOpacity = (on: number, off: number) => ['case', ['==', ['get', 'focus'], 1], on, off] as unknown as number;
      const selectedWidth = (on: number, off: number) => ['case', ['==', ['get', 'selected'], 1], on, off] as unknown as number;
      const radiiColor = ['match', ['get', 'threshold'], 64, '#ff6b5e', 50, '#ffb04a', '#ffe08a'] as unknown as string;

      map.addLayer({ id: 'ai-cones', type: 'fill', source: 'aiCones', paint: { 'fill-color': '#c58bff', 'fill-opacity': 0.05 } });
      map.addLayer({ id: 'ai-cones-line', type: 'line', source: 'aiCones', paint: { 'line-color': '#c58bff', 'line-opacity': 0.35, 'line-width': 0.75 } });
      map.addLayer({ id: 'radii-fill', type: 'fill', source: 'radii', paint: { 'fill-color': radiiColor, 'fill-opacity': focusOpacity(0.16, 0.06) } });
      map.addLayer({ id: 'radii-line', type: 'line', source: 'radii', paint: { 'line-color': radiiColor, 'line-width': 1, 'line-opacity': focusOpacity(0.8, 0.3) } });
      map.addLayer({ id: 'baseline-line', type: 'line', source: 'baseline', paint: { 'line-color': '#8b949e', 'line-width': 1.25, 'line-dasharray': [1, 2.5] } });
      // Past track: a glowing ice-blue comet tail, faint where the storm was long ago, bright at "now".
      const tail = ['interpolate', ['linear'], ['line-progress'], 0, 'rgba(95,212,255,0)', 0.3, 'rgba(95,212,255,0.35)', 0.8, 'rgba(95,212,255,0.95)', 1, '#eafbff'] as unknown as ExpressionSpecification;
      map.addLayer({
        id: 'tracks-glow', type: 'line', source: 'tracks', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-gradient': tail, 'line-width': selectedWidth(14, 9), 'line-blur': 9, 'line-opacity': focusOpacity(0.45, 0.15) },
      });
      map.addLayer({
        id: 'tracks-line', type: 'line', source: 'tracks', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-gradient': tail, 'line-width': selectedWidth(3.2, 2), 'line-opacity': focusOpacity(1, 0.45) },
      });
      map.addLayer({
        id: 'track-points', type: 'circle', source: 'trackPoints', minzoom: 4,
        paint: { 'circle-color': '#bdf0ff', 'circle-radius': 1.6, 'circle-opacity': focusOpacity(0.55, 0.2) },
      });
      // Official forecast: a soft glow under a line of round dots that flow forward (animated below).
      map.addLayer({ id: 'official-glow', type: 'line', source: 'official', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#ffffff', 'line-width': selectedWidth(9, 6), 'line-blur': 7, 'line-opacity': focusOpacity(0.22, 0.08) } });
      map.addLayer({ id: 'official-line', type: 'line', source: 'official', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#ffffff', 'line-width': selectedWidth(3.4, 2.4), 'line-dasharray': [0, 2.2], 'line-opacity': focusOpacity(0.95, 0.4) } });
      map.addLayer({
        id: 'official-points', type: 'circle', source: 'officialPoints',
        paint: { 'circle-color': 'rgba(14,42,71,0.55)', 'circle-radius': selectedWidth(4.5, 3), 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1.6, 'circle-opacity': focusOpacity(1, 0.45), 'circle-stroke-opacity': focusOpacity(0.95, 0.4) },
      });
      map.addLayer({
        id: 'official-labels', type: 'symbol', source: 'officialPoints', filter: ['==', ['get', 'selected'], 1],
        layout: { 'text-field': ['get', 'label'], 'text-size': 11, 'text-offset': [0.9, 0], 'text-anchor': 'left', 'text-font': ['Noto Sans Regular'] },
        paint: { 'text-color': '#c9ced6', 'text-halo-color': '#0b0d10', 'text-halo-width': 1.5 },
      });
      map.addLayer({ id: 'ai-line', type: 'line', source: 'ai', paint: { 'line-color': '#c58bff', 'line-width': selectedWidth(2, 1.25), 'line-opacity': focusOpacity(0.95, 0.35) } });
      map.addLayer({ id: 'ai-points', type: 'circle', source: 'aiPoints', paint: { 'circle-color': '#c58bff', 'circle-radius': 2.5, 'circle-opacity': focusOpacity(1, 0.35) } });
      map.addLayer({
        id: 'centers', type: 'symbol', source: 'centers',
        layout: {
          'icon-image': ['get', 'icon'],
          'icon-size': selectedWidth(1.15, 0.9),
          'icon-allow-overlap': true,
          'text-field': ['format', ['get', 'name'], { 'font-scale': 1 }, '\n', {}, ['get', 'sub'], { 'font-scale': 0.82, 'text-font': ['literal', ['Noto Sans Regular']] }],
          'text-font': ['Noto Sans Bold'],
          'text-size': 13,
          'text-anchor': 'left',
          'text-justify': 'left',
          'text-offset': [1.6, 0],
          'text-allow-overlap': true,
        },
        paint: { 'text-color': '#f1f3f5', 'text-halo-color': '#0b0d10', 'text-halo-width': 1.6, 'icon-opacity': focusOpacity(1, 0.75), 'text-opacity': focusOpacity(1, 0.7) },
      });

      map.addSource('anim', { type: 'geojson', data: emptyCollection() });
      map.addLayer({ id: 'anim-dot-glow', type: 'circle', source: 'anim', paint: { 'circle-radius': 10, 'circle-color': ['get', 'color'], 'circle-opacity': 0.28, 'circle-blur': 0.8 } }, 'centers');
      map.addLayer({ id: 'anim-dot', type: 'circle', source: 'anim', paint: { 'circle-radius': 4.5, 'circle-color': ['get', 'color'], 'circle-stroke-color': '#0b0d10', 'circle-stroke-width': 1.5 } }, 'centers');

      const pick = (event: MapMouseEvent & { features?: unknown[] }) => {
        const feature = (event.features as { properties?: { id?: string } }[] | undefined)?.[0];
        if (feature?.properties?.id) setSelectedId(feature.properties.id);
      };
      for (const layer of ['centers', 'tracks-line', 'official-line', 'ai-line']) {
        map.on('click', layer, pick);
        map.on('mouseenter', layer, () => { map.getCanvas().style.cursor = 'pointer'; });
        map.on('mouseleave', layer, () => { map.getCanvas().style.cursor = ''; });
      }
      map.addSource('dem', { type: 'raster-dem', tiles: ['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'], encoding: 'terrarium', tileSize: 256, maxzoom: 11, attribution: 'Elevation: Mapzen / AWS Terrain Tiles' });
      map.addLayer({ id: 'lowcoast', type: 'color-relief', source: 'dem', layout: { visibility: 'none' },
        paint: { 'color-relief-color': ['interpolate', ['linear'], ['elevation'], -0.5, 'rgba(0,0,0,0)', 0, 'rgba(70,160,255,0.75)', 3, 'rgba(70,160,255,0.6)', 6, 'rgba(70,160,255,0.38)', 10, 'rgba(70,160,255,0.12)', 10.5, 'rgba(0,0,0,0)'] } }, 'radii-fill');
      map.addSource('insight', { type: 'geojson', data: emptyCollection() });
      const k = (v: string) => ['==', ['get', 'kind'], v] as ['==', ['get', string], string];
      map.addLayer({ id: 'twin-before', type: 'line', source: 'insight', filter: k('twin-before'), paint: { 'line-color': ['get', 'color'], 'line-width': 1.2, 'line-opacity': 0.45, 'line-dasharray': [1, 2] } });
      map.addLayer({ id: 'twin-after', type: 'line', source: 'insight', filter: k('twin-after'), paint: { 'line-color': ['get', 'color'], 'line-width': 2, 'line-opacity': 0.85 } });
      map.addLayer({ id: 'twin-label', type: 'symbol', source: 'insight', filter: k('twin-end'), layout: { 'text-field': ['get', 'label'], 'text-font': ['Noto Sans Regular'], 'text-size': 11, 'text-offset': [0, 1], 'text-anchor': 'top' }, paint: { 'text-color': ['get', 'color'], 'text-halo-color': '#0b0d10', 'text-halo-width': 1.4 } });
      map.addLayer({ id: 'eye-ring', type: 'line', source: 'insight', filter: k('eye'), paint: { 'line-color': '#ffffff', 'line-width': 2, 'line-dasharray': [2, 1] } });
      map.addLayer({ id: 'shelters', type: 'circle', source: 'insight', filter: k('shelter'), paint: { 'circle-radius': 4, 'circle-color': ['case', ['==', ['get', 'type'], 'Hospital'], '#ff8fb1', '#5ed3c4'], 'circle-stroke-color': '#0b0d10', 'circle-stroke-width': 1 } });
      map.addLayer({ id: 'place-line', type: 'line', source: 'insight', filter: k('place-line'), paint: { 'line-color': '#ffbe55', 'line-width': 1.2, 'line-dasharray': [2, 2] } });
      map.addLayer({ id: 'place', type: 'circle', source: 'insight', filter: k('place'), paint: { 'circle-radius': 6, 'circle-color': '#ffbe55', 'circle-stroke-color': '#0b0d10', 'circle-stroke-width': 2 } });
      map.addLayer({ id: 'place-label', type: 'symbol', source: 'insight', filter: k('place'), layout: { 'text-field': ['get', 'label'], 'text-font': ['Noto Sans Bold'], 'text-size': 12, 'text-offset': [0, 1.2], 'text-anchor': 'top' }, paint: { 'text-color': '#ffbe55', 'text-halo-color': '#0b0d10', 'text-halo-width': 1.6 } });
      map.addLayer({ id: 'steer-wind-halo', type: 'line', source: 'insight', filter: k('steer-wind'), layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#0b0d10', 'line-width': 6, 'line-opacity': 0.75 } });
      map.addLayer({ id: 'steer-wind', type: 'line', source: 'insight', filter: k('steer-wind'), layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#4fd1a5', 'line-width': 3 } });
      map.addLayer({ id: 'steer-line', type: 'line', source: 'insight', filter: k('steer-line'), paint: { 'line-color': '#4fd1a5', 'line-width': 2.2, 'line-dasharray': [2, 1] } });
      map.addLayer({ id: 'steer-point', type: 'circle', source: 'insight', filter: k('steer-point'), paint: { 'circle-radius': 3, 'circle-color': '#4fd1a5', 'circle-stroke-color': '#0b0d10', 'circle-stroke-width': 1 } });
      map.addLayer({ id: 'steer-label', type: 'symbol', source: 'insight', filter: k('steer-point'), layout: { 'text-field': ['get', 'label'], 'text-font': ['Noto Sans Regular'], 'text-size': 10.5, 'text-offset': [0, 1], 'text-anchor': 'top' }, paint: { 'text-color': '#4fd1a5', 'text-halo-color': '#0b0d10', 'text-halo-width': 1.4 } });
      map.addLayer({ id: 'hospitals', type: 'circle', source: 'insight', filter: k('hospital'), paint: { 'circle-radius': 3.5, 'circle-color': '#ff8fb1', 'circle-stroke-color': '#0b0d10', 'circle-stroke-width': 1 } });
      map.addLayer({ id: 'scrub', type: 'circle', source: 'insight', filter: k('scrub'), paint: { 'circle-radius': 9, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': ['get', 'color'], 'circle-stroke-width': 3 } });
      map.addLayer({ id: 'scrub-label', type: 'symbol', source: 'insight', filter: k('scrub'), layout: { 'text-field': ['get', 'label'], 'text-font': ['Noto Sans Bold'], 'text-size': 12, 'text-offset': [0, -1.6], 'text-anchor': 'bottom' }, paint: { 'text-color': '#eceef1', 'text-halo-color': '#0b0d10', 'text-halo-width': 1.6 } });
      setMapReady(true);
    });
    return () => { map.remove(); mapRef.current = null; setMapReady(false); };
  }, []);

  // Satellite imagery, drawn under borders and place names.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !imagery) return;
    const before = map.getLayer('boundary_state') ? 'boundary_state' : undefined;
    for (const layer of imagery.layers) {
      const id = `gibs-${layer.id}`;
      if (map.getSource(id)) continue;
      const bounds = layer.bounds.map((v, i) => (i % 2 === 0 ? Math.max(-180, Math.min(180, v)) : v)) as [number, number, number, number];
      map.addSource(id, { type: 'raster', tiles: [tileUrl(layer, undefined, cloudStyle)], tileSize: 256, maxzoom: layer.max_zoom, bounds, attribution: imagery.attribution });
      map.addLayer({
        id, type: 'raster', source: id,
        paint: { 'raster-opacity': 0, 'raster-fade-duration': 200 },
      }, before);
    }
  }, [imagery, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !imagery) return;
    for (const layer of imagery.layers) {
      const id = `gibs-${layer.id}`;
      if (!map.getLayer(id)) continue;
      const visible = layer.group === 'ir' ? toggles.ir && !(loopOn && loopReady) : toggles.truecolor;
      map.setPaintProperty(id, 'raster-opacity', visible ? (layer.group === 'ir' ? irOpacity : 0.9) : 0);
    }
  }, [imagery, mapReady, toggles.ir, toggles.truecolor, irOpacity, loopOn, loopReady]);

  // Cloud video: the last 8 hourly infrared pictures, loaded as hidden layers, then shown in turn.
  const irLayerList = useMemo(() => imagery?.layers.filter(l => l.group === 'ir') ?? [], [imagery]);
  const loopTimes = useMemo(() => {
    const latest = irLayerList.map(l => Date.parse(l.time)).filter(Number.isFinite).sort().at(-1);
    return latest == null ? [] : Array.from({ length: LOOP_FRAMES }, (_, i) => latest - (LOOP_FRAMES - 1 - i) * 3600e3);
  }, [irLayerList]);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !loopOn || !loopTimes.length) return;
    const before = map.getLayer('boundary_state') ? 'boundary_state' : undefined;
    const ids: string[] = [];
    loopTimes.forEach((t, k) => {
      const stamp = new Date(t).toISOString().replace('.000', '');
      for (const layer of irLayerList) {
        const id = `loop-${k}-${layer.id}`;
        ids.push(id);
        const bounds = layer.bounds.map((v, i) => (i % 2 === 0 ? Math.max(-180, Math.min(180, v)) : v)) as [number, number, number, number];
        map.addSource(id, { type: 'raster', tiles: [tileUrl(layer, stamp, cloudStyle)], tileSize: 256, maxzoom: layer.max_zoom, bounds });
        map.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': 0, 'raster-fade-duration': 0 } }, before);
      }
    });
    const started = Date.now();
    const wait = window.setInterval(() => {
      if (ids.every(id => map.isSourceLoaded(id)) || Date.now() - started > 15000) { window.clearInterval(wait); setLoopReady(true); }
    }, 300);
    return () => {
      window.clearInterval(wait);
      setLoopReady(false);
      if (!mapRef.current) return;
      for (const id of ids) { if (map.getLayer(id)) map.removeLayer(id); if (map.getSource(id)) map.removeSource(id); }
    };
  }, [loopOn, loopTimes, irLayerList, mapReady, cloudStyle]);
  useEffect(() => {
    if (!loopOn || !loopReady) return;
    let frame = 0;
    setLoopFrame(0);
    let t: number;
    const step = () => {
      frame = (frame + 1) % LOOP_FRAMES;
      setLoopFrame(frame);
      t = window.setTimeout(step, frame === LOOP_FRAMES - 1 ? 1400 : 550);
    };
    t = window.setTimeout(step, 550);
    return () => window.clearTimeout(t);
  }, [loopOn, loopReady]);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !loopOn || !loopReady) return;
    for (let k = 0; k < LOOP_FRAMES; k++) for (const layer of irLayerList) {
      const id = `loop-${k}-${layer.id}`;
      if (map.getLayer(id)) map.setPaintProperty(id, 'raster-opacity', k === loopFrame ? irOpacity : 0);
    }
  }, [loopFrame, loopOn, loopReady, irLayerList, irOpacity, mapReady]);
  const startLoop = () => {
    if (loopOn) { setLoopOn(false); return; }
    setScrubPlaying(false);
    setScrub(null);
    if (!toggles.ir) setToggles(t => ({ ...t, ir: true }));
    setLoopOn(true);
  };

  // Storm symbol: a white eye ring with a soft ice-blue glow, spinning the storm's way, plus a pulse.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    map.setPaintProperty('centers', 'icon-opacity', 0);
    map.setPaintProperty('centers', 'text-opacity', 0); // the name sits in the marker's pill instead
    const markers = storms.map(storm => {
      const southern = storm.current.latitude < 0;
      const wind = storm.current.wind_kt ?? 30;
      const isSel = storm.id === selectedId;
      const el = document.createElement('div');
      el.className = `lc-storm ${isSel ? 'selected' : ''} ${selectedId && !isSel ? 'dim' : ''} ${motion ? '' : 'still'} ${storm.final_warning ? 'final' : ''}`;
      el.style.setProperty('--spin', `${Math.max(1.4, 6 - wind / 30).toFixed(2)}s`);
      el.style.setProperty('--dir', southern ? 'normal' : 'reverse');
      const code = categoryCode(storm.current.wind_kt);
      const cat = code.startsWith('C') ? `Cat ${code.slice(1)}` : code;
      el.innerHTML = `${isSel || !selectedId ? '<i class="lc-storm-pulse"></i>' : ''}<span class="lc-storm-ring"></span><span class="lc-storm-eye"></span>`
        + `<span class="lc-storm-label"><b></b><small>${cat} · ${storm.current.wind_kt ?? '–'} kt</small></span>`;
      (el.querySelector('.lc-storm-label b') as HTMLElement).textContent = stormTitle(storm);
      el.setAttribute('aria-hidden', 'true');
      el.addEventListener('click', () => setSelectedId(storm.id));
      return new Marker({ element: el }).setLngLat([storm.current.longitude, storm.current.latitude]).addTo(map);
    });
    return () => markers.forEach(m => m.remove());
  }, [storms, selectedId, motion, mapReady]);

  // Forecast dots flow forward along the official line.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !motion || !map.getLayer('official-line')) return;
    const steps = Array.from({ length: 11 }, (_, i) => { const s = (i / 11) * 2.2; return s === 0 ? [0, 2.2] : [0, s, 0, 2.2 - s]; });
    let i = 0;
    const t = window.setInterval(() => { i = (i + 1) % steps.length; map.setPaintProperty('official-line', 'line-dasharray', steps[i]); }, 90);
    return () => { window.clearInterval(t); if (map.getLayer('official-line')) map.setPaintProperty('official-line', 'line-dasharray', [0, 2.2]); };
  }, [motion, mapReady]);

  // A dot that keeps travelling along the selected storm's forecast, "now" to the last forecast point.
  useEffect(() => {
    const map = mapRef.current;
    const src = map?.getSource('anim') as GeoJSONSource | undefined;
    if (!map || !mapReady || !src) return;
    const path = selected && motion && (toggles.official || toggles.ai) ? forecastPath(selected, toggles.official) : [];
    if (path.length < 2) { src.setData(emptyCollection()); return; }
    const color = toggles.official && selected!.forecast.length ? '#ffffff' : '#c58bff';
    const end = path[path.length - 1].h;
    const travel = 6000, rest = 900;
    let raf = 0, last = 0;
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick);
      if (now - last < 33) return;
      last = now;
      const phase = now % (travel + rest);
      const at = along(path, Math.min(1, phase / travel) * end);
      src.setData({ type: 'FeatureCollection', features: at ? [{ type: 'Feature', properties: { color }, geometry: { type: 'Point', coordinates: at } }] : [] });
    };
    raf = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(raf); src.setData(emptyCollection()); };
  }, [selected, motion, toggles.official, toggles.ai, mapReady]);
  // Flowing wind streaks around each active storm (modelled vortex; see lib/windParticles.ts).
  const windKey = storms.filter(s => !s.final_warning).map(s => `${s.id}:${s.current.latitude},${s.current.longitude},${s.current.wind_kt}`).join('|');
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !motion) return;
    const live = storms.filter(s => !s.final_warning).map(s => s.current);
    return startWindParticles(map, live);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [windKey, motion, mapReady]);
  const setCloudStyleSaved = (v: CloudStyle) => { setCloudStyle(v); try { localStorage.setItem('oe-cloud-style', v); } catch { /* private mode */ } };
  const setMotionSaved = (on: boolean) => { setMotion(on); try { localStorage.setItem('oe-motion', on ? '1' : '0'); } catch { /* private mode */ } };

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const data = buildFeatures(storms, selectedId);
    for (const id of SOURCE_SOURCES) (map.getSource(id) as GeoJSONSource | undefined)?.setData(data[id]);
  }, [storms, selectedId, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const set = (ids: string[], on: boolean) => ids.forEach(id => map.getLayer(id) && map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none'));
    set(['official-glow', 'official-line', 'official-points', 'official-labels'], toggles.official);
    set(['ai-line', 'ai-points', 'ai-cones', 'ai-cones-line'], toggles.ai);
    set(['baseline-line'], toggles.baseline);
    set(['radii-fill', 'radii-line'], toggles.radii);
    set(['lowcoast'], toggles.lowcoast);
  }, [toggles, mapReady]);

  // Fit to the selected storm, or to all storms; only when the selection or storm set changes.
  const stormKey = storms.map(s => s.id).join('|');
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !storms.length) return;
    const wide = window.innerWidth > 860;
    if (selected) {
      map.fitBounds(stormBounds(selected), {
        padding: wide ? { top: 40, bottom: 70, left: 340, right: 440 } : { top: 30, bottom: window.innerHeight * 0.66, left: 30, right: 30 },
        maxZoom: 6, duration: 800,
      });
    } else {
      const lons = unwrapLongitudes(storms.map(s => s.current.longitude), storms[0].current.longitude);
      const bounds = new LngLatBounds([lons[0], storms[0].current.latitude], [lons[0], storms[0].current.latitude]);
      storms.forEach((s, i) => bounds.extend([lons[i], s.current.latitude]));
      map.fitBounds(bounds, { padding: wide ? { top: 60, bottom: 80, left: 360, right: 80 } : { top: 60, bottom: window.innerHeight * 0.42, left: 70, right: 70 }, maxZoom: 4, duration: 800 });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId, mapReady, stormKey]);

  // Insight overlays: storm twins, my place, shelters, detected eye and the time-slider marker.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const f: GeoJSON.Feature[] = [];
    twins.forEach((t, i) => {
      const color = TWIN_COLORS[i % TWIN_COLORS.length];
      if (t.path_before.length > 1) f.push({ type: 'Feature', properties: { kind: 'twin-before', color }, geometry: { type: 'LineString', coordinates: t.path_before } });
      if (t.path_after.length > 1) f.push({ type: 'Feature', properties: { kind: 'twin-after', color }, geometry: { type: 'LineString', coordinates: t.path_after } });
      const end = t.path_after[t.path_after.length - 1];
      if (end) f.push({ type: 'Feature', properties: { kind: 'twin-end', color, label: `${t.name} ${t.season}` }, geometry: { type: 'Point', coordinates: end } });
    });
    if (eye) {
      const r = Math.max(12, eye.radius_km ?? 15);
      f.push({ type: 'Feature', properties: { kind: 'eye' }, geometry: { type: 'LineString', coordinates: Array.from({ length: 49 }, (_, i) => { const a = (i / 48) * Math.PI * 2; return [eye.longitude + (r / (111.2 * Math.cos((eye.latitude * Math.PI) / 180))) * Math.cos(a), eye.latitude + (r / 111.2) * Math.sin(a)]; }) } });
    }
    for (const s of shelters) f.push({ type: 'Feature', properties: { kind: 'shelter', type: s.kind }, geometry: { type: 'Point', coordinates: [s.longitude, s.latitude] } });
    if (place && selected) {
      const im = impactAt(selected, place.lat, place.lon);
      f.push({ type: 'Feature', properties: { kind: 'place', label: `${place.name} · ${im.closest_km.toLocaleString()} km` }, geometry: { type: 'Point', coordinates: [place.lon, place.lat] } });
      const c = im.track.find(p => p.h === im.closest_hours);
      if (c) f.push({ type: 'Feature', properties: { kind: 'place-line' }, geometry: { type: 'LineString', coordinates: [[place.lon, place.lat], [c.lon, c.lat]] } });
    }
    for (const h of hospitals) f.push({ type: 'Feature', properties: { kind: 'hospital' }, geometry: { type: 'Point', coordinates: [h.longitude, h.latitude] } });
    if (steer && selected) {
      const line: [number, number][] = [[selected.current.longitude, selected.current.latitude], ...steer.points.map(p => [p.longitude, p.latitude] as [number, number])];
      f.push({ type: 'Feature', properties: { kind: 'steer-line' }, geometry: { type: 'LineString', coordinates: line } });
      for (const p of steer.points) if (p.tau_hours >= 24) f.push({ type: 'Feature', properties: { kind: 'steer-point', label: `+${p.tau_hours}h` }, geometry: { type: 'Point', coordinates: [p.longitude, p.latitude] } });
      // Steering-wind arrows on the ring: 12 hours of travel at that wind speed (at least 60 km so calm
      // winds still show a direction), with an arrowhead.
      for (const a of steer.steering.ring) {
        const speed = Math.hypot(a.u, a.v);
        if (speed < 0.2) continue;
        const km = Math.max(60, speed * 12 * 3.6);
        const ux = a.u / speed, uy = a.v / speed;
        const k = 111.2 * Math.cos((a.latitude * Math.PI) / 180);
        const at = (east: number, north: number): [number, number] => [a.longitude + east / k, a.latitude + north / 111.2];
        const tip = at(ux * km, uy * km);
        const head = km * 0.32;
        const left = at(ux * km - head * (ux * 0.87 - uy * 0.5), uy * km - head * (uy * 0.87 + ux * 0.5));
        const right = at(ux * km - head * (ux * 0.87 + uy * 0.5), uy * km - head * (uy * 0.87 - ux * 0.5));
        f.push({ type: 'Feature', properties: { kind: 'steer-wind' }, geometry: { type: 'MultiLineString', coordinates: [[[a.longitude, a.latitude], tip], [left, tip, right]] } });
      }
    }
    const loopHour = loopOn && loopReady && selected && loopTimes.length ? Math.round((loopTimes[loopFrame] - Date.parse(selected.current.time)) / 3600e3) : null;
    const markerHour = scrub ?? (loopHour != null && loopHour < 0 ? loopHour : null);
    if (selected && markerHour != null) {
      const scrub = markerHour;
      const pos = positionAt(selected, scrub);
      if (pos) f.push({ type: 'Feature', properties: { kind: 'scrub', color: scrub < 0 ? '#8ab4ff' : scrub > 0 ? '#c58bff' : '#ffffff', label: `${pos.wind ?? '–'} kt` }, geometry: { type: 'Point', coordinates: [pos.lon, pos.lat] } });
    }
    (map.getSource('insight') as GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: f });
  }, [twins, eye, shelters, place, selected, scrub, hospitals, steer, mapReady, loopOn, loopReady, loopFrame, loopTimes]);

  // People-at-risk wind zones: a transparent picture laid on the map under the tracks.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const src = map.getSource('impact') as ImageSource | undefined;
    if (!impactOverlay) { if (src) { map.removeLayer('impact-zones'); map.removeSource('impact'); } return; }
    const coordinates = impactOverlay.coordinates as [[number, number], [number, number], [number, number], [number, number]];
    if (src) src.updateImage({ url: impactOverlay.image, coordinates });
    else {
      map.addSource('impact', { type: 'image', url: impactOverlay.image, coordinates });
      map.addLayer({ id: 'impact-zones', type: 'raster', source: 'impact', paint: { 'raster-opacity': 1, 'raster-fade-duration': 0, 'raster-resampling': 'nearest' } }, map.getLayer('radii-fill') ? 'radii-fill' : undefined);
    }
  }, [impactOverlay, mapReady]);

  useEffect(() => { setTwins([]); setEye(null); setShelters([]); setScrub(null); setScrubPlaying(false); setImpactOverlay(null); setHospitals([]); setSteer(null); }, [selectedId]);

  // Time slider: past positions show the infrared image from that hour.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !imagery) return;
    const ref = selected ? Date.parse(selected.current.time) : 0;
    const when = selected && scrub != null && scrub < 0 ? new Date(Math.floor((ref + scrub * 3600e3) / 600e3) * 600e3).toISOString().replace('.000', '') : null;
    for (const layer of imagery.layers.filter(l => l.group === 'ir')) {
      const src = map.getSource(`gibs-${layer.id}`) as RasterTileSource | undefined;
      if (!src) continue;
      const url = tileUrl(layer, when ?? undefined, cloudStyle);
      if ((src as unknown as { tiles?: string[] }).tiles?.[0] !== url) src.setTiles([url]);
    }
  }, [scrub, imagery, mapReady, selected, cloudStyle]);

  useEffect(() => {
    if (!scrubPlaying || !selected) return;
    const span = timeSpan(selected);
    const t = window.setInterval(() => setScrub(v => { const n = (v ?? span.min) + 3; if (n > span.max) { setScrubPlaying(false); return span.max; } return n; }), 350);
    return () => clearInterval(t);
  }, [scrubPlaying, selected]);

  // Watched places: one browser alert per storm advisory that brings a forecast track within 400 km.
  useEffect(() => {
    if (!feed || !('Notification' in window) || Notification.permission !== 'granted') return;
    const watch = readWatch();
    if (!watch.length) return;
    const sent: string[] = JSON.parse(localStorage.getItem('oe-watch-sent') ?? '[]');
    for (const storm of feed.storms) for (const w of watch) {
      const key = `${storm.id}|${storm.issued ?? storm.current.time}|${w.name}`;
      if (sent.includes(key)) continue;
      const im = impactAt(storm, w.lat, w.lon);
      if (im.closest_km > 400) continue;
      sent.push(key);
      const n = new Notification(`${stormTitle(storm)} may pass ${im.closest_km} km from ${w.name}`, { body: `${im.wind_at_closest ?? '–'} kt near the closest point${im.gale_hours != null ? `; gale-force winds within ${im.gale_hours} h` : ''}. Follow official warnings.` });
      n.onclick = () => { window.focus(); setSelectedId(storm.id); n.close(); };
    }
    localStorage.setItem('oe-watch-sent', JSON.stringify(sent.slice(-200)));
  }, [feed]);

  // Arriving from the globe flyover: open the 3D view once the storm is selected.
  useEffect(() => {
    if (!selected) return;
    if (sessionStorage.getItem('oe-open3d') === selected.id) { sessionStorage.removeItem('oe-open3d'); setShow3d(true); }
  }, [selected]);

  const toggle = (key: keyof LayerToggles) => setToggles(t => ({ ...t, [key]: !t[key] }));
  const minutes = feed ? Math.max(0, Math.round((Date.now() - Date.parse(feed.generated_at)) / 60000)) : null;
  const active = storms.filter(s => !s.final_warning);
  const irLayers = imagery?.layers.filter(l => l.group === 'ir') ?? [];
  const latestIr = irLayers.map(l => l.time).sort().at(-1);
  const failing = feed?.sources.filter(s => s.status !== 'OK') ?? [];

  return (
    <div className="lc">
      <AppBar active="live">
        <div className="lc-sync">
          <span className={`lc-live ${error ? 'error' : ''}`}>{error ? 'Connection problem' : 'Live'}</span>
          <span className="lc-updated">{feed ? (minutes === 0 ? 'Updated just now' : `Updated ${minutes} min ago`) : 'Loading'}</span>
          <button className="lc-text-button" onClick={() => void load(true)} disabled={loading} aria-label="Refresh live data">
            {loading ? <LoaderCircle size={13} className="lc-spin" /> : <RefreshCw size={13} />} Refresh
          </button>
        </div>
      </AppBar>

      <div className="lc-map" ref={mapNode} />
      {!mapReady && <div className="lc-map-loading" role="status"><LoaderCircle size={14} className="lc-spin" />Loading map</div>}

      <section className="lc-list" aria-label="Active tropical cyclones">
        <div className="lc-list-head">
          <h1>{feed ? (active.length === 1 ? '1 active storm' : `${active.length} active storms`) : 'Checking agencies'}</h1>
          {feed && storms.length > active.length && <span>+{storms.length - active.length} ending</span>}
        </div>
        {error && !feed && <p className="lc-error" role="alert">{error}</p>}
        {feed && storms.length === 0 && (
          <div className="lc-empty">
            <b>No tropical cyclones right now</b>
            JTWC and NHC have no active warnings. New storms appear here within ten minutes of their first warning.
          </div>
        )}
        <ul className="lc-rows">
          {storms.map(storm => {
            const trend = storm.intensity.trend;
            return (
              <li key={storm.id}>
                <button className={`lc-row ${storm.final_warning ? 'final' : ''}`} aria-pressed={storm.id === selectedId} onClick={() => setSelectedId(storm.id === selectedId ? '' : storm.id)}>
                  {categoryBadge(storm.current.wind_kt)}
                  <span className="lc-row-main">
                    <b>{stormTitle(storm)}<small>{storm.code}</small></b>
                    <span>{storm.final_warning ? 'Final warning · ' : ''}{storm.basin.label}</span>
                    <WarningLine storm={storm} />
                  </span>
                  <span className="lc-row-side">
                    <strong>{storm.current.wind_kt ?? '–'} kt{trend === 'INTENSIFYING' ? <span className="lc-trend-up"> ↑</span> : trend === 'WEAKENING' ? <span className="lc-trend-down"> ↓</span> : null}</strong>
                    <span>{compass(storm.current.movement_dir_deg)} {storm.current.movement_speed_kt ?? '–'} kt</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
        <div className="lc-sources">
          {failing.length
            ? failing.map(s => <span key={s.agency} className="warn" title={s.error ?? undefined}>{s.agency} {s.status === 'STALE_CACHE' ? 'showing last good data' : 'unavailable'} · </span>)
            : `JTWC and NHC checked ${feed ? clock(new Date(feed.generated_at)) : '…'}`}
          {latestIr && <> · infrared picture {clock(new Date(latestIr))}</>}
        </div>
      </section>

      <div className="lc-layers">
        <div className="lc-layers-row">
          {loopTimes.length > 0 && (
            <button className={`lc-loop ${loopOn ? 'on' : ''}`} onClick={startLoop} aria-pressed={loopOn} title={loopOn ? 'Stop cloud video' : 'Play the last 8 hours of infrared clouds'}>
              {loopOn ? <Pause size={13} /> : <Play size={13} />}
              {!loopOn ? 'Cloud video · 8 h' : !loopReady ? <>Loading pictures<LoaderCircle size={12} className="lc-spin" /></> : <span className="lc-loop-time">{clock(new Date(loopTimes[loopFrame]))}<small>{loopFrame === LOOP_FRAMES - 1 ? 'latest' : `${LOOP_FRAMES - 1 - loopFrame} h ago`}</small></span>}
              {loopOn && loopReady && <span className="lc-loop-bar" aria-hidden>{loopTimes.map((t, k) => <i key={t} className={k <= loopFrame ? 'done' : ''} />)}</span>}
            </button>
          )}
          <button className="lc-text-button" onClick={() => setLayersOpen(o => !o)} aria-expanded={layersOpen}><Layers size={13} /> Layers</button>
        </div>
        {layersOpen && (
          <div className="lc-layers-panel">
            <h3>Satellite</h3>
            <label><input type="checkbox" checked={toggles.ir} onChange={() => toggle('ir')} /> Infrared clouds</label>
            {toggles.ir && <input type="range" min={0.2} max={1} step={0.05} value={irOpacity} onChange={e => setIrOpacity(Number(e.target.value))} aria-label="Infrared opacity" />}
            {toggles.ir && (
              <div className="lc-seg" role="radiogroup" aria-label="Cloud colours">
                <button role="radio" aria-checked={cloudStyle === 'natural'} className={cloudStyle === 'natural' ? 'on' : ''} onClick={() => setCloudStyleSaved('natural')}>Natural</button>
                <button role="radio" aria-checked={cloudStyle === 'enhanced'} className={cloudStyle === 'enhanced' ? 'on' : ''} onClick={() => setCloudStyleSaved('enhanced')}>Storm tops</button>
              </div>
            )}
            <label><input type="checkbox" checked={toggles.truecolor} onChange={() => toggle('truecolor')} /> True colour (daily)</label>
            <h3>Storms</h3>
            <label><input type="checkbox" checked={toggles.official} onChange={() => toggle('official')} /> Official forecast <i className="lc-key official" /></label>
            <label><input type="checkbox" checked={toggles.ai} onChange={() => toggle('ai')} /> Ocean-Eye AI track <i className="lc-key ai" /></label>
            <label><input type="checkbox" checked={toggles.baseline} onChange={() => toggle('baseline')} /> Persistence <i className="lc-key baseline" /></label>
            <label><input type="checkbox" checked={toggles.radii} onChange={() => toggle('radii')} /> Wind radii <i className="lc-key radii" /></label>
            <h3>Coast</h3>
            <label><input type="checkbox" checked={toggles.lowcoast} onChange={() => toggle('lowcoast')} /> Low-lying land (0–10 m) <i className="lc-key lowcoast" /></label>
            {toggles.lowcoast && <p>Land under 10 m elevation floods first in a storm surge. Zoom in for detail.</p>}
            <h3>Motion</h3>
            <label><input type="checkbox" checked={motion} onChange={() => setMotionSaved(!motion)} /> Animations (wind flow, spinning storms, moving forecast dot)</label>
            {irLayers.length > 0 && <p>{irLayers.map(l => l.label.replace(' IR', '')).join(', ')} via NASA GIBS</p>}
          </div>
        )}
      </div>

      <div className="lc-scale" aria-label="Map key and Saffir-Simpson category colours">
        <MapKey items={[
          ...(toggles.ir ? [{ id: 'clouds', label: cloudStyle === 'enhanced' ? 'Cloud tops: colder = stronger (−30 to −80 °C)' : 'Clouds (infrared): brighter = taller, stronger', swatch: <span className={`lc-key-ramp ${cloudStyle}`} aria-hidden /> }] : []),
          ...(motion && active.length ? [{ id: 'flow', label: 'Wind flow (modelled from the storm’s strength)', swatch: line('rgba(150,225,255,0.85)', '6 3', 1.5) }] : []),
          ...(toggles.official ? [{ id: 'official', label: 'Official forecast (JTWC / NHC)', swatch: line('#ffffff', '0.1 4', 3) }] : []),
          ...(toggles.ai ? [{ id: 'ai', label: 'Ocean-Eye AI track · 80% circles', swatch: line('#c58bff') }] : []),
          ...(steer ? [{ id: 'steer', label: 'AI + steering winds (arrows = winds)', swatch: line('#4fd1a5', '4 2') }] : []),
          ...(toggles.baseline ? [{ id: 'line', label: 'Straight-line guess', swatch: line('#8b949e', '1 3', 2) }] : []),
          ...(toggles.radii && selected ? [{ id: 'radii', label: 'Wind now: gale · storm · hurricane', swatch: patch(['#ffe08a', '#ffb04a', '#ff6b5e']) }] : []),
          ...(impactOverlay ? [{ id: 'zones', label: 'Forecast wind zones (people at risk)', swatch: patch(['#ffbe55', '#ff7846', '#ff465a']) }] : []),
          ...(twins.length ? [{ id: 'twins', label: 'Past twin storms (dotted = before)', swatch: patch(TWIN_COLORS) }] : []),
          ...(place ? [{ id: 'place', label: 'My place', swatch: dot('#ffbe55') }] : []),
          ...(hospitals.length || shelters.some(x => x.kind === 'Hospital') ? [{ id: 'hosp', label: 'Hospitals', swatch: dot('#ff8fb1') }] : []),
          ...(shelters.some(x => x.kind !== 'Hospital') ? [{ id: 'shelter', label: 'Cyclone shelters', swatch: dot('#5ed3c4') }] : []),
          ...(toggles.lowcoast ? [{ id: 'low', label: 'Low-lying land (0–10 m)', swatch: patch(['rgba(70,160,255,0.75)']) }] : []),
        ]} />
        <div className="lc-scale-bar">{SCALE.map(code => <span key={code} style={{ background: CATEGORY_COLORS[code] }} />)}</div>
        <div className="lc-scale-labels">{SCALE.map(code => <span key={code}>{SCALE_LABEL[code]}</span>)}</div>
      </div>

      {selected && <StormDetail storm={selected} onClose={() => setSelectedId('')} onOpen3d={() => setShow3d(true)} insight={{ place, onPlace: p => { setPlace(p); localStorage.setItem('oe-my-place', JSON.stringify(p)); }, onTwins: setTwins, onShelters: setShelters, onEye: setEye, onImpact: setImpactOverlay, onHospitals: setHospitals, onSteer: setSteer }} />}
      {selected && <TimeSlider storm={selected} value={scrub} playing={scrubPlaying} onChange={h => { setLoopOn(false); setScrub(h); }} onPlaying={p => { if (p) setLoopOn(false); setScrubPlaying(p); }} />}
      {selected && show3d && <Storm3D name={selected.name} latitude={selected.current.latitude} longitude={selected.current.longitude} onClose={() => setShow3d(false)} />}
    </div>
  );
}
