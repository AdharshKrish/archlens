import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Database, KeyRound, Link2 } from 'lucide-react';
import type { TableColumnMeta } from '../../../types/graph';
import { DriftNodeBadge, highlightRingClass, type ArchNodeProps } from './nodeShared';

export function DbTableNode({ data, selected }: NodeProps) {
  const p = data as unknown as ArchNodeProps;
  const node = p.graphNode;
  const columns = Array.isArray(node.metadata.columns)
    ? (node.metadata.columns as TableColumnMeta[])
    : [];

  return (
    <div
      style={{ opacity: p.dimmed ? 0.18 : 1 }}
      className={`h-full w-full overflow-hidden rounded-lg border border-violet-500/40 bg-panel shadow-sm transition-all duration-200 ${highlightRingClass(p.highlighted, selected)}`}
    >
      <Handle type="target" position={Position.Top} className="!bg-violet-400/80 !h-2 !w-2" />
      <Handle type="target" position={Position.Left} id="left" className="!bg-violet-400/80 !h-2 !w-2" />

      <div className="flex items-center justify-between border-b border-violet-500/30 bg-violet-500/15 px-3 py-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <Database className="h-3.5 w-3.5 shrink-0 text-violet-300" />
          <span className="truncate font-mono text-xs font-semibold text-violet-100">{node.label}</span>
        </div>
        {p.driftOverlay && <DriftNodeBadge drifts={p.nodeDrifts ?? []} onClick={p.onOpenDrift} />}
      </div>

      <div className="divide-y divide-borderSubtle/60 px-2.5 py-1">
        {columns.length === 0 ? (
          <div className="py-2 text-[10px] text-slate-400">No columns extracted</div>
        ) : (
          columns.map((col) => (
            <div key={col.name} className="flex items-center justify-between gap-2 py-1 font-mono text-[10px]">
              <div className="flex min-w-0 items-center gap-1 text-slate-200">
                {col.is_pk && <KeyRound className="h-2.5 w-2.5 shrink-0 text-amber-300" />}
                {col.fk_target && !col.is_pk && <Link2 className="h-2.5 w-2.5 shrink-0 text-sky-300" />}
                <span className="truncate">{col.name}</span>
              </div>
              <span className="shrink-0 text-slate-400">{col.type}</span>
            </div>
          ))
        )}
      </div>

      <Handle type="source" position={Position.Bottom} className="!bg-violet-400/80 !h-2 !w-2" />
      <Handle type="source" position={Position.Right} id="right" className="!bg-violet-400/80 !h-2 !w-2" />
    </div>
  );
}
