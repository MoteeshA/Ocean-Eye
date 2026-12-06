// Types and pure helpers for the global live cyclone workspace.
// Data comes from /api/live/cyclones (JTWC + NOAA NHC) and /api/live/imagery (NASA GIBS).

export type WindRadii = Record<string, { ne: number; se: number; sw: number; nw: number }>;

export type LiveFix = {
  time: string;
  latitude: number;
  longitude: number;
  wind_kt: number | null;
  pressure_hpa?: number | null;
};

export type LiveForecastPoint = {
  tau_hours: number;
  valid_time: string;
  latitude: number;
  longitude: number;
  wind_kt: number | null;
  pressure_hpa?: number | null;
  wind_radii_nm?: WindRadii;
};

export type LiveAiPoint = {
  tau_hours: number;
  valid_time: string;
  latitude: number;
  longitude: number;
  p80_radius_km: number | null;
  ensemble_spread_km: number | null;
  retrospective_median_error_km?: number | null;
  distance_from_official_km: number | null;
};

export type LiveAiTrack = {
  status: 'AVAILABLE' | 'WAITING' | 'UNAVAILABLE' | 'DISABLED';
  reason?: string;
  model_id?: string;
  model_version?: string;
  input_fix_count?: number;
  points?: LiveAiPoint[];
  baseline?: { tau_hours: number; valid_time: string; latitude: number; longitude: number }[];
  input_domain?: string;
  label?: string;
};

export type LiveStorm = {
  id: string;
  agency: { code: string; name: string; url: string };
  atcf_id: string;
  code: string;
  name: string;
  basin: { code: string; label: string };
  classification?: string | null;
  warning_number: number | null;
  final_warning: boolean;
  issued: string | null;
  current: {
    time: string;
    latitude: number;
    longitude: number;
    wind_kt: number | null;
    gust_kt: number | null;
    pressure_hpa: number | null;
    movement_dir_deg: number | null;
    movement_speed_kt: number | null;
    wind_radii_nm: WindRadii;
  };
  track: LiveFix[];
  forecast: LiveForecastPoint[];
  wind_averaging: string;
  links: { warning_text?: string | null; warning_graphic?: string | null; satellite_image?: string | null };
  category: { code: string; label: string; rank: number; term: string; scale?: string };
  peak_wind_kt: number | null;
  forecast_peak_wind_kt: number | null;
  intensity: { change_24h_kt: number | null; trend: string; rapid_intensification: boolean };
  freshness: { status: 'FRESH' | 'AGING' | 'STALE' | 'UNKNOWN'; age_hours: number | null };
  age_hours: number | null;
  track_distance_km: number;
  ai_track: LiveAiTrack;
  from_cache?: boolean;
};

export type LiveFeed = {
  generated_at: string;
  storm_count: number;
  storms: LiveStorm[];
  sources: { agency: string; status: string; storm_count: number; retrieved_at: string | null; error: string | null }[];
  note: string;
};

export type ImageryLayer = {
  id: string;
  group: 'ir' | 'truecolor';
  label: string;
  coverage: string;
  bounds: [number, number, number, number];
  time: string;
  age_hours: number | null;
  fresh: boolean;
  tile_url: string;
  max_zoom: number;
};

export type ImageryFeed = { status: string; layers: ImageryLayer[]; attribution: string; checked_at: string };

// Saffir-Simpson colours commonly used on track maps.
export const CATEGORY_COLORS: Record<string, string> = {
  UNK: '#9aa9ad',
  TD: '#5ebaff',
  TS: '#00e2d8',
  C1: '#ffffcc',
  C2: '#ffe775',
  C3: '#ffc140',
  C4: '#ff8f20',
  C5: '#ff6060',
};

export function categoryCode(windKt: number | null | undefined): string {
  if (windKt == null) return 'UNK';
  if (windKt >= 137) return 'C5';
  if (windKt >= 113) return 'C4';
  if (windKt >= 96) return 'C3';
  if (windKt >= 83) return 'C2';
  if (windKt >= 64) return 'C1';
  if (windKt >= 34) return 'TS';
  return 'TD';
}

export function categoryColor(windKt: number | null | undefined): string {
  return CATEGORY_COLORS[categoryCode(windKt)];
}

export const CATEGORY_SHORT: Record<string, string> = {
  UNK: '—', TD: 'TD', TS: 'TS', C1: 'CAT 1', C2: 'CAT 2', C3: 'CAT 3', C4: 'CAT 4', C5: 'CAT 5',
};

/**
 * Shift longitudes by ±360° so a line never jumps across the map at the
 * dateline. MapLibre draws longitudes outside [-180, 180] on the adjacent world copy.
 */
export function unwrapLongitudes(lons: number[], reference?: number): number[] {
  const out: number[] = [];
  let previous = reference;
  for (const lon of lons) {
    let value = lon;
    if (previous != null) {
      while (value - previous > 180) value -= 360;
      while (value - previous < -180) value += 360;
    }
    out.push(value);
    previous = value;
  }
  return out;
}

const EARTH_KM = 6371.0088;
const NM_TO_KM = 1.852;

