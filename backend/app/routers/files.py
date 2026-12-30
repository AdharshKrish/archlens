"""File peek endpoint serving safe line-bounded code slices for the Code Peek Drawer."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from app.chat.rag import safe_read_repo_slice
from app.db import db_session
from app.ingestion.indexer import detect_language
from app.models import FilePeekResponse

router = APIRouter(prefix="/api/workspaces/{workspace_id}/files", tags=["files"])


@router.get("/peek", response_model=FilePeekResponse)
def peek_file(
    workspace_id: str,
    repo_id: str = Query(...),
    path: str = Query(...),
    start_line: int = Query(default=1, ge=1),
    end_line: int = Query(default=120, ge=1),
) -> FilePeekResponse:
    """Return a bounded source code slice strictly contained within the repo root."""
    with db_session() as conn:
        repo = conn.execute(
            "SELECT id, local_clone_path FROM repositories WHERE workspace_id = ? AND id = ?",
            (workspace_id, repo_id),
        ).fetchone()
        if repo is None:
            raise HTTPException(
                status_code=404,
                detail=f"Repository '{repo_id}' not found in workspace '{workspace_id}'.",
            )

    try:
        content, safe_start, safe_end, total = safe_read_repo_slice(
            repo["local_clone_path"],
            path,
            start_line,
            end_line,
            max_lines=300,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    language = detect_language(Path(path)) or "text"
    return FilePeekResponse(
        repo_id=repo_id,
        path=path,
        language=language,
        start_line=safe_start,
        end_line=safe_end,
        total_lines=total,
        content=content,
    )
