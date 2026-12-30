import { useEffect, useMemo, useState } from 'react';
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
} from '@xyflow/react';
import { Activity, Code2, Loader2, MessageSquare, Radio, Users, X } from 'lucide-react';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';
import type { DriftIssue, GraphEdgeData, GraphNodeData } from '../../types/graph';
import { calculateElkLayout } from '../../utils/elkLayout';
import { DbTableNode } from './nodes/DbTableNode';
import { EndpointNode } from './nodes/EndpointNode';
import { ExternalNode } from './nodes/ExternalNode';
import { FeatureNode } from './nodes/FeatureNode';
import { JourneyStepNode } from './nodes/JourneyStepNode';
import { ServiceNode } from './nodes/ServiceNode';

const nodeTypes = {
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
    default:
      return '#475569';
  }
}

function GraphCanvasInner() {
  const { fitView } = useReactFlow();
  const {
    rawNodes,
    rawEdges,
    subView,
    graphLoading,
    collapsedIds,
    toggleCollapse,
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

  const [layoutNodes, setLayoutNodes] = useState<Node<Record<string, unknown>>[]>([]);
  const [layoutEdges, setLayoutEdges] = useState<Edge[]>([]);
  const [layouting, setLayouting] = useState(false);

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

  useEffect(() => {
    let active = true;
    setLayouting(true);
    void calculateElkLayout(rawNodes, rawEdges, subView, collapsedIds)
      .then((res) => {
        if (!active) return;
        setLayoutNodes(res.nodes);
        setLayoutEdges(res.edges);
        setLayouting(false);
        if (pendingFocusNodeIds.length === 0) {
          window.requestAnimationFrame(() => {
            void fitView({ duration: 300, padding: 0.18 });
          });
        }
      })
      .catch(() => {
        if (active) setLayouting(false);
      });
    return () => {
      active = false;
    };
  }, [rawNodes, rawEdges, subView, collapsedIds, fitView]);

  useEffect(() => {
    if (pendingFocusNodeIds.length === 0 || layoutNodes.length === 0) return;
    const valid = pendingFocusNodeIds
      .filter((id) => layoutNodes.some((n) => n.id === id))
      .map((id) => ({ id }));
    if (valid.length > 0) {
      window.setTimeout(() => {
        void fitView({ nodes: valid, duration: 600, padding: 0.45 });
      }, 120);
    }
    clearPendingFocus();
  }, [pendingFocusNodeIds, layoutNodes, fitView, clearPendingFocus]);

  const enrichedNodes = useMemo(() => {
    const upstreamSet = new Set(impactResult?.upstream_ids ?? []);
    const downstreamSet = new Set(impactResult?.downstream_ids ?? []);
    const traceSet = new Set(tracedPath?.visited_node_ids ?? []);

    return layoutNodes.map((n) => {
      const graphNode = n.data.graphNode as GraphNodeData;
      let highlighted: 'origin' | 'upstream' | 'downstream' | 'trace' | null = null;
      let dimmed = false;

      if (impactResult) {
        if (n.id === impactResult.origin_node_id) {
          highlighted = 'origin';
        } else if (upstreamSet.has(n.id)) {
          highlighted = 'upstream';
        } else if (downstreamSet.has(n.id)) {
          highlighted = 'downstream';
        } else {
          dimmed = true;
        }
      } else if (tracedPath) {
        if (traceSet.has(n.id)) {
          highlighted = 'trace';
        } else {
          dimmed = true;
        }
      }

      return {
        ...n,
        selected: n.id === selectedNodeId,
        data: {
          ...n.data,
          dimmed,
          highlighted,
          authLens,
          driftOverlay,
          nodeDrifts: driftByNodeId.get(graphNode.id) ?? [],
          onToggleCollapse: toggleCollapse,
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
    tracedPath,
    selectedNodeId,
    authLens,
    driftOverlay,
    driftByNodeId,
    toggleCollapse,
    runImpact,
    runTrace,
    focusNodesOnCanvas,
    setDriftPanelOpen,
  ]);

  const enrichedEdges = useMemo(() => {
    const impactEdgeSet = new Set(impactResult?.highlighted_edge_ids ?? []);
    const traceEdgeSet = new Set(tracedPath?.highlighted_edge_ids ?? []);

    return layoutEdges.map((edge) => {
      const raw = edge.data?.graphEdge as GraphEdgeData | undefined;
      const inImpact = impactResult ? impactEdgeSet.has(edge.id) : false;
      const inTrace = tracedPath ? traceEdgeSet.has(edge.id) : false;
      const isHighlighted = inImpact || inTrace;
      const isDimmed = Boolean((impactResult && !inImpact) || (tracedPath && !inTrace));
      const isEgress = raw?.metadata.egress === true || raw?.edge_type === 'cross_repo_call';
      const stroke = raw ? edgeStrokeColor(raw, authLens, inTrace) : '#475569';

      return {
        ...edge,
        animated: isHighlighted,
        className: inTrace ? 'archlens-edge-animated' : undefined,
        style: {
          stroke: inImpact ? '#fbbf24' : stroke,
          strokeWidth: isHighlighted ? 2.6 : 1.5,
          strokeDasharray: authLens && isEgress ? '6 4' : undefined,
          opacity: isDimmed ? 0.14 : 0.92,
        },
        labelStyle: { fill: '#cbd5e1', fontSize: 10, fontWeight: 500 },
        labelBgStyle: { fill: '#0b1120', fillOpacity: 0.85 },
        labelBgPadding: [4, 2] as [number, number],
        labelBgBorderRadius: 4,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: inImpact ? '#fbbf24' : stroke,
          width: 14,
          height: 14,
        },
      };
    });
  }, [layoutEdges, impactResult, tracedPath, authLens]);

  const selectedNode = rawNodes.find((n) => n.id === selectedNodeId) ?? null;

  return (
    <div className="relative h-full w-full bg-canvas">
      {(graphLoading || layouting) && (
        <div className="pointer-events-none absolute right-4 top-3 z-20 inline-flex items-center gap-1.5 rounded-full border border-borderSubtle bg-panel/90 px-3 py-1 text-[11px] text-slate-300 backdrop-blur">
          <Loader2 className="h-3 w-3 animate-spin text-sky-400" />
          Computing layout...
        </div>
      )}

      {/* Impact summary banner */}
      {impactResult && (
        <div className="absolute left-1/2 top-3 z-20 flex -translate-x-1/2 items-center gap-3 rounded-full border border-amber-400/50 bg-panel/95 px-4 py-1.5 text-xs text-amber-100 shadow-xl backdrop-blur">
          <Activity className="h-3.5 w-3.5 text-amber-300" />
          <span>
            <strong>{impactResult.upstream_ids.length}</strong> upstream,{' '}
            <strong>{impactResult.downstream_ids.length}</strong> downstream,{' '}
            <strong>{impactResult.affected_feature_ids.length}</strong> end-user feature(s) affected
          </span>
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
        <div className="absolute left-4 bottom-4 z-20 flex max-w-md flex-wrap items-center gap-1.5 rounded-xl border border-borderSubtle bg-panel/95 px-3 py-2 shadow-xl backdrop-blur">
          <div className="mr-1 min-w-0 max-w-[180px]">
            <div className="truncate text-xs font-semibold text-slate-100">{selectedNode.label}</div>
            <div className="text-[10px] text-slate-400">{selectedNode.node_type}</div>
          </div>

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
          onNodeClick={(_e, node) => selectNode(node.id)}
          onPaneClick={() => selectNode(null)}
          minZoom={0.15}
          maxZoom={2.2}
          fitView
        >
          <Background color="#1a2744" gap={22} size={1} />
          <Controls showInteractive={false} />
          <MiniMap
            pannable
            zoomable
            nodeColor={(n) => {
              const t = (n.data?.graphNode as GraphNodeData | undefined)?.node_type;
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
  );
}

export function GraphCanvas() {
  return (
    <ReactFlowProvider>
      <GraphCanvasInner />
    </ReactFlowProvider>
  );
}
