import ELK, { type ElkNode, type ElkExtendedEdge } from 'elkjs/lib/elk.bundled.js';
import type { Edge, Node } from '@xyflow/react';
import type { GraphEdgeData, GraphNodeData, SubView, TableColumnMeta } from '../types/graph';

const elk = new ELK();

export interface LayoutResult {
  nodes: Node<Record<string, unknown>>[];
  edges: Edge[];
}

function estimateNodeSize(node: GraphNodeData, isCollapsed: boolean): { width: number; height: number } {
  if (node.node_type === 'db_table') {
    const cols = Array.isArray(node.metadata.columns)
      ? (node.metadata.columns as TableColumnMeta[])
      : [];
    return {
      width: 260,
      height: Math.max(88, 64 + cols.length * 24),
    };
  }
  if (node.node_type === 'service' || node.node_type === 'repo') {
    return isCollapsed ? { width: 240, height: 84 } : { width: 260, height: 110 };
  }
  if (node.node_type === 'api_endpoint') {
    return { width: 268, height: 92 };
  }
  if (node.node_type === 'user_feature') {
    return { width: 280, height: 138 };
  }
  if (node.node_type === 'journey_step') {
    return { width: 230, height: 112 };
  }
  if (node.node_type === 'external_service' || node.node_type === 'event_topic') {
    return { width: 210, height: 76 };
  }
  return { width: 220, height: 78 };
}

function mapReactFlowNodeType(nodeType: GraphNodeData['node_type']): string {
  switch (nodeType) {
    case 'service':
    case 'repo':
    case 'layer':
      return 'serviceNode';
    case 'api_endpoint':
      return 'endpointNode';
    case 'db_table':
      return 'dbTableNode';
    case 'user_feature':
      return 'featureNode';
    case 'journey_step':
      return 'journeyStepNode';
    case 'external_service':
    case 'event_topic':
      return 'externalNode';
    default:
      return 'serviceNode';
  }
}

