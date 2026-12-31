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
    monkeypatch.setattr(settings, "CORS_ORIGINS", "https://archlens.kanini.online,http://localhost:5173")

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
        assert eu_graph.json()["detail"] == "full"
        assert eu_graph.json()["stats"]["visible_groups"] == 0

        # 5b. Verify hierarchical graph modes (overview, expanded_groups, drill_group_id, grouped)
        overview = client.get(
            f"/api/workspaces/{ws_id}/graph?view=technical&sub_view=system&detail=overview",
            headers=AUTH_HEADERS,
        )
        assert overview.status_code == 200
        ov_data = overview.json()
        assert ov_data["detail"] == "overview"
        assert ov_data["stats"]["visible_layers"] >= 1
        assert ov_data["stats"]["visible_groups"] >= 1
        assert ov_data["stats"]["total_leaf_nodes"] >= 4
        ov_nodes = ov_data["nodes"]
        assert any(n["node_type"] == "layer" for n in ov_nodes)
        ov_groups = [n for n in ov_nodes if n["node_type"] == "group"]
        assert len(ov_groups) == ov_data["stats"]["visible_groups"]
        assert len(ov_data["leaf_to_group"]) == ov_data["stats"]["total_leaf_nodes"]
        assert all(n["node_type"] in ("layer", "group") for n in ov_nodes)

        sample_group_id = ov_groups[0]["id"]
        expanded = client.get(
            f"/api/workspaces/{ws_id}/graph?view=technical&sub_view=system&detail=overview"
            f"&expanded_groups={sample_group_id}",
            headers=AUTH_HEADERS,
        )
        assert expanded.status_code == 200
        exp_nodes = expanded.json()["nodes"]
        exp_group = next(n for n in exp_nodes if n["id"] == sample_group_id)
        assert exp_group["metadata"]["is_expanded"] is True
        assert any(n["parent_id"] == sample_group_id for n in exp_nodes)

        drilled = client.get(
            f"/api/workspaces/{ws_id}/graph?view=technical&sub_view=system&detail=overview"
            f"&drill_group_id={sample_group_id}",
            headers=AUTH_HEADERS,
        )
        assert drilled.status_code == 200
        dr_data = drilled.json()
        assert dr_data["drill_group_id"] == sample_group_id
        dr_group = next(n for n in dr_data["nodes"] if n["id"] == sample_group_id)
        assert dr_group["metadata"]["is_drilled"] is True
        assert dr_group["metadata"]["is_expanded"] is True

        grouped = client.get(
            f"/api/workspaces/{ws_id}/graph?view=technical&sub_view=system&detail=grouped",
            headers=AUTH_HEADERS,
        )
        assert grouped.status_code == 200
        gr_data = grouped.json()
        assert gr_data["detail"] == "grouped"
        assert gr_data["stats"]["visible_groups"] >= 1
        assert any(n["node_type"] not in ("layer", "group") for n in gr_data["nodes"])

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

        # 10. Verify chat history endpoint & single-repo removal
        history = client.get(f"/api/workspaces/{ws_id}/chat/history", headers=AUTH_HEADERS)
        assert history.status_code == 200
        assert history.json() == []

        # Missing repo returns 404
        assert (
            client.delete(
                f"/api/workspaces/{ws_id}/repos/nonexistent-repo-id",
                headers=AUTH_HEADERS,
            ).status_code
            == 404
        )
        # Removing the repo cascades its nodes/edges/chunks and leaves workspace intact
        removed_repo = client.delete(
            f"/api/workspaces/{ws_id}/repos/{repo_id}",
            headers=AUTH_HEADERS,
        )
        assert removed_repo.status_code == 200
        assert removed_repo.json() == {"deleted": True, "repo_id": repo_id}
        assert client.get(f"/api/workspaces/{ws_id}/repos", headers=AUTH_HEADERS).json() == []
        remaining_graph = client.get(
            f"/api/workspaces/{ws_id}/graph?view=technical&sub_view=erd",
            headers=AUTH_HEADERS,
        )
        assert remaining_graph.status_code == 200
        assert remaining_graph.json()["nodes"] == []

        # 11. Verify workspace delete
        deleted = client.delete(f"/api/workspaces/{ws_id}", headers=AUTH_HEADERS)
        assert deleted.status_code == 200
        assert deleted.json() == {"deleted": True}
        assert client.get("/api/workspaces", headers=AUTH_HEADERS).json() == []


