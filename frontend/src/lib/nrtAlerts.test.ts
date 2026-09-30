import { describe, expect, it } from 'vitest';
import type { ValidatedCurrentStorm } from '../components/EarthExplorer';
import { findOfficialFixUpdates } from './nrtAlerts';

function storm(overrides:Partial<ValidatedCurrentStorm>={}):ValidatedCurrentStorm{return {
 id:'imd:one',name:'Example',classification:'DEPRESSION',category:'TROPICAL_DEPRESSION',latitude:18,longitude:84,
 pressure_hpa:null,basin:'North Indian Ocean',source_status:'VALIDATED',status:'CURRENT',observation_time:'2026-09-30T00:00:00Z',...overrides,
}}

describe('official browser alerts',()=>{
 it('does not alert for the baseline snapshot and alerts a later official fix',()=>{
  const first=storm();const baseline=findOfficialFixUpdates(new Map(),[first]);
  expect(baseline.updates).toEqual([]);
  const changed=storm({observation_time:'2026-09-30T06:00:00Z',latitude:19});
  const result=findOfficialFixUpdates(baseline.state,[changed],true);
  expect(result.updates).toEqual([changed]);
 });

 it('alerts a new storm only after the initial snapshot',()=>{
  const initial=findOfficialFixUpdates(new Map(),[]);
  const fresh=storm({id:'imd:new'});
  expect(findOfficialFixUpdates(initial.state,[fresh],true).updates).toEqual([fresh]);
 });

 it('ignores stale, unvalidated and older fixes',()=>{
  const previous=findOfficialFixUpdates(new Map(),[storm()]).state;
  const old=storm({observation_time:'2026-09-29T18:00:00Z'});
  const stale=storm({id:'imd:stale',status:'STALE'});
  const unvalidated=storm({id:'imd:bad',source_status:'UNAVAILABLE'});
  expect(findOfficialFixUpdates(previous,[old,stale,unvalidated],true).updates).toEqual([]);
 });
});
