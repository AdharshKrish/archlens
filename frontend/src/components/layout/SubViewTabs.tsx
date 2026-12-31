import {
  Layers,
  GitBranch,
  Webhook,
  Database,
  Sparkles,
  Footprints,
  BookOpen,
  RotateCcw,
} from 'lucide-react';
import { isSwimlaneSubView, useWorkspaceStore } from '../../store/useWorkspaceStore';
import type { DetailLevel, SubView } from '../../types/graph';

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

const DETAIL_OPTIONS: { id: DetailLevel; label: string; title: string }[] = [
  { id: 'overview', label: 'Overview', title: 'Swimlanes with collapsed module groups' },
  { id: 'grouped', label: 'Expanded', title: 'All groups expanded inside swimlanes' },
  { id: 'full', label: 'Flat', title: 'Unclustered flat ELK graph' },
];

export function SubViewTabs() {
  const {
    viewMode,
    subView,
    setSubView,
    detailLevel,
    setDetailLevel,
    requestResetView,
    rawNodes,
    rawEdges,
    graphStats,
    driftIssues,
    setDriftPanelOpen,
  } = useWorkspaceStore();

  const tabs = viewMode === 'technical' ? TECH_TABS : ENDUSER_TABS;
  const showDetailControls = isSwimlaneSubView(viewMode, subView);

  const statsLabel = graphStats
    ? `${graphStats.visible_groups} groups · ${graphStats.total_leaf_nodes} nodes · ${graphStats.visible_edges} links`
    : `${rawNodes.length} nodes · ${rawEdges.length} edges`;

  return (
    <nav className="flex h-10 shrink-0 items-center justify-between gap-2 border-b border-borderSubtle bg-surface/70 px-3">
      <div className="flex min-w-0 items-center gap-1 overflow-x-auto">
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

      <div className="flex shrink-0 items-center gap-2.5">
        {showDetailControls && (
          <div className="flex items-center gap-1.5">
            <div
              className="flex items-center rounded-md border border-borderSubtle bg-canvas p-0.5 text-[11px]"
              role="group"
              aria-label="Graph detail level"
            >
              {DETAIL_OPTIONS.map((opt) => {
                const active = detailLevel === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    title={opt.title}
                    onClick={() => void setDetailLevel(opt.id)}
                    className={`rounded px-2 py-0.5 font-medium transition ${
                      active
                        ? 'bg-sky-500/20 text-sky-200 shadow-sm'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            <button
              type="button"
              onClick={requestResetView}
              title="Reset viewport zoom & fit"
              className="inline-flex items-center gap-1 rounded-md border border-borderSubtle bg-canvas px-2 py-1 text-[11px] font-medium text-slate-300 transition hover:border-slate-500 hover:text-white"
            >
              <RotateCcw className="h-3 w-3" />
              <span className="hidden md:inline">Reset View</span>
            </button>
          </div>
        )}

        <div className="hidden items-center gap-3 text-[11px] text-slate-400 lg:flex">
          <span className="font-mono text-[10px]">{statsLabel}</span>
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
      </div>
    </nav>
  );
}