def test_spa_static_serving_and_api_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><title>ArchLens SPA</title>", encoding="utf-8")
    (dist_dir / "config.json").write_text('{"apiBaseUrl":"","includeCredentials":true}', encoding="utf-8")
    (assets_dir / "app-abc123.js").write_text("console.log('ok');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("top-secret", encoding="utf-8")

    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(settings, "ARCHLENS_API_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "FRONTEND_DIST_DIR", str(dist_dir))

    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "ArchLens SPA" in root.text
        assert root.headers.get("cache-control") == "no-store"

        cfg = client.get("/config.json")
        assert cfg.status_code == 200
        assert cfg.json()["apiBaseUrl"] == ""
        assert cfg.headers.get("cache-control") == "no-store"

        asset = client.get("/assets/app-abc123.js")
        assert asset.status_code == 200
        assert "immutable" in asset.headers.get("cache-control", "")

        missing_asset = client.get("/assets/does-not-exist.js")
        assert missing_asset.status_code == 404

        missing_api = client.get("/api/nonexistent", headers=AUTH_HEADERS)
        assert missing_api.status_code == 404
        assert "application/json" in missing_api.headers.get("content-type", "")

        spa_fallback = client.get("/some/client/route")
        assert spa_fallback.status_code == 200
        assert "ArchLens SPA" in spa_fallback.text

        traversal = client.get("/%2e%2e/secret.txt")
        assert traversal.status_code in (403, 404)
        assert "top-secret" not in traversal.text


def test_cf_access_jwt_verification_and_bearer_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    from types import SimpleNamespace

    import jwt as pyjwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from app import auth as auth_mod

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    team = "example.cloudflareaccess.com"
    aud = "test-aud-tag-123"

    class _FakeJWKClient:
        def get_signing_key_from_jwt(self, _token: str) -> SimpleNamespace:
            return SimpleNamespace(key=public_key)

    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(settings, "ARCHLENS_API_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "CF_ACCESS_TEAM_DOMAIN", team)
    monkeypatch.setattr(settings, "CF_ACCESS_AUD", aud)
    monkeypatch.setattr(auth_mod, "_get_jwk_client", lambda _url: _FakeJWKClient())

    now = int(time.time())
    valid_jwt = pyjwt.encode(
        {"aud": aud, "iss": f"https://{team}", "iat": now, "exp": now + 300, "email": "admin@example.com"},
        private_key,
        algorithm="RS256",
    )
    wrong_aud_jwt = pyjwt.encode(
        {"aud": "other-aud", "iss": f"https://{team}", "iat": now, "exp": now + 300},
        private_key,
        algorithm="RS256",
    )
    expired_jwt = pyjwt.encode(
        {"aud": aud, "iss": f"https://{team}", "iat": now - 600, "exp": now - 10},
        private_key,
        algorithm="RS256",
    )

    with TestClient(app) as client:
        # Missing both CF JWT and Bearer -> 401
        assert client.get("/api/auth/verify").status_code == 401
        # Valid CF Access JWT -> 200 (no Bearer token needed!)
        assert client.get("/api/auth/verify", headers={"Cf-Access-Jwt-Assertion": valid_jwt}).status_code == 200
        # Wrong audience -> 401
        assert client.get("/api/auth/verify", headers={"Cf-Access-Jwt-Assertion": wrong_aud_jwt}).status_code == 401
        # Expired JWT -> 401
        assert client.get("/api/auth/verify", headers={"Cf-Access-Jwt-Assertion": expired_jwt}).status_code == 401
        # Bearer token still works for local/CLI scripts
        assert client.get("/api/auth/verify", headers=AUTH_HEADERS).status_code == 200
