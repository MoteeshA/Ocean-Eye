import { beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import PatternClassificationCard from './PatternClassificationCard';

const apiMock=vi.fn();
vi.mock('../lib/api',()=>({api:(...args:unknown[])=>apiMock(...args),pathPart:(value:string)=>encodeURIComponent(value)}));

const sample={sample_id:'HUDHUD_20141011T0600',storm_id:'HUDHUD',storm_name:'HUDHUD',timestamp:'2014-10-11T06:00:00Z',split:'validation'};
const result={storm_name:'HUDHUD',observation_time:sample.timestamp,development_split:'validation',prediction:{status:'RESEARCH PROXY ONLY',class:'EYE-SIGNAL PROXY',score:.62,validation:'67 frames from 3 storms'},morphology:{status:'NOT_TRAINED',classes:['EYE','EMBEDDED_CENTER','CURVED_BAND','SHEAR','POST_TROPICAL','NO_STORM'],reason:'Independent labels required'},scope:'Research proxy'};
const modelStatus={status:'AWAITING_INDEPENDENT_LABELS',model_available:false,limitation:'Independent morphology labels are required.'};

describe('PatternClassificationCard',()=>{
 beforeEach(()=>{cleanup();apiMock.mockReset();apiMock.mockImplementation((url:string)=>url.includes('/api/classification/hursat?')?Promise.resolve({items:[sample]}):url==='/api/classification/morphology/status'?Promise.resolve(modelStatus):Promise.resolve(result))});
 it('runs the model automatically for a matching HURSAT IR replay frame',async()=>{
  render(<PatternClassificationCard sampleId={sample.sample_id} source="NOAA HURSAT-B1 v06" channel="IRWIN"/>);
  await waitFor(()=>expect(apiMock).toHaveBeenCalledWith(`/api/classification/hursat/${sample.sample_id}`));
  expect(await screen.findByText('EYE-SIGNAL PROXY')).toBeTruthy();
  expect(screen.getByText(/Full morphology requires independently annotated scenes/i)).toBeTruthy();
  expect(screen.getByText(/Seven-class morphology model · AWAITING_INDEPENDENT_LABELS/i)).toBeTruthy();
 });
 it('offers archive inference in NRT while explicitly withholding current INSAT classification',async()=>{
  render(<PatternClassificationCard source="INSAT-3DS TIR1" channel="IMG_TIR1"/>);
  expect(await screen.findByText(/outside the validated classifier input domain/i)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Run IR pattern model'}));
  expect(await screen.findByText('EYE-SIGNAL PROXY')).toBeTruthy();
 });
 it('does not classify non-IR channels as HURSAT IR',async()=>{
  render(<PatternClassificationCard sampleId={sample.sample_id} source="NOAA HURSAT-B1 v06" channel="IRWVP"/>);
  await screen.findByRole('button',{name:'Run IR pattern model'});
  expect(apiMock).not.toHaveBeenCalledWith(`/api/classification/hursat/${sample.sample_id}`);
 });
});
