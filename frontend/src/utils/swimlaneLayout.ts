import type { Edge, Node } from '@xyflow/react';
import type { GraphEdgeData, GraphNodeData, SubView, TableColumnMeta } from '../types/graph';

export interface SwimlaneLayoutResult {
  nodes: Node<Record<string, unknown>>[];
  edges: Edge[];
}

const DEFAULT_LAYER_ORDER: Record<string, number> = {
  presentation: 0,
  frontend: 0,
  ui: 0,
  api: 1,
  gateway: 1,
  edge: 1,
  business: 2,
  service: 2,
  services: 2,
  domain: 2,
  core: 2,
  data: 3,
  storage: 3,
  database: 3,
  external: 4,
  integration: 4,
  integrations: 4,
};

const COLLAPSED_GROUP_W = 264;
const COLLAPSED_GROUP_H = 124;

const EXPANDED_PAD_X = 18;
const EXPANDED_HEADER_H = 54;
const EXPANDED_GAP_X = 18;
const EXPANDED_GAP_Y = 16;
const EXPANDED_PAD_BOTTOM = 18;

const BAND_HEADER_H = 40;
const BAND_HEADER_H_COL = 56;
const BAND_PAD = 16;
const BAND_GAP_X = 44;
const BAND_GAP_Y = 22;
const SYSTEM_MAX_CONTENT_W = 1360;
const SYSTEM_MIN_BAND_W = 1220;
const SYSTEM_BAND_GAP = 42;
const COLUMN_GAP = 100;

function getLeafDims(node: GraphNodeData): { width: number; height: number } {
  if (node.node_type === 'db_table') {
    const cols = Array.isArray(node.metadata.columns)
      ? (node.metadata.columns as TableColumnMeta[]).length
      : 0;
    return {
      width: 240,
      height: Math.min(240, Math.max(88, 64 + cols * 22)),
    };
  }
  return { width: 232, height: 76 };
}