export function destinationPoint(lat: number, lon: number, bearingDeg: number, distanceKm: number): [number, number] {
  const angular = distanceKm / EARTH_KM;
  const bearing = (bearingDeg * Math.PI) / 180;
  const lat1 = (lat * Math.PI) / 180;
  const lon1 = (lon * Math.PI) / 180;
  const lat2 = Math.asin(Math.sin(lat1) * Math.cos(angular) + Math.cos(lat1) * Math.sin(angular) * Math.cos(bearing));
  const lon2 = lon1 + Math.atan2(Math.sin(bearing) * Math.sin(angular) * Math.cos(lat1), Math.cos(angular) - Math.sin(lat1) * Math.sin(lat2));
  return [(lon2 * 180) / Math.PI, (lat2 * 180) / Math.PI];
}

/** Ring for agency quadrant wind radii (NE, SE, SW, NW), in [lon, lat] order. */
export function windRadiiRing(lat: number, lon: number, radii: { ne: number; se: number; sw: number; nw: number }): [number, number][] | null {
  const quadrants: [number, number][] = [
    [0, radii.ne], [90, radii.se], [180, radii.sw], [270, radii.nw],
  ];
  if (quadrants.every(([, r]) => !r)) return null;
  const ring: [number, number][] = [];
  for (const [start, nm] of quadrants) {
    for (let step = 0; step <= 9; step += 1) {
      const bearing = start + step * 10;
      ring.push(nm > 0 ? destinationPoint(lat, lon, bearing, nm * NM_TO_KM) : [lon, lat]);
    }
  }
  ring.push(ring[0]);
  const lons = unwrapLongitudes(ring.map(p => p[0]), lon);
  return ring.map((p, i) => [lons[i], p[1]]);
}

export function circleRing(lat: number, lon: number, radiusKm: number, steps = 48): [number, number][] {
  const ring: [number, number][] = [];
  for (let i = 0; i <= steps; i += 1) ring.push(destinationPoint(lat, lon, (360 * i) / steps, radiusKm));
  const lons = unwrapLongitudes(ring.map(p => p[0]), lon);
  return ring.map((p, i) => [lons[i], p[1]]);
}

const COMPASS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];

export function compass(deg: number | null | undefined): string {
  if (deg == null) return '—';
  return COMPASS[Math.round((((deg % 360) + 360) % 360) / 22.5) % 16];
}

export function formatLatLon(lat: number, lon: number): string {
  const wrapped = ((((lon + 180) % 360) + 360) % 360) - 180;
  return `${Math.abs(lat).toFixed(1)}°${lat < 0 ? 'S' : 'N'} ${Math.abs(wrapped).toFixed(1)}°${wrapped < 0 ? 'W' : 'E'}`;
}

export function formatUtc(iso: string | null | undefined, withDate = true): string {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const time = `${String(date.getUTCHours()).padStart(2, '0')}:${String(date.getUTCMinutes()).padStart(2, '0')} UTC`;
  if (!withDate) return time;
  const month = date.toLocaleString('en-GB', { month: 'short', timeZone: 'UTC' });
  return `${date.getUTCDate()} ${month} ${time}`;
}

export function formatAge(hours: number | null | undefined): string {
  if (hours == null) return '—';
  if (hours < 1) return `${Math.max(1, Math.round(hours * 60))} min ago`;
  if (hours < 48) return `${Math.round(hours)} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

export function kmh(kt: number | null | undefined): string {
  return kt == null ? '—' : `${Math.round(kt * 1.852)} km/h`;
}

export function stormTitle(storm: LiveStorm): string {
  const isNumbered = /^\d|INVEST|^(ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN)/.test(storm.name);
  return isNumbered ? storm.code : storm.name.charAt(0) + storm.name.slice(1).toLowerCase();
}

/**
 * When the agency issued the current warning and when the next one is expected.
 * JTWC writes the issue time as "DD/HHMMZ"; NHC gives none, so the fix time plus 3 h is used.
 * JTWC issues West Pacific warnings every 6 h and other basins every 12 h; NHC advises every 6 h.
 */
export function warningSchedule(storm: LiveStorm, now: Date = new Date()): { issued: Date | null; next: Date; hours: number } {
  const fix = new Date(storm.current.time);
  let issued: Date | null = null;
  const m = /^(\d{2})\/(\d{2})(\d{2})Z$/.exec(storm.issued ?? '');
  if (m) {
    const d = new Date(Date.UTC(fix.getUTCFullYear(), fix.getUTCMonth(), Number(m[1]), Number(m[2]), Number(m[3])));
    // A day number larger than the fix day by a lot means the previous month (e.g. fix 1st, issued 31st).
    if (d.getTime() - fix.getTime() > 15 * 864e5) d.setUTCMonth(d.getUTCMonth() - 1);
    if (fix.getTime() - d.getTime() > 15 * 864e5) d.setUTCMonth(d.getUTCMonth() + 1);
    issued = d;
  } else if (storm.agency.code === 'NHC') {
    issued = new Date(fix.getTime() + 3 * 3600e3);
  }
  const hours = storm.agency.code === 'NHC' || storm.basin.code === 'W' ? 6 : 12;
  let next = new Date((issued ?? fix).getTime() + hours * 3600e3);
  while (next.getTime() < now.getTime() - hours * 3600e3) next = new Date(next.getTime() + hours * 3600e3);
  return { issued, next, hours };
}
