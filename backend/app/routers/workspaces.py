"""Workspace CRUD, repository ingestion, GitHub App auth test, and analysis SSE routers."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from starlette.datastructures import UploadFile

from app.analysis.pipeline import get_job_state, start_analysis_job
from app.config import settings
from app.db import db_session
from app.ingestion.github_auth import (
    GitHubAppAuthenticator,
    GitHubAuthError,
    parse_github_repo,
    save_private_key_pem,
)
from app.models import (
    AnalyzeRequest,
    AnalyzeTriggerResponse,
    GitHubRepoItem,
    RepoAuthTestResponse,
    RepositoryResponse,
    WorkspaceCreate,
    WorkspaceResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])
github_router = APIRouter(prefix="/api/github", tags=["github"])


@github_router.get("/repos", response_model=list[GitHubRepoItem])
async def list_github_app_repos() -> list[GitHubRepoItem]:
    """List repositories accessible via the server-configured GitHub App."""
    authenticator = GitHubAppAuthenticator()
    try:
        items = await asyncio.to_thread(authenticator.list_accessible_repositories)
    except GitHubAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return [GitHubRepoItem(**item) for item in items]


def _require_workspace(workspace_id: str) -> None:
    with db_session() as conn:
        row = conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found.")


@router.get("", response_model=list[WorkspaceResponse])
def list_workspaces() -> list[WorkspaceResponse]:
    """List all workspaces with their repository counts and status."""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT w.id, w.name, w.description, w.status, w.last_analyzed_at, w.created_at,
                   COUNT(r.id) AS repo_count
            FROM workspaces w
            LEFT JOIN repositories r ON r.workspace_id = w.id
            GROUP BY w.id
            ORDER BY w.created_at DESC
            """
        ).fetchall()
    return [WorkspaceResponse(**dict(row)) for row in rows]


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace(payload: WorkspaceCreate) -> WorkspaceResponse:
    """Create a new ArchLens workspace."""
    ws_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO workspaces (id, name, description, status, created_at)
            VALUES (?, ?, ?, 'idle', ?)
            """,
            (ws_id, payload.name.strip(), payload.description.strip(), now),
        )
    return WorkspaceResponse(
        id=ws_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        status="idle",
        repo_count=0,
        last_analyzed_at=None,
        created_at=now,
    )


def _cleanup_repo_files(repo: object) -> None:
    """Safely remove server-managed GitHub clones and per-repo PEM files."""
    clones_root = settings.clones_dir.resolve()
    secrets_root = settings.secrets_dir.resolve()
    source_type = repo["source_type"]  # type: ignore[index]
    if source_type == "github":
        clone_path = Path(str(repo["local_clone_path"])).resolve()  # type: ignore[index]
        try:
            clone_path.relative_to(clones_root)
            if clone_path.exists():
                shutil.rmtree(clone_path, ignore_errors=True)
        except ValueError:
            logger.warning("Refusing to remove clone outside clones_dir: %s", clone_path)
    pem_path_raw = repo["github_pem_path"]  # type: ignore[index]
    if pem_path_raw and pem_path_raw != "__env__":
        pem_path = Path(str(pem_path_raw)).resolve()
        try:
            pem_path.relative_to(secrets_root)
            if pem_path.is_file():
                pem_path.unlink()
        except ValueError:
            logger.warning("Refusing to remove secret outside secrets_dir: %s", pem_path)


@router.delete("/{workspace_id}")
def delete_workspace(workspace_id: str) -> dict[str, bool]:
    """Delete a workspace along with server-managed clones and secret .pem files."""
    with db_session() as conn:
        row = conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found.")
        repos = conn.execute(
            "SELECT id, source_type, local_clone_path, github_pem_path FROM repositories WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
        conn.execute("DELETE FROM chunks_fts WHERE workspace_id = ?", (workspace_id,))
        conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))

    for repo in repos:
        _cleanup_repo_files(repo)
    return {"deleted": True}


@router.delete("/{workspace_id}/repos/{repo_id}")
def delete_repository(workspace_id: str, repo_id: str) -> dict[str, object]:
    """Remove a single repository from a workspace and clean up its graph rows and files."""
    with db_session() as conn:
        repo = conn.execute(
            """
            SELECT id, source_type, local_clone_path, github_pem_path
            FROM repositories
            WHERE workspace_id = ? AND id = ?
            """,
            (workspace_id, repo_id),
        ).fetchone()
        if repo is None:
            raise HTTPException(
                status_code=404,
                detail=f"Repository '{repo_id}' not found in workspace '{workspace_id}'.",
            )

        node_ids = [
            str(r["id"])
            for r in conn.execute(
                "SELECT id FROM graph_nodes WHERE workspace_id = ? AND repo_id = ?",
                (workspace_id, repo_id),
            ).fetchall()
        ]
        if node_ids:
            placeholders = ",".join("?" for _ in node_ids)
            conn.execute(
                f"DELETE FROM graph_edges WHERE workspace_id = ? AND (source_id IN ({placeholders}) OR target_id IN ({placeholders}))",
                (workspace_id, *node_ids, *node_ids),
            )
            conn.execute(
                f"DELETE FROM drift_issues WHERE workspace_id = ? AND node_id IN ({placeholders})",
                (workspace_id, *node_ids),
            )

        chunk_ids = [
            int(r["id"])
            for r in conn.execute(
                "SELECT id FROM doc_chunks WHERE workspace_id = ? AND repo_id = ?",
                (workspace_id, repo_id),
            ).fetchall()
        ]
        if chunk_ids:
            c_placeholders = ",".join("?" for _ in chunk_ids)
            conn.execute(
                f"DELETE FROM chunks_fts WHERE workspace_id = ? AND chunk_id IN ({c_placeholders})",
                (workspace_id, *chunk_ids),
            )
            conn.execute(
                "DELETE FROM doc_chunks WHERE workspace_id = ? AND repo_id = ?",
                (workspace_id, repo_id),
            )

        conn.execute(
            "DELETE FROM repositories WHERE workspace_id = ? AND id = ?",
            (workspace_id, repo_id),
        )

    _cleanup_repo_files(repo)
    return {"deleted": True, "repo_id": repo_id}


@router.get("/{workspace_id}/repos", response_model=list[RepositoryResponse])
def list_repositories(workspace_id: str) -> list[RepositoryResponse]:
    """List repositories attached to a workspace (never exposes secrets)."""
    _require_workspace(workspace_id)
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM repositories WHERE workspace_id = ? ORDER BY created_at ASC",
            (workspace_id,),
        ).fetchall()
    return [
        RepositoryResponse(
            id=str(r["id"]),
            workspace_id=str(r["workspace_id"]),
            name=str(r["name"]),
            source_type=r["source_type"],
            source_uri=str(r["source_uri"]),
            local_clone_path=str(r["local_clone_path"]),
            auth_mode=r["auth_mode"] or "none",
            github_app_id=r["github_app_id"],
            has_pem=bool(r["github_pem_path"]),
            last_commit_sha=r["last_commit_sha"],
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]


@router.post(
    "/{workspace_id}/repos",
    response_model=RepositoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_repository(workspace_id: str, request: Request) -> RepositoryResponse:
    """Attach a local folder or GitHub repository (JSON or multipart with optional .pem)."""
    _require_workspace(workspace_id)
    content_type = request.headers.get("content-type", "").lower()

    source_type: str = "local"
    source_uri: str = ""
    name: str = ""
    auth_mode: str = "none"
    github_app_id: str | None = None
    pem_bytes: bytes | None = None
    use_env_pem: bool = False

    if "multipart/form-data" in content_type:
        form = await request.form()
        source_type = str(form.get("source_type", "local")).strip().lower()
        source_uri = str(form.get("source_uri", "")).strip()
        name = str(form.get("name", "")).strip()
        auth_mode = str(form.get("auth_mode", "none")).strip().lower()
        raw_app_id = str(form.get("github_app_id", "") or "").strip()
        github_app_id = raw_app_id or None
        use_env_pem = str(form.get("use_env_pem", "")).lower() in ("1", "true", "yes")
        uploaded = form.get("pem_file")
        if isinstance(uploaded, UploadFile):
            pem_bytes = await uploaded.read()
    else:
        body = await request.json()
        source_type = str(body.get("source_type", "local")).strip().lower()
        source_uri = str(body.get("source_uri", "")).strip()
        name = str(body.get("name", "")).strip()
        auth_mode = str(body.get("auth_mode", "none")).strip().lower()
        raw_app_id = str(body.get("github_app_id") or "").strip()
        github_app_id = raw_app_id or None
        use_env_pem = bool(body.get("use_env_pem", False))

    if source_type not in ("local", "github"):
        raise HTTPException(status_code=400, detail="source_type must be 'local' or 'github'.")
    if not source_uri:
        raise HTTPException(status_code=400, detail="source_uri is required.")

    repo_id = str(uuid.uuid4())
    github_pem_path: str | None = None

    if source_type == "local":
        local_path = Path(source_uri).expanduser().resolve()
        if not local_path.is_dir():
            raise HTTPException(status_code=400, detail=f"Local directory not found: {source_uri}")
        local_clone_path = str(local_path)
        source_uri_clean = local_clone_path
        if not name:
            name = local_path.name
        auth_mode = "none"
    else:
        try:
            owner, repo_name = parse_github_repo(source_uri)
        except GitHubAuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        source_uri_clean = f"{owner}/{repo_name}"
        if not name:
            name = repo_name
        local_clone_path = str((settings.clones_dir / workspace_id / repo_id).resolve())

        if auth_mode == "github_app":
            if pem_bytes:
                try:
                    saved = save_private_key_pem(repo_id, pem_bytes)
                except GitHubAuthError as exc:
                    raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
                github_pem_path = str(saved)
            elif use_env_pem or settings.GITHUB_APP_PRIVATE_KEY_PATH:
                github_pem_path = "__env__"
            else:
                raise HTTPException(
                    status_code=400,
                    detail="github_app auth requires uploading a .pem file or configuring GITHUB_APP_PRIVATE_KEY_PATH.",
                )
            if not github_app_id:
                github_app_id = settings.GITHUB_APP_ID.strip() or None
            if not github_app_id:
                raise HTTPException(status_code=400, detail="github_app_id is required for github_app auth.")
        else:
            auth_mode = "none"

    now = datetime.now(timezone.utc).isoformat()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO repositories (
                id, workspace_id, name, source_type, source_uri, local_clone_path,
                auth_mode, github_app_id, github_pem_path, last_commit_sha, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
            """,
            (
                repo_id,
                workspace_id,
                name,
                source_type,
                source_uri_clean,
                local_clone_path,
                auth_mode,
                github_app_id,
                github_pem_path,
                now,
            ),
        )

    return RepositoryResponse(
        id=repo_id,
        workspace_id=workspace_id,
        name=name,
        source_type="local" if source_type == "local" else "github",
        source_uri=source_uri_clean,
        local_clone_path=local_clone_path,
        auth_mode="github_app" if auth_mode == "github_app" else "none",
        github_app_id=github_app_id,
        has_pem=bool(github_pem_path),
        last_commit_sha=None,
        created_at=now,
    )


