import type { NodeProps } from '@xyflow/react';
import { AlertTriangle, ChevronsDownUp, ChevronsUpDown } from 'lucide-react';
import type { ArchNodeProps } from './nodeShared';

export interface LayerTheme {
  key: string;
  stripe: string;
  bg: string;
  border: string;
  labelText: string;
  dot: string;
  pill: string;
  btnHover: string;
}

export function getLayerTheme(layerOrLabel?: string | null): LayerTheme {
  const key = (layerOrLabel || '').toLowerCase();
  if (key.includes('present') || key.includes('front') || key.includes('ui')) {
    return {
      key: 'presentation',
      stripe: 'border-l-sky-400',
      bg: 'bg-sky-950/15',
      border: 'border-sky-500/20',
      labelText: 'text-sky-300',
      dot: 'bg-sky-400',
      pill: 'border-sky-500/30 bg-sky-500/10 text-sky-200',
      btnHover: 'hover:border-sky-400/50 hover:bg-sky-500/15 hover:text-sky-100',
    };
  }
  if (key.includes('api') || key.includes('gateway') || key.includes('edge')) {
    return {
      key: 'api',
      stripe: 'border-l-emerald-400',
      bg: 'bg-emerald-950/15',
      border: 'border-emerald-500/20',
      labelText: 'text-emerald-300',
      dot: 'bg-emerald-400',
      pill: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200',
      btnHover: 'hover:border-emerald-400/50 hover:bg-emerald-500/15 hover:text-emerald-100',
    };
  }
  if (key.includes('data') || key.includes('storage') || key.includes('db')) {
    return {
      key: 'data',
      stripe: 'border-l-amber-400',
      bg: 'bg-amber-950/15',
      border: 'border-amber-500/20',
      labelText: 'text-amber-300',
      dot: 'bg-amber-400',
      pill: 'border-amber-500/30 bg-amber-500/10 text-amber-200',
      btnHover: 'hover:border-amber-400/50 hover:bg-amber-500/15 hover:text-amber-100',
    };
  }
  if (key.includes('extern') || key.includes('integrat') || key.includes('third')) {
    return {
      key: 'external',
      stripe: 'border-l-rose-400',
      bg: 'bg-rose-950/15',
      border: 'border-rose-500/20',
      labelText: 'text-rose-300',
      dot: 'bg-rose-400',
      pill: 'border-rose-500/30 bg-rose-500/10 text-rose-200',
      btnHover: 'hover:border-rose-400/50 hover:bg-rose-500/15 hover:text-rose-100',
    };
  }
  return {
    key: 'business',
    stripe: 'border-l-indigo-400',
    bg: 'bg-indigo-950/15',
    border: 'border-indigo-500/20',
    labelText: 'text-indigo-300',
    dot: 'bg-indigo-400',
    pill: 'border-indigo-500/30 bg-indigo-500/10 text-indigo-200',
    btnHover: 'hover:border-indigo-400/50 hover:bg-indigo-500/15 hover:text-indigo-100',
  };
}

