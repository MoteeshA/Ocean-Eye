import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useCatalogReplay } from './catalogReplay';

afterEach(()=>vi.useRealTimers());

describe('catalog observation replay',()=>{
  it('starts at the first real fix, plays, pauses, seeks, and completes',()=>{
    vi.useFakeTimers();
    const {result}=renderHook(()=>useCatalogReplay('SID-A',3));
    expect(result.current.index).toBe(0);
    expect(result.current.state).toBe('idle');
    act(()=>result.current.play());
    act(()=>vi.advanceTimersByTime(720));
    expect(result.current.index).toBe(1);
    act(()=>result.current.pause());
    act(()=>vi.advanceTimersByTime(2000));
    expect(result.current.index).toBe(1);
    act(()=>result.current.play());
    act(()=>vi.advanceTimersByTime(720));
    expect(result.current.index).toBe(2);
    expect(result.current.state).toBe('complete');
    act(()=>result.current.seek(0));
    expect(result.current.index).toBe(0);
    expect(result.current.state).toBe('paused');
    act(()=>result.current.step(1));
    expect(result.current.index).toBe(1);
    act(()=>result.current.restart());
    expect(result.current.index).toBe(0);
    expect(result.current.state).toBe('idle');
  });

  it('resets when the selected SID changes and cleans the old timer',()=>{
    vi.useFakeTimers();
    const {result,rerender,unmount}=renderHook(({id})=>useCatalogReplay(id,4),{initialProps:{id:'SID-A'}});
    act(()=>result.current.play());
    act(()=>vi.advanceTimersByTime(720));
    expect(result.current.index).toBe(1);
    rerender({id:'SID-B'});
    expect(result.current.index).toBe(0);
    expect(result.current.state).toBe('idle');
    expect(vi.getTimerCount()).toBe(0);
    unmount();
  });
  it('restores an indexed observation and changes speed without duplicating timers',()=>{
    vi.useFakeTimers();
    const {result,unmount}=renderHook(()=>useCatalogReplay('SID-C',10,4));
    expect(result.current.index).toBe(4);
    act(()=>result.current.setSpeed(2));
    act(()=>result.current.play());
    expect(vi.getTimerCount()).toBe(1);
    act(()=>vi.advanceTimersByTime(360));
    expect(result.current.index).toBe(5);
    act(()=>result.current.seek(7));
    expect(result.current.state).toBe('paused');
    expect(vi.getTimerCount()).toBe(0);
    unmount();
  });
});
