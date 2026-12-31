import { type NodeProps } from '@xyflow/react';
import { Footprints } from 'lucide-react';
import { FourWayHandles, highlightRingClass, type ArchNodeProps } from './nodeShared';

export function JourneyStepNode({ data, selected }: NodeProps) {
  const p = data as unknown as ArchNodeProps;
  const node = p.graphNode;
  const order = typeof node.metadata.order === 'number' ? node.metadata.order : null;

  return (
    <div
      style={{ opacity: p.dimmed ? 0.18 : 1 }}
      className={`h-full w-full rounded-xl border border-cyan-500/40 bg-panel p-3 transition-all duration-200 ${highlightRingClass(p.highlighted, selected)}`}
    >
      <FourWayHandles colorClass="!bg-cyan-400/80" />

      <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-cyan-300">
        <Footprints className="h-3 w-3" />
        {order ? `Step ${order}` : 'Journey Step'}
      </div>
      <div className="mt-1.5 truncate text-xs font-semibold text-slate-100">{node.label}</div>
      <p className="mt-1 line-clamp-2 text-[10px] text-slate-400">{node.summary}</p>

    </div>
  );
}