@router.post("/{workspace_id}/repos/test-auth", response_model=RepoAuthTestResponse)
async def test_repo_auth(workspace_id: str, request: Request) -> RepoAuthTestResponse:
    """Test GitHub App ID + .pem credentials against owner/repo without saving secrets."""
    _require_workspace(workspace_id)
    content_type = request.headers.get("content-type", "").lower()
    source_uri = ""
    app_id = ""
    pem_text: str | None = None

    if "multipart/form-data" in content_type:
        form = await request.form()
        source_uri = str(form.get("source_uri", "")).strip()
        app_id = str(form.get("github_app_id", "") or settings.GITHUB_APP_ID).strip()
        uploaded = form.get("pem_file")
        if isinstance(uploaded, UploadFile):
            raw = await uploaded.read()
            pem_text = raw.decode("utf-8", errors="ignore")
    else:
        body = await request.json()
        source_uri = str(body.get("source_uri", "")).strip()
        app_id = str(body.get("github_app_id") or settings.GITHUB_APP_ID).strip()

    try:
        owner, repo = parse_github_repo(source_uri)
    except GitHubAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    authenticator = GitHubAppAuthenticator(app_id=app_id, private_key_pem=pem_text)
    ok, message, installation_id = await asyncio.to_thread(authenticator.test_auth, owner, repo)
    return RepoAuthTestResponse(
        ok=ok,
        owner=owner,
        repo=repo,
        message=message,
        installation_id=installation_id,
    )


