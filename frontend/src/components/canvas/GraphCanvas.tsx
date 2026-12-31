import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Background,
  ControlButton,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
} from '@xyflow/react';
import {
  Activity,
  ArrowLeft,
  ChevronRight,
  Code2,
  Expand,
  Loader2,
  Maximize2,
  MessageSquare,
  Minus,
  Plus,
  Radio,
  ScanSearch,
  Users,
  X,
} from 'lucide-react';
import { isSwimlaneSubView, useWorkspaceStore } from '../../store/useWorkspaceStore';
import type { DriftIssue, GraphEdgeData, GraphNodeData } from '../../types/graph';
import { calculateElkLayout } from '../../utils/elkLayout';
import { layoutSwimlaneGraph } from '../../utils/swimlaneLayout';
import { DbTableNode } from './nodes/DbTableNode';
import { EndpointNode } from './nodes/EndpointNode';
import { ExternalNode } from './nodes/ExternalNode';
import { FeatureNode } from './nodes/FeatureNode';
import { GroupNode } from './nodes/GroupNode';
import { JourneyStepNode } from './nodes/JourneyStepNode';
import { LayerBandNode } from './nodes/LayerBandNode';
import { ServiceNode } from './nodes/ServiceNode';

const nodeTypes = {
  layer: LayerBandNode,
  group: GroupNode,
  serviceNode: ServiceNode,
  endpointNode: EndpointNode,
  dbTableNode: DbTableNode,
  featureNode: FeatureNode,
  journeyStepNode: JourneyStepNode,
  externalNode: ExternalNode,
};

function edgeStrokeColor(edge: GraphEdgeData, authLens: boolean, isHighlighted: boolean): string {
  if (isHighlighted) return '#34d399';
  if (authLens && (edge.metadata.egress === true || edge.edge_type === 'cross_repo_call')) {
    return '#fb923c';
  }
  switch (edge.edge_type) {
    case 'db_read':
      return '#60a5fa';
    case 'db_write':
      return '#a78bfa';
    case 'foreign_key':
      return '#c084fc';
    case 'event_publish':
    case 'event_consume':
      return '#e879f9';
    case 'cross_repo_call':
      return '#f59e0b';
    case 'journey_next':
      return '#22d3ee';
    case 'bundled': {
      const primary = typeof edge.metadata.primary_type === 'string' ? edge.metadata.primary_type : '';
      if (primary === 'db_read') return '#60a5fa';
      if (primary === 'db_write') return '#a78bfa';
      if (primary === 'foreign_key') return '#c084fc';
      if (primary === 'event_publish' || primary === 'event_consume') return '#e879f9';
      if (primary === 'cross_repo_call') return '#f59e0b';
      return '#64748b';
    }
    default:
      return '#475569';
  }
}

function computeLayoutBounds(nodes: Node<Record<string, unknown>>[]): {
  minX: number;
  minY: number;
  width: number;
  height: number;
} | null {
  if (nodes.length === 0) return null;
  const byId = new Map<string, Node<Record<string, unknown>>>();
  for (const n of nodes) byId.set(n.id, n);

  const absPosCache = new Map<string, { x: number; y: number }>();
  const getAbsPos = (n: Node<Record<string, unknown>>): { x: number; y: number } => {
    const cached = absPosCache.get(n.id);
    if (cached) return cached;
    let x = n.position.x;
    let y = n.position.y;
    if (n.parentId) {
      const parent = byId.get(n.parentId);
      if (parent) {
        const pp = getAbsPos(parent);
        x += pp.x;
        y += pp.y;
      }
    }
    const pos = { x, y };
    absPosCache.set(n.id, pos);
    return pos;
  };

  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const n of nodes) {
    const p = getAbsPos(n);
    const w =
      typeof n.width === 'number'
        ? n.width
        : typeof n.style?.width === 'number'
          ? n.style.width
          : n.measured?.width ?? 232;
    const h =
      typeof n.height === 'number'
        ? n.height
        : typeof n.style?.height === 'number'
          ? n.style.height
          : n.measured?.height ?? 76;
    minX = Math.min(minX, p.x);
    minY = Math.min(minY, p.y);
    maxX = Math.max(maxX, p.x + w);
    maxY = Math.max(maxY, p.y + h);
  }
  if (!Number.isFinite(minX)) return null;
  return {
    minX,
    minY,
    width: Math.max(1, maxX - minX),
    height: Math.max(1, maxY - minY),
  };
}