export async function calculateElkLayout(
  rawNodes: GraphNodeData[],
  rawEdges: GraphEdgeData[],
  subView: SubView,
  collapsedIds: Set<string>
): Promise<LayoutResult> {
  if (rawNodes.length === 0) {
    return { nodes: [], edges: [] };
  }

  const nodeById = new Map(rawNodes.map((n) => [n.id, n]));
  const hiddenIds = new Set<string>();

  const isHiddenByAncestor = (node: GraphNodeData): boolean => {
    let currParent = node.parent_id;
    const guard = new Set<string>();
    while (currParent && !guard.has(currParent)) {
      guard.add(currParent);
      if (collapsedIds.has(currParent)) return true;
      currParent = nodeById.get(currParent)?.parent_id ?? null;
    }
    return false;
  };

  for (const n of rawNodes) {
    if (isHiddenByAncestor(n)) {
      hiddenIds.add(n.id);
    }
  }

  const visibleNodes = rawNodes.filter((n) => !hiddenIds.has(n.id));
  const visibleIds = new Set(visibleNodes.map((n) => n.id));
  const useHierarchy = subView === 'system';

  const visibleEdges = rawEdges.filter((e) => {
    if (!visibleIds.has(e.source_id) || !visibleIds.has(e.target_id)) return false;
    if (useHierarchy && e.edge_type === 'contains') return false;
    return true;
  });

  // Bounded-grid fallback for disconnected ERD tables so ERD never sprawls horizontally.
  if (subView === 'erd') {
    const degreeIds = new Set<string>();
    for (const e of visibleEdges) {
      if (e.source_id === e.target_id) continue;
      degreeIds.add(e.source_id);
      degreeIds.add(e.target_id);
    }
    const connectedNodes = visibleNodes.filter((n) => degreeIds.has(n.id));
    const isolatedNodes = visibleNodes.filter((n) => !degreeIds.has(n.id));

    const flowNodes: Node<Record<string, unknown>>[] = [];
    let nextY = 0;

    if (connectedNodes.length > 0) {
      const connectedIdSet = new Set(connectedNodes.map((n) => n.id));
      const connectedEdges = visibleEdges.filter(
        (e) => connectedIdSet.has(e.source_id) && connectedIdSet.has(e.target_id)
      );
      const erdGraph: ElkNode = {
        id: 'root',
        layoutOptions: {
          'elk.algorithm': 'layered',
          'elk.direction': 'DOWN',
          'elk.spacing.nodeNode': '48',
          'elk.spacing.edgeEdge': '22',
          'elk.layered.spacing.nodeNodeBetweenLayers': '88',
          'elk.edgeRouting': 'ORTHOGONAL',
        },
        children: connectedNodes.map((n) => {
          const size = estimateNodeSize(n, false);
          return { id: n.id, width: size.width, height: size.height };
        }),
        edges: connectedEdges.map((e) => ({
          id: e.id,
          sources: [e.source_id],
          targets: [e.target_id],
        })),
      };
      const layout = await elk.layout(erdGraph);
      let maxBottom = 0;
      for (const child of layout.children ?? []) {
        const raw = nodeById.get(child.id);
        if (!raw) continue;
        const x = child.x ?? 0;
        const y = child.y ?? 0;
        const w = child.width ?? 260;
        const h = child.height ?? 100;
        maxBottom = Math.max(maxBottom, y + h);
        flowNodes.push({
          id: raw.id,
          type: mapReactFlowNodeType(raw.node_type),
          position: { x, y },
          width: w,
          height: h,
          style: { width: w, height: h, zIndex: 10 },
          data: {
            graphNode: raw,
            isContainer: false,
            isCollapsed: false,
            childCount: 0,
          },
        });
      }
      nextY = maxBottom + 64;
    }

    if (isolatedNodes.length > 0) {
      const sortedIsolated = [...isolatedNodes].sort((a, b) => a.label.localeCompare(b.label));
      const cols = Math.min(4, Math.max(2, Math.ceil(Math.sqrt(sortedIsolated.length))));
      const rowCount = Math.ceil(sortedIsolated.length / cols);
      const dims = sortedIsolated.map((n) => estimateNodeSize(n, false));
      const colWidths = new Array<number>(cols).fill(0);
      const rowHeights = new Array<number>(rowCount).fill(0);

      for (let i = 0; i < sortedIsolated.length; i++) {
        const r = Math.floor(i / cols);
        const c = i % cols;
        colWidths[c] = Math.max(colWidths[c], dims[i].width);
        rowHeights[r] = Math.max(rowHeights[r], dims[i].height);
      }

      const gapX = 32;
      const gapY = 28;
      const colX = new Array<number>(cols).fill(0);
      for (let c = 1; c < cols; c++) colX[c] = colX[c - 1] + colWidths[c - 1] + gapX;
      const rowY = new Array<number>(rowCount).fill(nextY);
      for (let r = 1; r < rowCount; r++) rowY[r] = rowY[r - 1] + rowHeights[r - 1] + gapY;

      sortedIsolated.forEach((raw, i) => {
        const r = Math.floor(i / cols);
        const c = i % cols;
        const { width, height } = dims[i];
        flowNodes.push({
          id: raw.id,
          type: mapReactFlowNodeType(raw.node_type),
          position: { x: colX[c], y: rowY[r] },
          width,
          height,
          style: { width, height, zIndex: 10 },
          data: {
            graphNode: raw,
            isContainer: false,
            isCollapsed: false,
            childCount: 0,
          },
        });
      });
    }

    const flowEdges: Edge[] = visibleEdges.map((e) => ({
      id: e.id,
      source: e.source_id,
      target: e.target_id,
      sourceHandle: 'bottom',
      targetHandle: 'top',
      label: e.label || e.edge_type.replace(/_/g, ' '),
      type: 'smoothstep',
      data: { graphEdge: e },
    }));

    return { nodes: flowNodes, edges: flowEdges };
  }

  const childrenMap = new Map<string, GraphNodeData[]>();
  const rootNodes: GraphNodeData[] = [];

  if (useHierarchy) {
    for (const n of visibleNodes) {
      if (n.parent_id && visibleIds.has(n.parent_id) && !collapsedIds.has(n.parent_id)) {
        const list = childrenMap.get(n.parent_id) || [];
        list.push(n);
        childrenMap.set(n.parent_id, list);
      } else {
        rootNodes.push(n);
      }
    }
  } else {
    rootNodes.push(...visibleNodes);
  }

  const buildElkNode = (n: GraphNodeData): ElkNode => {
    const kids = useHierarchy ? childrenMap.get(n.id) || [] : [];
    const isCollapsed = collapsedIds.has(n.id);
    const size = estimateNodeSize(n, isCollapsed);

    if (kids.length > 0) {
      return {
        id: n.id,
        layoutOptions: {
          'elk.padding': '[top=54,left=20,bottom=20,right=20]',
          'elk.spacing.nodeNode': '28',
          'elk.layered.spacing.nodeNodeBetweenLayers': '48',
        },
        children: kids.map(buildElkNode),
      };
    }

    return {
      id: n.id,
      width: size.width,
      height: size.height,
    };
  };

  const direction =
    subView === 'data_flow' || subView === 'api_map' || subView === 'journeys' ? 'RIGHT' : 'DOWN';

  const elkEdges: ElkExtendedEdge[] = visibleEdges.map((e) => ({
    id: e.id,
    sources: [e.source_id],
    targets: [e.target_id],
  }));

  const graph: ElkNode = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': direction,
      'elk.hierarchyHandling': useHierarchy ? 'INCLUDE_CHILDREN' : 'SEPARATE_CHILDREN',
      'elk.spacing.nodeNode': '48',
      'elk.spacing.edgeEdge': '22',
      'elk.layered.spacing.edgeEdgeBetweenLayers': '22',
      'elk.layered.spacing.nodeNodeBetweenLayers': direction === 'RIGHT' ? '104' : '92',
      'elk.edgeRouting': 'ORTHOGONAL',
    },
    children: rootNodes.map(buildElkNode),
    edges: elkEdges,
  };

  const layout = await elk.layout(graph);

  const flowNodes: Node<Record<string, unknown>>[] = [];
  const flatten = (elkNode: ElkNode, parentId?: string) => {
    const raw = nodeById.get(elkNode.id);
    if (raw) {
      const hasKids = (elkNode.children?.length ?? 0) > 0;
      flowNodes.push({
        id: raw.id,
        type: mapReactFlowNodeType(raw.node_type),
        position: { x: elkNode.x ?? 0, y: elkNode.y ?? 0 },
        parentId: parentId,
        extent: parentId ? 'parent' : undefined,
        style: hasKids
          ? {
              width: elkNode.width ?? 320,
              height: elkNode.height ?? 180,
              zIndex: 0,
            }
          : {
              width: elkNode.width ?? 220,
              height: elkNode.height ?? 80,
              zIndex: 10,
            },
        data: {
          graphNode: raw,
          isContainer: hasKids,
          isCollapsed: collapsedIds.has(raw.id),
          childCount: rawNodes.filter((item) => item.parent_id === raw.id).length,
        },
      });
    }
    for (const child of elkNode.children ?? []) {
      flatten(child, raw ? raw.id : undefined);
    }
  };

  for (const child of layout.children ?? []) {
    flatten(child, undefined);
  }

  const flowEdges: Edge[] = visibleEdges.map((e) => ({
    id: e.id,
    source: e.source_id,
    target: e.target_id,
    label: e.label || e.edge_type.replace(/_/g, ' '),
    type: 'smoothstep',
    data: { graphEdge: e },
  }));

  return { nodes: flowNodes, edges: flowEdges };
}
