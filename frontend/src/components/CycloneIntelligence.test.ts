import { describe, expect, it } from 'vitest';
import { playbackStart, sortAnalyses, summarizePatternEvolution } from './CycloneIntelligence';

const frame=(filename:string,time:string|null,score?:number,classification='NO EYE-SIGNAL PROXY')=>({
  analysis_id:filename,filename,source:'test',observation_time:time,units:'K',status:'ANALYZED',valid_pixels:100,
  pattern_model:score===undefined?{status:'NOT RUN'}:{status:'RESEARCH PROXY ONLY',score,class:classification},
});

describe('Cyclone intelligence sequence helpers',()=>{
  it('orders dated frames chronologically and leaves undated visual files last',()=>{
    const rows=[frame('visual.png',null),frame('late.nc','2015-11-05T00:00:00Z'),frame('early.nc','2015-11-04T00:00:00Z')];
    expect(rows.sort(sortAnalyses).map(row=>row.filename)).toEqual(['early.nc','late.nc','visual.png']);
  });

  it('smooths only compatible proxy scores and reports persistent class state',()=>{
    const rows=[frame('a.nc','2015-11-04T00:00:00Z',.2),frame('b.nc','2015-11-05T00:00:00Z',.4),frame('display.png',null),frame('c.nc','2015-11-06T00:00:00Z',.8)];
    const summary=summarizePatternEvolution(rows,3);
    expect(summary?.smoothed).toBeCloseTo(.61,5);
    expect(summary?.transition).toBe('No class change');
    expect(summary?.persistence).toBe(3);
    expect(summary?.count).toBe(3);
  });

  it('reports a proxy class transition without claiming morphology',()=>{
    const rows=[frame('a.nc','2015-11-04T00:00:00Z',.2),frame('b.nc','2015-11-05T00:00:00Z',.8,'EYE-SIGNAL PROXY')];
    expect(summarizePatternEvolution(rows,1)?.transition).toBe('NO EYE-SIGNAL PROXY → EYE-SIGNAL PROXY');
  });

  it('restarts replay at frame one when play is pressed on the final frame',()=>{
    expect(playbackStart(4,5)).toBe(0);
    expect(playbackStart(2,5)).toBe(2);
  });
});
