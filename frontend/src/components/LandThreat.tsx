import { useMemo } from 'react';
import { closestApproaches } from '../lib/landThreat';
import type { LiveStorm } from '../lib/liveCyclones';

const when = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' });

/** Places the official forecast track passes closest to, with timing and forecast wind. */
export default function LandThreat({ storm }: { storm: LiveStorm }) {
  const result = useMemo(() => closestApproaches(storm), [storm]);
  if (!storm.forecast.length) return <p className="lt-empty">No forecast track in the latest warning, so the path cannot be checked against land.</p>;
  const tone = (d: number) => (d < 150 ? 'high' : d < 350 ? 'mid' : 'low');
  return (
    <div className="lt">
      {result.hits.length ? (
        <ul>
          {result.hits.map(p => (
            <li key={p.name} className={tone(p.distance_km)}>
              <i className="lt-dot" />
              <span><b>{p.name}</b><small>{p.country} · now {p.nowDistance_km.toLocaleString()} km away</small></span>
              <span className="lt-num"><b>{p.distance_km.toLocaleString()} km</b><small>{p.hours === 0 ? 'now' : `+${p.hours}h · ${when(p.time)}`}{p.wind_kt != null ? ` · ${p.wind_kt} kt` : ''}</small></span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="lt-clear">No listed coastal city or island within 600 km of the forecast track through +{result.horizon} h.{result.nearest ? ` Closest: ${result.nearest.name} (${result.nearest.country}), ${result.nearest.distance_km.toLocaleString()} km at +${result.nearest.hours} h.` : ''}</p>
      )}
      <small className="lt-note">Distance from the storm centre on the official forecast track, checked hourly. Damaging winds can reach well beyond the centre; follow local warnings.</small>
    </div>
  );
}