@router.post("/{workspace_id}/analyze", response_model=AnalyzeTriggerResponse)
async def trigger_analysis(
    workspace_id: str,
    payload: AnalyzeRequest = AnalyzeRequest(),
) -> AnalyzeTriggerResponse:
    """Start asynchronous hybrid codebase analysis for a workspace."""
    _require_workspace(workspace_id)
    job = start_analysis_job(workspace_id, force_rebuild=payload.force_rebuild)
    return AnalyzeTriggerResponse(job_id=job.job_id, workspace_id=workspace_id, status="analyzing")


@router.get("/{workspace_id}/analyze/stream")
async def stream_analysis_progress(workspace_id: str) -> StreamingResponse:
    """Fetch-compatible SSE stream emitting analysis progress events."""
    _require_workspace(workspace_id)
    job = get_job_state(workspace_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No active or recent analysis job for this workspace.")

    async def event_gen() -> AsyncIterator[str]:
        queue = job.subscribe()
        try:
            while True:
                event = await asyncio.wait_for(queue.get(), timeout=120.0)
                yield f"data: {event.model_dump_json()}\n\n"
                if event.done:
                    break
        except asyncio.TimeoutError:
            timeout_payload = json.dumps(
                {
                    "stage": "timeout",
                    "progress_pct": 0,
                    "message": "SSE stream timed out waiting for analysis progress.",
                    "done": True,
                    "error": "Stream timeout",
                }
            )
            yield f"data: {timeout_payload}\n\n"
        finally:
            job.unsubscribe(queue)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
