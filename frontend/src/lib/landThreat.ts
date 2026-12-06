import type { LiveStorm } from './liveCyclones';

/** Coastal cities and islands in tropical-cyclone basins: [name, country, lat, lon]. */
export const PLACES: [string, string, number, number][] = [
  // North Indian Ocean
  ['Kolkata', 'India', 22.57, 88.36], ['Bhubaneswar', 'India', 20.3, 85.82], ['Puri', 'India', 19.81, 85.83],
  ['Visakhapatnam', 'India', 17.69, 83.22], ['Kakinada', 'India', 16.99, 82.25], ['Machilipatnam', 'India', 16.19, 81.14],
  ['Chennai', 'India', 13.08, 80.27], ['Nellore', 'India', 14.44, 79.99], ['Puducherry', 'India', 11.94, 79.81],
  ['Nagapattinam', 'India', 10.77, 79.84], ['Thoothukudi', 'India', 8.76, 78.13], ['Thiruvananthapuram', 'India', 8.52, 76.94],
  ['Kochi', 'India', 9.93, 76.27], ['Mangaluru', 'India', 12.91, 74.86], ['Goa', 'India', 15.5, 73.83],
  ['Mumbai', 'India', 19.08, 72.88], ['Veraval', 'India', 20.91, 70.37], ['Dwarka', 'India', 22.24, 68.97],
  ['Port Blair', 'India', 11.62, 92.73], ['Kavaratti', 'India', 10.57, 72.64],
  ['Karachi', 'Pakistan', 24.86, 67.0], ['Gwadar', 'Pakistan', 25.12, 62.33], ['Muscat', 'Oman', 23.59, 58.41],
  ['Salalah', 'Oman', 17.02, 54.09], ['Duqm', 'Oman', 19.66, 57.7], ['Mukalla', 'Yemen', 14.54, 49.12],
  ['Aden', 'Yemen', 12.79, 45.03], ['Socotra', 'Yemen', 12.5, 53.82], ['Bosaso', 'Somalia', 11.28, 49.18],
  ['Chittagong', 'Bangladesh', 22.36, 91.78], ["Cox's Bazar", 'Bangladesh', 21.43, 92.0], ['Khulna', 'Bangladesh', 22.82, 89.55],
  ['Sittwe', 'Myanmar', 20.15, 92.9], ['Yangon', 'Myanmar', 16.87, 96.2], ['Pathein', 'Myanmar', 16.78, 94.73],
  ['Colombo', 'Sri Lanka', 6.93, 79.85], ['Trincomalee', 'Sri Lanka', 8.59, 81.21], ['Jaffna', 'Sri Lanka', 9.66, 80.03],
  ['Batticaloa', 'Sri Lanka', 7.73, 81.69], ['Malé', 'Maldives', 4.18, 73.51], ['Addu City', 'Maldives', -0.63, 73.16],
  // South Indian Ocean
  ['Diego Garcia', 'Chagos', -7.31, 72.41], ['Port Louis', 'Mauritius', -20.16, 57.5], ['Saint-Denis', 'Réunion', -20.88, 55.45],
  ['Rodrigues', 'Mauritius', -19.72, 63.43], ['Antananarivo', 'Madagascar', -18.88, 47.51], ['Toamasina', 'Madagascar', -18.15, 49.4],
  ['Mahajanga', 'Madagascar', -15.72, 46.32], ['Toliara', 'Madagascar', -23.35, 43.67], ['Antsiranana', 'Madagascar', -12.28, 49.29],
  ['Beira', 'Mozambique', -19.84, 34.84], ['Quelimane', 'Mozambique', -17.88, 36.89], ['Pemba', 'Mozambique', -12.97, 40.52],
  ['Maputo', 'Mozambique', -25.97, 32.57], ['Moroni', 'Comoros', -11.7, 43.26], ['Mamoudzou', 'Mayotte', -12.78, 45.23],
  ['Victoria', 'Seychelles', -4.62, 55.45], ['Cocos Islands', 'Australia', -12.19, 96.83], ['Christmas Island', 'Australia', -10.49, 105.63],
  ['Broome', 'Australia', -17.96, 122.24], ['Port Hedland', 'Australia', -20.31, 118.58], ['Karratha', 'Australia', -20.74, 116.85],
  ['Exmouth', 'Australia', -21.93, 114.13], ['Darwin', 'Australia', -12.46, 130.84], ['Perth', 'Australia', -31.95, 115.86],
  // Australia / South Pacific
  ['Cairns', 'Australia', -16.92, 145.77], ['Townsville', 'Australia', -19.26, 146.82], ['Mackay', 'Australia', -21.14, 149.19],
  ['Brisbane', 'Australia', -27.47, 153.03], ['Port Moresby', 'Papua New Guinea', -9.44, 147.18], ['Honiara', 'Solomon Islands', -9.43, 159.95],
  ['Port Vila', 'Vanuatu', -17.73, 168.32], ['Nouméa', 'New Caledonia', -22.27, 166.44], ['Suva', 'Fiji', -18.14, 178.44],
  ['Nadi', 'Fiji', -17.8, 177.42], ["Nuku'alofa", 'Tonga', -21.14, -175.2], ['Apia', 'Samoa', -13.83, -171.76],
  ['Pago Pago', 'American Samoa', -14.28, -170.7], ['Avarua', 'Cook Islands', -21.21, -159.78], ['Papeete', 'French Polynesia', -17.54, -149.57],
  ['Auckland', 'New Zealand', -36.85, 174.76],
  // Western Pacific
  ['Manila', 'Philippines', 14.6, 120.98], ['Tacloban', 'Philippines', 11.24, 125.0], ['Legazpi', 'Philippines', 13.14, 123.74],
  ['Cebu', 'Philippines', 10.32, 123.89], ['Aparri', 'Philippines', 18.36, 121.64], ['Davao', 'Philippines', 7.07, 125.61],
  ['Taipei', 'Taiwan', 25.03, 121.57], ['Kaohsiung', 'Taiwan', 22.63, 120.3], ['Hong Kong', 'China', 22.32, 114.17],
  ['Shenzhen', 'China', 22.54, 114.06], ['Haikou', 'China', 20.04, 110.34], ['Xiamen', 'China', 24.48, 118.09],
  ['Shanghai', 'China', 31.23, 121.47], ['Wenzhou', 'China', 28.0, 120.67], ['Da Nang', 'Vietnam', 16.05, 108.2],
  ['Hai Phong', 'Vietnam', 20.84, 106.69], ['Ho Chi Minh City', 'Vietnam', 10.82, 106.63], ['Okinawa (Naha)', 'Japan', 26.21, 127.68],
  ['Kagoshima', 'Japan', 31.6, 130.56], ['Tokyo', 'Japan', 35.68, 139.69], ['Osaka', 'Japan', 34.69, 135.5],
  ['Busan', 'South Korea', 35.18, 129.08], ['Jeju', 'South Korea', 33.5, 126.53], ['Guam (Hagåtña)', 'Guam', 13.47, 144.75],
  ['Saipan', 'Northern Mariana Islands', 15.18, 145.75], ['Koror', 'Palau', 7.34, 134.48], ['Yap', 'Micronesia', 9.51, 138.13],
  // Central / Eastern Pacific
  ['Honolulu', 'United States', 21.31, -157.86], ['Hilo', 'United States', 19.71, -155.08], ['Majuro', 'Marshall Islands', 7.12, 171.18],
  ['Cabo San Lucas', 'Mexico', 22.89, -109.91], ['La Paz', 'Mexico', 24.14, -110.31], ['Mazatlán', 'Mexico', 23.25, -106.41],
  ['Puerto Vallarta', 'Mexico', 20.65, -105.23], ['Manzanillo', 'Mexico', 19.05, -104.32], ['Acapulco', 'Mexico', 16.85, -99.82],
  ['Salina Cruz', 'Mexico', 16.17, -95.2], ['Puerto Ángel', 'Mexico', 15.67, -96.49],
  // Atlantic
  ['Miami', 'United States', 25.76, -80.19], ['Key West', 'United States', 24.56, -81.78], ['Tampa', 'United States', 27.95, -82.46],
  ['New Orleans', 'United States', 29.95, -90.07], ['Houston', 'United States', 29.76, -95.37], ['Corpus Christi', 'United States', 27.8, -97.4],
  ['Charleston', 'United States', 32.78, -79.93], ['Wilmington', 'United States', 34.21, -77.89], ['Cape Hatteras', 'United States', 35.22, -75.69],
  ['New York', 'United States', 40.71, -74.01], ['Bermuda', 'United Kingdom', 32.3, -64.78], ['Nassau', 'Bahamas', 25.05, -77.36],
  ['Havana', 'Cuba', 23.11, -82.37], ['Santiago de Cuba', 'Cuba', 20.02, -75.82], ['Kingston', 'Jamaica', 17.97, -76.79],
  ['Port-au-Prince', 'Haiti', 18.59, -72.31], ['Santo Domingo', 'Dominican Republic', 18.49, -69.93], ['San Juan', 'Puerto Rico', 18.47, -66.11],
  ['St. Thomas', 'US Virgin Islands', 18.34, -64.93], ['Guadeloupe', 'France', 16.24, -61.53], ['Barbados', 'Barbados', 13.19, -59.54],
  ['Grenada', 'Grenada', 12.06, -61.75], ['Cancún', 'Mexico', 21.16, -86.85], ['Veracruz', 'Mexico', 19.17, -96.13],
  ['Belize City', 'Belize', 17.5, -88.2], ['Bluefields', 'Nicaragua', 12.01, -83.76], ['Halifax', 'Canada', 44.65, -63.57],
  ['Cape Verde (Praia)', 'Cape Verde', 14.93, -23.51], ['Azores (Ponta Delgada)', 'Portugal', 37.74, -25.67],
];

