import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, Check, ChevronLeft, ChevronRight, Search, X } from 'lucide-react';
import { AttributionControl, LngLatBounds, Map as MapLibreMap, NavigationControl, setWorkerUrl, type GeoJSONSource, type LineLayerSpecification } from 'maplibre-gl';
import mapLibreWorker from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { api } from '../lib/api';
import { longitudeNear, mapTrackSegments } from '../lib/catalogTrack';
import { buildHistoricalComparison, formatMetric } from '../lib/historicalComparison';
import type { CatalogDetail, CatalogSummary } from './HistoricalCatalog';

setWorkerUrl(mapLibreWorker);

type CatalogList = { items: CatalogSummary[]; page: number; pageSize: number; total: number };
type CatalogMeta = { basins: { code: string; name: string; count: number }[] };
const COLORS = ['#73ddca', '#ffc477', '#92b8ff'];
const DASHES = [undefined, [2, 1.5], [0.6, 1.2]] as const;
const LINE_STYLES = ['solid', 'dashed', 'dotted'] as const;
const shownDate = (value: string | null) => value ? value.replace('T', ' ').replace('Z', ' UTC') : 'Not available';

function ComparisonMap({ storms }: { storms: CatalogDetail[] }) {
  const host = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibreMap | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!host.current) return;
    const instance = new MapLibreMap({ container: host.current, style: 'https://tiles.openfreemap.org/styles/dark', center: [0, 15], zoom: 1.2, attributionControl: false, renderWorldCopies: true });
    map.current = instance;
    instance.addControl(new NavigationControl({ showCompass: false }), 'top-left');
    instance.addControl(new AttributionControl({ compact: true, customAttribution: '© OpenFreeMap · © OpenStreetMap contributors' }), 'bottom-left');
    instance.once('load', () => setReady(true));
    instance.on('error', () => setFailed(true));
    return () => { instance.remove(); map.current = null; };
  }, []);

  useEffect(() => {
    const instance = map.current;
    if (!ready || !instance) return;
    const features: GeoJSON.Feature[] = [];
    const valid: Array<{ longitude: number; latitude: number }> = [];
    storms.forEach((storm, index) => {
      for (const segment of mapTrackSegments(storm.track)) {
        if (segment.length < 2) continue;
        features.push({ type: 'Feature', properties: { stormIndex: index }, geometry: { type: 'LineString', coordinates: segment } });
      }
      for (const point of storm.track) {
        if (!Number.isFinite(point.latitude) || Math.abs(point.latitude) > 90 || !Number.isFinite(point.longitude) || Math.abs(point.longitude) > 180) continue;
        valid.push({ longitude: point.longitude, latitude: point.latitude });
      }
    });
    const collection: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features };
    storms.forEach((_, index) => {
      const sourceId = `compare-${index}`;
      const layerId = `compare-line-${index}`;
      const source = instance.getSource(sourceId) as GeoJSONSource | undefined;
      if (source) source.setData({ ...collection, features: features.filter(feature => feature.properties?.stormIndex === index) });
      else {
        instance.addSource(sourceId, { type: 'geojson', data: { ...collection, features: features.filter(feature => feature.properties?.stormIndex === index) } });
        const layer: LineLayerSpecification = { id: layerId, type: 'line', source: sourceId, paint: { 'line-color': COLORS[index], 'line-width': 3.3, 'line-opacity': 0.9 } };
        if (DASHES[index]) layer.paint!['line-dasharray'] = [...DASHES[index]!];
        instance.addLayer(layer);
      }
    });
    for (let index = storms.length; index < 3; index++) {
      const sourceId = `compare-${index}`;
      if (instance.getLayer(`compare-line-${index}`)) instance.removeLayer(`compare-line-${index}`);
      if (instance.getSource(sourceId)) instance.removeSource(sourceId);
    }
    if (!valid.length) return;
    const radians = Math.PI / 180;
    const sin = valid.reduce((sum, p) => sum + Math.sin(p.longitude * radians), 0);
    const cos = valid.reduce((sum, p) => sum + Math.cos(p.longitude * radians), 0);
    const reference = Math.atan2(sin, cos) / radians;
    const points = valid.map(point => [longitudeNear(reference, point.longitude), point.latitude] as [number, number]);
    const west = Math.min(...points.map(point => point[0])), east = Math.max(...points.map(point => point[0]));
    const south = Math.min(...points.map(point => point[1])), north = Math.max(...points.map(point => point[1]));
    instance.resize();
    if (east - west < 300) instance.fitBounds(new LngLatBounds([west, south], [east, north]), { padding: 54, maxZoom: 5, duration: 450 });
    else instance.flyTo({ center: [reference, (south + north) / 2], zoom: 1, duration: 450 });
  }, [storms, ready]);

  return <div className="comparison-map" ref={host} role="img" aria-label={`Map of ${storms.length} selected archived cyclone tracks`}>{failed && <div className="comparison-map-error">Basemap unavailable. Selected storm names and track data remain listed below.</div>}<div className="comparison-legend" aria-label="Track legend">{storms.map((storm, index) => <span key={storm.id}><i style={{ '--track-color': COLORS[index], '--track-dash': LINE_STYLES[index] } as React.CSSProperties}/><b>Track {String.fromCharCode(65 + index)} · {storm.name ?? 'Unnamed storm'} · {storm.season}</b></span>)}</div></div>;
}