function GraphCanvasInner() {
  const { fitView, setViewport } = useReactFlow();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const {
    activeWorkspaceId,
    viewMode,
    rawNodes,
    rawEdges,
    subView,
    detailLevel,
    expandedGroupIds,
    drillGroupId,
    leafToGroup,
    groupToLayer,
    resetViewNonce,
    graphLoading,
    collapsedIds,
    toggleCollapse,
    toggleGroupExpanded,
    setLayerExpanded,
    drillIntoGroup,
    expandGroups,
    authLens,
    driftOverlay,
    driftIssues,
    impactResult,
    clearImpact,
    tracedPath,
    clearTrace,
    runImpact,
    runTrace,
    selectedNodeId,
    selectNode,
    pendingFocusNodeIds,
    clearPendingFocus,
    focusNodesOnCanvas,
    setFocusedChatNodeId,
    setChatOpen,
    openCodePeek,
    setDriftPanelOpen,
  } = useWorkspaceStore();

  const [layoutState, setLayoutState] = useState<{
    nodes: Node<Record<string, unknown>>[];
    edges: Edge[];
    sourceRawNodes: GraphNodeData[] | null;
  }>({ nodes: [], edges: [], sourceRawNodes: null });
  const layoutNodes = layoutState.nodes;
  const layoutEdges = layoutState.edges;
  const [layouting, setLayouting] = useState(false);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [hoveredEdgeId, setHoveredEdgeId] = useState<string | null>(null);
  const lastFitKeyRef = useRef<string>('');

  const isSwimlaneMode = useMemo(
    () => rawNodes.some((n) => n.node_type === 'layer' || n.node_type === 'group'),
    [rawNodes]
  );

  const driftByNodeId = useMemo(() => {
    const map = new Map<string, DriftIssue[]>();
    for (const issue of driftIssues) {
      if (!issue.node_id) continue;
      const list = map.get(issue.node_id) || [];
      list.push(issue);
      map.set(issue.node_id, list);
    }
    return map;
  }, [driftIssues]);

  // Compute fit key that changes on workspace/view/subView/detail/drill/reset (not on expand/collapse pan).
  const currentFitKey = `${activeWorkspaceId ?? ''}|${viewMode}|${subView}|${detailLevel}|${drillGroupId ?? ''}|${resetViewNonce}`;

  useEffect(() => {
    let active = true;

    if (isSwimlaneMode) {
      const res = layoutSwimlaneGraph(rawNodes, rawEdges, subView);
      setLayoutState({ nodes: res.nodes, edges: res.edges, sourceRawNodes: rawNodes });
      setLayouting(false);
      return () => {
        active = false;
      };
    }

    setLayouting(true);
    void calculateElkLayout(rawNodes, rawEdges, subView, collapsedIds)
      .then((res) => {
        if (!active) return;
        setLayoutState({ nodes: res.nodes, edges: res.edges, sourceRawNodes: rawNodes });
        setLayouting(false);
      })
      .catch(() => {
        if (active) setLayouting(false);
      });
    return () => {
      active = false;
    };
  }, [rawNodes, rawEdges, subView, collapsedIds, isSwimlaneMode]);

  const fitLayoutToWidth = useCallback(
    (duration = 240) => {
      const el = containerRef.current;
      const bounds = computeLayoutBounds(layoutNodes);
      if (!el || !bounds) return;
      const cw = el.clientWidth;
      const ch = el.clientHeight;
      if (cw <= 0 || ch <= 0) return;

      const padX = 28;
      const padTop = 20;
      const availW = Math.max(100, cw - padX * 2);
      const zoom = Math.min(1.05, Math.max(0.25, availW / bounds.width));
      const x = (cw - bounds.width * zoom) / 2 - bounds.minX * zoom;
      const scaledH = bounds.height * zoom;
      const y =
        scaledH > ch - padTop * 2
          ? padTop - bounds.minY * zoom
          : (ch - scaledH) / 2 - bounds.minY * zoom;

      void setViewport({ x, y, zoom }, { duration });
    },
    [layoutNodes, setViewport]
  );

  useEffect(() => {
    if (pendingFocusNodeIds.length > 0) return;
    if (graphLoading || layouting || layoutState.sourceRawNodes !== rawNodes || layoutNodes.length === 0) {
      return;
    }
    if (lastFitKeyRef.current === currentFitKey) return;
    lastFitKeyRef.current = currentFitKey;
    const timer = window.setTimeout(() => {
      fitLayoutToWidth(240);
    }, 60);
    return () => window.clearTimeout(timer);
  }, [
    currentFitKey,
    graphLoading,
    layouting,
    layoutState.sourceRawNodes,
    rawNodes,
    layoutNodes.length,
    pendingFocusNodeIds.length,
    fitLayoutToWidth,
  ]);

  useEffect(() => {
    if (pendingFocusNodeIds.length === 0) return;
    if (graphLoading || layouting || layoutState.sourceRawNodes !== rawNodes) return;
    const valid = pendingFocusNodeIds
      .filter((id) => layoutNodes.some((n) => n.id === id))
      .map((id) => ({ id }));
    if (valid.length > 0) {
      window.setTimeout(() => {
        void fitView({
          nodes: valid,
          duration: 450,
          padding: 0.55,
          minZoom: 0.65,
          maxZoom: 1.05,
        });
      }, 120);
    }
    clearPendingFocus();
  }, [
    pendingFocusNodeIds,
    layoutNodes,
    layoutState.sourceRawNodes,
    rawNodes,
    graphLoading,
    layouting,
    fitView,
    clearPendingFocus,
  ]);

  // Map impacted leaf nodes to their owning groups for Overview highlighting & "Expand Impacted Groups".
  const impactByGroup = useMemo(() => {
    const counts = new Map<string, number>();
    const roles = new Map<string, 'origin' | 'upstream' | 'downstream'>();
    const collapsedImpactedGroups = new Set<string>();
    if (!impactResult) {
      return { counts, roles, collapsedImpactedGroups };
    }

    const rank = { downstream: 1, upstream: 2, origin: 3 };
    const record = (leafId: string, role: 'origin' | 'upstream' | 'downstream') => {
      const gid = leafToGroup[leafId];
      if (!gid) return;
      counts.set(gid, (counts.get(gid) ?? 0) + 1);
      const prev = roles.get(gid);
      if (!prev || rank[role] > rank[prev]) {
        roles.set(gid, role);
      }
      if (!expandedGroupIds.includes(gid) && drillGroupId !== gid) {
        collapsedImpactedGroups.add(gid);
      }
    };

    record(impactResult.origin_node_id, 'origin');
    for (const id of impactResult.upstream_ids) record(id, 'upstream');
    for (const id of impactResult.downstream_ids) record(id, 'downstream');

    return { counts, roles, collapsedImpactedGroups };
  }, [impactResult, leafToGroup, expandedGroupIds, drillGroupId]);

  const enrichedNodes = useMemo(() => {
    const upstreamSet = new Set(impactResult?.upstream_ids ?? []);
    const downstreamSet = new Set(impactResult?.downstream_ids ?? []);
    const traceSet = new Set(tracedPath?.visited_node_ids ?? []);

    return layoutNodes.map((n) => {
      const graphNode = n.data.graphNode as GraphNodeData;
      const isLayer = graphNode.node_type === 'layer';
      const isGroup = graphNode.node_type === 'group';

      let highlighted: 'origin' | 'upstream' | 'downstream' | 'trace' | null = null;
      let dimmed = false;
      let impactCount = 0;

      if (!isLayer) {
        if (impactResult) {
          if (n.id === impactResult.origin_node_id) {
            highlighted = 'origin';
          } else if (upstreamSet.has(n.id)) {
            highlighted = 'upstream';
          } else if (downstreamSet.has(n.id)) {
            highlighted = 'downstream';
          } else if (isGroup && impactByGroup.roles.has(n.id)) {
            highlighted = impactByGroup.roles.get(n.id) ?? null;
            impactCount = impactByGroup.counts.get(n.id) ?? 0;
          } else if (isGroup && n.data.isContainer) {
            // Keep expanded group container subtly visible when a child leaf is impacted.
            dimmed = false;
          } else {
            dimmed = true;
          }
        } else if (tracedPath) {
          if (traceSet.has(n.id)) {
            highlighted = 'trace';
          } else if (isGroup && n.data.isContainer) {
            dimmed = false;
          } else {
            dimmed = true;
          }
        }
      }

      return {
        ...n,
        selected: !isLayer && n.id === selectedNodeId,
        data: {
          ...n.data,
          dimmed,
          highlighted,
          impactCount,
          authLens,
          driftOverlay,
          nodeDrifts: driftByNodeId.get(graphNode.id) ?? [],
          onToggleCollapse: toggleCollapse,
          onToggleGroupExpanded: (id: string) => void toggleGroupExpanded(id),
          onDrillIntoGroup: (id: string) => void drillIntoGroup(id),
          onSetLayerExpanded: (layerId: string, expand: boolean) =>
            void setLayerExpanded(layerId, expand),
          onRunImpact: (id: string) => void runImpact(id),
          onRunTrace: (id: string) => void runTrace(id),
          onBridgeToTech: (techIds: string[]) => {
            if (techIds.length > 0) {
              void focusNodesOnCanvas(techIds, 'technical', 'system');
            }
          },
          onOpenDrift: () => setDriftPanelOpen(true),
        },
      };
    });
  }, [
    layoutNodes,
    impactResult,
    impactByGroup,
    tracedPath,
    selectedNodeId,
    authLens,
    driftOverlay,
    driftByNodeId,
    toggleCollapse,
    toggleGroupExpanded,
    drillIntoGroup,
    setLayerExpanded,
    runImpact,
    runTrace,
    focusNodesOnCanvas,
    setDriftPanelOpen,
  ]);

  const enrichedEdges = useMemo(() => {
    const impactEdgeSet = new Set(impactResult?.highlighted_edge_ids ?? []);
    const traceEdgeSet = new Set(tracedPath?.highlighted_edge_ids ?? []);

    const selectedNode = rawNodes.find((n) => n.id === selectedNodeId);
    const activeFocusNodeId =
      hoveredNodeId ??
      (selectedNode && selectedNode.node_type !== 'layer' ? selectedNodeId : null);
    const hasHoverFocus = Boolean(!impactResult && !tracedPath && (hoveredEdgeId || activeFocusNodeId));

    return layoutEdges.map((edge) => {
      const raw = edge.data?.graphEdge as GraphEdgeData | undefined;
      const isBundled = raw?.edge_type === 'bundled';
      const bundledCount =
        isBundled && typeof raw?.metadata.count === 'number' ? raw.metadata.count : 1;

      const bundledImpacted =
        Boolean(impactResult) &&
        isBundled &&
        impactByGroup.roles.has(edge.source) &&
        impactByGroup.roles.has(edge.target);

      const inImpact = impactResult ? impactEdgeSet.has(edge.id) || bundledImpacted : false;
      const inTrace = tracedPath ? traceEdgeSet.has(edge.id) : false;
      const isHighlighted = inImpact || inTrace;

      const isConnectedToFocus =
        hasHoverFocus &&
        (hoveredEdgeId === edge.id ||
          (activeFocusNodeId !== null &&
            (edge.source === activeFocusNodeId || edge.target === activeFocusNodeId)));

      const isDimmed = Boolean(
        (impactResult && !inImpact) ||
          (tracedPath && !inTrace) ||
          (hasHoverFocus && !isConnectedToFocus)
      );

      const isEgress = raw?.metadata.egress === true || raw?.edge_type === 'cross_repo_call';
      const baseStroke = raw ? edgeStrokeColor(raw, authLens, inTrace) : '#475569';
      const stroke = inImpact
        ? '#fbbf24'
        : isConnectedToFocus
          ? isBundled
            ? '#38bdf8'
            : baseStroke === '#475569'
              ? '#38bdf8'
              : baseStroke
          : baseStroke;

      const restingWidth = isBundled ? Math.min(4, 1.5 + Math.log2(bundledCount + 1) * 0.7) : 1.5;
      const strokeWidth = isHighlighted
        ? Math.max(2.6, restingWidth + 0.8)
        : isConnectedToFocus
          ? Math.max(2.4, restingWidth + 0.8)
          : restingWidth;

      const opacity = isDimmed
        ? impactResult || tracedPath
          ? 0.12
          : 0.1
        : isHighlighted || isConnectedToFocus
          ? 1
          : isBundled
            ? 0.42
            : 0.85;

      const showLabel =
        !isDimmed && (!isBundled || isConnectedToFocus || isHighlighted || opacity >= 0.42);

      return {
        ...edge,
        animated: isHighlighted,
        className: inTrace ? 'archlens-edge-animated' : undefined,
        label: showLabel ? edge.label : undefined,
        style: {
          stroke,
          strokeWidth,
          strokeDasharray: authLens && isEgress ? '6 4' : undefined,
          opacity,
          transition: 'opacity 160ms ease, stroke 160ms ease, stroke-width 160ms ease',
        },
        labelStyle: {
          fill: isConnectedToFocus || isHighlighted ? '#f8fafc' : '#cbd5e1',
          fontSize: 10,
          fontWeight: isBundled ? 600 : 500,
        },
        labelBgStyle: {
          fill: '#0b1120',
          fillOpacity: isConnectedToFocus || isHighlighted ? 0.96 : 0.88,
          stroke: isConnectedToFocus || isHighlighted ? stroke : '#1e2c4a',
          strokeWidth: 0.75,
        },
        labelBgPadding: [5, 2] as [number, number],
        labelBgBorderRadius: 6,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: stroke,
          width: isBundled ? 12 : 14,
          height: isBundled ? 12 : 14,
        },
        zIndex: isHighlighted || isConnectedToFocus ? 20 : 0,
      };
    });
  }, [
    layoutEdges,
    rawNodes,
    selectedNodeId,
    hoveredNodeId,
    hoveredEdgeId,
    impactResult,
    impactByGroup,
    tracedPath,
    authLens,
  ]);

  const selectedNode = rawNodes.find((n) => n.id === selectedNodeId && n.node_type !== 'layer') ?? null;

  const drilledGroupNode = drillGroupId
    ? rawNodes.find((n) => n.id === drillGroupId) ?? null
    : null;
  const drilledLayerId = drillGroupId
    ? drilledGroupNode?.parent_id ?? groupToLayer[drillGroupId] ?? null
    : null;
  const drilledLayerLabel = drilledLayerId
    ? rawNodes.find((n) => n.id === drilledLayerId)?.label ??
      drilledLayerId.replace(/^layer:/, '').replace(/_/g, ' ')
    : drilledGroupNode?.layer ?? null;

  const canExpandImpacted =
    Boolean(impactResult) &&
    isSwimlaneSubView(viewMode, subView) &&
    detailLevel === 'overview' &&
    impactByGroup.collapsedImpactedGroups.size > 0;

  return (
    <div className="relative flex h-full w-full flex-col bg-canvas">
      {/* Drill-In Breadcrumb Bar (non-overlapping dedicated strip) */}
      {drillGroupId && (
        <div className="z-20 flex shrink-0 items-center justify-between gap-2 border-b border-sky-500/30 bg-panel/95 px-4 py-1.5 text-xs text-slate-200 backdrop-blur">
          <div className="flex min-w-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => void drillIntoGroup(null)}
              className="text-slate-400 transition hover:text-sky-200"
            >
              All Layers
            </button>
            {drilledLayerLabel && (
              <>
                <ChevronRight className="h-3 w-3 shrink-0 text-slate-500" />
                <span className="truncate capitalize text-slate-300">{drilledLayerLabel}</span>
              </>
            )}
            <ChevronRight className="h-3 w-3 shrink-0 text-slate-500" />
            <span className="max-w-[260px] truncate font-semibold text-sky-200">
              {drilledGroupNode?.label ?? drillGroupId}
            </span>
          </div>
          <button
            type="button"
            onClick={() => void drillIntoGroup(null)}
            className="inline-flex shrink-0 items-center gap-1 rounded-full border border-sky-500/40 bg-sky-500/15 px-2.5 py-0.5 text-[10px] font-medium text-sky-200 hover:bg-sky-500/25"
          >
            <ArrowLeft className="h-2.5 w-2.5" />
            Back to Overview
          </button>
        </div>
      )}

      <div ref={containerRef} className="relative min-h-0 flex-1 w-full">
      {(graphLoading || layouting) && (
        <div className="pointer-events-none absolute right-4 top-3 z-20 inline-flex items-center gap-1.5 rounded-full border border-borderSubtle bg-panel/90 px-3 py-1 text-[11px] text-slate-300 backdrop-blur">
          <Loader2 className="h-3 w-3 animate-spin text-sky-400" />
          Computing layout...
        </div>
      )}

      {/* Impact summary banner */}
      {impactResult && (
        <div className="absolute left-1/2 top-3 z-20 flex -translate-x-1/2 flex-wrap items-center justify-center gap-2.5 rounded-full border border-amber-400/50 bg-panel/95 px-4 py-1.5 text-xs text-amber-100 shadow-xl backdrop-blur">
          <Activity className="h-3.5 w-3.5 text-amber-300" />
          <span>
            <strong>{impactResult.upstream_ids.length}</strong> upstream,{' '}
            <strong>{impactResult.downstream_ids.length}</strong> downstream,{' '}
            <strong>{impactResult.affected_feature_ids.length}</strong> end-user feature(s) affected
          </span>
          {canExpandImpacted && (
            <button
              type="button"
              onClick={() => void expandGroups(Array.from(impactByGroup.collapsedImpactedGroups))}
              className="inline-flex items-center gap-1 rounded-full border border-amber-400/50 bg-amber-500/20 px-2 py-0.5 text-[10px] font-semibold text-amber-100 hover:bg-amber-500/30"
            >
              <Expand className="h-2.5 w-2.5" />
              Expand Impacted Groups ({impactByGroup.collapsedImpactedGroups.size})
            </button>
          )}
          {impactResult.affected_feature_ids.length > 0 && (
            <button
              type="button"
              onClick={() =>
                void focusNodesOnCanvas(impactResult.affected_feature_ids, 'end_user', 'features')
              }
              className="inline-flex items-center gap-1 rounded-full border border-teal-400/40 bg-teal-500/20 px-2 py-0.5 text-[10px] font-medium text-teal-200 hover:bg-teal-500/30"
            >
              <Users className="h-2.5 w-2.5" />
              View Features
            </button>
          )}
          <button
            type="button"
            onClick={clearImpact}
            className="rounded-full p-0.5 text-slate-300 hover:bg-slate-800 hover:text-white"
            title="Clear impact highlight"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Path trace banner */}
      {tracedPath && (
        <div className="absolute left-1/2 top-3 z-20 flex -translate-x-1/2 items-center gap-3 rounded-full border border-emerald-400/50 bg-panel/95 px-4 py-1.5 text-xs text-emerald-100 shadow-xl backdrop-blur">
          <Radio className="h-3.5 w-3.5 text-emerald-300" />
          <span>
            Traced <strong>{tracedPath.hops.length}</strong> hop level(s) across{' '}
            <strong>{tracedPath.visited_node_ids.length}</strong> node(s)
          </span>
          <button
            type="button"
            onClick={clearTrace}
            className="rounded-full p-0.5 text-slate-300 hover:bg-slate-800 hover:text-white"
            title="Clear trace highlight"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Selected node quick action bar */}
      {selectedNode && (
        <div className="absolute bottom-4 left-4 z-20 flex max-w-md flex-wrap items-center gap-1.5 rounded-xl border border-borderSubtle bg-panel/95 px-3 py-2 shadow-xl backdrop-blur">
          <div className="mr-1 min-w-0 max-w-[180px]">
            <div className="truncate text-xs font-semibold text-slate-100">{selectedNode.label}</div>
            <div className="text-[10px] text-slate-400">{selectedNode.node_type}</div>
          </div>

          {selectedNode.node_type === 'group' ? (
            <>
              <button
                type="button"
                onClick={() => void toggleGroupExpanded(selectedNode.id)}
                className="inline-flex items-center gap-1 rounded-md border border-sky-500/40 bg-sky-500/15 px-2 py-1 text-[11px] text-sky-200 hover:bg-sky-500/25"
              >
                {expandedGroupIds.includes(selectedNode.id) || detailLevel === 'grouped' ? (
                  <>
                    <Minus className="h-3 w-3" />
                    Collapse
                  </>
                ) : (
                  <>
                    <Plus className="h-3 w-3" />
                    Expand
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => void drillIntoGroup(selectedNode.id)}
                className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-surface px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
              >
                <ScanSearch className="h-3 w-3 text-sky-300" />
                Drill In
              </button>
            </>
          ) : (
            <>
              {selectedNode.repo_id && selectedNode.file_path && (
                <button
                  type="button"
                  onClick={() =>
                    openCodePeek({
                      repoId: selectedNode.repo_id!,
                      path: selectedNode.file_path!,
                      startLine: selectedNode.start_line ?? 1,
                      endLine: selectedNode.end_line ?? (selectedNode.start_line ?? 1) + 45,
                    })
                  }
                  className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-surface px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                >
                  <Code2 className="h-3 w-3 text-sky-300" />
                  Inspect Code
                </button>
              )}

              <button
                type="button"
                onClick={() => void runImpact(selectedNode.id)}
                className="inline-flex items-center gap-1 rounded-md border border-amber-500/40 bg-amber-500/10 px-2 py-1 text-[11px] text-amber-200 hover:bg-amber-500/20"
              >
                <Activity className="h-3 w-3" />
                Impact
              </button>

              {selectedNode.node_type === 'api_endpoint' && (
                <button
                  type="button"
                  onClick={() => void runTrace(selectedNode.id)}
                  className="inline-flex items-center gap-1 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2 py-1 text-[11px] text-emerald-200 hover:bg-emerald-500/20"
                >
                  <Radio className="h-3 w-3" />
                  Trace
                </button>
              )}
            </>
          )}

          <button
            type="button"
            onClick={() => {
              setFocusedChatNodeId(selectedNode.id);
              setChatOpen(true);
            }}
            className="inline-flex items-center gap-1 rounded-md border border-sky-500/40 bg-sky-500/15 px-2 py-1 text-[11px] text-sky-200 hover:bg-sky-500/25"
          >
            <MessageSquare className="h-3 w-3" />
            Ask
          </button>
        </div>
      )}

      {rawNodes.length === 0 && !graphLoading && !layouting ? (
        <div className="flex h-full items-center justify-center p-6 text-center">
          <div className="max-w-sm rounded-2xl border border-borderSubtle bg-panel/70 p-6">
            <h3 className="text-sm font-semibold text-slate-200">No graph entities yet</h3>
            <p className="mt-1.5 text-xs text-slate-400">
              Click <strong>New / Add Repo</strong> in the top bar to connect a local codebase or GitHub repository and run analysis.
            </p>
          </div>
        </div>
      ) : (
        <ReactFlow
          nodes={enrichedNodes}
          edges={enrichedEdges}
          nodeTypes={nodeTypes}
          onNodeClick={(_e, node) => {
            if (node.type === 'layer') return;
            selectNode(node.id);
          }}
          onNodeMouseEnter={(_e, node) => {
            if (node.type === 'layer') return;
            setHoveredNodeId(node.id);
          }}
          onNodeMouseLeave={() => setHoveredNodeId(null)}
          onEdgeMouseEnter={(_e, edge) => setHoveredEdgeId(edge.id)}
          onEdgeMouseLeave={() => setHoveredEdgeId(null)}
          onPaneClick={() => selectNode(null)}
          minZoom={0.15}
          maxZoom={2.2}
        >
          <Background color="#1a2744" gap={22} size={1} />
          <Controls showInteractive={false} showFitView={false}>
            <ControlButton
              onClick={() => fitLayoutToWidth(240)}
              title="Fit layout to width"
              aria-label="Fit layout to width"
            >
              <Maximize2 className="h-3.5 w-3.5" />
            </ControlButton>
          </Controls>
          <MiniMap
            pannable
            zoomable
            nodeColor={(n) => {
              const t = (n.data?.graphNode as GraphNodeData | undefined)?.node_type;
              if (t === 'layer') return 'rgba(30, 41, 59, 0.25)';
              if (t === 'group') return '#475569';
              if (t === 'db_table') return '#8b5cf6';
              if (t === 'api_endpoint') return '#0ea5e9';
              if (t === 'user_feature') return '#14b8a6';
              if (t === 'external_service') return '#f97316';
              if (t === 'event_topic') return '#d946ef';
              return '#334155';
            }}
          />
        </ReactFlow>
      )}
      </div>
    </div>
  );
}

export function GraphCanvas() {
  return (
    <ReactFlowProvider>
      <GraphCanvasInner />
    </ReactFlowProvider>
  );
}
