import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Cloud, RadioTower } from 'lucide-react';
import { AuthBadgePill, highlightRingClass, type ArchNodeProps } from './nodeShared';

export function ExternalNode({ data, selected }: NodeProps) {
  const p = data as unknown as ArchNodeProps;
  const node = p.graphNode;
  const isTopic = node.node_type === 'event_topic';
  const Icon = isTopic ? RadioTower : Cloud;

  return (
    <div
      style={{ opacity: p.dimmed ? 0.18 : 1 }}
      className={`flex h-full w-full flex-col justify-center rounded-xl border border-dashed px-3 py-2 transition-all duration-200 ${
        isTopic
          ? 'border-fuchsia-400/60 bg-fuchsia-950/30'
          : 'border-orange-400/60 bg-orange-950/25'
      } ${highlightRingClass(p.highlighted, selected)}`}
    >
      <Handle type="target" position={Position.Top} className="!bg-orange-400/80 !h-2 !w-2" />
      <Handle type="target" position={Position.Left} id="left" className="!bg-orange-400/80 !h-2 !w-2" />

      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <Icon className={`h-3.5 w-3.5 shrink-0 ${isTopic ? 'text-fuchsia-300' : 'text-orange-300'}`} />
          <div className="min-w-0">
            <div className="truncate font-mono text-[11px] font-semibold text-slate-100">{node.label}</div>
            <div className="text-[10px] uppercase tracking-wide text-slate-400">
              {isTopic ? 'event topic' : 'external'}
            </div>
          </div>
        </div>
        {p.authLens && !isTopic && <AuthBadgePill badge={node.auth_badge} />}
      </div>

      <Handle type="source" position={Position.Bottom} className="!bg-orange-400/80 !h-2 !w-2" />
      <Handle type="source" position={Position.Right} id="right" className="!bg-orange-400/80 !h-2 !w-2" />
    </div>
  );
}