export default function HistoricalComparison({ onClose }: { onClose: () => void }) {
  const [query, setQuery] = useState('');
  const [season, setSeason] = useState('');
  const [basin, setBasin] = useState('');
  const [meta, setMeta] = useState<CatalogMeta | null>(null);
  const [page, setPage] = useState(1);
  const [results, setResults] = useState<CatalogList | null>(null);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState('');
  const [details, setDetails] = useState<CatalogDetail[]>([]);
  const [loadingIds, setLoadingIds] = useState<string[]>([]);
  const [methodologyOpen, setMethodologyOpen] = useState(false);
  const [linkCopied, setLinkCopied] = useState(false);
  const restored = useRef(false);
  const [selectionHydrated, setSelectionHydrated] = useState(false);

  useEffect(() => {
    if (restored.current) return;
    restored.current = true;
    const raw = new URLSearchParams(window.location.search).get('compare');
    if (raw === null) { setSelectionHydrated(true); return; }
    const rawIds = raw.split(',').map(value => value.trim()).filter(Boolean);
    const ids = [...new Set(rawIds)].slice(0, 3);
    if (rawIds.length > 3) setError('Comparison links support at most three storm IDs; only the first three are shown.');
    else if (new Set(rawIds).size !== rawIds.length) setError('Duplicate storm IDs in the saved comparison link were removed.');
    if (!ids.length) { setSelectionHydrated(true); return; }
    setLoadingIds(ids);
    Promise.allSettled(ids.map(id => api<CatalogDetail>(`/api/catalog/storms/${encodeURIComponent(id)}`)))
      .then(outcomes => {
        const restoredDetails = outcomes.flatMap(outcome => outcome.status === 'fulfilled' ? [outcome.value] : []);
        setDetails(restoredDetails);
        if (restoredDetails.length !== ids.length) setError('Some saved storm IDs could not be restored. Search the archive and select them again.');
      })
      .finally(() => { setLoadingIds([]); setSelectionHydrated(true); });
  }, []);

  useEffect(() => { const controller = new AbortController(); api<CatalogMeta>('/api/catalog/meta', controller.signal).then(setMeta).catch(() => {}); return () => controller.abort(); }, []);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setSearching(true);
      const params = new URLSearchParams({ page: String(page), page_size: '12' });
      if (query.trim()) params.set('q', query.trim());
      if (season) params.set('season', season);
      if (basin) params.set('basin', basin);
      api<CatalogList>(`/api/catalog/storms?${params}`, controller.signal)
        .then(setResults)
        .catch(reason => { if (!controller.signal.aborted) setError(String(reason)); })
        .finally(() => { if (!controller.signal.aborted) setSearching(false); });
    }, 220);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [page, query, season, basin]);

  const comparison = useMemo(() => buildHistoricalComparison(details), [details]);
  const add = useCallback(async (id: string) => {
    if (details.some(storm => storm.id === id) || details.length >= 3 || loadingIds.includes(id)) return;
    setError(''); setLoadingIds(current => [...current, id]);
    try {
      const storm = await api<CatalogDetail>(`/api/catalog/storms/${encodeURIComponent(id)}`);
      setDetails(current => current.length < 3 && !current.some(item => item.id === storm.id) ? [...current, storm] : current);
    } catch (reason) { setError(`Could not load the selected catalog storm: ${String(reason)}`); }
    finally { setLoadingIds(current => current.filter(value => value !== id)); }
  }, [details, loadingIds]);

  useEffect(() => {
    if (!selectionHydrated) return;
    const url = new URL(window.location.href);
    if (details.length) url.searchParams.set('compare', details.map(storm => storm.id).join(','));
    else url.searchParams.delete('compare');
    window.history.replaceState(null, '', url);
  }, [details, selectionHydrated]);

  const remove = (id: string) => setDetails(current => current.filter(storm => storm.id !== id));
  const copyLink = async () => {
    try { await navigator.clipboard.writeText(window.location.href); setLinkCopied(true); window.setTimeout(() => setLinkCopied(false), 1800); }
    catch { setError('Clipboard access is unavailable. Copy the comparison URL from your browser address bar.'); }
  };
  const metrics = comparison.storms;
  return <main className="comparison-shell">
    <header className="comparison-header"><button className="comparison-back" onClick={onClose}><ArrowLeft size={17}/> HISTORICAL CATALOG</button><div><span className="eyebrow">IBTRACS v04r01 · HISTORICAL ARCHIVE</span><h1>Compare archived storms</h1></div><span className="comparison-count">{details.length} of 3 selected</span></header>
    <div className="comparison-content">
      <aside className="comparison-picker"><p>Choose two or three catalog storms. This compares archived observations; it does not rank danger or forecast storms.</p><label className="comparison-search"><Search size={16}/><input aria-label="Search storms to compare" placeholder="Search by storm name" value={query} onChange={event => { setQuery(event.target.value); setPage(1); }}/></label><div className="comparison-filters"><label>SEASON<input aria-label="Filter comparison by season" type="number" min="1980" placeholder="Any year" value={season} onChange={event => { setSeason(event.target.value); setPage(1); }}/></label><label>BASIN<select aria-label="Filter comparison by basin" value={basin} onChange={event => { setBasin(event.target.value); setPage(1); }}><option value="">All basins</option>{meta?.basins.map(item => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label></div>
        <div className="comparison-selected"><b>SELECTED STORMS</b>{details.length ? details.map((storm, index) => <div className="comparison-chip" key={storm.id}><span><i style={{ background: COLORS[index] }}/><strong>Track {String.fromCharCode(65 + index)} · {storm.name ?? 'Unnamed storm'}</strong><small>{storm.season} · {storm.basinName} · {storm.id}</small></span><button onClick={() => remove(storm.id)} aria-label={`Remove ${storm.name ?? storm.id}`}><X size={15}/></button></div>) : <small>Add two storms to begin comparison.</small>}{loadingIds.length > 0 && <small>Loading selected storm details…</small>}</div>
        <div className="comparison-results-heading"><b>{searching ? 'Searching archive…' : `${results?.total.toLocaleString() ?? '—'} results`}</b><span>Page {results?.page ?? page} / {results ? Math.max(1, Math.ceil(results.total / results.pageSize)) : '—'}</span></div>
        {error && <div className="comparison-error" role="alert">{error}</div>}
        <div className="comparison-results">{results?.items.map(storm => { const selectedIndex = details.findIndex(item => item.id === storm.id); const isLoading = loadingIds.includes(storm.id); return <button key={storm.id} className={selectedIndex >= 0 ? 'is-selected' : ''} disabled={selectedIndex >= 0 || details.length >= 3 || isLoading} onClick={() => void add(storm.id)}><span><strong>{storm.name ?? 'Unnamed storm'}</strong><small>{storm.season} · {storm.basinName} · {storm.id}</small></span><span>{selectedIndex >= 0 ? <Check size={16}/> : isLoading ? '…' : 'ADD'}</span></button>; })}</div>
        <div className="comparison-pagination"><button aria-label="Previous comparison search page" disabled={!results || page <= 1} onClick={() => setPage(value => Math.max(1, value - 1))}><ChevronLeft size={16}/></button><button aria-label="Next comparison search page" disabled={!results || page >= Math.ceil(results.total / results.pageSize)} onClick={() => setPage(value => value + 1)}><ChevronRight size={16}/></button></div>
      </aside>
      <section className="comparison-results-view" aria-label="Historical storm comparison">
        {details.length < 2 ? <div className="comparison-empty"><span className="eyebrow">HISTORICAL VS HISTORICAL</span><h2>Select at least two storms</h2><p>Search the indexed IBTrACS catalog, then add a second storm. Full track details load only after you select a result.</p></div> : <>
          <div className="comparison-map-wrap"><ComparisonMap storms={details}/><div className="comparison-map-badge"><span>HISTORICAL ARCHIVE</span><b>{details.length} selected tracks · IBTrACS v04r01</b></div></div>
          <div className="comparison-table-wrap"><div className="comparison-table-head"><div><span className="eyebrow">OBSERVATIONS · DETERMINISTIC METRICS</span><h2>Recorded track comparison</h2></div><div className="comparison-table-actions"><button onClick={() => void copyLink()}>{linkCopied ? 'Link copied' : 'Copy link'}</button><button onClick={() => setMethodologyOpen(true)}>How metrics are calculated</button></div></div>
            <div className="comparison-table-scroll"><table className="comparison-table"><thead><tr><th scope="col">Metric</th>{metrics.map((storm, index) => <th scope="col" key={storm.id}><span className="comparison-th-label"><i style={{ background: COLORS[index] }}/>{storm.name ?? 'Unnamed storm'} · {storm.season}</span><small>{storm.basinName} · {storm.id}</small></th>)}</tr></thead><tbody>
              <tr><th scope="row">First archived observation</th>{metrics.map(storm => <td key={storm.id}>{shownDate(storm.metrics.firstTime)}</td>)}</tr>
              <tr><th scope="row">Last archived observation</th>{metrics.map(storm => <td key={storm.id}>{shownDate(storm.metrics.lastTime)}</td>)}</tr>
              <tr><th scope="row">Observed track duration</th>{metrics.map(storm => <td key={storm.id}>{formatMetric(storm.metrics.observedDurationHours, 'h')}</td>)}</tr>
              <tr><th scope="row">Archived observations</th>{metrics.map(storm => <td key={storm.id}>{formatMetric(storm.metrics.observationCount)}</td>)}</tr>
              <tr><th scope="row">Approx. observed-track distance</th>{metrics.map(storm => <td key={storm.id}>{formatMetric(storm.metrics.observedTrackDistanceKm, 'km')}</td>)}</tr>
              <tr><th scope="row">Peak available WMO wind</th>{metrics.map(storm => <td key={storm.id}>{formatMetric(storm.metrics.peakAvailableWmoWindKt, 'kt')}</td>)}</tr>
              <tr><th scope="row">Minimum available WMO pressure</th>{metrics.map(storm => <td key={storm.id}>{formatMetric(storm.metrics.minimumAvailableWmoPressureHpa, 'hPa')}</td>)}</tr>
            </tbody></table></div>
            <p className="comparison-caveat">Wind measurements retain agency and averaging-period differences; values are shown without conversion and are not a universal cross-basin intensity ranking. No severity winner or impact inference is produced.</p>
            <p className="comparison-provenance">Source: NOAA/NCEI IBTrACS v04r01 · Methodology v{comparison.methodologyVersion} · per-storm basin and source metadata retained.</p>
          </div>
        </>}
      </section>
    </div>
    {methodologyOpen && <div className="comparison-modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) setMethodologyOpen(false); }}><section className="comparison-methodology" role="dialog" aria-modal="true" aria-labelledby="comparison-methodology-title"><button className="comparison-method-close" onClick={() => setMethodologyOpen(false)} aria-label="Close methodology"><X size={18}/></button><span className="eyebrow">REPRODUCIBLE · VERSION {comparison.methodologyVersion}</span><h2 id="comparison-methodology-title">How comparison metrics are calculated</h2><dl><dt>Observed track duration</dt><dd>Last valid archived timestamp minus first valid archived timestamp. It describes available archive coverage, not necessarily the cyclone’s complete physical lifetime.</dd><dt>Approximate track distance</dt><dd>Sum of haversine distances between consecutive valid archived positions using a mean Earth radius of 6,371.0088 km. Longitude differences are wrapped to the shortest arc at the dateline; the result is not the exact distance travelled between observations.</dd><dt>Wind</dt><dd>Maximum available WMO wind in each storm’s archived points. Agency and wind-averaging semantics can differ, so no conversion or universal cross-basin ranking is applied.</dd><dt>Pressure and missing data</dt><dd>Minimum actual non-null WMO pressure. Unavailable wind, pressure, duration, or distance stays unavailable and is never replaced with zero or inferred from another metric.</dd><dt>Scope</dt><dd>Observed IBTrACS tracks only. This view does not contain forecasts, AI conclusions, danger rankings, or impact estimates.</dd></dl></section></div>}
  </main>;
}