const R = 6371;
function km(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const p1 = (lat1 * Math.PI) / 180, p2 = (lat2 * Math.PI) / 180;
  const dp = p2 - p1, dl = ((((lon2 - lon1 + 540) % 360) - 180) * Math.PI) / 180;
  const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
}

export type Approach = { name: string; country: string; distance_km: number; hours: number; time: string; wind_kt: number | null; nowDistance_km: number };

/** Closest approach of the official forecast track to each place (hourly interpolation), nearest first. */
export function closestApproaches(storm: LiveStorm, withinKm = 600): { hits: Approach[]; nearest: Approach | null; horizon: number } {
  const t0 = Date.parse(storm.current.time);
  const pts = [{ h: 0, lat: storm.current.latitude, lon: storm.current.longitude, wind: storm.current.wind_kt },
    ...storm.forecast.map(f => ({ h: f.tau_hours, lat: f.latitude, lon: f.longitude, wind: f.wind_kt }))].sort((a, b) => a.h - b.h);
  const path: { h: number; lat: number; lon: number; wind: number | null }[] = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1], dl = ((b.lon - a.lon + 540) % 360) - 180;
    for (let h = a.h; h < b.h; h++) {
      const f = (h - a.h) / (b.h - a.h);
      path.push({ h, lat: a.lat + (b.lat - a.lat) * f, lon: a.lon + dl * f, wind: a.wind == null || b.wind == null ? (a.wind ?? b.wind) : Math.round(a.wind + (b.wind - a.wind) * f) });
    }
  }
  if (pts.length) path.push(pts[pts.length - 1]);
  const all: Approach[] = PLACES.map(([name, country, lat, lon]) => {
    let best = { d: Infinity, h: 0, wind: null as number | null };
    for (const p of path) { const d = km(lat, lon, p.lat, p.lon); if (d < best.d) best = { d, h: p.h, wind: p.wind }; }
    return { name, country, distance_km: Math.round(best.d), hours: best.h, time: new Date(t0 + best.h * 3600e3).toISOString(), wind_kt: best.wind,
      nowDistance_km: Math.round(km(lat, lon, storm.current.latitude, storm.current.longitude)) };
  }).sort((a, b) => a.distance_km - b.distance_km);
  return { hits: all.filter(a => a.distance_km <= withinKm).slice(0, 6), nearest: all[0] ?? null, horizon: pts[pts.length - 1]?.h ?? 0 };
}

