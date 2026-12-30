"""Deterministic Stage 1, Stage 2, Stitcher, Drift, Impact, and Offline Stage 3 tests."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.analysis.drift import detect_drift
from app.analysis.impact import compute_impact, trace_request_path
from app.analysis.pipeline import run_workspace_analysis
from app.analysis.stage1_docs import run_stage1_docs
from app.analysis.stage2_static import run_stage2_static
from app.analysis.stitcher import normalize_path, stitch_graph
from app.config import settings
from app.db import db_session, init_db
from app.ingestion.indexer import walk_and_index_repo
from app.llm.client import AgyGatewayClient
from app.models import AuthBadge, DriftType, EdgeType, NodeType

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"


def test_normalize_path_variants() -> None:
    assert normalize_path("/api/orders/{order_id}") == "/api/orders/{param}"
    assert normalize_path("/api/orders/${orderId}") == "/api/orders/{param}"
    assert normalize_path("/api/orders/:id/") == "/api/orders/{param}"
    assert normalize_path("https://api.example.com/api/orders/<int:id>?foo=1") == "/api/orders/{param}"


def test_deterministic_pipeline_on_sample_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    init_db()

    ws_id = "ws-test-12345678"
    repo_id = "repo-sample-1234"
    with db_session() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, name, created_at) VALUES (?, 'Sample', '2026-01-01T00:00:00Z')",
            (ws_id,),
        )
        conn.execute(
            """
            INSERT INTO repositories (id, workspace_id, name, source_type, source_uri, local_clone_path, created_at)
            VALUES (?, ?, 'sample_repo', 'local', ?, ?, '2026-01-01T00:00:00Z')
            """,
            (repo_id, ws_id, str(FIXTURE_REPO), str(FIXTURE_REPO)),
        )
        idx = walk_and_index_repo(conn, repo_id, FIXTURE_REPO)

    # Stage 1 assertions (docs, env keys only, docker-compose, OpenAPI)
    s1 = run_stage1_docs(repo_id, idx.all_files)
    assert s1.has_openapi_spec is True
    assert {"DATABASE_URL", "JWT_SECRET", "STRIPE_API_KEY"}.issubset(set(s1.env_keys))
    assert not any("never-ingest" in k for k in s1.env_keys)
    svc_names = {s.name for s in s1.declared_services}
    assert {"api", "frontend", "postgres", "redis"}.issubset(svc_names)
    assert len(s1.declared_endpoints) == 5

    # Stage 2 assertions (routes, auth badges, SQL tables + FK, db_read/db_write, events)
    s2 = run_stage2_static(ws_id, repo_id, "sample_repo", idx.all_files, s1)
    ep_by_key = {(ep.method, ep.path): ep for ep in s2.endpoints}
    assert ("GET", "/health") in ep_by_key
    assert ep_by_key[("GET", "/health")].auth_badge == AuthBadge.PUBLIC
    assert ep_by_key[("GET", "/api/orders")].auth_badge == AuthBadge.JWT
    assert ep_by_key[("POST", "/api/orders")].auth_badge == AuthBadge.JWT
    assert ep_by_key[("GET", "/api/orders/{order_id}")].auth_badge == AuthBadge.JWT
    assert ep_by_key[("GET", "/api/users/{user_id}")].auth_badge == AuthBadge.PUBLIC

    table_names = {t.name for t in s2.tables}
    assert table_names == {"users", "orders"}
    fk_edges = [e for e in s2.edges if e.edge_type == EdgeType.FOREIGN_KEY]
    assert len(fk_edges) == 1
    assert fk_edges[0].source_id.endswith(":db_table:orders")
    assert fk_edges[0].target_id.endswith(":db_table:users")

    db_read_edges = [e for e in s2.edges if e.edge_type == EdgeType.DB_READ]
    db_write_edges = [e for e in s2.edges if e.edge_type == EdgeType.DB_WRITE]
    assert len(db_read_edges) >= 3
    assert any(e.target_id.endswith(":db_table:orders") for e in db_write_edges)

    # Stitcher assertions (frontend -> backend http_call & order.created event_publish)
    stitched_nodes, stitched_edges = stitch_graph(
        ws_id, s2.nodes, s2.edges, s2.endpoints, s2.outbound_calls, s2.event_links
    )
    http_calls = [e for e in stitched_edges if e.edge_type == EdgeType.HTTP_CALL]
    assert len(http_calls) >= 4
    assert any(e.source_id.endswith("frontend/api.ts") and "GET:/api/orders" in e.target_id for e in http_calls)
    assert any(n.node_type == NodeType.EVENT_TOPIC and n.label == "order.created" for n in stitched_nodes)
    assert any(e.edge_type == EdgeType.EVENT_PUBLISH for e in stitched_edges)

    # Drift assertions (stale legacy endpoint, undocumented user profile, auth mismatch)
    drifts = detect_drift(ws_id, [s1], s2.endpoints, s2.tables, s2.orm_tables)
    drift_types = {d.drift_type for d in drifts}
    assert DriftType.STALE_DOC_ENDPOINT in drift_types
    assert DriftType.UNDOCUMENTED_ENDPOINT in drift_types
    assert DriftType.AUTH_MISMATCH in drift_types
    assert any("legacy" in d.title.lower() for d in drifts if d.drift_type == DriftType.STALE_DOC_ENDPOINT)
    assert any("/api/users/" in d.title for d in drifts if d.drift_type == DriftType.UNDOCUMENTED_ENDPOINT)

    # Full pipeline with mocked unreachable gateway -> offline heuristic Stage 3
    mock_gw = AgyGatewayClient()
    monkeypatch.setattr(mock_gw, "check_health", AsyncMock(return_value=False))
    events = []
    stats = asyncio.run(
        run_workspace_analysis(ws_id, force_rebuild=True, on_progress=events.append, gateway=mock_gw)
    )
    assert stats["nodes"] > 0
    assert stats["features"] >= 1
    assert stats["tours"] == 3
    assert events[-1].done is True
    assert events[-1].progress_pct == 100

    # Impact & trace assertions
    with db_session() as conn:
        orders_node = conn.execute(
            "SELECT id FROM graph_nodes WHERE workspace_id = ? AND node_type = 'db_table' AND label = 'orders'",
            (ws_id,),
        ).fetchone()
        assert orders_node is not None
        impact = compute_impact(conn, ws_id, str(orders_node["id"]))
        assert len(impact.upstream_ids) >= 2
        assert len(impact.downstream_ids) >= 1  # FK orders -> users
        assert len(impact.affected_feature_ids) >= 1

        create_ep = conn.execute(
            "SELECT id FROM graph_nodes WHERE workspace_id = ? AND label = 'POST /api/orders'",
            (ws_id,),
        ).fetchone()
        assert create_ep is not None
        trace = trace_request_path(conn, ws_id, str(create_ep["id"]))
        assert len(trace.hops) >= 2
        assert len(trace.highlighted_edge_ids) >= 2
