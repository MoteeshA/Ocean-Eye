import { useEffect, useMemo, useRef, useState } from 'react';
import { ExternalLink, X } from 'lucide-react';
import { AttributionControl, LngLatBounds, Map as MapLibreMap, NavigationControl, type GeoJSONSource } from 'maplibre-gl';
import { api, pathPart } from '../lib/api';
import type { ValidatedCurrentStorm } from './EarthExplorer';

type SimilarityResult = {
  historicalStormId: string; historicalStormName: string | null; season: number; basin: string;
  matchedObservationIndex: number; matchedObservationTime: string; latitude: number; longitude: number;
  windKt: number | null; pressureHpa: number | null; reportingAgency: string | null; windAveragingPeriod: string | null;
  evidence: { sameBasin: boolean; positionDistanceKm: number; seasonalDifferenceDays: number; windDifferenceKt: number | null; headingDifferenceDeg: number | null };
  featuresUsed: string[]; methodologyVersion: string;
};
type SimilarityResponse = {
  status: 'AVAILABLE' | 'NO_MATCHES' | 'UNAVAILABLE'; reason: string | null;
  current: null | { stormName: string; classification: string; basin: string; observationTime: string; latitude: number; longitude: number;
    wind: ValidatedCurrentStorm['max_wind']; sourceAgency: string; sourceUrl: string; ageSeconds: number; freshness: string };
  results: SimilarityResult[]; queryDurationMs?: number; candidateRowsScanned?: number; methodologyVersion: string;
  thresholds?: { maximumPositionDistanceKm: number; maximumSeasonalDifferenceDays: number; maximumResults: number };
  disclaimer: string;
};
type TrackDetail = { track: Array<{ timestamp: string; latitude: number | null; longitude: number | null }> };

