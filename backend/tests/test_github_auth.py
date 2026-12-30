"""Phase 1 tests: GitHub App RS256 JWT, mocked token exchange, gh CLI injection, and Bearer auth."""

from __future__ import annotations

import stat
import subprocess
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.config import settings
from app.db import db_session, init_db, insert_chunk, search_chunks_fts, search_chunks_vector
from app.ingestion.github_auth import (
    GitHubAppAuthenticator,
    GitHubAuthError,
    parse_github_repo,
    save_private_key_pem,
)
from app.ingestion.indexer import walk_and_index_repo
from app.main import app


@pytest.fixture(scope="module")
def ephemeral_rsa_keypair() -> tuple[str, str]:
    """Generate an ephemeral 2048-bit RSA keypair in PEM format for testing."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_pem, public_pem


def test_mint_jwt_rs256_claims(ephemeral_rsa_keypair: tuple[str, str]) -> None:
    private_pem, public_pem = ephemeral_rsa_keypair
    before = int(time.time())
    token = GitHubAppAuthenticator.mint_jwt("123456", private_pem)
    after = int(time.time())

    decoded = jwt.decode(token, public_pem, algorithms=["RS256"])
    assert decoded["iss"] == "123456"
    assert before - 65 <= decoded["iat"] <= after - 55
    assert before + 535 <= decoded["exp"] <= after + 545


def test_parse_github_repo_variants() -> None:
    assert parse_github_repo("octocat/hello-world") == ("octocat", "hello-world")
    assert parse_github_repo("https://github.com/octocat/hello-world.git") == (
        "octocat",
        "hello-world",
    )
    assert parse_github_repo("https://github.com/octocat/hello-world/") == (
        "octocat",
        "hello-world",
    )
    assert parse_github_repo("git@github.com:octocat/hello-world.git") == (
        "octocat",
        "hello-world",
    )
    with pytest.raises(GitHubAuthError):
        parse_github_repo("not a valid repo")


def test_get_installation_token_mocked_success(ephemeral_rsa_keypair: tuple[str, str]) -> None:
    private_pem, public_pem = ephemeral_rsa_keypair
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        auth_header = request.headers.get("Authorization", "")
        assert auth_header.startswith("Bearer ")
        raw_jwt = auth_header.removeprefix("Bearer ")
        claims = jwt.decode(raw_jwt, public_pem, algorithms=["RS256"])
        assert claims["iss"] == "998877"

        if request.method == "GET" and request.url.path == "/repos/acme/private-api/installation":
            return httpx.Response(200, json={"id": 4242})
        if (
            request.method == "POST"
            and request.url.path == "/app/installations/4242/access_tokens"
        ):
            return httpx.Response(201, json={"token": "ghs_mock_installation_token_123"})
        return httpx.Response(404, json={"message": "Not Found"})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as mock_client:
        auth = GitHubAppAuthenticator(
            app_id="998877",
            private_key_pem=private_pem,
            http_client=mock_client,
        )
        token = auth.get_installation_token("acme", "private-api")

    assert token == "ghs_mock_installation_token_123"
    assert len(seen_requests) == 2


def test_get_installation_token_error_paths(ephemeral_rsa_keypair: tuple[str, str]) -> None:
    private_pem, _ = ephemeral_rsa_keypair

    def not_installed(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    with httpx.Client(transport=httpx.MockTransport(not_installed)) as mock_client:
        auth = GitHubAppAuthenticator(
            app_id="1234",
            private_key_pem=private_pem,
            http_client=mock_client,
        )
        with pytest.raises(GitHubAuthError) as exc_info:
            auth.get_installation_token("acme", "missing-repo")
        assert exc_info.value.status_code == 403
        assert "not installed" in str(exc_info.value).lower()

    def bad_jwt(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Bad credentials"})

    with httpx.Client(transport=httpx.MockTransport(bad_jwt)) as mock_client:
        auth = GitHubAppAuthenticator(
            app_id="1234",
            private_key_pem=private_pem,
            http_client=mock_client,
        )
        with pytest.raises(GitHubAuthError) as exc_info:
            auth.get_installation_token("acme", "repo")
        assert exc_info.value.status_code == 403


def test_save_private_key_pem_permissions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ephemeral_rsa_keypair: tuple[str, str],
) -> None:
    private_pem, _ = ephemeral_rsa_keypair
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))

    saved_path = save_private_key_pem("repo_abc123", private_pem.encode("utf-8"))
    assert saved_path.is_file()
    mode = stat.S_IMODE(saved_path.stat().st_mode)
    assert mode == 0o600

    with pytest.raises(GitHubAuthError):
        save_private_key_pem("repo_bad", b"not a pem key")


def test_clone_and_pull_injects_gh_token(
    tmp_path: Path,
    ephemeral_rsa_keypair: tuple[str, str],
) -> None:
    private_pem, _ = ephemeral_rsa_keypair
    recorded_calls: list[tuple[list[str], dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"id": 77})
        return httpx.Response(201, json={"token": "ghs_injected_secret"})

    def fake_run(
        cmd: list[str],
        env: dict[str, str],
        capture_output: bool,
        text: bool,
        check: bool,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        assert capture_output is True
        assert text is True
        assert check is False
        assert timeout > 0
        recorded_calls.append((cmd, env))
        stdout = "deadbeef1234567890\n" if "rev-parse" in cmd else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    repo_record: dict[str, Any] = {
        "source_uri": "acme/private-service",
        "auth_mode": "github_app",
        "github_app_id": "555",
    }

    clone_dir = tmp_path / "repo_clone"
    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as mock_client,
        patch("app.ingestion.github_auth.subprocess.run", side_effect=fake_run),
    ):
        auth = GitHubAppAuthenticator(
            app_id="555",
            private_key_pem=private_pem,
            http_client=mock_client,
        )
        sha = auth.clone_or_pull_repo(repo_record, clone_dir)

    assert sha == "deadbeef1234567890"
    assert recorded_calls[0][0][:4] == ["gh", "repo", "clone", "acme/private-service"]
    assert recorded_calls[0][0][-3:] == ["--", "--depth", "1"]
    assert recorded_calls[0][1]["GH_TOKEN"] == "ghs_injected_secret"
    assert recorded_calls[0][1]["GIT_TERMINAL_PROMPT"] == "0"

    (clone_dir / ".git").mkdir(parents=True)
    recorded_calls.clear()
    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as mock_client,
        patch("app.ingestion.github_auth.subprocess.run", side_effect=fake_run),
    ):
        auth = GitHubAppAuthenticator(
            app_id="555",
            private_key_pem=private_pem,
            http_client=mock_client,
        )
        sha_pull = auth.clone_or_pull_repo(repo_record, clone_dir)

    assert sha_pull == "deadbeef1234567890"
    assert "fetch" in recorded_calls[0][0]
    assert "reset" in recorded_calls[1][0]
    assert recorded_calls[0][1]["GH_TOKEN"] == "ghs_injected_secret"
    assert recorded_calls[0][1]["GIT_TERMINAL_PROMPT"] == "0"


def test_bearer_auth_and_health_endpoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "ARCHLENS_API_TOKEN", "super-secret-token")

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["auth_required"] is True
        assert isinstance(body["gh_cli_available"], bool)
        assert isinstance(body["sqlite_vec_available"], bool)
        assert isinstance(body["agy_gateway_reachable"], bool)
        assert isinstance(body["llm_configured"], bool)

        missing = client.get("/api/auth/verify")
        assert missing.status_code == 401

        wrong = client.get(
            "/api/auth/verify",
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert wrong.status_code == 401

        valid = client.get(
            "/api/auth/verify",
            headers={"Authorization": "Bearer super-secret-token"},
        )
        assert valid.status_code == 200
        assert valid.json() == {"authenticated": True}


def test_db_fts_vector_and_incremental_indexer(tmp_path: Path) -> None:
    db_file = tmp_path / "test_archlens.db"
    init_db(db_file)

    repo_dir = tmp_path / "sample"
    repo_dir.mkdir()
    (repo_dir / "main.py").write_text("print('hello archlens')\n", encoding="utf-8")
    (repo_dir / "node_modules").mkdir()
    (repo_dir / "node_modules" / "ignored.js").write_text("module.exports = {}\n", encoding="utf-8")
    (repo_dir / ".env").write_text("SECRET=should_be_skipped\n", encoding="utf-8")

    with db_session(db_file) as conn:
        conn.execute(
            "INSERT INTO workspaces (id, name, created_at) VALUES ('ws1', 'Demo', '2026-01-01T00:00:00Z')"
        )
        conn.execute(
            """
            INSERT INTO repositories (id, workspace_id, name, source_type, source_uri, local_clone_path, created_at)
            VALUES ('r1', 'ws1', 'sample', 'local', ?, ?, '2026-01-01T00:00:00Z')
            """,
            (str(repo_dir), str(repo_dir)),
        )
        first_idx = walk_and_index_repo(conn, "r1", repo_dir)
        assert [f.rel_path for f in first_idx.all_files] == ["main.py"]
        assert [f.rel_path for f in first_idx.changed_files] == ["main.py"]

        second_idx = walk_and_index_repo(conn, "r1", repo_dir)
        assert second_idx.changed_files == []

        insert_chunk(
            conn,
            workspace_id="ws1",
            repo_id="r1",
            source_kind="code",
            file_path="main.py",
            start_line=1,
            end_line=1,
            content="Order checkout endpoint using JWT authentication",
            embedding=[1.0, 0.0, 0.0, 0.0],
        )
        fts_hits = search_chunks_fts(conn, "ws1", "checkout")
        assert len(fts_hits) == 1

        vec_hits = search_chunks_vector(conn, "ws1", [0.9, 0.1, 0.0, 0.0])
        assert len(vec_hits) == 1
        assert vec_hits[0]["similarity"] > 0.9
