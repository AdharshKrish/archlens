"""Tool-calling RAG chat SSE endpoint and chat history router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.chat.rag import stream_chat_response
from app.db import db_session
from app.models import ChatMessageRecord, ChatRequest

router = APIRouter(prefix="/api/workspaces/{workspace_id}/chat", tags=["chat"])


@router.post("")
async def post_chat(workspace_id: str, payload: ChatRequest) -> StreamingResponse:
    """Stream tool-calling RAG chat responses via fetch-compatible SSE."""
    with db_session() as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if ws is None:
            raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found.")

    return StreamingResponse(
        stream_chat_response(
            workspace_id=workspace_id,
            user_message=payload.message,
            audience=payload.audience,
            focused_node_id=payload.focused_node_id,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/history", response_model=list[ChatMessageRecord])
def get_chat_history(workspace_id: str) -> list[ChatMessageRecord]:
    """Return prior chat messages persisted for the workspace."""
    with db_session() as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if ws is None:
            raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found.")
        rows = conn.execute(
            "SELECT * FROM chat_messages WHERE workspace_id = ? ORDER BY created_at ASC",
            (workspace_id,),
        ).fetchall()
    return [
        ChatMessageRecord(
            id=str(r["id"]),
            workspace_id=str(r["workspace_id"]),
            role=r["role"],
            audience=r["audience"],
            focused_node_id=r["focused_node_id"],
            content=str(r["content"]),
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]
