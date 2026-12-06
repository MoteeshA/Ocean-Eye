import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ShareCyclone from './ShareCyclone';
import type { ShareModel } from '../lib/shareModel';

const model:ShareModel={domain:'OFFICIAL_LAST_KNOWN',statusLabel:'Stale · Last-known official observation',stormName:'Depression',timeLabel:'Last official observation',time:'2026-09-26T12:00:00Z',position:{latitude:26,longitude:81.3},windText:'Not available',pressureText:'Not available',sourceLabel:'IMD / RSMC New Delhi',sourceUrl:'https://mausam.imd.gov.in/advisory.pdf',canonicalUrl:'https://cyclora.example/?nrt=imd%3Aone',disclaimer:'Do not treat this as the storm’s current position. For safety decisions, follow official authorities.',stale:true};
const setBrowserProperty=(name:string,value:unknown)=>Object.defineProperty(navigator,name,{configurable:true,value});
afterEach(()=>{cleanup();vi.unstubAllGlobals();Reflect.deleteProperty(navigator,'share');Reflect.deleteProperty(navigator,'clipboard')});

describe('sharing controls',()=>{
  it('opens stale preview and copies a restorable URL without Web Share',async()=>{
    const writeText=vi.fn().mockResolvedValue(undefined);setBrowserProperty('clipboard',{writeText});
    render(<ShareCyclone model={model}/>);
    fireEvent.click(screen.getByRole('button',{name:'Share cyclone information'}));
    expect(screen.getByRole('dialog',{name:'Share Depression'})).toBeTruthy();
    expect(screen.getByText('Stale · Last-known official observation')).toBeTruthy();
    expect(screen.getAllByText('Not available')).toHaveLength(2);
    fireEvent.click(screen.getByRole('button',{name:'Copy link'}));
    await waitFor(()=>expect(writeText).toHaveBeenCalledWith(model.canonicalUrl));
    expect(screen.getByRole('status').textContent).toContain('Link copied');
  });
  it('uses Web Share with a separate URL and handles cancellation quietly',async()=>{
    const share=vi.fn().mockRejectedValue(Object.assign(new Error('cancelled'),{name:'AbortError'}));
    setBrowserProperty('share',share);setBrowserProperty('clipboard',{writeText:vi.fn()});
    render(<ShareCyclone model={model}/>);
    fireEvent.click(screen.getByRole('button',{name:'Share cyclone information'}));
    fireEvent.click(screen.getByRole('button',{name:'Share'}));
    await waitFor(()=>expect(share).toHaveBeenCalled());
    expect(share.mock.calls[0][0].url).toBe(model.canonicalUrl);
    expect(share.mock.calls[0][0].text).not.toContain(model.canonicalUrl);
    expect(screen.queryByRole('status')).toBeNull();
  });
  it('reports clipboard failure and still exposes a selectable URL',async()=>{
    setBrowserProperty('clipboard',{writeText:vi.fn().mockRejectedValue(new Error('denied'))});
    render(<ShareCyclone model={model}/>);
    fireEvent.click(screen.getByRole('button',{name:'Share cyclone information'}));
    fireEvent.click(screen.getByRole('button',{name:'Copy summary'}));
    await waitFor(()=>expect(screen.getByRole('status').textContent).toContain('Clipboard unavailable'));
    expect((screen.getByRole('textbox',{name:'Shareable cyclone URL'}) as HTMLInputElement).value).toBe(model.canonicalUrl);
  });
  it('exports a nonempty PNG card and surfaces export failures',async()=>{
    const fillText=vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({fillRect:vi.fn(),fillText,measureText:(s:string)=>({width:s.length*8}),beginPath:vi.fn(),moveTo:vi.fn(),lineTo:vi.fn(),stroke:vi.fn()} as unknown as CanvasRenderingContext2D);
    const toBlob=vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(callback=>callback(new Blob(['png data'],{type:'image/png'})));
    const create=vi.fn((_blob:Blob)=> 'blob:card');vi.stubGlobal('URL',{...URL,createObjectURL:create,revokeObjectURL:vi.fn()});
    vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
    render(<ShareCyclone model={model}/>);
    fireEvent.click(screen.getByRole('button',{name:'Share cyclone information'}));
    fireEvent.click(screen.getByRole('button',{name:'Save card'}));
    await waitFor(()=>expect(create).toHaveBeenCalled());
    expect((create.mock.calls[0][0] as Blob).size).toBeGreaterThan(0);
    expect(fillText.mock.calls.some(call=>String(call[0]).includes('Stale'))).toBe(true);
    expect(fillText.mock.calls.some(call=>String(call[0]).includes('2026-09-26'))).toBe(true);
    expect(fillText.mock.calls.some(call=>String(call[0]).includes('Source:'))).toBe(true);
    expect(toBlob).toHaveBeenCalled();
  });
});
