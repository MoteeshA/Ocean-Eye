import { useEffect, useState } from 'react';
import { api } from './api';
import type { GlobeStorm } from '../components/EarthExplorer';
import type { LiveFeed } from './liveCyclones';

const REFRESH_MS = 10 * 60 * 1000;

/** Active cyclones worldwide as globe markers. Ids are prefixed with `live:` so clicks open the live tracker. */
export function toLiveGlobeStorms(feed: LiveFeed): GlobeStorm[] {
  return feed.storms
    .filter(storm => !storm.final_warning)
    .map(storm => ({
      id: `live:${storm.id}`,
      name: storm.name,
      latitude: storm.current.latitude,
      longitude: storm.current.longitude,
      track: storm.track.slice(-16).map(p => ({ latitude: p.latitude, longitude: p.longitude })),
      kind: 'current' as const,
      domain: 'OFFICIAL_CURRENT_FIX' as const,
      timestamp: storm.current.time,
      source: storm.agency.code,
      classification: `${storm.category.label} · ${storm.current.wind_kt ?? '—'} kt`,
      category: (storm.current.wind_kt ?? 0) >= 34 ? 'TROPICAL_CYCLONE' : 'TROPICAL_DEPRESSION',
      status: storm.freshness.status === 'STALE' ? 'STALE' : 'CURRENT',
      wind_kt: storm.current.wind_kt,
      region: storm.basin.label,
      code: storm.code,
    }));
}

/** Returns null until the first response so the home screen can tell "loading" from "no storms". */
export function useLiveGlobeStorms(): GlobeStorm[] | null {
  const [storms, setStorms] = useState<GlobeStorm[] | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () => {
      api<LiveFeed>('/api/live/cyclones')
        .then(feed => { if (alive) setStorms(toLiveGlobeStorms(feed)); })
        .catch(() => { if (alive) setStorms(current => current ?? []); });
    };
    load();
    const timer = window.setInterval(load, REFRESH_MS);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);
  return storms;
}
