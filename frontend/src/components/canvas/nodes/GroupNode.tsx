import type { NodeProps } from '@xyflow/react';
import { AlertTriangle, Minus, Plus, ScanSearch } from 'lucide-react';
import { getLayerTheme } from './LayerBandNode';
import {
  AuthBadgePill,
  DriftNodeBadge,
  FourWayHandles,
  highlightRingClass,
  type ArchNodeProps,
} from './nodeShared';

export function GroupNode({ data, selected }: NodeProps) {
  const p = data as unknown as ArchNodeProps;
  const node = p.graphNode;
  const isExpanded = Boolean(p.isContainer) && !p.isCollapsed;
  const theme = getLayerTheme(node.layer || (node.metadata.layer as string | undefined) || '');

  const childCount =
    typeof node.metadata.child_count === 'number'
      ? node.metadata.child_count
      : p.childCount ?? 0;
  const repoTag =
    typeof node.metadata.repo_name === 'string' && node.metadata.repo_name
      ? node.metadata.repo_name
      : typeof node.metadata.repo === 'string' && node.metadata.repo
        ? node.metadata.repo
        : null;
  const previewItems = Array.isArray(node.metadata.preview_items)
    ? (node.metadata.preview_items as string[]).slice(0, 3)
    : [];
  const metaDriftCount =
    typeof node.metadata.drift_count === 'number' ? node.metadata.drift_count : 0;
  const hasNodeDrifts = (p.nodeDrifts?.length ?? 0) > 0;
  const impactCount = p.impactCount ?? 0;

  const impactBadgeCls =
    p.highlighted === 'origin'
      ? 'border-amber-400/70 bg-amber-500/20 text-amber-200'
      : p.highlighted === 'upstream'
        ? 'border-rose-400/70 bg-rose-500/20 text-rose-200'
        : 'border-sky-400/70 bg-sky-500/20 text-sky-200';

  if (isExpanded) {
    return (
      <div
        style={{ opacity: p.dimmed ? 0.2 : 1 }}
        className={`h-full w-full rounded-xl border ${theme.border} bg-surface/65 shadow-inner transition-all duration-200 ${highlightRingClass(p.highlighted, selected)}`}
      >
        <FourWayHandles colorClass="!bg-slate-400/70" />

        <div className="flex h-[46px] items-center justify-between gap-2 rounded-t-xl border-b border-borderSubtle/80 bg-panel/90 px-3">
          <div className="flex min-w-0 items-center gap-2">
            <span className={`h-2 w-2 shrink-0 rounded-full ${theme.dot}`} />
            <span className="truncate text-xs font-semibold text-slate-100" title={node.label}>
              {node.label}
            </span>
            <span className="shrink-0 rounded-full border border-borderSubtle bg-canvas/80 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
              {childCount}
            </span>
            {repoTag && (
              <span className="hidden truncate rounded bg-canvas/70 px-1.5 py-0.5 font-mono text-[9px] text-slate-400 sm:inline">
                {repoTag}
              </span>
            )}
            {impactCount > 0 && (
              <span
                className={`shrink-0 rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${impactBadgeCls}`}
              >
                {impactCount} impacted
              </span>
            )}
            {p.driftOverlay && hasNodeDrifts && (
              <DriftNodeBadge drifts={p.nodeDrifts ?? []} onClick={p.onOpenDrift} />
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                p.onDrillIntoGroup?.(node.id);
              }}
              className="nodrag nopan inline-flex items-center gap-1 rounded border border-borderSubtle bg-surface px-1.5 py-0.5 text-[10px] text-slate-300 transition hover:border-sky-500/50 hover:bg-sky-500/15 hover:text-sky-200"
              title="Drill into this group"
            >
              <ScanSearch className="h-3 w-3" />
              Drill In
            </button>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                p.onToggleGroupExpanded?.(node.id);
              }}
              className="nodrag nopan inline-flex items-center justify-center rounded border border-borderSubtle bg-surface p-1 text-slate-300 transition hover:border-slate-500 hover:bg-slate-800 hover:text-white"
              title="Collapse group"
            >
              <Minus className="h-3 w-3" />
            </button>
          </div>
        </div>
      </div>
    );
  }

  // Collapsed Group Card (264 x 124)
  return (
    <div
      style={{ opacity: p.dimmed ? 0.18 : 1 }}
      className={`flex h-full w-full flex-col justify-between rounded-xl border border-borderSubtle bg-panel p-3 shadow-md transition-all duration-200 hover:border-slate-500/80 ${highlightRingClass(p.highlighted, selected)}`}
    >
      <FourWayHandles colorClass="!bg-sky-400/75" />

      <div>
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5">
            <span className={`h-2 w-2 shrink-0 rounded-full ${theme.dot}`} />
            {repoTag ? (
              <span className="truncate font-mono text-[9px] uppercase tracking-wider text-slate-400">
                {repoTag}
              </span>
            ) : (
              <span className={`truncate text-[9px] font-semibold uppercase tracking-wider ${theme.labelText}`}>
                {node.layer || 'group'}
              </span>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1">
            {impactCount > 0 && (
              <span
                className={`rounded-full border px-1.5 py-0.5 text-[9px] font-semibold ${impactBadgeCls}`}
              >
                {impactCount} impacted
              </span>
            )}
            {p.authLens && node.auth_badge !== 'unknown' && (
              <AuthBadgePill badge={node.auth_badge} />
            )}
            {(p.driftOverlay || metaDriftCount > 0) &&
              (hasNodeDrifts ? (
                <DriftNodeBadge drifts={p.nodeDrifts ?? []} onClick={p.onOpenDrift} />
              ) : metaDriftCount > 0 ? (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    p.onOpenDrift?.();
                  }}
                  className="nodrag nopan inline-flex items-center gap-0.5 rounded border border-amber-500/50 bg-amber-500/15 px-1 py-0.5 text-[9px] font-semibold text-amber-200 hover:bg-amber-500/25"
                  title={`${metaDriftCount} drift issue(s)`}
                >
                  <AlertTriangle className="h-2.5 w-2.5" />
                  {metaDriftCount}
                </button>
              ) : null)}
            <span className="rounded-full border border-borderSubtle bg-canvas px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-200">
              {childCount}
            </span>
          </div>
        </div>

        <div className="mt-1.5 truncate text-[13px] font-semibold text-slate-100" title={node.label}>
          {node.label}
        </div>

        {previewItems.length > 0 ? (
          <div className="mt-1.5 flex items-center gap-1 overflow-hidden">
            {previewItems.map((item) => (
              <span
                key={item}
                className="max-w-[78px] truncate rounded border border-borderSubtle/80 bg-canvas/80 px-1.5 py-0.5 font-mono text-[9px] text-slate-400"
                title={item}
              >
                {item}
              </span>
            ))}
          </div>
        ) : (
          node.summary && (
            <p className="mt-1 truncate text-[10px] text-slate-400">{node.summary}</p>
          )
        )}
      </div>

      <div className="mt-2 flex items-center justify-end gap-1.5">
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            p.onDrillIntoGroup?.(node.id);
          }}
          className="nodrag nopan inline-flex items-center gap-1 rounded-md border border-borderSubtle bg-surface px-2 py-0.5 text-[10px] font-medium text-slate-300 transition hover:border-sky-500/50 hover:bg-sky-500/15 hover:text-sky-200"
          title="Drill into group"
        >
          <ScanSearch className="h-2.5 w-2.5" />
          Drill In
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            p.onToggleGroupExpanded?.(node.id);
          }}
          className="nodrag nopan inline-flex items-center gap-1 rounded-md border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 text-[10px] font-semibold text-sky-200 transition hover:bg-sky-500/25"
          title="Expand group inline"
        >
          <Plus className="h-2.5 w-2.5" />
          Expand
        </button>
      </div>
    </div>
  );
}
