import { Handle, Position, type NodeProps } from '@xyflow/react';
import { ChevronDown, ChevronRight, Boxes, FileCode2, FolderGit2 } from 'lucide-react';
import { AuthBadgePill, DriftNodeBadge, highlightRingClass, type ArchNodeProps } from './nodeShared';

export function ServiceNode({ data, selected }: NodeProps) {
  const p = data as unknown as ArchNodeProps;
  const node = p.graphNode;
  const frameworks = Array.isArray(node.metadata.frameworks)
    ? (node.metadata.frameworks as string[])
    : [];
  const isContainer = Boolean(p.isContainer);
  const isCollapsed = Boolean(p.isCollapsed);
  const childCount = p.childCount ?? 0;

  const isRepo = node.node_type === 'repo';
  const isModule = node.node_type === 'module';
  const Icon = isRepo ? FolderGit2 : isModule ? FileCode2 : Boxes;

  return (
    <div
      style={{ opacity: p.dimmed ? 0.18 : 1 }}
      className={`h-full w-full rounded-xl border transition-all duration-200 ${
        isContainer
          ? 'border-sky-500/35 bg-surface/80 backdrop-blur-sm'
          : isModule
            ? 'border-slate-700/80 bg-panel/95'
            : 'border-indigo-500/40 bg-panel/95'
      } ${highlightRingClass(p.highlighted, selected)}`}
    >
      <Handle type="target" position={Position.Top} className="!bg-sky-400/70 !h-2 !w-2" />
      <Handle type="target" position={Position.Left} id="left" className="!bg-sky-400/70 !h-2 !w-2" />

      <div className={`flex items-start justify-between gap-2 px-3 ${isContainer ? 'py-2.5 border-b border-borderSubtle/80' : 'py-2.5'}`}>
        <div className="flex min-w-0 items-center gap-2">
          <div className="rounded-md bg-sky-500/15 p-1.5 text-sky-300">
            <Icon className="h-3.5 w-3.5" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-xs font-semibold text-slate-100" title={node.label}>
              {node.label}
            </div>
            <div className="flex items-center gap-1.5 text-[10px] text-slate-400">
              <span className="uppercase tracking-wide">{node.node_type.replace('_', ' ')}</span>
              {node.layer && <span>• {node.layer}</span>}
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1">
          {p.driftOverlay && (
            <DriftNodeBadge drifts={p.nodeDrifts ?? []} onClick={p.onOpenDrift} />
          )}
          {(isContainer || (isCollapsed && childCount > 0)) && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                p.onToggleCollapse?.(node.id);
              }}
              className="nodrag nopan inline-flex items-center gap-0.5 rounded border border-borderSubtle bg-surface px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-slate-800"
              title={isCollapsed ? 'Expand container' : 'Collapse container'}
            >
              {isCollapsed ? <ChevronRight className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
              {childCount > 0 && <span>{childCount}</span>}
            </button>
          )}
        </div>
      </div>

      {!isContainer && (
        <div className="px-3 pb-2.5">
          {node.summary && (
            <p className="line-clamp-1 text-[10px] text-slate-400">{node.summary}</p>
          )}
          <div className="mt-1.5 flex flex-wrap items-center gap-1">
            {frameworks.slice(0, 3).map((fw) => (
              <span
                key={fw}
                className="rounded border border-indigo-500/30 bg-indigo-500/15 px-1.5 py-0.5 text-[10px] text-indigo-200"
              >
                {fw}
              </span>
            ))}
            {p.authLens && node.auth_badge !== 'unknown' && (
              <AuthBadgePill badge={node.auth_badge} />
            )}
          </div>
        </div>
      )}

      <Handle type="source" position={Position.Bottom} className="!bg-sky-400/70 !h-2 !w-2" />
      <Handle type="source" position={Position.Right} id="right" className="!bg-sky-400/70 !h-2 !w-2" />
    </div>
  );
}