export type PlaceImpact = {
  closest_km: number; closest_hours: number; closest_time: string; wind_at_closest: number | null;
  gale_hours: number | null; storm_force_hours: number | null; now_km: number;
  surge: 'Extreme' | 'High' | 'Moderate' | 'Low'; track: { h: number; lat: number; lon: number; wind: number | null }[];
};

const nm = 1.852;
function radius(storm: LiveStorm, kt: '34' | '64', wind: number | null): number {
  const r = storm.current.wind_radii_nm?.[kt];
  if (r) return Math.max(r.ne, r.se, r.sw, r.nw) * nm;
  if (wind == null) return kt === '34' ? 120 : 0;
  if (kt === '64') return wind >= 64 ? 30 + (wind - 64) * 0.8 : 0;
  return wind >= 34 ? 80 + (wind - 34) * 1.6 : 0;
}

/** Hour-by-hour exposure of one place along the official forecast track. */
export function impactAt(storm: LiveStorm, lat: number, lon: number): PlaceImpact {
  const pts = [{ h: 0, lat: storm.current.latitude, lon: storm.current.longitude, wind: storm.current.wind_kt },
    ...storm.forecast.map(f => ({ h: f.tau_hours, lat: f.latitude, lon: f.longitude, wind: f.wind_kt }))].sort((a, b) => a.h - b.h);
  const track: PlaceImpact['track'] = [];
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1], dl = ((b.lon - a.lon + 540) % 360) - 180;
    for (let h = a.h; h < b.h; h++) {
      const f = (h - a.h) / (b.h - a.h);
      track.push({ h, lat: a.lat + (b.lat - a.lat) * f, lon: a.lon + dl * f, wind: a.wind == null || b.wind == null ? (a.wind ?? b.wind) : Math.round(a.wind + (b.wind - a.wind) * f) });
    }
  }
  track.push(pts[pts.length - 1]);
  const t0 = Date.parse(storm.current.time);
  let best = { d: Infinity, h: 0, wind: null as number | null }, gale: number | null = null, storm64: number | null = null;
  for (const p of track) {
    const d = km(lat, lon, p.lat, p.lon);
    if (d < best.d) best = { d, h: p.h, wind: p.wind };
    if (gale == null && d <= radius(storm, '34', p.wind)) gale = p.h;
    if (storm64 == null && (p.wind ?? 0) >= 64 && d <= radius(storm, '64', p.wind)) storm64 = p.h;
  }
  const w = best.wind ?? 0, d = best.d;
  const surge = w >= 96 && d < 60 ? 'Extreme' : w >= 64 && d < 100 ? 'High' : w >= 34 && d < radius(storm, '34', w) ? 'Moderate' : 'Low';
  return { closest_km: Math.round(d), closest_hours: best.h, closest_time: new Date(t0 + best.h * 3600e3).toISOString(), wind_at_closest: best.wind,
    gale_hours: gale, storm_force_hours: storm64, now_km: Math.round(km(lat, lon, storm.current.latitude, storm.current.longitude)), surge, track };
}

export function nearestPlace(lat: number, lon: number): { name: string; country: string; km: number } {
  let best = { name: '', country: '', km: Infinity };
  for (const [name, country, plat, plon] of PLACES) { const d = km(lat, lon, plat, plon); if (d < best.km) best = { name, country, km: d }; }
  return { ...best, km: Math.round(best.km) };
}
