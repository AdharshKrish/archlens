import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Activity, Radio } from 'lucide-react';
import { AuthBadgePill, DriftNodeBadge, highlightRingClass, type ArchNodeProps } from './nodeShared';

const METHOD_COLORS: Record<string, string> = {
  GET: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
  POST: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
  PUT: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  PATCH: 'bg-orange-500/20 text-orange-300 border-orange-500/40',
  DELETE: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
};

export function EndpointNode({ data, selected }: NodeProps) {
  const p = data as unknown as ArchNodeProps;
  const node = p.graphNode;
  const method = String(node.metadata.method || node.label.split(' ')[0] || 'GET').toUpperCase();
  const routePath = String(node.metadata.path || node.label.split(' ').slice(1).join(' ') || node.label);
  const methodCls = METHOD_COLORS[method] || 'bg-slate-500/20 text-slate-300 border-slate-500/40';

  return (
    <div
      style={{ opacity: p.dimmed ? 0.18 : 1 }}
      className={`h-full w-full rounded-lg border border-sky-500/35 bg-panel px-2.5 py-2 shadow-sm transition-all duration-200 ${highlightRingClass(p.highlighted, selected)}`}
    >
      <Handle type="target" position={Position.Top} className="!bg-emerald-400/70 !h-2 !w-2" />
      <Handle type="target" position={Position.Left} id="left" className="!bg-emerald-400/70 !h-2 !w-2" />

      <div className="flex items-center justify-between gap-1.5">
        <span className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-bold ${methodCls}`}>
          {method}
        </span>
        <div className="flex items-center gap-1">
          {p.authLens && <AuthBadgePill badge={node.auth_badge} />}
          {p.driftOverlay && <DriftNodeBadge drifts={p.nodeDrifts ?? []} onClick={p.onOpenDrift} />}
        </div>
      </div>

      <div className="mt-1.5 truncate font-mono text-[11px] font-medium text-slate-100" title={routePath}>
        {routePath}
      </div>

      <div className="mt-2 flex items-center gap-1.5">
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            p.onRunTrace?.(node.id);
          }}
          className="nodrag nopan inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-200 hover:bg-emerald-500/25"
        >
          <Radio className="h-2.5 w-2.5" />
          Trace Flow
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            p.onRunImpact?.(node.id);
          }}
          className="nodrag nopan inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-200 hover:bg-amber-500/25"
        >
          <Activity className="h-2.5 w-2.5" />
          Impact
        </button>
      </div>

      <Handle type="source" position={Position.Bottom} className="!bg-sky-400/70 !h-2 !w-2" />
      <Handle type="source" position={Position.Right} id="right" className="!bg-sky-400/70 !h-2 !w-2" />
    </div>
  );
}
