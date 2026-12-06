import { useContext, useEffect, useMemo, useState } from 'react';
import { Bell, BellOff, Copy, LocateFixed, MessageCircle, Printer, Volume2 } from 'lucide-react';
import { api } from '../lib/api';
import { categoryColor, type LiveStorm } from '../lib/liveCyclones';
import { PLACES, impactAt, nearestPlace } from '../lib/landThreat';
import { useIrAnalysis } from './IrInsight';
import { AppNavContext } from './AppBar';
import './LiveInsights.css';

export type Twin = {
  storm_id: string; name: string; season: number; match_time: string; match_wind_kt: number | null; similarity: number;
  next_peak_wind_kt: number | null; storm_peak_wind_kt: number | null; travel_km_5d: number; heading: string; lasted_hours: number;
  outcome: string; path_before: [number, number][]; path_after: [number, number][];
};
export type Shelter = { name: string; kind: string; latitude: number; longitude: number; distance_km: number };
export type Place = { name: string; country: string; lat: number; lon: number };
export const TWIN_COLORS = ['#ffbe55', '#5ed3c4', '#ff8fb1'];

const title = (s: LiveStorm) => s.name.charAt(0) + s.name.slice(1).toLowerCase();
const kmh = (kt: number | null | undefined) => (kt == null ? '–' : Math.round(kt * 1.852));
const utc = (iso: string) => new Date(iso).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' }) + ' UTC';
const catLabel = (kt: number | null) => (kt == null ? 'tropical system' : kt >= 64 ? `Category ${kt >= 137 ? 5 : kt >= 113 ? 4 : kt >= 96 ? 3 : kt >= 83 ? 2 : 1} cyclone` : kt >= 34 ? 'tropical storm' : 'tropical depression');

