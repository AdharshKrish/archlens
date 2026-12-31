import {
  Lock,
  Shield,
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
  Globe,
  KeyRound,
} from 'lucide-react';
import { Handle, Position } from '@xyflow/react';
import type { AuthBadge, DriftIssue, GraphNodeData } from '../../../types/graph';

export interface ArchNodeProps {
  graphNode: GraphNodeData;
  isContainer?: boolean;
  isCollapsed?: boolean;
  childCount?: number;
  dimmed?: boolean;
  highlighted?: 'origin' | 'upstream' | 'downstream' | 'trace' | null;
  impactCount?: number;
  authLens?: boolean;
  driftOverlay?: boolean;
  nodeDrifts?: DriftIssue[];
  layerExpandedState?: { expanded: number; total: number };
  onToggleCollapse?: (id: string) => void;
  onToggleGroupExpanded?: (id: string) => void;
  onDrillIntoGroup?: (id: string) => void;
  onSetLayerExpanded?: (layerId: string, expand: boolean) => void;
  onRunImpact?: (id: string) => void;
  onRunTrace?: (id: string) => void;
  onBridgeToTech?: (techIds: string[]) => void;
  onOpenDrift?: () => void;
}

export function FourWayHandles({ colorClass = '!bg-sky-400/70' }: { colorClass?: string }) {
  return (
    <>
      <Handle
        type="target"
        position={Position.Top}
        id="top"
        isConnectable={false}
        className={`${colorClass} !h-2 !w-2`}
      />
      <Handle
        type="source"
        position={Position.Bottom}
        id="bottom"
        isConnectable={false}
        className={`${colorClass} !h-2 !w-2`}
      />
      <Handle
        type="target"
        position={Position.Left}
        id="left"
        isConnectable={false}
        className={`${colorClass} !h-2 !w-2`}
      />
      <Handle
        type="source"
        position={Position.Right}
        id="right"
        isConnectable={false}
        className={`${colorClass} !h-2 !w-2`}
      />
      {/* Reverse-direction handles for back-edges so React Flow emits zero handle warnings */}
      <Handle
        type="source"
        position={Position.Top}
        id="top"
        isConnectable={false}
        className="!pointer-events-none !h-1 !w-1 !border-0 !bg-transparent !opacity-0"
      />
      <Handle
        type="target"
        position={Position.Bottom}
        id="bottom"
        isConnectable={false}
        className="!pointer-events-none !h-1 !w-1 !border-0 !bg-transparent !opacity-0"
      />
      <Handle
        type="source"
        position={Position.Left}
        id="left"
        isConnectable={false}
        className="!pointer-events-none !h-1 !w-1 !border-0 !bg-transparent !opacity-0"
      />
      <Handle
        type="target"
        position={Position.Right}
        id="right"
        isConnectable={false}
        className="!pointer-events-none !h-1 !w-1 !border-0 !bg-transparent !opacity-0"
      />
    </>
  );
}

export function AuthBadgePill({ badge }: { badge: AuthBadge }) {
  const styles: Record<AuthBadge, { cls: string; label: string; Icon: typeof Lock }> = {
    public: { cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40', label: 'public', Icon: Globe },
    jwt: { cls: 'bg-sky-500/15 text-sky-300 border-sky-500/40', label: 'jwt', Icon: ShieldCheck },
    oauth: { cls: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/40', label: 'oauth', Icon: Shield },
    api_key: { cls: 'bg-amber-500/15 text-amber-300 border-amber-500/40', label: 'api_key', Icon: KeyRound },
    role_admin: { cls: 'bg-rose-500/15 text-rose-300 border-rose-500/40', label: 'admin', Icon: ShieldAlert },
    service_internal: { cls: 'bg-purple-500/15 text-purple-300 border-purple-500/40', label: 'internal', Icon: Lock },
    unknown: { cls: 'bg-slate-500/15 text-slate-300 border-slate-500/30', label: 'unknown', Icon: Lock },
  };
  const cfg = styles[badge] ?? styles.unknown;
  const Icon = cfg.Icon;
  return (
    <span className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium ${cfg.cls}`}>
      <Icon className="h-2.5 w-2.5" />
      {cfg.label}
    </span>
  );
}

export function DriftNodeBadge({
  drifts,
  onClick,
}: {
  drifts: DriftIssue[];
  onClick?: () => void;
}) {
  if (!drifts.length) return null;
  const hasHigh = drifts.some((d) => d.severity === 'high');
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onClick?.();
      }}
      className={`nodrag nopan inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${
        hasHigh
          ? 'border-rose-500/60 bg-rose-500/20 text-rose-200 hover:bg-rose-500/30'
          : 'border-amber-500/60 bg-amber-500/20 text-amber-200 hover:bg-amber-500/30'
      }`}
      title={`${drifts.length} drift issue(s)`}
    >
      <AlertTriangle className="h-2.5 w-2.5" />
      {drifts.length}
    </button>
  );
}

export function highlightRingClass(highlighted: ArchNodeProps['highlighted'], selected: boolean): string {
  if (highlighted === 'origin') return 'ring-2 ring-amber-400 border-amber-400 shadow-lg shadow-amber-500/20';
  if (highlighted === 'upstream') return 'ring-2 ring-rose-400 border-rose-400/80';
  if (highlighted === 'downstream') return 'ring-2 ring-sky-400 border-sky-400/80';
  if (highlighted === 'trace') return 'ring-2 ring-emerald-400 border-emerald-400/80 shadow-lg shadow-emerald-500/20';
  if (selected) return 'ring-2 ring-sky-400 border-sky-400';
  return '';
}
