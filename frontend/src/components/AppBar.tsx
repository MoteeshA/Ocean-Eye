import { createContext, useContext, type ReactNode } from 'react';
import { Search } from 'lucide-react';
import './AppBar.css';

export type AppSection = 'live' | 'historical' | 'nrt' | 'lab' | 'status';

/** Navigation between Ocean-Eye workspaces, supplied once by App. */
export type AppNav = { go: (section: AppSection, stormId?: string) => void; search: () => void };

const noop: AppNav = { go: () => {}, search: () => {} };
export const AppNavContext = createContext<AppNav>(noop);

const SECTIONS: { id: AppSection; label: string }[] = [
  { id: 'live', label: 'Live' },
  { id: 'historical', label: 'Historical' },
  { id: 'nrt', label: 'Indian Ocean' },
  { id: 'lab', label: 'Satellite lab' },
  { id: 'status', label: 'Status' },
];

/**
 * The one top bar every workspace uses: wordmark, workspace tabs, the
 * screen's own tools (children) and search. Matches the live tracker.
 */
export default function AppBar({ active, children, search = true }: { active?: AppSection; children?: ReactNode; search?: boolean }) {
  const nav = useContext(AppNavContext);
  return (
    <header className="app-bar">
      <button className="app-bar-wordmark" onClick={() => nav.go('historical')} aria-label="Ocean-Eye home">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <circle cx="12" cy="12" r="3" />
          <path d="M12 9c0-3 2-5 6-6-1 3-2 5-6 6zM12 15c0 3-2 5-6 6 1-3 2-5 6-6z" />
        </svg>
        <span>Ocean-Eye</span>
      </button>
      <nav className="app-bar-tabs" aria-label="Workspaces">
        {SECTIONS.map(section => (
          <button
            key={section.id}
            aria-current={active === section.id ? 'page' : undefined}
            onClick={() => nav.go(section.id)}
          >
            {section.id === 'live' && <span className="app-bar-live-dot" aria-hidden="true" />}
            {section.label}
          </button>
        ))}
      </nav>
      {children && <div className="app-bar-tools">{children}</div>}
      {search && (
        <button className="app-bar-search" onClick={nav.search} aria-label="Search commands">
          <Search size={14} />
          <span>Search</span>
          <kbd>⌘K</kbd>
        </button>
      )}
    </header>
  );
}
