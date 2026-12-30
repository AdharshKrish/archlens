"""Deterministic BFS/DFS blast-radius impact analysis and request path tracer."""

from __future__ import annotations

import sqlite3
from collections import deque

from app.models import EdgeType, ImpactResult, TraceHop, TraceResult

IMPACT_EDGE_TYPES: frozenset[str] = frozenset(
    {
        EdgeType.HTTP_CALL.value,
        EdgeType.CROSS_REPO_CALL.value,
        EdgeType.EVENT_PUBLISH.value,
        EdgeType.EVENT_CONSUME.value,
        EdgeType.DB_READ.value,
        EdgeType.DB_WRITE.value,
        EdgeType.FOREIGN_KEY.value,
        EdgeType.IMPORTS.value,
    }
)

TRACE_EDGE_TYPES: frozenset[str] = frozenset(
    {
        EdgeType.HTTP_CALL.value,
        EdgeType.CROSS_REPO_CALL.value,
        EdgeType.EVENT_PUBLISH.value,
        EdgeType.EVENT_CONSUME.value,
        EdgeType.DB_READ.value,
        EdgeType.DB_WRITE.value,
    }
)


def _load_edges(conn: sqlite3.Connection, workspace_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id, source_id, target_id, edge_type FROM graph_edges WHERE workspace_id = ?",
        (workspace_id,),
    ).fetchall()


def compute_impact(
    conn: sqlite3.Connection,
    workspace_id: str,
    node_id: str,
    max_depth: int = 6,
) -> ImpactResult:
    """Compute reverse/forward BFS blast-radius and affected end-user features."""
    rows = _load_edges(conn, workspace_id)
    outgoing: dict[str, list[tuple[str, str]]] = {}
    incoming: dict[str, list[tuple[str, str]]] = {}
    feature_links: dict[str, list[tuple[str, str]]] = {}

    for row in rows:
        e_id = str(row["id"])
        src = str(row["source_id"])
        tgt = str(row["target_id"])
        e_type = str(row["edge_type"])
        if e_type == EdgeType.IMPLEMENTS_FEATURE.value:
            feature_links.setdefault(tgt, []).append((src, e_id))
            feature_links.setdefault(src, []).append((tgt, e_id))
            continue
        if e_type in IMPACT_EDGE_TYPES:
            outgoing.setdefault(src, []).append((tgt, e_id))
            incoming.setdefault(tgt, []).append((src, e_id))

    def _bfs(adj: dict[str, list[tuple[str, str]]]) -> tuple[dict[str, int], set[str]]:
        visited: dict[str, int] = {node_id: 0}
        edges_hit: set[str] = set()
        queue: deque[tuple[str, int]] = deque([(node_id, 0)])
        while queue:
            curr, depth = queue.popleft()
            if depth >= max_depth:
                continue
            for nxt, e_id in adj.get(curr, []):
                edges_hit.add(e_id)
                if nxt not in visited:
                    visited[nxt] = depth + 1
                    queue.append((nxt, depth + 1))
        return visited, edges_hit

    up_dist, up_edges = _bfs(incoming)
    down_dist, down_edges = _bfs(outgoing)

    upstream_ids = sorted(nid for nid in up_dist if nid != node_id)
    downstream_ids = sorted(nid for nid in down_dist if nid != node_id)
    hop_distances: dict[str, int] = {node_id: 0}
    for nid, d in up_dist.items():
        if nid != node_id:
            hop_distances[nid] = min(hop_distances.get(nid, d), d)
    for nid, d in down_dist.items():
        if nid != node_id:
            hop_distances[nid] = min(hop_distances.get(nid, d), d)

    impacted_set = {node_id, *upstream_ids, *downstream_ids}
    affected_features: set[str] = set()
    highlighted_edges: set[str] = set(up_edges) | set(down_edges)

    feature_node_rows = conn.execute(
        "SELECT id FROM graph_nodes WHERE workspace_id = ? AND node_type = 'user_feature'",
        (workspace_id,),
    ).fetchall()
    feature_node_ids = {str(r["id"]) for r in feature_node_rows}

    for tech_id in impacted_set:
        for linked_id, e_id in feature_links.get(tech_id, []):
            if linked_id in feature_node_ids:
                affected_features.add(linked_id)
                highlighted_edges.add(e_id)

    return ImpactResult(
        origin_node_id=node_id,
        upstream_ids=upstream_ids,
        downstream_ids=downstream_ids,
        affected_feature_ids=sorted(affected_features),
        highlighted_edge_ids=sorted(highlighted_edges),
        hop_distances=hop_distances,
    )


def trace_request_path(
    conn: sqlite3.Connection,
    workspace_id: str,
    start_node_id: str,
    max_depth: int = 8,
) -> TraceResult:
    """Trace forward request/data-flow hops from an entry node."""
    rows = _load_edges(conn, workspace_id)
    outgoing: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        if str(row["edge_type"]) in TRACE_EDGE_TYPES:
            outgoing.setdefault(str(row["source_id"]), []).append((str(row["target_id"]), str(row["id"])))

    visited: set[str] = {start_node_id}
    hops: list[TraceHop] = [TraceHop(level=0, node_ids=[start_node_id], edge_ids=[])]
    all_edges: set[str] = set()
    frontier = [start_node_id]

    for level in range(1, max_depth + 1):
        next_nodes: list[str] = []
        level_edges: list[str] = []
        for curr in frontier:
            for nxt, e_id in outgoing.get(curr, []):
                if e_id not in all_edges:
                    all_edges.add(e_id)
                    level_edges.append(e_id)
                if nxt not in visited:
                    visited.add(nxt)
                    next_nodes.append(nxt)
        if not next_nodes and not level_edges:
            break
        hops.append(TraceHop(level=level, node_ids=next_nodes, edge_ids=level_edges))
        if not next_nodes:
            break
        frontier = next_nodes

    return TraceResult(
        start_node_id=start_node_id,
        hops=hops,
        visited_node_ids=list(visited),
        highlighted_edge_ids=sorted(all_edges),
    )