const mapStyle = 'https://tiles.openfreemap.org/styles/dark';
const utc = (value: string) => new Date(value).toLocaleString('en-GB', { timeZone: 'UTC', day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short' });

function SimilarityMap({ current, result }: { current: NonNullable<SimilarityResponse['current']>; result: SimilarityResult }) {
  const host = useRef<HTMLDivElement | null>(null);
  const map = useRef<MapLibreMap | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [track, setTrack] = useState<TrackDetail['track']>([]);

  useEffect(() => {
    if (!host.current) return;
    const instance = new MapLibreMap({ container: host.current, style: mapStyle, center: [current.longitude, current.latitude], zoom: 3, attributionControl: false, renderWorldCopies: false });
    map.current = instance;
    instance.addControl(new NavigationControl({ showCompass: false }), 'top-right');
    instance.addControl(new AttributionControl({ compact: true, customAttribution: '© OpenFreeMap · © OpenStreetMap contributors' }), 'bottom-right');
    instance.once('load', () => {
      instance.addSource('historical-similarity-track', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
      instance.addLayer({ id: 'historical-similarity-line', type: 'line', source: 'historical-similarity-track', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': '#ffbd70', 'line-width': 2.5, 'line-opacity': .9 } });
      instance.addSource('historical-similarity-points', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
      instance.addLayer({ id: 'historical-similarity-markers', type: 'circle', source: 'historical-similarity-points', paint: { 'circle-radius': 7, 'circle-color': ['match', ['get', 'kind'], 'current', '#70e0c8', '#ffbd70'], 'circle-stroke-color': '#f4fff9', 'circle-stroke-width': 2 } });
      instance.addLayer({ id: 'historical-similarity-labels', type: 'symbol', source: 'historical-similarity-points', layout: { 'text-field': ['get', 'label'], 'text-size': 10, 'text-offset': [0, 1.3], 'text-anchor': 'top', 'text-allow-overlap': true }, paint: { 'text-color': '#f2eee1', 'text-halo-color': '#07141a', 'text-halo-width': 1.5 } });
      setLoaded(true);
    });
    return () => { instance.remove(); map.current = null; };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void api<TrackDetail>(`/api/catalog/storms/${pathPart(result.historicalStormId)}`, controller.signal)
      .then(detail => setTrack(detail.track)).catch(() => setTrack([]));
    return () => controller.abort();
  }, [result.historicalStormId]);

  useEffect(() => {
    const instance = map.current;
    if (!instance || !loaded) return;
    const valid = track.flatMap(point => Number.isFinite(point.latitude) && Number.isFinite(point.longitude)
      ? [[point.longitude as number, point.latitude as number] as [number, number]] : []);
    const features: GeoJSON.Feature[] = [];
    if (valid.length > 1) features.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: valid }, properties: { kind: 'historical' } });
    (instance.getSource('historical-similarity-track') as GeoJSONSource).setData({ type: 'FeatureCollection', features });
    const points: GeoJSON.Feature[] = [
      { type: 'Feature', geometry: { type: 'Point', coordinates: [current.longitude, current.latitude] }, properties: { kind: 'current', label: 'Current · Official' } },
      { type: 'Feature', geometry: { type: 'Point', coordinates: [result.longitude, result.latitude] }, properties: { kind: 'historical', label: 'Historical match' } },
    ];
    (instance.getSource('historical-similarity-points') as GeoJSONSource).setData({ type: 'FeatureCollection', features: points });
    const coordinates = [[current.longitude, current.latitude] as [number, number], [result.longitude, result.latitude] as [number, number]];
    if (coordinates.length) {
      const bounds = coordinates.reduce((bounds, point) => bounds.extend(point), new LngLatBounds(coordinates[0], coordinates[0]));
      instance.fitBounds(bounds, { padding: 42, maxZoom: 4.5, duration: 0 });
    }
  }, [current, loaded, result, track]);

  return <div className="similarity-map-shell"><div ref={host} className="similarity-map" aria-label="Map comparing current official fix with a historical archived track"/><div className="similarity-map-legend"><span><i className="current"/> Current official observation</span><span><i className="archive"/> Historical archive track and matched point</span></div>{track.length < 2 && <small className="similarity-map-note">Historical track detail is unavailable; the textual evidence remains available.</small>}</div>;
}

export default function HistoricalSimilarity({ storm, onClose }: { storm: ValidatedCurrentStorm; onClose: () => void }) {
  const [data, setData] = useState<SimilarityResponse | null>(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState(0);
  const observationTime = storm.observation_time ?? storm.timestamp ?? '';
  const selectedResult = data?.results[selected];
  const replayUrl = useMemo(() => selectedResult ? `/?catalog=${encodeURIComponent(selectedResult.historicalStormId)}&fix=${selectedResult.matchedObservationIndex}` : '', [selectedResult]);

  useEffect(() => {
    const controller = new AbortController();
    setData(null); setError(''); setSelected(0);
    void api<SimilarityResponse>(`/api/catalog/similarity/current?system_id=${encodeURIComponent(storm.id)}`, controller.signal)
      .then(setData).catch(cause => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Historical similarity is unavailable.'); });
    return () => controller.abort();
  }, [storm.id, observationTime]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const heading = data?.current;
  return <div className="similarity-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="similarity-dialog" role="dialog" aria-modal="true" aria-labelledby="similarity-title">
      <header className="similarity-heading"><div><span className="eyebrow">DETERMINISTIC · IBTRACS v04r01</span><h2 id="similarity-title">Historical observation matches</h2></div><button aria-label="Close historical similarity" onClick={onClose}><X size={18}/></button></header>
      <p className="similarity-intro">Same-basin archived observations with nearby position and seasonal timing. This explores resemblance; it does not predict what happens next.</p>
      {error && <div className="similarity-state" role="alert">Could not load historical matches. {error}</div>}
      {!data && !error && <div className="similarity-state" role="status">Checking the latest validated official observation…</div>}
      {data && !heading && <div className="similarity-state" role="status">{data.reason}</div>}
      {data && heading && <>
        <div className="similarity-current"><b>Based on latest validated official observation</b><span>{heading.stormName} · {heading.basin} · {heading.freshness}</span><span>{utc(heading.observationTime)} · {Math.abs(heading.latitude).toFixed(1)}°{heading.latitude >= 0 ? 'N' : 'S'} {Math.abs(heading.longitude).toFixed(1)}°{heading.longitude >= 0 ? 'E' : 'W'}</span><small>{heading.sourceAgency} · source observation age {Math.floor(heading.ageSeconds / 3600)}h {Math.floor(heading.ageSeconds % 3600 / 60)}m</small></div>
        <p className="similarity-disclaimer">{data.disclaimer}</p>
        {data.status === 'NO_MATCHES' && <div className="similarity-state" role="status">{data.reason}</div>}
        {data.status === 'AVAILABLE' && selectedResult && <div className="similarity-content">
          <div className="similarity-results" aria-label="Historical matches">{data.results.map((result, index) => <button key={result.historicalStormId} className={index === selected ? 'selected' : ''} onClick={() => setSelected(index)} aria-pressed={index === selected}>
            <span className="similarity-result-top"><b>{result.historicalStormName || 'Unnamed storm'} · {result.season}</b><small>{result.basin}</small></span>
            <span>{utc(result.matchedObservationTime)}</span><span>{Math.abs(result.latitude).toFixed(1)}°{result.latitude >= 0 ? 'N' : 'S'} · {Math.abs(result.longitude).toFixed(1)}°{result.longitude >= 0 ? 'E' : 'W'}</span>
            <span className="similarity-raw-observation">IBTrACS reported · wind {result.windKt === null ? 'not reported' : `${result.windKt.toFixed(0)} kt`}{result.windAveragingPeriod ? ` (${result.windAveragingPeriod})` : ''} · pressure {result.pressureHpa === null ? 'not reported' : `${result.pressureHpa.toFixed(0)} hPa`}</span>
            <span className="similarity-why"><b>Why this matched</b>{result.evidence.positionDistanceKm.toFixed(0)} km away · {result.evidence.seasonalDifferenceDays.toFixed(0)} days apart in seasonal timing{result.evidence.windDifferenceKt === null ? '' : ` · wind differs by ${result.evidence.windDifferenceKt.toFixed(0)} kt`}{result.evidence.headingDifferenceDeg === null ? '' : ` · observed heading differs by ${result.evidence.headingDifferenceDeg.toFixed(0)}°`}</span>
            <span className="similarity-source">IBTrACS v04r01 · {result.reportingAgency || 'reporting agency unavailable'}{result.windAveragingPeriod ? ` · ${result.windAveragingPeriod}` : ''}</span>
          </button>)}</div>
          <div className="similarity-map-column"><SimilarityMap current={heading} result={selectedResult}/><a className="similarity-replay-link" href={replayUrl}>Open Historical Replay <ExternalLink size={14}/></a><small>Replay opens the matched archived observation. The map does not connect the two storms or imply a forecast.</small></div>
        </div>}
        {data.queryDurationMs !== undefined && <small className="similarity-query-note">{data.results.length} result{data.results.length === 1 ? '' : 's'} · methodology v{data.methodologyVersion} · query {data.queryDurationMs} ms</small>}
      </>}
      <footer className="similarity-footer">IBTrACS archives historical best-track estimates. Historical resemblance does not imply a future track, intensity, landfall, or impact.</footer>
    </section>
  </div>;
}
