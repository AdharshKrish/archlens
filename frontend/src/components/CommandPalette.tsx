import { useEffect, useState } from 'react';
import { Command } from 'cmdk';
import { AlertTriangle, Database, FileCode2, Search, Sparkles, Webhook } from 'lucide-react';
import { api } from '../api/client';
import { useWorkspaceStore } from '../store/useWorkspaceStore';
import type { SearchHit } from '../types/graph';

export function CommandPalette() {
  const {
    commandPaletteOpen,
    setCommandPaletteOpen,
    activeWorkspaceId,
    focusAndRevealNode,
    setDriftPanelOpen,
  } = useWorkspaceStore();

  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<SearchHit[]>([]);

  useEffect(() => {
    if (!commandPaletteOpen || !activeWorkspaceId || !query.trim()) {
      setHits([]);
      return;
    }
    const timer = window.setTimeout(() => {
      void api
        .search(activeWorkspaceId, query.trim())
        .then(setHits)
        .catch(() => setHits([]));
    }, 150);
    return () => window.clearTimeout(timer);
  }, [commandPaletteOpen, activeWorkspaceId, query]);

  if (!commandPaletteOpen) return null;

  const iconForHit = (hit: SearchHit) => {
    if (hit.kind === 'drift') return <AlertTriangle className="h-3.5 w-3.5 text-amber-300" />;
    if (hit.kind === 'feature' || hit.node_type === 'user_feature') {
      return <Sparkles className="h-3.5 w-3.5 text-teal-300" />;
    }
    if (hit.node_type === 'db_table') return <Database className="h-3.5 w-3.5 text-violet-300" />;
    if (hit.node_type === 'api_endpoint') return <Webhook className="h-3.5 w-3.5 text-sky-300" />;
    return <FileCode2 className="h-3.5 w-3.5 text-slate-400" />;
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/65 pt-24 backdrop-blur-sm"
      onClick={() => setCommandPaletteOpen(false)}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-borderSubtle bg-panel shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <Command label="Global Search" shouldFilter={false}>
          <div className="flex items-center gap-2 border-b border-borderSubtle px-4 py-3">
            <Search className="h-4 w-4 text-slate-400" />
            <Command.Input
              autoFocus
              value={query}
              onValueChange={setQuery}
              placeholder="Search nodes, API endpoints, DB tables, features, drift..."
              className="w-full bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
            />
            <kbd className="rounded border border-slate-700 bg-canvas px-1.5 py-0.5 text-[10px] text-slate-400">
              ESC
            </kbd>
          </div>
          <Command.List className="max-h-80 overflow-y-auto p-2">
            {query.trim() && hits.length === 0 && (
              <Command.Empty className="px-3 py-6 text-center text-xs text-slate-400">
                No matches found.
              </Command.Empty>
            )}
            {!query.trim() && (
              <div className="px-3 py-6 text-center text-xs text-slate-400">
                Type to search across your analyzed workspace graph and indexed files.
              </div>
            )}
            {hits.map((hit, idx) => (
              <Command.Item
                key={`${hit.kind}-${hit.id}-${idx}`}
                value={`${hit.label}-${idx}`}
                onSelect={() => {
                  setCommandPaletteOpen(false);
                  if (hit.kind === 'drift') {
                    setDriftPanelOpen(true);
                  } else if (hit.kind === 'feature' || hit.node_type === 'user_feature') {
                    void focusAndRevealNode(hit.id, { view: 'end_user', subView: 'features' });
                  } else if (hit.node_type === 'db_table') {
                    void focusAndRevealNode(hit.id, { view: 'technical', subView: 'erd' });
                  } else {
                    void focusAndRevealNode(hit.id, { view: 'technical', subView: 'system' });
                  }
                }}
                className="flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-xs text-slate-200 aria-selected:bg-sky-500/20"
              >
                <div className="flex min-w-0 items-center gap-2.5">
                  {iconForHit(hit)}
                  <div className="min-w-0">
                    <div className="truncate font-semibold">{hit.label}</div>
                    <div className="truncate text-[10px] text-slate-400">{hit.subtitle}</div>
                  </div>
                </div>
                <span className="shrink-0 rounded bg-canvas px-1.5 py-0.5 text-[9px] uppercase text-slate-400">
                  {hit.node_type || hit.kind}
                </span>
              </Command.Item>
            ))}
          </Command.List>
        </Command>
      </div>
    </div>
  );
}
