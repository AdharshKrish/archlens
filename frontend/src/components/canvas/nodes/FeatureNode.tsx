import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Code2, Sparkles, UserRound } from 'lucide-react';
import { highlightRingClass, type ArchNodeProps } from './nodeShared';

export function FeatureNode({ data, selected }: NodeProps) {
  const p = data as unknown as ArchNodeProps;
  const node = p.graphNode;
  const domain = String(node.metadata.domain || 'General');
  const persona = String(node.metadata.persona || 'End User');
  const linkedTech = Array.isArray(node.metadata.linked_tech_node_ids)
    ? (node.metadata.linked_tech_node_ids as string[])
    : [];

  return (
    <div
      style={{ opacity: p.dimmed ? 0.18 : 1 }}
      className={`flex h-full w-full flex-col justify-between rounded-xl border border-teal-500/40 bg-panel p-3 shadow-sm transition-all duration-200 ${highlightRingClass(p.highlighted, selected)}`}
    >
      <Handle type="target" position={Position.Top} className="!bg-teal-400/80 !h-2 !w-2" />
      <div>
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1 rounded border border-teal-500/35 bg-teal-500/15 px-1.5 py-0.5 text-[10px] font-medium text-teal-200">
            <Sparkles className="h-2.5 w-2.5" />
            {domain}
          </span>
          <span className="inline-flex items-center gap-1 text-[10px] text-slate-400">
            <UserRound className="h-2.5 w-2.5" />
            {persona}
          </span>
        </div>
        <div className="mt-2 truncate text-xs font-semibold text-slate-100">{node.label}</div>
        <p className="mt-1 line-clamp-2 text-[10px] leading-relaxed text-slate-400">
          {node.summary}
        </p>
      </div>

      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          p.onBridgeToTech?.(linkedTech);
        }}
        className="nodrag nopan mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-sky-500/40 bg-sky-500/10 px-2 py-1 text-[10px] font-medium text-sky-200 transition hover:bg-sky-500/20"
      >
        <Code2 className="h-3 w-3" />
        Show Technical Implementation ({linkedTech.length})
      </button>

      <Handle type="source" position={Position.Bottom} className="!bg-teal-400/80 !h-2 !w-2" />
    </div>
  );
}
