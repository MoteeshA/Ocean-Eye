import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import CommandPalette from './CommandPalette';

afterEach(cleanup);

describe('CommandPalette', () => {
  it('hides context-specific actions until a selected eligible system exists', () => {
    const { rerender } = render(<CommandPalette open onClose={vi.fn()} onAction={vi.fn()} />);
    expect(screen.queryByRole('option', { name: /Explain selected cyclone/i })).not.toBeInTheDocument();
    rerender(<CommandPalette open onClose={vi.fn()} onAction={vi.fn()} contextualCommands={['explain', 'share']} />);
    expect(screen.getByRole('option', { name: /Explain selected cyclone/i })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /Find similar historical observations/i })).not.toBeInTheDocument();
  });

  it('runs the filtered command with Enter and closes on Escape', () => {
    const onAction = vi.fn(), onClose = vi.fn();
    render(<CommandPalette open onClose={onClose} onAction={onAction} contextualCommands={['explain']} />);
    const input = screen.getByRole('combobox', { name: 'Search commands' });
    fireEvent.change(input, { target: { value: 'explain' } });
    fireEvent.keyDown(window, { key: 'Enter' });
    expect(onAction).toHaveBeenCalledWith('explain');
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalled();
  });
});
