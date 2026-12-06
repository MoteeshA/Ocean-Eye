import type { ReactNode } from 'react';
import { Activity, ArrowUpRight, Clock3, MapPin, Radio, Satellite } from 'lucide-react';
import type { CyclonePulseViewModel, PulseProviderState } from '../lib/cyclonePulse';
import type { ValidatedCurrentStorm } from './EarthExplorer';

const stateLabel: Record<PulseProviderState, string> = {
  checking: 'Checking official NRT source…', current: 'Official source current', stale: 'Official source stale',
  cached: 'Using cached official data', no_active: 'Official source current', unavailable: 'Official NRT source temporarily unavailable',
};
const utc = (value: string | null | undefined) => {
  if (!value) return 'Not reported';
  const time = Date.parse(value);
  return Number.isFinite(time) ? new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false }).format(time) + ' UTC' : 'Not reported';
};
const wind = (storm: ValidatedCurrentStorm) => storm.max_wind ? `${storm.max_wind.minimum}–${storm.max_wind.maximum} ${storm.max_wind.unit}` : 'Not reported';

export default function CyclonePulse({ model, onSelectSystem, compact = false, children }: { model: CyclonePulseViewModel; onSelectSystem: (id: string) => void; compact?: boolean; children?: ReactNode }) {
  const count = model.activeSystems.length;
  return <section className={`cyclone-pulse${compact ? ' cyclone-pulse-compact' : ''}`} aria-label="North Indian Ocean Cyclone Pulse">
    <header className="pulse-heading">
      <div><span className="pulse-kicker"><Activity size={13}/> North Indian Ocean</span><h2>Cyclone Pulse</h2><small>IMD / RSMC New Delhi · validated operational source</small></div>
      <span className={`pulse-status pulse-${model.providerState}`} role="status" aria-live="polite"><i aria-hidden="true"/>{stateLabel[model.providerState]}</span>
    </header>
    {model.providerState === 'checking' && <p className="pulse-message" role="status">Checking official NRT source…</p>}
    {model.providerState === 'unavailable' && <p className="pulse-message">Official NRT source temporarily unavailable. Ocean-Eye cannot establish a current system count.</p>}
    {model.providerState === 'no_active' && <p className="pulse-message">No validated active systems reported by the monitored official source.</p>}
    {(model.providerState === 'current' || model.providerState === 'cached') && <div className="pulse-count"><b>{count}</b><span>Validated active system{count === 1 ? '' : 's'}</span></div>}
    {model.providerState === 'stale' && model.staleSystems.length === 0 && <p className="pulse-message">Official source is stale. No fresh validated active count is available.</p>}
    {model.providerState === 'cached' && <p className="pulse-cache"><Radio size={13}/> Using cached official data · last successful retrieval: {utc(model.lastSuccessfulRetrieval)}</p>}
    {model.activeSystems.length > 0 && <div className="pulse-systems" aria-label="Validated active systems">{model.activeSystems.map(storm => <button className="pulse-system" key={storm.id} onClick={() => onSelectSystem(storm.id)} aria-label={`Inspect ${storm.name ?? storm.classification ?? 'unnamed system'}, official observation ${utc(storm.observation_time ?? storm.timestamp)}`}>
      <span className="pulse-system-top"><b>{storm.name ?? storm.classification ?? 'Unnamed system'}</b><ArrowUpRight size={14}/></span>
      <span>{storm.classification ?? 'Classification not reported'} · {storm.status ?? 'CURRENT'}</span>
      <small><Clock3 size={12}/> Observed {utc(storm.observation_time ?? storm.timestamp)}</small>
      {!compact && <small>Wind {wind(storm)} · Pressure {storm.pressure_hpa == null ? 'Not reported' : `${storm.pressure_hpa} hPa`}</small>}
    </button>)}</div>}
    {children}
    {model.staleSystems.length > 0 && <div className="pulse-stale-group"><div className="pulse-stale-label">Stale last-known systems: {model.staleSystems.length}</div>{model.staleSystems.map(storm => <button className="pulse-system pulse-system-stale" key={storm.id} onClick={() => onSelectSystem(storm.id)} aria-label={`Inspect stale last-known fix for ${storm.name ?? storm.classification ?? 'unnamed system'}`}>
      <span className="pulse-system-top"><b>{storm.name ?? storm.classification ?? 'Unnamed system'}</b><MapPin size={13}/></span>
      <span>STALE — Last-known official observation</span>
      <small><Clock3 size={12}/> Observed {utc(storm.observation_time ?? storm.timestamp)}</small>
      {!compact && <small>Wind {wind(storm)} · Pressure {storm.pressure_hpa == null ? 'Not reported' : `${storm.pressure_hpa} hPa`}</small>}
    </button>)}</div>}
    {model.latestOfficialObservation && (!compact || (model.activeSystems.length === 0 && model.staleSystems.length === 0)) && <p className="pulse-time"><Clock3 size={13}/> Latest official observation · {utc(model.latestOfficialObservation)}</p>}
    {model.providerState !== 'cached' && model.lastSuccessfulRetrieval && <p className="pulse-time"><Radio size={13}/> Last successful retrieval · {utc(model.lastSuccessfulRetrieval)}</p>}
    {model.lastCheck && model.providerState === 'unavailable' && <p className="pulse-time"><Clock3 size={13}/> Last check · {utc(model.lastCheck)}</p>}
    {!compact && <footer className="pulse-footer"><Satellite size={13}/> Satellite candidates, historical storms and forecast points are not included in official active counts.</footer>}
  </section>;
}
