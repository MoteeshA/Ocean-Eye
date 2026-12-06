import type { CatalogDetail, CatalogPoint } from '../components/HistoricalCatalog';
import type { OfficialForecastPoint, ValidatedCurrentStorm } from '../components/EarthExplorer';

export type ShareDomain='HISTORICAL_CATALOG'|'HISTORICAL_RESEARCH'|'OFFICIAL_CURRENT'|'OFFICIAL_LAST_KNOWN'|'OFFICIAL_FORECAST';
export type ShareModel={domain:ShareDomain;statusLabel:string;stormName:string;timeLabel:string;time:string|null;position:{latitude:number;longitude:number}|null;windText:string;pressureText:string;sourceLabel:string;sourceUrl:string|null;canonicalUrl:string;disclaimer:string;stale:boolean};

export const canonicalUrl=(params:Record<string,string>,base=window.location.href)=>{const url=new URL(base);url.search='';url.hash='';for(const [key,value] of Object.entries(params))url.searchParams.set(key,value);return url.toString()};
export const officialAdvisoryUrl=(value:string|null|undefined):string|null=>{if(!value)return null;try{const url=new URL(value);return url.protocol==='https:'&&(url.hostname==='imd.gov.in'||url.hostname.endsWith('.imd.gov.in'))?url.toString():null}catch{return null}};
const available=(value:number|null|undefined,unit:string)=>value==null||!Number.isFinite(value)?'Not available':`${value} ${unit}`;

export function catalogShareModel(storm:CatalogDetail,point:CatalogPoint,index:number,base?:string):ShareModel{
  return {domain:'HISTORICAL_CATALOG',statusLabel:'Historical archive',stormName:storm.name??'Unnamed storm',timeLabel:'Historical observation',time:point.timestamp,position:{latitude:point.latitude,longitude:point.longitude},windText:available(point.windKt,'kt'),pressureText:available(point.pressureHpa,'hPa'),sourceLabel:`NOAA/NCEI IBTrACS ${storm.source.version}${point.reportingAgency?` · ${point.reportingAgency}`:''}`,sourceUrl:storm.source.url,canonicalUrl:canonicalUrl({catalog:storm.id,fix:String(index)},base),disclaimer:'Historical information — not a current cyclone alert.',stale:false};
}

export function officialShareModel(storm:ValidatedCurrentStorm,base?:string):ShareModel{
  const stale=storm.status==='STALE';const wind=storm.max_wind?`${storm.max_wind.minimum}–${storm.max_wind.maximum} ${storm.max_wind.unit}`:storm.wind_kt==null?'Not available':`${storm.wind_kt} kt`;
  return {domain:stale?'OFFICIAL_LAST_KNOWN':'OFFICIAL_CURRENT',statusLabel:stale?'Stale · Last-known official observation':storm.status==='AGING'?'Aging · Official observation':'Official observation',stormName:storm.name??storm.classification??'Unnamed system',timeLabel:stale?'Last official observation':'Observed',time:storm.observation_time??storm.timestamp??null,position:{latitude:storm.latitude,longitude:storm.longitude},windText:wind,pressureText:available(storm.pressure_hpa,'hPa'),sourceLabel:storm.provider??storm.source??'IMD / RSMC New Delhi',sourceUrl:officialAdvisoryUrl(storm.source_url),canonicalUrl:canonicalUrl({nrt:storm.id},base),disclaimer:stale?'Do not treat this as the storm’s current position. For safety decisions, follow official authorities.':'For safety decisions, follow official authorities.',stale};
}

export function forecastShareModel(storm:ValidatedCurrentStorm,point:OfficialForecastPoint,base?:string):ShareModel{
  const wind=point.max_wind?`${point.max_wind.minimum}–${point.max_wind.maximum} ${point.max_wind.unit}`:'Not available';
  return {domain:'OFFICIAL_FORECAST',statusLabel:'Official RSMC forecast',stormName:storm.name??storm.classification??'Unnamed system',timeLabel:'Forecast valid',time:point.valid_time,position:{latitude:point.latitude,longitude:point.longitude},windText:wind,pressureText:'Not available',sourceLabel:point.source??storm.provider??'IMD / RSMC New Delhi',sourceUrl:officialAdvisoryUrl(point.source_url??storm.source_url),canonicalUrl:canonicalUrl({nrt:storm.id,forecast:point.valid_time},base),disclaimer:'Official forecast from the issuing authority. For safety decisions, follow official authorities.',stale:false};
}

export function researchShareModel(input:{id:string;name:string;anchorTime:string;latitude:number;longitude:number;windKt:number|null;pressureHpa:number|null},base?:string):ShareModel{
  return {domain:'HISTORICAL_RESEARCH',statusLabel:'Ocean-Eye research replay',stormName:input.name,timeLabel:'Historical research anchor',time:input.anchorTime,position:{latitude:input.latitude,longitude:input.longitude},windText:available(input.windKt,'kt'),pressureText:available(input.pressureHpa,'hPa'),sourceLabel:'Ocean-Eye historical research dataset · IBTrACS/HURSAT/OISST/NCEP',sourceUrl:null,canonicalUrl:canonicalUrl({research:input.id,time:input.anchorTime},base),disclaimer:'Historical research output — not an official forecast.',stale:false};
}

export function shareSummary(model:ShareModel,includeUrl=true):string{
  const location=model.position?`Position ${Math.abs(model.position.latitude).toFixed(2)}°${model.position.latitude<0?'S':'N'}, ${Math.abs(model.position.longitude).toFixed(2)}°${model.position.longitude<0?'W':'E'}. `:'';
  return `Ocean-Eye — ${model.stormName}. ${model.statusLabel}. ${model.timeLabel}: ${model.time??'Not available'}. ${location}Wind: ${model.windText}. Pressure: ${model.pressureText}. Source: ${model.sourceLabel}${model.sourceUrl?` (${model.sourceUrl})`:''}. ${model.disclaimer}${includeUrl?` ${model.canonicalUrl}`:''}`;
}
