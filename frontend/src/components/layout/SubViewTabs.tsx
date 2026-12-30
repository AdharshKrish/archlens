import { Layers, GitBranch, Webhook, Database, Sparkles, Footprints, BookOpen } from 'lucide-react';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';
import type { SubView } from '../../types/graph';

const TECH_TABS: { id: SubView; label: string; Icon: typeof Layers }[] = [
  { id: 'system', label: 'System & Layers', Icon: Layers },
  { id: 'data_flow', label: 'Data Flow', Icon: GitBranch },
  { id: 'api_map', label: 'API & Events', Icon: Webhook },
  { id: 'erd', label: 'Database ERD', Icon: Database },
];

const ENDUSER_TABS: { id: SubView; label: string; Icon: typeof Sparkles }[] = [
  { id: 'features', label: 'Feature Map', Icon: Sparkles },
  { id: 'journeys', label: 'User Journeys', Icon: Footprints },
  { id: 'guide', label: 'How-To Guide', Icon: BookOpen },
];

export function SubViewTabs() {
  const { viewMode, subView, setSubView, rawNodes, rawEdges, driftIssues, setDriftPanelOpen } =
    useWorkspaceStore();

  const tabs = viewMode === 'technical' ? TECH_TABS : ENDUSER_TABS;

  return (
    <nav className="flex h-10 shrink-0 items-center justify-between border-b border-borderSubtle bg-surface/70 px-3">
      <div className="flex items-center gap-1 overflow-x-auto">
        {tabs.map(({ id, label, Icon }) => {
          const active = subView === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => void setSubView(id)}
              className={`inline-flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-medium transition ${
                active
                  ? viewMode === 'technical'
                    ? 'border-sky-400 text-sky-200'
                    : 'border-teal-400 text-teal-200'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          );
        })}
      </div>

      <div className="hidden items-center gap-3 text-[11px] text-slate-400 sm:flex">
        <span>{rawNodes.length} nodes</span>
        <span>{rawEdges.length} edges</span>
        {viewMode === 'technical' && driftIssues.length > 0 && (
          <button
            type="button"
            onClick={() => setDriftPanelOpen(true)}
            className="text-amber-300 underline decoration-amber-500/40 underline-offset-2 hover:text-amber-200"
          >
            {driftIssues.length} drift issue(s)
          </button>
        )}
      </div>
    </nav>
  );
}