/* ---------------- Storm twins ---------------- */
export function TwinsPanel({ storm, onTwins }: { storm: LiveStorm; onTwins: (t: Twin[]) => void }) {
  const nav = useContext(AppNavContext);
  const [data, setData] = useState<{ twins: Twin[]; method: string } | null>(null);
  const [error, setError] = useState('');
  const [shown, setShown] = useState(true);
  useEffect(() => {
    let live = true; setData(null); setError('');
    api<{ twins: Twin[]; method: string }>(`/api/live/cyclones/${encodeURIComponent(storm.id)}/twins`)
      .then(d => { if (live) setData(d); }).catch(e => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [storm.id]);
  useEffect(() => { onTwins(shown ? data?.twins ?? [] : []); }, [data, shown]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onTwins([]), []); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <p className="li-muted">Archive comparison unavailable.</p>;
  if (!data) return <p className="li-muted">Searching 45 years of storms…</p>;
  if (!data.twins.length) return <p className="li-muted">No past storm in the archive was in a similar place, season and state.</p>;
  const verdict = (() => {
    const o = data.twins.map(t => t.outcome);
    const s = o.filter(x => x === 'strengthened').length, w = o.filter(x => x === 'weakened').length;
    return s > w ? 'Most of its closest matches went on to strengthen.' : w > s ? 'Most of its closest matches weakened afterwards.' : 'Its closest matches did different things, so history gives no clear signal.';
  })();
  return (
    <div className="li-twins">
      <p className="li-lead">{verdict}</p>
      {data.twins.map((t, i) => (
        <button key={t.storm_id} className="li-twin" onClick={() => nav.go('historical', t.storm_id)} title="Replay this storm in the archive">
          <i style={{ background: TWIN_COLORS[i] }} />
          <span><b>{t.name} <small>{t.season}</small></b><small>{t.match_wind_kt ?? '–'} kt here · then {t.outcome}{t.next_peak_wind_kt != null ? ` to ${t.next_peak_wind_kt} kt` : ''} · went {t.heading} {t.travel_km_5d.toLocaleString()} km</small></span>
          <em>{Math.round(t.similarity * 100)}%</em>
        </button>
      ))}
      <label className="li-check"><input type="checkbox" checked={shown} onChange={e => setShown(e.target.checked)} /> Draw their paths on the map</label>
      <small className="li-note">{data.method} Click a storm to replay it.</small>
    </div>
  );
}

/* ---------------- Rapid intensification signal ---------------- */
export function RiSignal({ storm, onEye }: { storm: LiveStorm; onEye: (eye: { latitude: number; longitude: number; radius_km: number | null } | null) => void }) {
  const { data } = useIrAnalysis(storm.current.latitude, storm.current.longitude);
  const eye = data?.latest?.eye ?? null;
  useEffect(() => { onEye(eye ? { latitude: eye.latitude, longitude: eye.longitude, radius_km: eye.radius_km } : null); }, [eye?.latitude, eye?.longitude]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onEye(null), []); // eslint-disable-line react-hooks/exhaustive-deps
  const factors = useMemo(() => {
    const out: { label: string; value: string; points: number; max: number }[] = [];
    const ch = storm.intensity.change_24h_kt;
    out.push({ label: 'Wind change, last 24 h', value: ch == null ? 'unknown' : `${ch > 0 ? '+' : ''}${ch} kt`, points: ch == null ? 0 : Math.max(0, Math.min(25, ch * 1.25)), max: 25 });
    const f24 = storm.forecast.find(f => f.tau_hours === 24);
    const fc = f24?.wind_kt != null && storm.current.wind_kt != null ? f24.wind_kt - storm.current.wind_kt : null;
    out.push({ label: 'Agency forecast, next 24 h', value: fc == null ? 'none' : `${fc > 0 ? '+' : ''}${fc} kt`, points: fc == null ? 0 : Math.max(0, Math.min(25, fc * 1.0)), max: 25 });
    const tr = data?.trend;
    out.push({ label: 'Cold cloud growth (infrared)', value: tr ? `${tr.cold_cloud_change_km2 > 0 ? '+' : ''}${Math.round(tr.cold_cloud_change_km2 / 1000)}k km² in ${tr.hours} h` : 'checking', points: tr ? Math.max(0, Math.min(20, tr.cold_cloud_change_km2 / 2500)) : 0, max: 20 });
    const lat = Math.abs(storm.current.latitude);
    out.push({ label: 'Latitude (warm water band)', value: `${lat.toFixed(1)}°`, points: lat < 20 ? 10 : lat < 25 ? 5 : 0, max: 10 });
    const sym = data?.latest?.symmetry;
    out.push({ label: 'Eye / symmetric core', value: eye ? 'eye visible' : sym != null ? `${Math.round(sym * 100)}% symmetric` : 'checking', points: eye ? 12 : sym != null ? Math.max(0, (sym - 0.5) * 24) : 0, max: 12 });
    const w = storm.current.wind_kt ?? 0;
    out.push({ label: 'Room to grow', value: `${w} kt now`, points: w < 50 ? 8 : w < 100 ? 8 - (w - 50) / 7 : 0, max: 8 });
    return out;
  }, [storm, data, eye]);
  const score = Math.round(factors.reduce((a, f) => a + f.points, 0));
  const level = score >= 60 ? 'High' : score >= 35 ? 'Elevated' : 'Low';
  return (
    <div className={`li-ri ${level.toLowerCase()}`}>
      <div className="li-ri-head">
        <div className="li-ri-dial" style={{ ['--p' as string]: `${score}%` }}><b>{score}</b></div>
        <div><b>{level} chance of rapid strengthening</b><small>Rapid strengthening = +30 kt or more in 24 h. {storm.intensity.rapid_intensification ? 'The agency data already shows it happening.' : ''}</small></div>
      </div>
      <ul>
        {factors.map(f => <li key={f.label}><span>{f.label}</span><em>{f.value}</em><i><s style={{ width: `${(f.points / f.max) * 100}%` }} /></i></li>)}
      </ul>
      {eye && <p className="li-eye">Eye detected on infrared, about {eye.radius_km ?? '–'} km across the warm centre, {Math.round(eye.offset_km)} km from the last official fix. It is ringed on the map.</p>}
      <small className="li-note">A transparent checklist built from known warning signs, not a trained probability. Ocean temperature is not included yet.</small>
    </div>
  );
}

/* ---------------- My place, watch zone, shelters ---------------- */
type Watch = Place;
const WATCH_KEY = 'oe-watch-places';
export const readWatch = (): Watch[] => { try { return JSON.parse(localStorage.getItem(WATCH_KEY) ?? '[]'); } catch { return []; } };
const writeWatch = (w: Watch[]) => localStorage.setItem(WATCH_KEY, JSON.stringify(w));

export function MyPlacePanel({ storm, place, onPlace, onShelters }: { storm: LiveStorm; place: Place | null; onPlace: (p: Place | null) => void; onShelters: (s: Shelter[]) => void }) {
  const [query, setQuery] = useState(place?.name ?? '');
  const [locating, setLocating] = useState(false);
  const [msg, setMsg] = useState('');
  const [watch, setWatch] = useState<Watch[]>(readWatch);
  const [shelters, setShelters] = useState<{ places: Shelter[]; source: string; note: string } | null>(null);
  const [shelterBusy, setShelterBusy] = useState(false);
  const impact = useMemo(() => (place ? impactAt(storm, place.lat, place.lon) : null), [storm, place]);
  useEffect(() => { setShelters(null); onShelters([]); }, [place?.lat, place?.lon]); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = (text: string) => {
    setQuery(text);
    const hit = PLACES.find(([n, c]) => `${n}, ${c}`.toLowerCase() === text.toLowerCase() || n.toLowerCase() === text.toLowerCase());
    if (hit) { onPlace({ name: hit[0], country: hit[1], lat: hit[2], lon: hit[3] }); setMsg(''); }
  };
  const locate = () => {
    if (!navigator.geolocation) { setMsg('This browser cannot share a location.'); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(pos => {
      setLocating(false);
      const { latitude: lat, longitude: lon } = pos.coords;
      const near = nearestPlace(lat, lon);
      onPlace({ name: near.km < 40 ? `Near ${near.name}` : 'My location', country: near.km < 40 ? near.country : `${lat.toFixed(2)}°, ${lon.toFixed(2)}°`, lat, lon });
      setQuery('');
    }, () => { setLocating(false); setMsg('Location permission was not granted.'); }, { timeout: 10000 });
  };
  const watching = place ? watch.some(w => Math.abs(w.lat - place.lat) < 1e-3 && Math.abs(w.lon - place.lon) < 1e-3) : false;
  const toggleWatch = async () => {
    if (!place) return;
    const next = watching ? watch.filter(w => !(Math.abs(w.lat - place.lat) < 1e-3 && Math.abs(w.lon - place.lon) < 1e-3)) : [...watch, place];
    if (!watching && 'Notification' in window && Notification.permission === 'default') await Notification.requestPermission();
    setWatch(next); writeWatch(next);
    setMsg(watching ? `Stopped watching ${place.name}.` : `Watching ${place.name}: you will get a browser alert when any forecast track comes within 400 km.`);
  };
  const findShelters = async () => {
    if (!place) return;
    setShelterBusy(true);
    try {
      const d = await api<{ places: Shelter[]; source: string; note: string }>(`/api/places/shelters?lat=${place.lat.toFixed(4)}&lon=${place.lon.toFixed(4)}`);
      setShelters(d); onShelters(d.places);
    } catch (e) { setMsg(String(e).replace(/^Error: \d+ /, '')); } finally { setShelterBusy(false); }
  };
  const hrs = (h: number | null) => (h == null ? null : h === 0 ? 'now' : h < 24 ? `in ${h} h` : `in ${Math.floor(h / 24)} d ${h % 24} h`);

  return (
    <div className="li-place">
      <div className="li-place-pick">
        <input list="li-places" value={query} placeholder="Type a coastal city or island" aria-label="Choose a place" onChange={e => pick(e.target.value)} />
        <datalist id="li-places">{PLACES.map(([n, c]) => <option key={`${n}-${c}`} value={`${n}, ${c}`} />)}</datalist>
        <button onClick={locate} disabled={locating} title="Use my location"><LocateFixed size={14} />{locating ? '…' : ''}</button>
      </div>
      {!place && <p className="li-muted">Pick a place to see when the storm would arrive, how strong it would be, and where the nearest shelters are.</p>}
      {place && impact && (
        <>
          <div className={`li-impact ${impact.surge.toLowerCase()}`}>
            <div><small>Closest approach</small><b>{impact.closest_km.toLocaleString()} km</b><span>{impact.closest_hours === 0 ? 'right now' : utc(impact.closest_time)}</span></div>
            <div><small>Wind then</small><b>{impact.wind_at_closest ?? '–'} kt</b><span>{kmh(impact.wind_at_closest)} km/h at the centre</span></div>
            <div><small>Gale-force winds</small><b>{hrs(impact.gale_hours) ?? 'not expected'}</b><span>{impact.storm_force_hours != null ? `cyclone-force ${hrs(impact.storm_force_hours)}` : '34 kt+ reaching this place'}</span></div>
            <div><small>Surge risk (rough)</small><b>{impact.surge}</b><span>{impact.surge === 'Low' ? 'centre stays well offshore' : 'for exposed, low-lying coast'}</span></div>
          </div>
          {impact.closest_hours > 0 && impact.closest_km < 600 && <Countdown target={impact.closest_time} label={`until closest approach to ${place.name}`} />}
          <div className="li-actions">
            <button onClick={() => void toggleWatch()}>{watching ? <BellOff size={14} /> : <Bell size={14} />}{watching ? 'Stop watching' : 'Watch this place'}</button>
            <button onClick={() => void findShelters()} disabled={shelterBusy}>{shelterBusy ? 'Searching OpenStreetMap…' : 'Find shelters and hospitals'}</button>
          </div>
          {shelters && (
            <div className="li-shelters">
              {shelters.places.length === 0 ? <p className="li-muted">No shelters or hospitals mapped within 25 km.</p> : (
                <ul>{shelters.places.slice(0, 8).map((s, i) => <li key={`${s.name}-${i}`}><i className={s.kind === 'Hospital' ? 'h' : 's'} /><span><b>{s.name}</b><small>{s.kind}</small></span><em>{s.distance_km} km</em></li>)}</ul>
              )}
              <small className="li-note">{shelters.source}. {shelters.note} Distances are straight-line.</small>
            </div>
          )}
          <small className="li-note">Arrival and surge are a rough guide from the {storm.agency.code} track and wind radii, not an official warning.</small>
        </>
      )}
      {watch.length > 0 && <p className="li-watching">Watching: {watch.map(w => w.name).join(', ')}</p>}
      {msg && <p className="li-msg" role="status">{msg}</p>}
    </div>
  );
}

function Countdown({ target, label }: { target: string; label: string }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const ms = Math.max(0, Date.parse(target) - now);
  const d = Math.floor(ms / 864e5), h = Math.floor(ms / 36e5) % 24, m = Math.floor(ms / 6e4) % 60, s = Math.floor(ms / 1e3) % 60;
  return <div className="li-countdown"><b>{d > 0 ? `${d}d ` : ''}{String(h).padStart(2, '0')}:{String(m).padStart(2, '0')}:{String(s).padStart(2, '0')}</b><span>{label}</span></div>;
}

/* ---------------- Briefing + multilingual alerts ---------------- */
const LANGS = [
  { id: 'en', label: 'English', voice: 'en-IN' }, { id: 'hi', label: 'हिन्दी', voice: 'hi-IN' }, { id: 'or', label: 'ଓଡ଼ିଆ', voice: 'or-IN' },
  { id: 'te', label: 'తెలుగు', voice: 'te-IN' }, { id: 'bn', label: 'বাংলা', voice: 'bn-IN' }, { id: 'ta', label: 'தமிழ்', voice: 'ta-IN' },
] as const;
type Lang = (typeof LANGS)[number]['id'];
const PLACE_ALERT: Record<Lang, string> = {
  en: 'Cyclone {name} ({cat}, winds {wind} km/h) is {dist} km from {place} and is forecast to pass closest around {when}. Follow official warnings, secure your home, keep phones charged, and go to a cyclone shelter if told to evacuate.',
  hi: 'चक्रवात {name} ({cat}, हवा की गति {wind} किमी/घंटा) {place} से {dist} किमी दूर है और लगभग {when} तक सबसे नज़दीक पहुँचने का अनुमान है। आधिकारिक चेतावनियों का पालन करें, घर सुरक्षित करें, फ़ोन चार्ज रखें, और निकासी का आदेश मिलने पर चक्रवात आश्रय में जाएँ।',
  or: 'ବାତ୍ୟା {name} ({cat}, ପବନ ବେଗ {wind} କିମି/ଘଣ୍ଟା) {place}ଠାରୁ {dist} କିମି ଦୂରରେ ଅଛି ଏବଂ ପ୍ରାୟ {when} ସୁଦ୍ଧା ସବୁଠାରୁ ପାଖରେ ପହଞ୍ଚିବାର ପୂର୍ବାନୁମାନ। ସରକାରୀ ଚେତାବନୀ ମାନନ୍ତୁ, ଘର ସୁରକ୍ଷିତ କରନ୍ତୁ, ଫୋନ୍ ଚାର୍ଜ ରଖନ୍ତୁ, ଏବଂ ସ୍ଥାନାନ୍ତର ନିର୍ଦ୍ଦେଶ ମିଳିଲେ ବାତ୍ୟା ଆଶ୍ରୟସ୍ଥଳୀକୁ ଯାଆନ୍ତୁ।',
  te: 'తుఫాను {name} ({cat}, గాలి వేగం {wind} కి.మీ/గం) {place} నుండి {dist} కి.మీ దూరంలో ఉంది, సుమారు {when} నాటికి అత్యంత దగ్గరగా వస్తుందని అంచనా. అధికారిక హెచ్చరికలను పాటించండి, ఇంటిని సురక్షితం చేసుకోండి, ఫోన్‌లు ఛార్జ్ చేసి ఉంచండి, ఖాళీ చేయమని చెబితే తుఫాను ఆశ్రయానికి వెళ్ళండి.',
  bn: 'ঘূর্ণিঝড় {name} ({cat}, বাতাসের গতি {wind} কিমি/ঘণ্টা) {place} থেকে {dist} কিমি দূরে রয়েছে এবং আনুমানিক {when} নাগাদ সবচেয়ে কাছে আসতে পারে। সরকারি সতর্কতা মেনে চলুন, ঘর সুরক্ষিত করুন, ফোন চার্জ রাখুন, এবং সরে যেতে বলা হলে ঘূর্ণিঝড় আশ্রয়কেন্দ্রে যান।',
  ta: 'புயல் {name} ({cat}, காற்றின் வேகம் {wind} கி.மீ/மணி) {place} இலிருந்து {dist} கி.மீ தொலைவில் உள்ளது; சுமார் {when} அளவில் மிக அருகில் வரும் என கணிக்கப்படுகிறது. அதிகாரப்பூர்வ எச்சரிக்கைகளைப் பின்பற்றுங்கள், வீட்டைப் பாதுகாப்பாக்குங்கள், கைபேசிகளை சார்ஜ் செய்து வையுங்கள், வெளியேறச் சொன்னால் புயல் பாதுகாப்பு மையத்திற்குச் செல்லுங்கள்.',
};
const GENERIC_ALERT: Record<Lang, string> = {
  en: 'Cyclone {name} ({cat}, winds {wind} km/h) is active in the {basin}. Check the forecast track and follow official warnings.',
  hi: 'चक्रवात {name} ({cat}, हवा की गति {wind} किमी/घंटा) {basin} में सक्रिय है। पूर्वानुमान मार्ग देखें और आधिकारिक चेतावनियों का पालन करें।',
  or: 'ବାତ୍ୟା {name} ({cat}, ପବନ ବେଗ {wind} କିମି/ଘଣ୍ଟା) {basin}ରେ ସକ୍ରିୟ ଅଛି। ପୂର୍ବାନୁମାନ ପଥ ଦେଖନ୍ତୁ ଏବଂ ସରକାରୀ ଚେତାବନୀ ମାନନ୍ତୁ।',
  te: 'తుఫాను {name} ({cat}, గాలి వేగం {wind} కి.మీ/గం) {basin}లో చురుకుగా ఉంది. అంచనా మార్గాన్ని చూడండి, అధికారిక హెచ్చరికలను పాటించండి.',
  bn: 'ঘূর্ণিঝড় {name} ({cat}, বাতাসের গতি {wind} কিমি/ঘণ্টা) {basin}-এ সক্রিয়। পূর্বাভাসের পথ দেখুন এবং সরকারি সতর্কতা মেনে চলুন।',
  ta: 'புயல் {name} ({cat}, காற்றின் வேகம் {wind} கி.மீ/மணி) {basin} பகுதியில் செயலில் உள்ளது. கணிப்பு பாதையைப் பார்த்து அதிகாரப்பூர்வ எச்சரிக்கைகளைப் பின்பற்றுங்கள்.',
};
const fill = (t: string, v: Record<string, string>) => t.replace(/\{(\w+)\}/g, (_, k) => v[k] ?? '');

function englishBriefing(storm: LiveStorm, place: Place | null): string[] {
  const name = title(storm), cur = storm.current;
  const lines: string[] = [];
  const motion = cur.movement_dir_deg != null ? `moving ${['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'][Math.round(cur.movement_dir_deg / 45) % 8]} at ${cur.movement_speed_kt ?? '–'} kt` : 'with no reported motion';
  lines.push(`${name} is a ${catLabel(cur.wind_kt)} in the ${storm.basin.label}, with maximum sustained winds of ${cur.wind_kt ?? '–'} kt (${kmh(cur.wind_kt)} km/h), ${motion}, as of ${utc(cur.time)}.`);
  const ch = storm.intensity.change_24h_kt;
  if (ch != null) lines.push(`Over the last 24 hours it has ${ch > 0 ? `strengthened by ${ch} kt` : ch < 0 ? `weakened by ${-ch} kt` : 'held steady'}${storm.intensity.rapid_intensification ? ', which counts as rapid intensification' : ''}.`);
  const last = storm.forecast[storm.forecast.length - 1];
  const peak = storm.forecast.reduce((m, f) => Math.max(m, f.wind_kt ?? 0), cur.wind_kt ?? 0);
  if (last) lines.push(`${storm.agency.code} forecasts it to ${peak > (cur.wind_kt ?? 0) ? `peak near ${peak} kt` : 'not strengthen further'} and to be near ${Math.abs(last.latitude).toFixed(1)}°${last.latitude < 0 ? 'S' : 'N'}, ${Math.abs(last.longitude).toFixed(1)}°${last.longitude < 0 ? 'W' : 'E'} by ${utc(last.valid_time)}.`);
  if (place) {
    const im = impactAt(storm, place.lat, place.lon);
    lines.push(`For ${place.name}: closest approach about ${im.closest_km.toLocaleString()} km ${im.closest_hours ? `around ${utc(im.closest_time)}` : 'now'}; ${im.gale_hours != null ? `gale-force winds could arrive within ${im.gale_hours} h` : 'gale-force winds are not expected to reach it'}; rough surge risk ${im.surge.toLowerCase()}.`);
  }
  lines.push(`Official source: ${storm.agency.name}. This briefing is generated from the agency data and is not an official warning.`);
  return lines;
}

export function BriefingPanel({ storm, place }: { storm: LiveStorm; place: Place | null }) {
  const [lang, setLang] = useState<Lang>('en');
  const [note, setNote] = useState('');
  const im = place ? impactAt(storm, place.lat, place.lon) : null;
  const vars = { name: title(storm), cat: catLabel(storm.current.wind_kt), wind: String(kmh(storm.current.wind_kt)), basin: storm.basin.label,
    place: place?.name ?? '', dist: im ? im.now_km.toLocaleString() : '', when: im ? utc(im.closest_time) : '' };
  const alert = fill(place && im && im.closest_km < 800 ? PLACE_ALERT[lang] : GENERIC_ALERT[lang], vars);
  const briefing = englishBriefing(storm, place);
  const text = lang === 'en' ? `${briefing.join(' ')}` : alert;
  const speak = () => {
    if (!('speechSynthesis' in window)) { setNote('This browser cannot read text aloud.'); return; }
    const voice = LANGS.find(l => l.id === lang)!.voice;
    const u = new SpeechSynthesisUtterance(lang === 'en' ? briefing.join(' ') : alert);
    u.lang = voice;
    const v = speechSynthesis.getVoices().find(x => x.lang.toLowerCase().startsWith(voice.slice(0, 2)));
    if (v) u.voice = v; else if (lang !== 'en') setNote(`No ${LANGS.find(l => l.id === lang)!.label} voice is installed on this device; it may read with a default voice.`);
    speechSynthesis.cancel(); speechSynthesis.speak(u);
  };
  const copy = async () => { try { await navigator.clipboard.writeText(text); setNote('Copied.'); } catch { setNote('Copy failed.'); } };
  const print = () => {
    const w = window.open('', '_blank', 'noopener,width=720,height=900');
    if (!w) return;
    w.document.write(`<title>${vars.name} briefing</title><body style="font:15px/1.6 system-ui;max-width:640px;margin:40px auto;color:#111"><h1 style="font-size:22px">${vars.name} · storm briefing</h1>${briefing.map(l => `<p>${l}</p>`).join('')}${lang !== 'en' ? `<hr><p>${alert}</p>` : ''}<p style="color:#666;font-size:12px">Ocean-Eye · ${new Date().toUTCString()}</p></body>`);
    w.document.close(); w.print();
  };
  return (
    <div className="li-brief">
      <div className="li-langs" role="group" aria-label="Alert language">
        {LANGS.map(l => <button key={l.id} aria-pressed={lang === l.id} onClick={() => { setLang(l.id); setNote(''); }}>{l.label}</button>)}
      </div>
      {lang === 'en' ? <div className="li-brief-text">{briefing.map((l, i) => <p key={i}>{l}</p>)}</div> : <p className="li-alert-text" lang={lang}>{alert}</p>}
      <div className="li-actions">
        <button onClick={speak}><Volume2 size={14} />Read aloud</button>
        <button onClick={() => void copy()}><Copy size={14} />Copy</button>
        <a href={`https://wa.me/?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer"><MessageCircle size={14} />WhatsApp</a>
        <button onClick={print}><Printer size={14} />Print</button>
      </div>
      {note && <p className="li-msg">{note}</p>}
      <small className="li-note">{place ? `Alert is for ${place.name}. ` : 'Pick a place above for a local alert. '}Translations are drafted by Ocean-Eye; check them before sending widely.</small>
    </div>
  );
}

export const placeColor = (s: LiveStorm) => categoryColor(s.current.wind_kt);
