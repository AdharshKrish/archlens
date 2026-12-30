import type { GraphEdgeData, GraphNodeData, SubView, TableColumnMeta } from '../types/graph';

function sanitizeId(raw: string): string {
  return `n_${raw.replace(/[^A-Za-z0-9_]/g, '_')}`;
}

function escapeLabel(raw: string): string {
  return raw.replace(/"/g, "'").replace(/\n/g, ' ');
}

export function exportGraphToMermaid(
  nodes: GraphNodeData[],
  edges: GraphEdgeData[],
  subView: SubView
): string {
  if (subView === 'erd') {
    const lines: string[] = ['erDiagram'];
    const tables = nodes.filter((n) => n.node_type === 'db_table');
    const tableIds = new Set(tables.map((t) => t.id));
    for (const tbl of tables) {
      lines.push(`  ${sanitizeId(tbl.label)} {`);
      const cols = Array.isArray(tbl.metadata.columns)
        ? (tbl.metadata.columns as TableColumnMeta[])
        : [];
      for (const col of cols) {
        const keyFlag = col.is_pk ? ' PK' : col.fk_target ? ' FK' : '';
        const safeType = String(col.type || 'text').replace(/[^A-Za-z0-9_]/g, '_');
        lines.push(`    ${safeType} ${col.name}${keyFlag}`);
      }
      lines.push('  }');
    }
    const labelMap = new Map(tables.map((t) => [t.id, sanitizeId(t.label)]));
    for (const edge of edges) {
      if (edge.edge_type === 'foreign_key' && tableIds.has(edge.source_id) && tableIds.has(edge.target_id)) {
        lines.push(
          `  ${labelMap.get(edge.source_id)} }o--|| ${labelMap.get(edge.target_id)} : "${escapeLabel(edge.label || 'fk')}"`
        );
      }
    }
    return lines.join('\n');
  }

  const direction = subView === 'data_flow' || subView === 'api_map' || subView === 'journeys' ? 'LR' : 'TD';
  const lines: string[] = [`flowchart ${direction}`];
  const nodeIds = new Set(nodes.map((n) => n.id));
  for (const node of nodes) {
    const safeId = sanitizeId(node.id);
    const label = escapeLabel(node.label);
    if (node.node_type === 'db_table') {
      lines.push(`  ${safeId}[("${label}")]`);
    } else if (node.node_type === 'api_endpoint') {
      lines.push(`  ${safeId}(["${label}"])`);
    } else {
      lines.push(`  ${safeId}["${label}"]`);
    }
  }
  for (const edge of edges) {
    if (!nodeIds.has(edge.source_id) || !nodeIds.has(edge.target_id)) continue;
    if (edge.edge_type === 'contains') continue;
    const label = escapeLabel(edge.label || edge.edge_type);
    lines.push(`  ${sanitizeId(edge.source_id)} -->|"${label}"| ${sanitizeId(edge.target_id)}`);
  }
  return lines.join('\n');
}