export function LayerBandNode({ data }: NodeProps) {
  const p = data as unknown as ArchNodeProps;
  const node = p.graphNode;
  const theme = getLayerTheme(node.layer || node.label || node.id);

  const groupCount =
    typeof node.metadata.group_count === 'number'
      ? node.metadata.group_count
      : p.layerExpandedState?.total ?? p.childCount ?? 0;
  const nodeCount =
    typeof node.metadata.node_count === 'number' ? node.metadata.node_count : null;
  const driftCount =
    typeof node.metadata.drift_count === 'number' ? node.metadata.drift_count : 0;

  const expandedCount = p.layerExpandedState?.expanded ?? 0;
  const totalGroups = p.layerExpandedState?.total ?? groupCount;
  const allExpanded = totalGroups > 0 && expandedCount >= totalGroups;
  const isStackedHeader = Boolean((node.metadata as Record<string, unknown>)._stacked_header) || Boolean((p as unknown as { stackedHeader?: boolean }).stackedHeader);

  if (isStackedHeader) {
    return (
      <div
        className={`pointer-events-none h-full w-full rounded-2xl border border-l-4 ${theme.border} ${theme.stripe} ${theme.bg} backdrop-blur-[2px]`}
      >
        <div className="pointer-events-auto flex h-[56px] flex-col justify-center gap-1 border-b border-borderSubtle/50 px-3.5">
          <div className="flex min-w-0 items-center gap-2">
            <span className={`h-2 w-2 shrink-0 rounded-full ${theme.dot}`} />
            <span
              className={`whitespace-nowrap text-[10.5px] font-bold uppercase tracking-[0.11em] ${theme.labelText}`}
            >
              {node.label}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <span
                className={`inline-flex shrink-0 items-center rounded-full border px-2 py-0.5 font-mono text-[9.5px] font-medium ${theme.pill}`}
              >
                {groupCount} {groupCount === 1 ? 'group' : 'groups'}
                {nodeCount !== null ? ` · ${nodeCount} nodes` : ''}
              </span>
              {driftCount > 0 && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    p.onOpenDrift?.();
                  }}
                  className="nodrag nopan inline-flex shrink-0 items-center gap-1 rounded-full border border-amber-500/45 bg-amber-500/15 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-200 hover:bg-amber-500/25"
                  title={`${driftCount} drift issue(s) in this layer`}
                >
                  <AlertTriangle className="h-2.5 w-2.5" />
                  {driftCount}
                </button>
              )}
            </div>
            {totalGroups > 0 && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  p.onSetLayerExpanded?.(node.id, !allExpanded);
                }}
                className={`nodrag nopan inline-flex shrink-0 items-center gap-1 rounded-md border border-borderSubtle bg-surface/90 px-1.5 py-0.5 text-[9.5px] font-medium text-slate-300 transition ${theme.btnHover}`}
                title={allExpanded ? 'Collapse all groups in layer' : 'Expand all groups in layer'}
              >
                {allExpanded ? (
                  <>
                    <ChevronsDownUp className="h-2.5 w-2.5" />
                    Collapse
                  </>
                ) : (
                  <>
                    <ChevronsUpDown className="h-2.5 w-2.5" />
                    Expand All
                  </>
                )}
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      className={`pointer-events-none h-full w-full rounded-2xl border border-l-4 ${theme.border} ${theme.stripe} ${theme.bg} backdrop-blur-[2px]`}
    >
      <div className="pointer-events-auto flex h-[40px] items-center justify-between gap-3 border-b border-borderSubtle/50 px-4">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className={`h-2 w-2 shrink-0 rounded-full ${theme.dot}`} />
          <span
            className={`truncate text-[11px] font-bold uppercase tracking-[0.12em] ${theme.labelText}`}
          >
            {node.label}
          </span>
          <span
            className={`inline-flex shrink-0 items-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-medium ${theme.pill}`}
          >
            {groupCount} {groupCount === 1 ? 'group' : 'groups'}
            {nodeCount !== null ? ` · ${nodeCount} nodes` : ''}
          </span>
          {driftCount > 0 && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                p.onOpenDrift?.();
              }}
              className="nodrag nopan inline-flex shrink-0 items-center gap-1 rounded-full border border-amber-500/45 bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-200 hover:bg-amber-500/25"
              title={`${driftCount} drift issue(s) in this layer`}
            >
              <AlertTriangle className="h-2.5 w-2.5" />
              {driftCount} drift
            </button>
          )}
        </div>

        {totalGroups > 0 && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              p.onSetLayerExpanded?.(node.id, !allExpanded);
            }}
            className={`nodrag nopan inline-flex shrink-0 items-center gap-1.5 rounded-md border border-borderSubtle bg-surface/90 px-2 py-1 text-[10px] font-medium text-slate-300 transition ${theme.btnHover}`}
            title={allExpanded ? 'Collapse all groups in layer' : 'Expand all groups in layer'}
          >
            {allExpanded ? (
              <>
                <ChevronsDownUp className="h-3 w-3" />
                Collapse All
              </>
            ) : (
              <>
                <ChevronsUpDown className="h-3 w-3" />
                Expand All
              </>
            )}
          </button>
        )}
      </div>
    </div>
  );
}