function mapLeafReactFlowType(nodeType: GraphNodeData['node_type']): string {
  switch (nodeType) {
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

function getLayerOrder(layer: GraphNodeData): number {
  const metaOrder = layer.metadata.layer_order;
  if (typeof metaOrder === 'number' && Number.isFinite(metaOrder)) {
    return metaOrder;
  }
  const key = (layer.layer || layer.label || layer.id).toLowerCase().trim();
  if (key in DEFAULT_LAYER_ORDER) {
    return DEFAULT_LAYER_ORDER[key];
  }
  for (const [token, order] of Object.entries(DEFAULT_LAYER_ORDER)) {
    if (key.includes(token)) return order;
  }
  return 99;
}

interface PackedGroup {
  raw: GraphNodeData;
  expanded: boolean;
  children: GraphNodeData[];
  childPlacements: { raw: GraphNodeData; x: number; y: number; width: number; height: number }[];
  width: number;
  height: number;
}

function packGroup(raw: GraphNodeData, children: GraphNodeData[]): PackedGroup {
  const sortedChildren = [...children].sort((a, b) => {
    if (a.node_type !== b.node_type) return a.node_type.localeCompare(b.node_type);
    return a.label.localeCompare(b.label);
  });

  if (sortedChildren.length === 0) {
    return {
      raw,
      expanded: false,
      children: [],
      childPlacements: [],
      width: COLLAPSED_GROUP_W,
      height: COLLAPSED_GROUP_H,
    };
  }

  const n = sortedChildren.length;
  const maxCols = n <= 4 ? Math.min(2, n) : n <= 12 ? 3 : 4;
  const rowCount = Math.ceil(n / maxCols);

  const dims = sortedChildren.map(getLeafDims);
  const colWidths = new Array<number>(maxCols).fill(0);
  const rowHeights = new Array<number>(rowCount).fill(0);

  for (let i = 0; i < n; i++) {
    const row = Math.floor(i / maxCols);
    const col = i % maxCols;
    colWidths[col] = Math.max(colWidths[col], dims[i].width);
    rowHeights[row] = Math.max(rowHeights[row], dims[i].height);
  }

  const colOffsets = new Array<number>(maxCols).fill(EXPANDED_PAD_X);
  for (let c = 1; c < maxCols; c++) {
    colOffsets[c] = colOffsets[c - 1] + colWidths[c - 1] + EXPANDED_GAP_X;
  }

  const rowOffsets = new Array<number>(rowCount).fill(EXPANDED_HEADER_H);
  for (let r = 1; r < rowCount; r++) {
    rowOffsets[r] = rowOffsets[r - 1] + rowHeights[r - 1] + EXPANDED_GAP_Y;
  }

  const childPlacements = sortedChildren.map((child, i) => {
    const row = Math.floor(i / maxCols);
    const col = i % maxCols;
    return {
      raw: child,
      x: colOffsets[col],
      y: rowOffsets[row],
      width: dims[i].width,
      height: dims[i].height,
    };
  });

  const contentW =
    colWidths.reduce((sum, w) => sum + w, 0) + EXPANDED_GAP_X * Math.max(0, maxCols - 1);
  const contentH =
    rowHeights.reduce((sum, h) => sum + h, 0) + EXPANDED_GAP_Y * Math.max(0, rowCount - 1);

  return {
    raw,
    expanded: true,
    children: sortedChildren,
    childPlacements,
    width: Math.max(COLLAPSED_GROUP_W, EXPANDED_PAD_X * 2 + contentW),
    height: Math.max(COLLAPSED_GROUP_H, EXPANDED_HEADER_H + contentH + EXPANDED_PAD_BOTTOM),
  };
}

function sortGroupsByBarycenter(
  layerOrderList: GraphNodeData[],
  groupsByLayer: Map<string, PackedGroup[]>,
  rawEdges: GraphEdgeData[],
  nodeToGroupId: Map<string, string>
): void {
  const adjacency = new Map<string, Set<string>>();
  const ensure = (id: string) => {
    if (!adjacency.has(id)) adjacency.set(id, new Set());
    return adjacency.get(id)!;
  };

  for (const edge of rawEdges) {
    if (edge.edge_type === 'contains') continue;
    const sg = nodeToGroupId.get(edge.source_id);
    const tg = nodeToGroupId.get(edge.target_id);
    if (!sg || !tg || sg === tg) continue;
    ensure(sg).add(tg);
    ensure(tg).add(sg);
  }

  // Deterministic initial sort: larger/more-connected groups first, then label.
  for (const layer of layerOrderList) {
    const list = groupsByLayer.get(layer.id);
    if (!list) continue;
    list.sort((a, b) => {
      if (a.expanded !== b.expanded) return a.expanded ? -1 : 1;
      const degA = adjacency.get(a.raw.id)?.size ?? 0;
      const degB = adjacency.get(b.raw.id)?.size ?? 0;
      if (degB !== degA) return degB - degA;
      return a.raw.label.localeCompare(b.raw.label);
    });
  }

  const groupPosNorm = new Map<string, number>();
  const refreshNormalizedPositions = () => {
    for (const layer of layerOrderList) {
      const list = groupsByLayer.get(layer.id) ?? [];
      const denom = Math.max(1, list.length - 1);
      list.forEach((g, idx) => {
        groupPosNorm.set(g.raw.id, list.length === 1 ? 0.5 : idx / denom);
      });
    }
  };

  const layerIndexByGroup = new Map<string, number>();
  layerOrderList.forEach((layer, lIdx) => {
    for (const g of groupsByLayer.get(layer.id) ?? []) {
      layerIndexByGroup.set(g.raw.id, lIdx);
    }
  });

  // 3 lightweight barycenter sweeps (forward + backward)
  for (let pass = 0; pass < 3; pass++) {
    refreshNormalizedPositions();
    const forward = pass % 2 === 0;
    const indices = forward
      ? layerOrderList.map((_, i) => i)
      : layerOrderList.map((_, i) => layerOrderList.length - 1 - i);

    for (const lIdx of indices) {
      const layer = layerOrderList[lIdx];
      const list = groupsByLayer.get(layer.id);
      if (!list || list.length <= 1) continue;

      const scores = new Map<string, number>();
      list.forEach((g, fallbackIdx) => {
        const neighbors = adjacency.get(g.raw.id);
        if (!neighbors || neighbors.size === 0) {
          scores.set(g.raw.id, fallbackIdx / Math.max(1, list.length - 1));
          return;
        }
        let sum = 0;
        let count = 0;
        let adjSum = 0;
        let adjCount = 0;
        for (const nId of neighbors) {
          const pos = groupPosNorm.get(nId);
          if (pos === undefined) continue;
          const nLayerIdx = layerIndexByGroup.get(nId);
          sum += pos;
          count += 1;
          if (nLayerIdx !== undefined && Math.abs(nLayerIdx - lIdx) === 1) {
            adjSum += pos;
            adjCount += 1;
          }
        }
        if (adjCount > 0) {
          scores.set(g.raw.id, adjSum / adjCount);
        } else if (count > 0) {
          scores.set(g.raw.id, sum / count);
        } else {
          scores.set(g.raw.id, fallbackIdx / Math.max(1, list.length - 1));
        }
      });

      list.sort((a, b) => {
        const diff = (scores.get(a.raw.id) ?? 0) - (scores.get(b.raw.id) ?? 0);
        if (Math.abs(diff) > 1e-4) return diff;
        return a.raw.label.localeCompare(b.raw.label);
      });
    }
  }
}

interface BoxRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

function chooseHandles(
  src: BoxRect,
  tgt: BoxRect,
  isHorizontalLayout: boolean
): { sourceHandle: string; targetHandle: string } {
  const scx = src.x + src.width / 2;
  const scy = src.y + src.height / 2;
  const tcx = tgt.x + tgt.width / 2;
  const tcy = tgt.y + tgt.height / 2;
  const dx = tcx - scx;
  const dy = tcy - scy;

  if (!isHorizontalLayout) {
    // Stacked horizontal swimlanes (top -> bottom primary flow)
    if (Math.abs(dy) < 28 || Math.abs(dx) > Math.abs(dy) * 1.45) {
      return dx >= 0
        ? { sourceHandle: 'right', targetHandle: 'left' }
        : { sourceHandle: 'left', targetHandle: 'right' };
    }
    return dy >= 0
      ? { sourceHandle: 'bottom', targetHandle: 'top' }
      : { sourceHandle: 'top', targetHandle: 'bottom' };
  }

  // Left-to-right columns (left -> right primary flow)
  if (Math.abs(dx) < 28 || Math.abs(dy) > Math.abs(dx) * 1.45) {
    return dy >= 0
      ? { sourceHandle: 'bottom', targetHandle: 'top' }
      : { sourceHandle: 'top', targetHandle: 'bottom' };
  }
  return dx >= 0
    ? { sourceHandle: 'right', targetHandle: 'left' }
    : { sourceHandle: 'left', targetHandle: 'right' };
}

function packShelfRows(
  groups: PackedGroup[],
  maxContentWidth: number,
  gapX: number,
  gapY: number
): { placements: Map<string, { x: number; y: number }>; width: number; height: number } {
  const placements = new Map<string, { x: number; y: number }>();
  if (groups.length === 0) {
    return { placements, width: 0, height: 0 };
  }

  const rows: PackedGroup[][] = [];
  let currentRow: PackedGroup[] = [];
  let currentW = 0;

  for (const g of groups) {
    const needed = currentRow.length === 0 ? g.width : currentW + gapX + g.width;
    if (currentRow.length > 0 && needed > maxContentWidth) {
      rows.push(currentRow);
      currentRow = [g];
      currentW = g.width;
    } else {
      currentRow.push(g);
      currentW = needed;
    }
  }
  if (currentRow.length > 0) rows.push(currentRow);

  let y = 0;
  let maxRowW = 0;
  for (let r = 0; r < rows.length; r++) {
    const row = rows[r];
    let x = 0;
    let rowH = 0;
    for (const g of row) {
      placements.set(g.raw.id, { x, y });
      x += g.width + gapX;
      rowH = Math.max(rowH, g.height);
    }
    maxRowW = Math.max(maxRowW, x - gapX);
    y += rowH + (r < rows.length - 1 ? gapY : 0);
  }

  return { placements, width: maxRowW, height: y };
}

function packColumnGroups(
  groups: PackedGroup[],
  gapX: number,
  gapY: number
): { placements: Map<string, { x: number; y: number }>; width: number; height: number } {
  const placements = new Map<string, { x: number; y: number }>();
  if (groups.length === 0) {
    return { placements, width: COLLAPSED_GROUP_W, height: COLLAPSED_GROUP_H };
  }

  const collapsedCount = groups.filter((g) => !g.expanded).length;
  const subColCount = collapsedCount > 5 ? 2 : 1;

  if (subColCount === 1) {
    let y = 0;
    let maxW = 0;
    for (let i = 0; i < groups.length; i++) {
      const g = groups[i];
      placements.set(g.raw.id, { x: 0, y });
      maxW = Math.max(maxW, g.width);
      y += g.height + (i < groups.length - 1 ? gapY : 0);
    }
    return { placements, width: maxW, height: y };
  }

  // Balance expanded and collapsed groups across 2 sub-columns by height.
  const subCols: PackedGroup[][] = [[], []];
  const colHeights = [0, 0];
  for (const g of groups) {
    const targetCol = colHeights[0] <= colHeights[1] ? 0 : 1;
    subCols[targetCol].push(g);
    colHeights[targetCol] += g.height + gapY;
  }

  const colWidths = subCols.map((col) => col.reduce((m, g) => Math.max(m, g.width), 0));
  let x = 0;
  let maxH = 0;
  for (let c = 0; c < subCols.length; c++) {
    const col = subCols[c];
    let y = 0;
    for (let r = 0; r < col.length; r++) {
      const g = col[r];
      placements.set(g.raw.id, { x, y });
      y += g.height + (r < col.length - 1 ? gapY : 0);
    }
    maxH = Math.max(maxH, y);
    x += colWidths[c] + (c < subCols.length - 1 ? gapX : 0);
  }

  return { placements, width: x, height: maxH };
}

export function layoutSwimlaneGraph(
  rawNodes: GraphNodeData[],
  rawEdges: GraphEdgeData[],
  subView: SubView
): SwimlaneLayoutResult {
  if (rawNodes.length === 0) {
    return { nodes: [], edges: [] };
  }

  const isHorizontal = subView === 'data_flow' || subView === 'api_map';

  const layerRawNodes = rawNodes
    .filter((n) => n.node_type === 'layer')
    .sort((a, b) => {
      const orderDiff = getLayerOrder(a) - getLayerOrder(b);
      if (orderDiff !== 0) return orderDiff;
      return a.label.localeCompare(b.label);
    });

  const groupRawNodes = rawNodes.filter((n) => n.node_type === 'group');
  const layerIds = new Set(layerRawNodes.map((n) => n.id));
  const groupIds = new Set(groupRawNodes.map((n) => n.id));

  // Map leaves to their parent group (or ungrouped fallback).
  const childrenByGroup = new Map<string, GraphNodeData[]>();
  const orphanLeaves: GraphNodeData[] = [];
  const nodeToGroupId = new Map<string, string>();

  for (const n of rawNodes) {
    if (n.node_type === 'layer') continue;
    if (n.node_type === 'group') {
      nodeToGroupId.set(n.id, n.id);
      if (!childrenByGroup.has(n.id)) childrenByGroup.set(n.id, []);
      continue;
    }
    if (n.parent_id && groupIds.has(n.parent_id)) {
      const list = childrenByGroup.get(n.parent_id) ?? [];
      list.push(n);
      childrenByGroup.set(n.parent_id, list);
      nodeToGroupId.set(n.id, n.parent_id);
    } else {
      orphanLeaves.push(n);
    }
  }

  const packedGroups = groupRawNodes.map((g) => packGroup(g, childrenByGroup.get(g.id) ?? []));
  const packedGroupById = new Map(packedGroups.map((pg) => [pg.raw.id, pg]));

  // Assign groups to layers.
  const groupsByLayer = new Map<string, PackedGroup[]>();
  const unlayeredGroups: PackedGroup[] = [];

  for (const layer of layerRawNodes) {
    groupsByLayer.set(layer.id, []);
  }

  for (const pg of packedGroups) {
    if (pg.raw.parent_id && layerIds.has(pg.raw.parent_id)) {
      groupsByLayer.get(pg.raw.parent_id)!.push(pg);
    } else {
      unlayeredGroups.push(pg);
    }
  }

  const activeLayers = layerRawNodes.filter((l) => (groupsByLayer.get(l.id)?.length ?? 0) > 0);
  sortGroupsByBarycenter(activeLayers, groupsByLayer, rawEdges, nodeToGroupId);

  const absRects = new Map<string, BoxRect>();
  const layerFlowNodes: Node<Record<string, unknown>>[] = [];
  const groupFlowNodes: Node<Record<string, unknown>>[] = [];
  const leafFlowNodes: Node<Record<string, unknown>>[] = [];

  const pushGroupAndLeaves = (
    pg: PackedGroup,
    relX: number,
    relY: number,
    parentLayerId: string | undefined,
    parentAbsX: number,
    parentAbsY: number
  ) => {
    const absX = parentAbsX + relX;
    const absY = parentAbsY + relY;
    absRects.set(pg.raw.id, { x: absX, y: absY, width: pg.width, height: pg.height });

    const metaChildCount =
      typeof pg.raw.metadata.child_count === 'number'
        ? pg.raw.metadata.child_count
        : pg.children.length;

    groupFlowNodes.push({
      id: pg.raw.id,
      type: 'group',
      position: { x: relX, y: relY },
      parentId: parentLayerId,
      extent: parentLayerId ? 'parent' : undefined,
      draggable: false,
      width: pg.width,
      height: pg.height,
      zIndex: pg.expanded ? -5 : 5,
      style: {
        width: pg.width,
        height: pg.height,
      },
      data: {
        graphNode: pg.raw,
        isContainer: pg.expanded,
        isCollapsed: !pg.expanded,
        childCount: metaChildCount,
      },
    });

    for (const child of pg.childPlacements) {
      absRects.set(child.raw.id, {
        x: absX + child.x,
        y: absY + child.y,
        width: child.width,
        height: child.height,
      });

      leafFlowNodes.push({
        id: child.raw.id,
        type: mapLeafReactFlowType(child.raw.node_type),
        position: { x: child.x, y: child.y },
        parentId: pg.raw.id,
        extent: 'parent',
        width: child.width,
        height: child.height,
        zIndex: 10,
        style: {
          width: child.width,
          height: child.height,
        },
        data: {
          graphNode: child.raw,
          isContainer: false,
          isCollapsed: false,
          childCount: 0,
        },
      });
    }
  };

  if (activeLayers.length > 0 && !isHorizontal) {
    // Stacked horizontal swimlanes for 'system'
    const bandLayouts = activeLayers.map((layer) => {
      const groups = groupsByLayer.get(layer.id) ?? [];
      const packed = packShelfRows(groups, SYSTEM_MAX_CONTENT_W, BAND_GAP_X, BAND_GAP_Y);
      return { layer, groups, packed };
    });

    const maxRowWidth = bandLayouts.reduce((m, b) => Math.max(m, b.packed.width), 0);
    const unifiedBandWidth = Math.max(SYSTEM_MIN_BAND_W, maxRowWidth + BAND_PAD * 2);

    let currY = 0;
    for (const { layer, groups, packed } of bandLayouts) {
      const bandHeight = BAND_HEADER_H + BAND_PAD + packed.height + BAND_PAD;
      absRects.set(layer.id, { x: 0, y: currY, width: unifiedBandWidth, height: bandHeight });

      layerFlowNodes.push({
        id: layer.id,
        type: 'layer',
        position: { x: 0, y: currY },
        draggable: false,
        selectable: false,
        width: unifiedBandWidth,
        height: bandHeight,
        zIndex: -20,
        style: {
          width: unifiedBandWidth,
          height: bandHeight,
        },
        data: {
          graphNode: layer,
          isContainer: true,
          childCount: groups.length,
          layerExpandedState: {
            expanded: groups.filter((g) => g.expanded).length,
            total: groups.length,
          },
        },
      });

      for (const g of groups) {
        const pos = packed.placements.get(g.raw.id) ?? { x: 0, y: 0 };
        pushGroupAndLeaves(
          g,
          BAND_PAD + pos.x,
          BAND_HEADER_H + BAND_PAD + pos.y,
          layer.id,
          0,
          currY
        );
      }

      currY += bandHeight + SYSTEM_BAND_GAP;
    }

    if (unlayeredGroups.length > 0) {
      const packed = packShelfRows(unlayeredGroups, SYSTEM_MAX_CONTENT_W, BAND_GAP_X, BAND_GAP_Y);
      for (const g of unlayeredGroups) {
        const pos = packed.placements.get(g.raw.id) ?? { x: 0, y: 0 };
        pushGroupAndLeaves(g, BAND_PAD + pos.x, currY + pos.y, undefined, 0, 0);
      }
      currY += packed.height + SYSTEM_BAND_GAP;
    }
  } else if (activeLayers.length > 0 && isHorizontal) {
    // Left-to-right layer columns for 'data_flow' / 'api_map'
    const colLayouts = activeLayers.map((layer) => {
      const groups = groupsByLayer.get(layer.id) ?? [];
      const packed = packColumnGroups(groups, BAND_GAP_X, BAND_GAP_Y);
      return { layer, groups, packed };
    });

    const maxContentH = colLayouts.reduce((m, c) => Math.max(m, c.packed.height), 0);
    const unifiedColH = BAND_HEADER_H_COL + BAND_PAD + Math.max(220, maxContentH) + BAND_PAD;

    let currX = 0;
    for (const { layer, groups, packed } of colLayouts) {
      const colW = Math.max(COLLAPSED_GROUP_W + BAND_PAD * 2, packed.width + BAND_PAD * 2);
      absRects.set(layer.id, { x: currX, y: 0, width: colW, height: unifiedColH });

      layerFlowNodes.push({
        id: layer.id,
        type: 'layer',
        position: { x: currX, y: 0 },
        draggable: false,
        selectable: false,
        width: colW,
        height: unifiedColH,
        zIndex: -20,
        style: {
          width: colW,
          height: unifiedColH,
        },
        data: {
          graphNode: layer,
          isContainer: true,
          stackedHeader: true,
          childCount: groups.length,
          layerExpandedState: {
            expanded: groups.filter((g) => g.expanded).length,
            total: groups.length,
          },
        },
      });

      for (const g of groups) {
        const pos = packed.placements.get(g.raw.id) ?? { x: 0, y: 0 };
        pushGroupAndLeaves(
          g,
          BAND_PAD + pos.x,
          BAND_HEADER_H_COL + BAND_PAD + pos.y,
          layer.id,
          currX,
          0
        );
      }

      currX += colW + COLUMN_GAP;
    }

    if (unlayeredGroups.length > 0) {
      const packed = packColumnGroups(unlayeredGroups, BAND_GAP_X, BAND_GAP_Y);
      for (const g of unlayeredGroups) {
        const pos = packed.placements.get(g.raw.id) ?? { x: 0, y: 0 };
        pushGroupAndLeaves(g, currX + pos.x, BAND_HEADER_H + BAND_PAD + pos.y, undefined, 0, 0);
      }
    }
  } else {
    // Drill-in / flat group mode (no layer bands present)
    const allGroups = Array.from(packedGroupById.values());
    const expandedGroups = allGroups.filter((g) => g.expanded);
    const collapsedGroups = allGroups.filter((g) => !g.expanded);

    if (expandedGroups.length === 1 && collapsedGroups.length > 0) {
      // Center the drilled expanded group with neighbor collapsed groups neatly around it.
      const focus = expandedGroups[0];
      const leftNeighbors: PackedGroup[] = [];
      const rightNeighbors: PackedGroup[] = [];

      const incomingCount = new Map<string, number>();
      const outgoingCount = new Map<string, number>();
      for (const e of rawEdges) {
        if (e.edge_type === 'contains') continue;
        const sg = nodeToGroupId.get(e.source_id);
        const tg = nodeToGroupId.get(e.target_id);
        if (sg && tg === focus.raw.id && sg !== focus.raw.id) {
          incomingCount.set(sg, (incomingCount.get(sg) ?? 0) + 1);
        } else if (tg && sg === focus.raw.id && tg !== focus.raw.id) {
          outgoingCount.set(tg, (outgoingCount.get(tg) ?? 0) + 1);
        }
      }

      for (const ng of collapsedGroups) {
        const inc = incomingCount.get(ng.raw.id) ?? 0;
        const out = outgoingCount.get(ng.raw.id) ?? 0;
        if (inc > out) {
          leftNeighbors.push(ng);
        } else if (out > inc) {
          rightNeighbors.push(ng);
        } else if (leftNeighbors.length <= rightNeighbors.length) {
          leftNeighbors.push(ng);
        } else {
          rightNeighbors.push(ng);
        }
      }

      const leftPacked = packColumnGroups(leftNeighbors, BAND_GAP_X, BAND_GAP_Y);
      const rightPacked = packColumnGroups(rightNeighbors, BAND_GAP_X, BAND_GAP_Y);
      const totalH = Math.max(
        focus.height,
        leftNeighbors.length > 0 ? leftPacked.height : 0,
        rightNeighbors.length > 0 ? rightPacked.height : 0
      );

      let cursorX = 0;
      if (leftNeighbors.length > 0) {
        const offsetY = (totalH - leftPacked.height) / 2;
        for (const ng of leftNeighbors) {
          const pos = leftPacked.placements.get(ng.raw.id) ?? { x: 0, y: 0 };
          pushGroupAndLeaves(ng, cursorX + pos.x, offsetY + pos.y, undefined, 0, 0);
        }
        cursorX += leftPacked.width + COLUMN_GAP;
      }

      pushGroupAndLeaves(focus, cursorX, (totalH - focus.height) / 2, undefined, 0, 0);
      cursorX += focus.width + COLUMN_GAP;

      if (rightNeighbors.length > 0) {
        const offsetY = (totalH - rightPacked.height) / 2;
        for (const ng of rightNeighbors) {
          const pos = rightPacked.placements.get(ng.raw.id) ?? { x: 0, y: 0 };
          pushGroupAndLeaves(ng, cursorX + pos.x, offsetY + pos.y, undefined, 0, 0);
        }
      }
    } else {
      const packed = isHorizontal
        ? packColumnGroups(allGroups, BAND_GAP_X, BAND_GAP_Y)
        : packShelfRows(allGroups, SYSTEM_MAX_CONTENT_W, BAND_GAP_X, BAND_GAP_Y);
      for (const g of allGroups) {
        const pos = packed.placements.get(g.raw.id) ?? { x: 0, y: 0 };
        pushGroupAndLeaves(g, pos.x, pos.y, undefined, 0, 0);
      }
    }
  }

  // Place any ungrouped orphan leaves cleanly below everything in a bounded grid.
  if (orphanLeaves.length > 0) {
    let maxBottom = 0;
    for (const r of absRects.values()) {
      maxBottom = Math.max(maxBottom, r.y + r.height);
    }
    const startY = absRects.size > 0 ? maxBottom + 48 : 0;
    const cols = Math.min(4, Math.max(1, orphanLeaves.length));
    orphanLeaves.forEach((leaf, idx) => {
      const dims = getLeafDims(leaf);
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      const x = col * (240 + EXPANDED_GAP_X);
      const y = startY + row * (96 + EXPANDED_GAP_Y);
      absRects.set(leaf.id, { x, y, width: dims.width, height: dims.height });
      leafFlowNodes.push({
        id: leaf.id,
        type: mapLeafReactFlowType(leaf.node_type),
        position: { x, y },
        width: dims.width,
        height: dims.height,
        zIndex: 10,
        style: { width: dims.width, height: dims.height },
        data: {
          graphNode: leaf,
          isContainer: false,
          isCollapsed: false,
          childCount: 0,
        },
      });
    });
  }

  // Build edges strictly between rendered nodes, omitting contains/self-loops.
  const renderedIds = new Set(absRects.keys());
  const flowEdges: Edge[] = [];

  for (const e of rawEdges) {
    if (e.edge_type === 'contains') continue;
    if (e.source_id === e.target_id) continue;
    if (!renderedIds.has(e.source_id) || !renderedIds.has(e.target_id)) continue;

    const srcRect = absRects.get(e.source_id)!;
    const tgtRect = absRects.get(e.target_id)!;
    const { sourceHandle, targetHandle } = chooseHandles(srcRect, tgtRect, isHorizontal);

    const bundledCount =
      typeof e.metadata.count === 'number' && Number.isFinite(e.metadata.count)
        ? e.metadata.count
        : 1;
    const label =
      e.label ||
      (e.edge_type === 'bundled' && bundledCount > 1
        ? `${bundledCount} links`
        : e.edge_type.replace(/_/g, ' '));

    flowEdges.push({
      id: e.id,
      source: e.source_id,
      target: e.target_id,
      sourceHandle,
      targetHandle,
      label,
      type: 'smoothstep',
      data: { graphEdge: e },
    });
  }

  // Strict topological order: layers -> groups -> leaves
  return {
    nodes: [...layerFlowNodes, ...groupFlowNodes, ...leafFlowNodes],
    edges: flowEdges,
  };
}
