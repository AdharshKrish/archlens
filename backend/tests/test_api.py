"""End-to-end FastAPI TestClient verification covering all REST endpoints, auth, and CORS."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.analysis.pipeline import run_workspace_analysis
from app.config import settings
from app.llm.client import AgyGatewayClient
from app.main import app

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"
TOKEN = "integration-test-secret"
AUTH_HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def test_full_api_lifecycle_auth_and_cors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "ARCHLENS_API_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "CORS_ORIGINS", "https://example.github.io,http://localhost:5173")

    with TestClient(app) as client:
        # 1. Unauthenticated /api/health works; protected endpoint rejects missing token
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["auth_required"] is True
        assert client.get("/api/workspaces").status_code == 401

        # 2. CORS preflight OPTIONS check
        preflight = client.options(
            "/api/workspaces",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"

        # 3. Create workspace + add local fixture repo
        ws_resp = client.post(
            "/api/workspaces",
            json={"name": "Sample App", "description": "E2E API test workspace"},
            headers=AUTH_HEADERS,
        )
        assert ws_resp.status_code == 201
        ws_id = ws_resp.json()["id"]

        repo_resp = client.post(
            f"/api/workspaces/{ws_id}/repos",
            json={"source_type": "local", "source_uri": str(FIXTURE_REPO)},
            headers=AUTH_HEADERS,
        )
        assert repo_resp.status_code == 201
        repo_id = repo_resp.json()["id"]

        # 4. Run workspace analysis deterministically with offline gateway fallback
        offline_gw = AgyGatewayClient()
        monkeypatch.setattr(offline_gw, "check_health", AsyncMock(return_value=False))
        asyncio.run(run_workspace_analysis(ws_id, force_rebuild=True, gateway=offline_gw))

        # 5. Verify graph views
        tech_graph = client.get(
            f"/api/workspaces/{ws_id}/graph?view=technical&sub_view=system",
            headers=AUTH_HEADERS,
        )
        assert tech_graph.status_code == 200
        tech_nodes = tech_graph.json()["nodes"]
        assert len(tech_nodes) >= 6

        erd_graph = client.get(
            f"/api/workspaces/{ws_id}/graph?view=technical&sub_view=erd",
            headers=AUTH_HEADERS,
        )
        assert erd_graph.status_code == 200
        assert {n["label"] for n in erd_graph.json()["nodes"]} == {"users", "orders"}
        assert len(erd_graph.json()["edges"]) == 1

        eu_graph = client.get(
            f"/api/workspaces/{ws_id}/graph?view=end_user&sub_view=features",
            headers=AUTH_HEADERS,
        )
        assert eu_graph.status_code == 200
        assert len(eu_graph.json()["nodes"]) >= 1

        # 6. Verify impact & trace endpoints (node IDs include slashes -> :path route)
        orders_id = next(n["id"] for n in erd_graph.json()["nodes"] if n["label"] == "orders")
        impact = client.get(f"/api/workspaces/{ws_id}/impact/{orders_id}", headers=AUTH_HEADERS)
        assert impact.status_code == 200
        assert len(impact.json()["upstream_ids"]) >= 2

        create_ep_id = next(n["id"] for n in tech_nodes if n["label"] == "POST /api/orders")
        trace = client.get(f"/api/workspaces/{ws_id}/trace/{create_ep_id}", headers=AUTH_HEADERS)
        assert trace.status_code == 200
        assert len(trace.json()["hops"]) >= 2

        # 7. Verify drift, features, tours, search
        drift = client.get(f"/api/workspaces/{ws_id}/drift", headers=AUTH_HEADERS)
        assert drift.status_code == 200
        assert len(drift.json()) >= 2

        features = client.get(f"/api/workspaces/{ws_id}/features", headers=AUTH_HEADERS)
        assert features.status_code == 200
        assert len(features.json()) >= 1

        tours = client.get(f"/api/workspaces/{ws_id}/tours", headers=AUTH_HEADERS)
        assert tours.status_code == 200
        assert len(tours.json()) == 3

        search = client.get(f"/api/workspaces/{ws_id}/search?q=orders", headers=AUTH_HEADERS)
        assert search.status_code == 200
        assert len(search.json()) >= 1

        # 8. Verify file peek + path traversal rejection
        peek = client.get(
            f"/api/workspaces/{ws_id}/files/peek",
            params={"repo_id": repo_id, "path": "schema.sql", "start_line": 1, "end_line": 20},
            headers=AUTH_HEADERS,
        )
        assert peek.status_code == 200
        assert "CREATE TABLE orders" in peek.json()["content"]

        bad_peek = client.get(
            f"/api/workspaces/{ws_id}/files/peek",
            params={"repo_id": repo_id, "path": "../../../etc/passwd"},
            headers=AUTH_HEADERS,
        )
        assert bad_peek.status_code == 403

        # 9. Verify export bundles (markdown & html)
        md_export = client.get(
            f"/api/workspaces/{ws_id}/export/bundle?format=markdown",
            headers=AUTH_HEADERS,
        )
        assert md_export.status_code == 200
        assert "Sample App" in md_export.text
        assert "Drift" in md_export.text

        html_export = client.get(
            f"/api/workspaces/{ws_id}/export/bundle?format=html",
            headers=AUTH_HEADERS,
        )
        assert html_export.status_code == 200
        assert "<!DOCTYPE html>" in html_export.text

        # 10. Verify chat history endpoint & workspace delete
        history = client.get(f"/api/workspaces/{ws_id}/chat/history", headers=AUTH_HEADERS)
        assert history.status_code == 200
        assert history.json() == []

        deleted = client.delete(f"/api/workspaces/{ws_id}", headers=AUTH_HEADERS)
        assert deleted.status_code == 200
        assert deleted.json() == {"deleted": True}
        assert client.get("/api/workspaces", headers=AUTH_HEADERS).json() == []
