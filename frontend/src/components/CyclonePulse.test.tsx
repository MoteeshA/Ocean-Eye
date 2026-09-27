import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import CyclonePulse from './CyclonePulse';
import { buildCyclonePulse } from '../lib/cyclonePulse';
import type { ValidatedCurrentStorm } from './EarthExplorer';

const fix: ValidatedCurrentStorm = {
  id: 'imd:fixture', name: 'Example Depression', classification: 'DEPRESSION', category: 'TROPICAL_DEPRESSION',
  latitude: 20, longitude: 82, observation_time: '2026-09-25T06:00:00Z', pressure_hpa: null, max_wind: null,
  basin: 'Bay of Bengal', source_status: 'VALIDATED', status: 'CURRENT',
};

describe('CyclonePulse', () => {
  it('shows validated systems and opens the existing selected-system flow', () => {
    const onSelect = vi.fn();
    const model = buildCyclonePulse({ status: 'AVAILABLE', systems: [fix], lastSuccessfulRetrieval: '2026-09-25T06:10:00Z', lastCheck: '2026-09-25T06:11:00Z' });
    render(<CyclonePulse model={model} onSelectSystem={onSelect}/>);
    expect(screen.getByText('1')).toBeInTheDocument();
    expect(screen.getByText(/Observed 25 Sept, 06:00 UTC/)).toBeInTheDocument();
    expect(screen.getByText(/Last successful retrieval/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Inspect Example Depression/ }));
    expect(onSelect).toHaveBeenCalledWith('imd:fixture');
  });

  it('distinguishes verified empty from unavailable and labels stale fixes', () => {
    const onSelect = vi.fn();
    const noActive = buildCyclonePulse({ status: 'AVAILABLE', systems: [] });
    const unavailable = buildCyclonePulse({ status: 'PROVIDER_UNAVAILABLE', systems: [] });
    const stale = buildCyclonePulse({ status: 'STALE', systems: [], lastKnownSystems: [{ ...fix, status: 'STALE' }] });
    const { rerender } = render(<CyclonePulse model={noActive} onSelectSystem={onSelect}/>);
    expect(screen.getByText('No validated active systems reported by the monitored official source.')).toBeInTheDocument();
    rerender(<CyclonePulse model={unavailable} onSelectSystem={onSelect}/>);
    expect(screen.getAllByText(/Official NRT source temporarily unavailable/)).toHaveLength(2);
    expect(screen.queryByText('0')).not.toBeInTheDocument();
    rerender(<CyclonePulse model={stale} onSelectSystem={onSelect}/>);
    expect(screen.getByText('STALE — Last-known official observation')).toBeInTheDocument();
  });
});
