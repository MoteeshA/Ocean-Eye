import type { ValidatedCurrentStorm } from '../components/EarthExplorer';

export type OfficialAlertStamp={observationTime:string;classification:string};
export type OfficialAlertState=Map<string,OfficialAlertStamp>;

export function eligibleOfficialAlerts(storms:ValidatedCurrentStorm[]):ValidatedCurrentStorm[]{
 return storms.filter(storm=>storm.source_status==='VALIDATED'&&storm.status==='CURRENT'
  &&Number.isFinite(storm.latitude)&&Number.isFinite(storm.longitude)
  &&Boolean(storm.observation_time??storm.timestamp));
}

export function findOfficialFixUpdates(previous:OfficialAlertState,storms:ValidatedCurrentStorm[],alertUnseen=false){
 const updates:ValidatedCurrentStorm[]=[];const next:OfficialAlertState=new Map(previous);
 for(const storm of eligibleOfficialAlerts(storms)){
  const observationTime=storm.observation_time??storm.timestamp??'';
  const classification=storm.classification??storm.category??'Official cyclone';
  const old=previous.get(storm.id);
  if(old&&(Date.parse(observationTime)<Date.parse(old.observationTime)))continue;
  if((!old&&alertUnseen)||(old&&(old.observationTime!==observationTime||old.classification!==classification)))updates.push(storm);
  next.set(storm.id,{observationTime,classification});
 }
 return {updates,state:next};
}
