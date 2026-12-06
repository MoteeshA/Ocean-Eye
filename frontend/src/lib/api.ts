export type Storm = {
  storm_id: string;
  storm_name: string;
  replay_anchors: number;
  first_anchor: string;
  last_anchor: string;
  split: string;
};

export type Timeline = string[];
export type TrackPoint = { timestamp: string; latitude: number | null; longitude: number | null; wind_speed_kt: number | null; pressure_hpa: number | null };
export type ForecastLead = {
  horizon_hours: number;
  track: { latitude: number; longitude: number; method: string };
  intensity: { wind_speed_kt: number; method: string };
  uncertainty: {
    track: { method: string; radius_km: number | null; percentile: number; sample_count: number; coverage_note: string };
    intensity: { method: string; half_width_kt: number | null; percentile: number; sample_count: number; coverage_note: string };
  };
  intensity_trend_24h?: string;
  intensity_change_24h_kt?: number | null;
};
export type Analogue = {
  storm_id: string; storm_name: string; year: number; timestamp: string;
  current_at_match: { latitude: number; longitude: number; wind_speed_kt: number | null; pressure_hpa: number | null; movement_speed_kmh: number; movement_direction_deg: number };
  distance: number; distance_definition: string; similarity: number;
  subsequent_evolution: Record<string, { latitude: number | null; longitude: number | null; wind_speed_kt: number | null }>;
};
export type Replay = {
  storm: { storm_id: string; storm_name: string; split: string };
  anchor_time: string;
  observed_track: TrackPoint[];
  current_state: { latitude: number; longitude: number; wind_speed_kt: number | null; pressure_hpa: number | null; movement_speed_kt: number; movement_direction_deg: number };
  satellite_frames: { timestamp: string; sample_id: string; offset_hours: number }[];
  environment_summary: { source: string; available: boolean; feature_names: string[]; values: (number | null)[]; wind_time_difference_minutes: number | null };
  forecast: Record<'+6h' | '+12h' | '+24h', ForecastLead>;
  analogues: Analogue[];
  truth_state: string;
};
export type ActualReveal = {
  storm_id: string; anchor_time: string; label: string;
  actual_future: Record<'+6h' | '+12h' | '+24h', {
    actual: { latitude: number | null; longitude: number | null; wind_speed_kt: number | null };
    forecast_error: { track_error_km: number | null; wind_error_kt_forecast_minus_actual: number | null };
  }>;
};
export type Satellite = {
  storm_id: string; sample_id: string; timestamp: string; channel: 'IRWIN' | 'IRWVP' | 'VSCHN'; units: string; source: string;
  coordinates: { lat: number[]; lon: number[] }; display: { range: number[]; palette: string };
  data: { shape: number[]; dtype: string; encoding: string; values: string; mask_encoding: string; valid_mask: string };
};
export type Structure = {
  timestamp: string; storm_id: string; channel: 'IRWIN'; raw_units: string; method: string; z_axis: string;
  structure_scale_options: number[]; coordinates: { lat: number[]; lon: number[] };
  raw_brightness_temperature: Satellite['data']; structure_index: Satellite['data'];
};
export type NrtStructure = {
  timestamp:string; storm_id:string; channel:string; provider:string; raw_units:'K'; method:string; z_axis:string;
  structure_scale_options:number[]; coordinates:{lat:Satellite['data'];lon:Satellite['data']};
  raw_brightness_temperature:Satellite['data']; structure_index:Satellite['data']; source_time:string; retrieval_time:string;
  product:string; coverage:{west:number;south:number;east:number;north:number}; valid_pixels:number; display_note:string;
  identifier?:string; image_url?:string; cache_status?:string;
};
export type NrtStructureSequence={provider:string;product:string;channel:string;units:string;center:{latitude:number;longitude:number};frames:NrtStructure[];refresh_error?:string|null;motion_method:string};
export type Evaluation = {
  baseline_validation: Record<string, unknown>[];
  phase2_confirmation_validation: Record<string, unknown>[];
  phase3_confirmation_validation: Record<string, unknown>[];
  phase3_training_grouped_cv: Record<string, unknown>[];
  former_test: string; independent_blinded_final_test_available: boolean;
};

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? '';
export function apiUrl(path: string) { return `${BASE}${path}`; }
export async function api<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(apiUrl(path), { signal, headers: { Accept: 'application/json' } });
  if (!response.ok) {
    const detail = await response.text();
    let message = '';
    try {
      const parsed = JSON.parse(detail) as { detail?: unknown };
      if (typeof parsed.detail === 'string') message = parsed.detail;
    } catch {
      // not JSON; fall back to the raw body
    }
    throw new Error(`${response.status} ${response.statusText}${message ? ` — ${message}` : detail ? ` — ${detail.slice(0, 240)}` : ''}`);
  }
  return response.json() as Promise<T>;
}
export async function apiPost<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(apiUrl(path), { method: 'POST', signal, headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!response.ok) throw new Error(`Request unavailable (${response.status}). The sourced evidence remains available.`);
  return response.json() as Promise<T>;
}
const productCache=new Map<string,unknown>();
export async function apiProduct<T>(path:string,signal?:AbortSignal):Promise<T>{
  if(productCache.has(path)){const value=productCache.get(path) as T;productCache.delete(path);productCache.set(path,value);return value;}
  const value=await api<T>(path,signal);
  if(!signal?.aborted){productCache.set(path,value);if(productCache.size>20)productCache.delete(productCache.keys().next().value as string);}
  return value;
}
export function pathPart(value: string) { return encodeURIComponent(value); }

/**
 * Historical replay storms. Asks /api/health first: when the server reports the
 * replay dataset is not built, fail with its explanation instead of requesting
 * /api/storms and logging a 503 in the browser console.
 */
export async function loadHistoricalStorms(signal?: AbortSignal): Promise<Storm[]> {
  const health = await api<{ historical?: { ready: boolean; detail?: string | null } }>('/api/health', signal).catch(() => null);
  if (health?.historical && !health.historical.ready) {
    throw new Error(health.historical.detail ?? 'Historical replay data is not built yet.');
  }
  return api<Storm[]>('/api/storms', signal);
}
