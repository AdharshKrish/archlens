"""Graph views, impact analysis, request path tracer, drift report, features, tours, and search."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query

from app.analysis.hierarchy import build_hierarchical_graph
from app.analysis.impact import compute_impact, trace_request_path
from app.db import db_session, search_chunks_fts
from app.models import (
    AuthBadge,
    DriftIssue,
    DriftSeverity,
    DriftType,
    EdgeType,
    GraphEdge,
    GraphNode,
    GraphResponse,
    GraphStats,
    GuidedTour,
    ImpactResult,
    NodeType,
    SearchHit,
    TourStep,
    TraceResult,
    UserFeature,
)

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["graph"])


def _row_to_node(row: sqlite3.Row) -> GraphNode:
    meta: dict[str, Any] = {}
    try:
        meta = json.loads(row["metadata_json"] or "{}")
    except json.JSONDecodeError:
        meta = {}
    return GraphNode(
        id=str(row["id"]),
        workspace_id=str(row["workspace_id"]),
        repo_id=row["repo_id"],
        parent_id=row["parent_id"],
        node_type=NodeType(row["node_type"]),
        label=str(row["label"]),
        layer=row["layer"],
        summary=str(row["summary"] or ""),
        auth_badge=AuthBadge(row["auth_badge"] or "unknown"),
        file_path=row["file_path"],
        start_line=row["start_line"],
        end_line=row["end_line"],
        metadata=meta,
    )


def _row_to_edge(row: sqlite3.Row) -> GraphEdge:
    meta: dict[str, Any] = {}
    try:
        meta = json.loads(row["metadata_json"] or "{}")
    except json.JSONDecodeError:
        meta = {}
    return GraphEdge(
        id=str(row["id"]),
        workspace_id=str(row["workspace_id"]),
        source_id=str(row["source_id"]),
        target_id=str(row["target_id"]),
        edge_type=EdgeType(row["edge_type"]),
        label=str(row["label"] or ""),
        metadata=meta,
    )


def _ensure_workspace(conn: sqlite3.Connection, workspace_id: str) -> None:
    if conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found.")


@router.get("/graph", response_model=GraphResponse)
def get_graph(
    workspace_id: str,
    view: str = Query(default="technical"),
    sub_view: str = Query(default="system"),
    detail: Literal["overview", "grouped", "full"] = Query(default="full"),
    expanded_groups: str | None = Query(default=None),
    drill_group_id: str | None = Query(default=None),
) -> GraphResponse:
    """Return filtered nodes and edges for the requested perspective, sub-view, and detail level."""
    with db_session() as conn:
        _ensure_workspace(conn, workspace_id)
        all_nodes = [
            _row_to_node(r)
            for r in conn.execute(
                "SELECT * FROM graph_nodes WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchall()
        ]
        all_edges = [
            _row_to_edge(r)
            for r in conn.execute(
                "SELECT * FROM graph_edges WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchall()
        ]
        drift_node_ids = {
            str(r["node_id"])
            for r in conn.execute(
                "SELECT node_id FROM drift_issues WHERE workspace_id = ? AND node_id IS NOT NULL",
                (workspace_id,),
            ).fetchall()
        }
        repo_names = {
            str(r["id"]): str(r["name"])
            for r in conn.execute(
                "SELECT id, name FROM repositories WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchall()
        }

    if (
        view == "technical"
        and sub_view in ("system", "data_flow", "api_map")
        and detail in ("overview", "grouped")
    ):
        expanded_set = {
            gid.strip()
            for gid in (expanded_groups or "").split(",")
            if gid.strip()
        }
        clean_drill = drill_group_id.strip() if drill_group_id and drill_group_id.strip() else None
        h_nodes, h_edges, leaf_to_group, group_to_layer, stats = build_hierarchical_graph(
            nodes=all_nodes,
            edges=all_edges,
            drift_node_ids=drift_node_ids,
            repo_names=repo_names,
            sub_view=sub_view,
            detail=detail,
            expanded_groups=expanded_set,
            drill_group_id=clean_drill,
        )
        return GraphResponse(
            view=view,
            sub_view=sub_view,
            detail=detail,
            drill_group_id=clean_drill,
            nodes=h_nodes,
            edges=h_edges,
            leaf_to_group=leaf_to_group,
            group_to_layer=group_to_layer,
            stats=stats,
        )

    if view == "end_user":
        if sub_view == "journeys":
            allowed_types = {NodeType.JOURNEY_STEP}
            allowed_edges = {EdgeType.JOURNEY_NEXT}
        else:
            allowed_types = {NodeType.USER_FEATURE, NodeType.JOURNEY_STEP}
            allowed_edges = {EdgeType.JOURNEY_NEXT, EdgeType.IMPLEMENTS_FEATURE}
    else:
        if sub_view == "erd":
            allowed_types = {NodeType.DB_TABLE}
            allowed_edges = {EdgeType.FOREIGN_KEY}
        elif sub_view == "api_map":
            allowed_types = {
                NodeType.SERVICE,
                NodeType.API_ENDPOINT,
                NodeType.EVENT_TOPIC,
                NodeType.EXTERNAL_SERVICE,
                NodeType.MODULE,
            }
            allowed_edges = {
                EdgeType.CONTAINS,
                EdgeType.HTTP_CALL,
                EdgeType.CROSS_REPO_CALL,
                EdgeType.EVENT_PUBLISH,
                EdgeType.EVENT_CONSUME,
            }
        elif sub_view == "data_flow":
            allowed_types = {
                NodeType.SERVICE,
                NodeType.MODULE,
                NodeType.API_ENDPOINT,
                NodeType.EVENT_TOPIC,
                NodeType.DB_TABLE,
                NodeType.EXTERNAL_SERVICE,
            }
            allowed_edges = {
                EdgeType.HTTP_CALL,
                EdgeType.CROSS_REPO_CALL,
                EdgeType.EVENT_PUBLISH,
                EdgeType.EVENT_CONSUME,
                EdgeType.DB_READ,
                EdgeType.DB_WRITE,
            }
        else:
            allowed_types = {
                NodeType.REPO,
                NodeType.SERVICE,
                NodeType.LAYER,
                NodeType.MODULE,
                NodeType.API_ENDPOINT,
                NodeType.EVENT_TOPIC,
                NodeType.DB_TABLE,
                NodeType.EXTERNAL_SERVICE,
            }
            allowed_edges = {
                EdgeType.CONTAINS,
                EdgeType.HTTP_CALL,
                EdgeType.CROSS_REPO_CALL,
                EdgeType.EVENT_PUBLISH,
                EdgeType.EVENT_CONSUME,
                EdgeType.DB_READ,
                EdgeType.DB_WRITE,
                EdgeType.FOREIGN_KEY,
                EdgeType.IMPORTS,
            }

    filtered_nodes = [n for n in all_nodes if n.node_type in allowed_types]
    node_ids = {n.id for n in filtered_nodes}
    filtered_edges = [
        e
        for e in all_edges
        if e.edge_type in allowed_edges and e.source_id in node_ids and e.target_id in node_ids
    ]
    return GraphResponse(
        view=view,
        sub_view=sub_view,
        detail="full",
        nodes=filtered_nodes,
        edges=filtered_edges,
        stats=GraphStats(
            total_leaf_nodes=len(filtered_nodes),
            total_raw_edges=len(filtered_edges),
            visible_groups=0,
            visible_layers=0,
            visible_edges=len(filtered_edges),
        ),
    )


@router.get("/impact/{node_id:path}", response_model=ImpactResult)
def get_impact(workspace_id: str, node_id: str) -> ImpactResult:
    """Compute blast-radius impact analysis from a verified node ID."""
    with db_session() as conn:
        _ensure_workspace(conn, workspace_id)
        exists = conn.execute(
            "SELECT id FROM graph_nodes WHERE workspace_id = ? AND id = ?",
            (workspace_id, node_id),
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found in workspace.")
        return compute_impact(conn, workspace_id, node_id)


@router.get("/trace/{node_id:path}", response_model=TraceResult)
def get_trace(workspace_id: str, node_id: str) -> TraceResult:
    """Trace ordered request/data-flow hops from an entry node."""
    with db_session() as conn:
        _ensure_workspace(conn, workspace_id)
        exists = conn.execute(
            "SELECT id FROM graph_nodes WHERE workspace_id = ? AND id = ?",
            (workspace_id, node_id),
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found in workspace.")
        return trace_request_path(conn, workspace_id, node_id)


@router.get("/drift", response_model=list[DriftIssue])
def get_drift(workspace_id: str) -> list[DriftIssue]:
    """Return detected documentation, auth, and schema drift issues."""
    with db_session() as conn:
        _ensure_workspace(conn, workspace_id)
        rows = conn.execute(
            "SELECT * FROM drift_issues WHERE workspace_id = ? ORDER BY severity ASC, title ASC",
            (workspace_id,),
        ).fetchall()
    return [
        DriftIssue(
            id=str(r["id"]),
            workspace_id=str(r["workspace_id"]),
            drift_type=DriftType(r["drift_type"]),
            severity=DriftSeverity(r["severity"]),
            title=str(r["title"]),
            description=str(r["description"]),
            node_id=r["node_id"],
            doc_ref=r["doc_ref"],
            code_ref=r["code_ref"],
        )
        for r in rows
    ]


@router.get("/features", response_model=list[UserFeature])
def get_features(workspace_id: str) -> list[UserFeature]:
    """Return end-user feature catalog and generated How-To guides."""
    with db_session() as conn:
        _ensure_workspace(conn, workspace_id)
        rows = conn.execute(
            "SELECT * FROM user_features WHERE workspace_id = ? ORDER BY domain ASC, title ASC",
            (workspace_id,),
        ).fetchall()
    return [
        UserFeature(
            id=str(r["id"]),
            workspace_id=str(r["workspace_id"]),
            node_id=str(r["node_id"]),
            domain=str(r["domain"]),
            persona=str(r["persona"]),
            title=str(r["title"]),
            summary=str(r["summary"]),
            how_to_markdown=str(r["how_to_markdown"]),
            linked_tech_node_ids=json.loads(r["linked_tech_node_ids_json"] or "[]"),
        )
        for r in rows
    ]


@router.get("/tours", response_model=list[GuidedTour])
def get_tours(workspace_id: str) -> list[GuidedTour]:
    """Return interactive guided tours for the workspace."""
    with db_session() as conn:
        _ensure_workspace(conn, workspace_id)
        rows = conn.execute(
            "SELECT * FROM guided_tours WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
    return [
        GuidedTour(
            id=str(r["id"]),
            workspace_id=str(r["workspace_id"]),
            title=str(r["title"]),
            audience=r["audience"],
            description=str(r["description"]),
            steps=[TourStep(**s) for s in json.loads(r["steps_json"] or "[]")],
        )
        for r in rows
    ]


@router.get("/search", response_model=list[SearchHit])
def global_search(
    workspace_id: str,
    q: str = Query(..., min_length=1, max_length=200),
) -> list[SearchHit]:
    """Instant global search across graph nodes, features, drift issues, and FTS5 chunks."""
    like = f"%{q.strip()}%"
    hits: list[SearchHit] = []
    with db_session() as conn:
        _ensure_workspace(conn, workspace_id)
        node_rows = conn.execute(
            """
            SELECT id, node_type, label, summary, file_path, start_line
            FROM graph_nodes
            WHERE workspace_id = ? AND (label LIKE ? OR summary LIKE ? OR file_path LIKE ?)
            LIMIT 15
            """,
            (workspace_id, like, like, like),
        ).fetchall()
        for r in node_rows:
            hits.append(
                SearchHit(
                    kind="node",
                    id=str(r["id"]),
                    label=str(r["label"]),
                    subtitle=str(r["summary"] or r["node_type"]),
                    node_type=str(r["node_type"]),
                    file_path=r["file_path"],
                    start_line=r["start_line"],
                )
            )

        feat_rows = conn.execute(
            """
            SELECT node_id, title, domain, summary
            FROM user_features
            WHERE workspace_id = ? AND (title LIKE ? OR summary LIKE ? OR domain LIKE ?)
            LIMIT 8
            """,
            (workspace_id, like, like, like),
        ).fetchall()
        for r in feat_rows:
            hits.append(
                SearchHit(
                    kind="feature",
                    id=str(r["node_id"]),
                    label=str(r["title"]),
                    subtitle=f"{r['domain']} — {r['summary'][:80]}",
                    node_type=NodeType.USER_FEATURE.value,
                )
            )

        drift_rows = conn.execute(
            """
            SELECT id, title, severity, node_id, code_ref
            FROM drift_issues
            WHERE workspace_id = ? AND (title LIKE ? OR description LIKE ?)
            LIMIT 6
            """,
            (workspace_id, like, like),
        ).fetchall()
        for r in drift_rows:
            hits.append(
                SearchHit(
                    kind="drift",
                    id=str(r["node_id"] or r["id"]),
                    label=str(r["title"]),
                    subtitle=f"Drift ({r['severity']})",
                    file_path=r["code_ref"],
                )
            )

        chunks = search_chunks_fts(conn, workspace_id, q, limit=6)
        for ch in chunks:
            hits.append(
                SearchHit(
                    kind="chunk",
                    id=str(ch["node_id"] or ch["id"]),
                    label=str(ch["file_path"] or "indexed chunk"),
                    subtitle=str(ch["content"])[:100].replace("\n", " "),
                    file_path=ch["file_path"],
                    start_line=ch["start_line"],
                )
            )
    return hits
