import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AttributionControl,
  LngLatBounds,
  Map as MapLibreMap,
  NavigationControl,
  setWorkerUrl,
  type GeoJSONSource,
  type MapMouseEvent,
} from 'maplibre-gl';
import mapLibreWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { ArrowUpRight, Layers, LoaderCircle, RefreshCw, X } from 'lucide-react';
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
  windRadiiRing,
  type ImageryFeed,
  type LiveFeed,
  type LiveStorm,
} from '../lib/liveCyclones';
import { cycloneSymbol } from '../lib/cycloneSymbol';
import ExplainCyclone, { type ExplanationContext } from './ExplainCyclone';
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
};

type Props = {
  onHistorical: () => void;
  onNrtMonitor: () => void;
  onSatelliteLab: () => void;
  onMissionControl?: () => void;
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
    for (let i = 1; i < past.length; i += 1) {
      out.tracks.push({
        type: 'Feature',
        properties: { ...props, color: categoryColor(past[i].wind_kt) },
        geometry: { type: 'LineString', coordinates: [[pastLons[i - 1], past[i - 1].latitude], [pastLons[i], past[i].latitude]] },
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

function StormDetail({ storm, onClose }: { storm: LiveStorm; onClose: () => void }) {
  const ai = storm.ai_track;
  const aiByLead = new Map((ai.points ?? []).map(p => [p.tau_hours, p]));
  const { change_24h_kt: change, trend, rapid_intensification: rapid } = storm.intensity;
  const days = storm.age_hours == null ? null : storm.age_hours / 24;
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

      <dl className="lc-facts">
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

      <section className="lc-section">
        <h3>Intensity <span>{storm.wind_averaging}</span></h3>
        <IntensityChart storm={storm} />
      </section>

      <section className="lc-section">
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

      <section className="lc-section">
        <h3>Sources</h3>
        <div className="lc-links">
          {storm.links.warning_text && <a href={storm.links.warning_text} target="_blank" rel="noopener noreferrer">Warning text <ArrowUpRight size={12} /></a>}
          {storm.links.warning_graphic && <a href={storm.links.warning_graphic} target="_blank" rel="noopener noreferrer">Warning graphic <ArrowUpRight size={12} /></a>}
          {storm.links.satellite_image && <a href={storm.links.satellite_image} target="_blank" rel="noopener noreferrer">Satellite image <ArrowUpRight size={12} /></a>}
          <a href={storm.agency.url} target="_blank" rel="noopener noreferrer">{storm.agency.name} <ArrowUpRight size={12} /></a>
        </div>
      </section>

      <section className="lc-section lc-ask">
        <ExplainCyclone context={explanationContext(storm)} label={`Ask about ${stormTitle(storm)}`} />
      </section>

      <p className="lc-fine">Positions, winds and forecasts are copied from the {storm.agency.name}. For warnings and safety decisions, follow the issuing agency and your national weather service.</p>
    </aside>
  );
}

export default function LiveCyclones({ onHistorical, onNrtMonitor, onSatelliteLab, onMissionControl, initialStormId }: Props) {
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
  const [toggles, setToggles] = useState<LayerToggles>({ ir: true, truecolor: false, official: true, ai: true, baseline: false, radii: true });
  const [irOpacity, setIrOpacity] = useState(0.65);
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

      for (const id of SOURCE_SOURCES) map.addSource(id, { type: 'geojson', data: emptyCollection() });
      const focusOpacity = (on: number, off: number) => ['case', ['==', ['get', 'focus'], 1], on, off] as unknown as number;
      const selectedWidth = (on: number, off: number) => ['case', ['==', ['get', 'selected'], 1], on, off] as unknown as number;
      const radiiColor = ['match', ['get', 'threshold'], 64, '#ff6b5e', 50, '#ffb04a', '#ffe08a'] as unknown as string;

      map.addLayer({ id: 'ai-cones', type: 'fill', source: 'aiCones', paint: { 'fill-color': '#c58bff', 'fill-opacity': 0.05 } });
      map.addLayer({ id: 'ai-cones-line', type: 'line', source: 'aiCones', paint: { 'line-color': '#c58bff', 'line-opacity': 0.35, 'line-width': 0.75 } });
      map.addLayer({ id: 'radii-fill', type: 'fill', source: 'radii', paint: { 'fill-color': radiiColor, 'fill-opacity': focusOpacity(0.16, 0.06) } });
      map.addLayer({ id: 'radii-line', type: 'line', source: 'radii', paint: { 'line-color': radiiColor, 'line-width': 1, 'line-opacity': focusOpacity(0.8, 0.3) } });
      map.addLayer({ id: 'baseline-line', type: 'line', source: 'baseline', paint: { 'line-color': '#8b949e', 'line-width': 1.25, 'line-dasharray': [1, 2.5] } });
      map.addLayer({
        id: 'tracks-casing', type: 'line', source: 'tracks', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#0b0d10', 'line-width': selectedWidth(5.5, 4), 'line-opacity': focusOpacity(0.7, 0.3) },
      });
      map.addLayer({
        id: 'tracks-line', type: 'line', source: 'tracks', layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': ['get', 'color'], 'line-width': selectedWidth(3, 2), 'line-opacity': focusOpacity(1, 0.45) },
      });
      map.addLayer({
        id: 'track-points', type: 'circle', source: 'trackPoints', minzoom: 3,
        paint: { 'circle-color': ['get', 'color'], 'circle-radius': 2.2, 'circle-stroke-color': '#0b0d10', 'circle-stroke-width': 1, 'circle-opacity': focusOpacity(1, 0.4), 'circle-stroke-opacity': focusOpacity(1, 0.4) },
      });
      map.addLayer({ id: 'official-line', type: 'line', source: 'official', paint: { 'line-color': '#f1f3f5', 'line-width': selectedWidth(2, 1.5), 'line-dasharray': [3, 2], 'line-opacity': focusOpacity(0.95, 0.4) } });
      map.addLayer({
        id: 'official-points', type: 'circle', source: 'officialPoints',
        paint: { 'circle-color': ['get', 'color'], 'circle-radius': selectedWidth(4.5, 3), 'circle-stroke-color': '#0b0d10', 'circle-stroke-width': 1.5, 'circle-opacity': focusOpacity(1, 0.45), 'circle-stroke-opacity': focusOpacity(1, 0.45) },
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

      const pick = (event: MapMouseEvent & { features?: unknown[] }) => {
        const feature = (event.features as { properties?: { id?: string } }[] | undefined)?.[0];
        if (feature?.properties?.id) setSelectedId(feature.properties.id);
      };
      for (const layer of ['centers', 'tracks-line', 'official-line', 'ai-line']) {
        map.on('click', layer, pick);
        map.on('mouseenter', layer, () => { map.getCanvas().style.cursor = 'pointer'; });
        map.on('mouseleave', layer, () => { map.getCanvas().style.cursor = ''; });
      }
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
      map.addSource(id, { type: 'raster', tiles: [layer.tile_url], tileSize: 256, maxzoom: layer.max_zoom, bounds, attribution: imagery.attribution });
      map.addLayer({
        id, type: 'raster', source: id,
        paint: { 'raster-opacity': 0, 'raster-saturation': layer.group === 'ir' ? -0.45 : 0, 'raster-fade-duration': 200 },
      }, before);
    }
  }, [imagery, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !imagery) return;
    for (const layer of imagery.layers) {
      const id = `gibs-${layer.id}`;
      if (!map.getLayer(id)) continue;
      const visible = layer.group === 'ir' ? toggles.ir : toggles.truecolor;
      map.setPaintProperty(id, 'raster-opacity', visible ? (layer.group === 'ir' ? irOpacity : 0.9) : 0);
    }
  }, [imagery, mapReady, toggles.ir, toggles.truecolor, irOpacity]);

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
    set(['official-line', 'official-points', 'official-labels'], toggles.official);
    set(['ai-line', 'ai-points', 'ai-cones', 'ai-cones-line'], toggles.ai);
    set(['baseline-line'], toggles.baseline);
    set(['radii-fill', 'radii-line'], toggles.radii);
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

  const toggle = (key: keyof LayerToggles) => setToggles(t => ({ ...t, [key]: !t[key] }));
  const minutes = feed ? Math.max(0, Math.round((Date.now() - Date.parse(feed.generated_at)) / 60000)) : null;
  const active = storms.filter(s => !s.final_warning);
  const irLayers = imagery?.layers.filter(l => l.group === 'ir') ?? [];
  const latestIr = irLayers.map(l => l.time).sort().at(-1);
  const failing = feed?.sources.filter(s => s.status !== 'OK') ?? [];

  return (
    <div className="lc">
      <header className="lc-bar">
        <div className="lc-wordmark">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
            <circle cx="12" cy="12" r="3" />
            <path d="M12 9c0-3 2-5 6-6-1 3-2 5-6 6zM12 15c0 3-2 5-6 6 1-3 2-5 6-6z" />
          </svg>
          <span>Ocean-Eye</span>
        </div>
        <nav className="lc-tabs" aria-label="Workspaces">
          <button aria-current="page">Live</button>
          <button onClick={onHistorical}>Historical</button>
          <button onClick={onNrtMonitor}>Indian Ocean</button>
          <button onClick={onSatelliteLab}>Satellite lab</button>
          {onMissionControl && <button onClick={onMissionControl}>Status</button>}
        </nav>
        <div className="lc-sync">
          <span className={`lc-live ${error ? 'error' : ''}`}>{error ? 'Connection problem' : 'Live'}</span>
          <span className="lc-updated">{feed ? (minutes === 0 ? 'Updated just now' : `Updated ${minutes} min ago`) : 'Loading'}</span>
          <button className="lc-text-button" onClick={() => void load(true)} disabled={loading} aria-label="Refresh live data">
            {loading ? <LoaderCircle size={13} className="lc-spin" /> : <RefreshCw size={13} />} Refresh
          </button>
        </div>
      </header>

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
            : 'JTWC and NHC warnings'}
          {latestIr && <> · Infrared {formatUtc(latestIr, false)}</>}
        </div>
      </section>

      <div className="lc-layers">
        <button className="lc-text-button" onClick={() => setLayersOpen(o => !o)} aria-expanded={layersOpen}><Layers size={13} /> Layers</button>
        {layersOpen && (
          <div className="lc-layers-panel">
            <h3>Satellite</h3>
            <label><input type="checkbox" checked={toggles.ir} onChange={() => toggle('ir')} /> Infrared clouds</label>
            {toggles.ir && <input type="range" min={0.2} max={1} step={0.05} value={irOpacity} onChange={e => setIrOpacity(Number(e.target.value))} aria-label="Infrared opacity" />}
            <label><input type="checkbox" checked={toggles.truecolor} onChange={() => toggle('truecolor')} /> True colour (daily)</label>
            <h3>Storms</h3>
            <label><input type="checkbox" checked={toggles.official} onChange={() => toggle('official')} /> Official forecast <i className="lc-key official" /></label>
            <label><input type="checkbox" checked={toggles.ai} onChange={() => toggle('ai')} /> Ocean-Eye AI track <i className="lc-key ai" /></label>
            <label><input type="checkbox" checked={toggles.baseline} onChange={() => toggle('baseline')} /> Persistence <i className="lc-key baseline" /></label>
            <label><input type="checkbox" checked={toggles.radii} onChange={() => toggle('radii')} /> Wind radii <i className="lc-key radii" /></label>
            {irLayers.length > 0 && <p>{irLayers.map(l => l.label.replace(' IR', '')).join(', ')} via NASA GIBS</p>}
          </div>
        )}
      </div>

      <div className="lc-scale" aria-label="Saffir-Simpson category colours">
        <div className="lc-scale-bar">{SCALE.map(code => <span key={code} style={{ background: CATEGORY_COLORS[code] }} />)}</div>
        <div className="lc-scale-labels">{SCALE.map(code => <span key={code}>{SCALE_LABEL[code]}</span>)}</div>
      </div>

      {selected && <StormDetail storm={selected} onClose={() => setSelectedId('')} />}
    </div>
  );
}
