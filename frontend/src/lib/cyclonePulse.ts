import type { ValidatedCurrentStorm } from '../components/EarthExplorer';

export type PulseProviderState = 'checking' | 'current' | 'stale' | 'cached' | 'no_active' | 'unavailable';

export type CyclonePulseViewModel = {
  scope: { label: 'North Indian Ocean'; authority: 'IMD / RSMC New Delhi' };
  providerState: PulseProviderState;
  activeSystems: ValidatedCurrentStorm[];
  staleSystems: ValidatedCurrentStorm[];
  lastSuccessfulRetrieval: string | null;
  lastCheck: string | null;
  latestOfficialObservation: string | null;
  sourceUrl: string | null;
};

type PulseInput = {
  status: string;
  systems: ValidatedCurrentStorm[];
  lastKnownSystems?: ValidatedCurrentStorm[];
  cacheStatus?: string | null;
  lastSuccessfulRetrieval?: string | null;
  lastCheck?: string | null;
  latestOfficialObservation?: string | null;
  sourceUrl?: string | null;
};

const validFix = (storm: ValidatedCurrentStorm) => storm.source_status === 'VALIDATED'
  && Number.isFinite(storm.latitude) && Number.isFinite(storm.longitude);
const fixTime = (storm: ValidatedCurrentStorm) => storm.observation_time ?? storm.timestamp ?? null;
const latestTime = (storms: ValidatedCurrentStorm[]) => storms.map(fixTime).filter((value): value is string => Boolean(value))
  .sort((a, b) => Date.parse(b) - Date.parse(a))[0] ?? null;

/** Pure projection of the existing IMD/RSMC state; it performs no I/O or meteorological derivation. */
export function buildCyclonePulse(input: PulseInput): CyclonePulseViewModel {
  const current = input.systems.filter(storm => validFix(storm) && (storm.status === 'CURRENT' || storm.status === 'AGING'));
  const stale = [...input.systems, ...(input.lastKnownSystems ?? [])]
    .filter(storm => validFix(storm) && storm.status === 'STALE');
  const uniqueStale = [...new Map(stale.map(storm => [storm.id, storm])).values()];
  const cached = Boolean(input.cacheStatus && /CACHED|STALE_CACHE/i.test(input.cacheStatus));
  let providerState: PulseProviderState;
  if (input.status === 'CHECKING' || !input.status) providerState = 'checking';
  else if (input.status === 'PROVIDER_UNAVAILABLE' || input.status === 'ACCOUNT_REQUIRED') providerState = 'unavailable';
  else if (input.status === 'STALE') providerState = cached ? 'cached' : 'stale';
  else if (input.status === 'AVAILABLE') providerState = cached ? 'cached' : current.length ? 'current' : 'no_active';
  else providerState = 'unavailable';

  // An unavailable fetch cannot assert a current active count, even if an old state is retained.
  const activeSystems = input.status === 'AVAILABLE' && (providerState === 'current' || providerState === 'cached') ? current : [];
  const staleSystems = uniqueStale;
  return {
    scope: { label: 'North Indian Ocean', authority: 'IMD / RSMC New Delhi' },
    providerState,
    activeSystems,
    staleSystems,
    lastSuccessfulRetrieval: input.lastSuccessfulRetrieval || null,
    lastCheck: input.lastCheck || null,
    latestOfficialObservation: input.latestOfficialObservation || latestTime([...activeSystems, ...staleSystems]),
    sourceUrl: input.sourceUrl || null,
  };
}
