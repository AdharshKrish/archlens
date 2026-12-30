"""Tests for the 5-tool RAG chat loop, SSE event ordering, and path-traversal security."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.analysis.pipeline import run_workspace_analysis
from app.chat.rag import safe_read_repo_slice, stream_chat_response
from app.config import settings
from app.db import db_session, init_db
from app.llm.client import AgyGatewayClient, ToolsUnsupportedError

FIXTURE_REPO = Path(__file__).parent / "fixtures" / "sample_repo"


def _parse_sse(raw_chunks: list[str]) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    joined = "".join(raw_chunks)
    for block in joined.split("\n\n"):
        if not block.strip():
            continue
        ev_name = "message"
        ev_data = "{}"
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                ev_data = line.removeprefix("data:").strip()
        events.append((ev_name, json.loads(ev_data)))
    return events


def test_safe_read_repo_slice_blocks_traversal() -> None:
    content, start, end, total = safe_read_repo_slice(FIXTURE_REPO, "backend/main.py", 1, 5)
    assert start == 1
    assert end == 5
    assert total > 5
    assert "FastAPI" in content

    with pytest.raises(PermissionError):
        safe_read_repo_slice(FIXTURE_REPO, "../../etc/passwd", 1, 5)


def test_chat_tool_calling_loop_executes_impact_and_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    init_db()

    ws_id = "ws-chat-12345678"
    repo_id = "repo-chat-123456"
    with db_session() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, name, created_at) VALUES (?, 'ChatDemo', '2026-01-01T00:00:00Z')",
            (ws_id,),
        )
        conn.execute(
            """
            INSERT INTO repositories (id, workspace_id, name, source_type, source_uri, local_clone_path, created_at)
            VALUES (?, ?, 'sample_repo', 'local', ?, ?, '2026-01-01T00:00:00Z')
            """,
            (repo_id, ws_id, str(FIXTURE_REPO), str(FIXTURE_REPO)),
        )

    offline_gw = AgyGatewayClient()
    monkeypatch.setattr(offline_gw, "check_health", AsyncMock(return_value=False))
    asyncio.run(run_workspace_analysis(ws_id, force_rebuild=True, gateway=offline_gw))

    with db_session() as conn:
        orders_id = str(
            conn.execute(
                "SELECT id FROM graph_nodes WHERE workspace_id = ? AND label = 'orders'",
                (ws_id,),
            ).fetchone()["id"]
        )

    tool_resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="",
                    tool_calls=[
                        SimpleNamespace(
                            id="call_1",
                            function=SimpleNamespace(
                                name="compute_impact",
                                arguments=json.dumps({"node_id": orders_id}),
                            ),
                        ),
                        SimpleNamespace(
                            id="call_2",
                            function=SimpleNamespace(
                                name="read_code_slice",
                                arguments=json.dumps(
                                    {
                                        "repo_id": repo_id,
                                        "file_path": "backend/main.py",
                                        "start_line": 1,
                                        "end_line": 20,
                                    }
                                ),
                            ),
                        ),
                    ],
                )
            )
        ]
    )
    final_resp = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=(
                        f"Modifying [[node:{orders_id}|orders]] affects endpoints "
                        f"defined in [[file:{repo_id}:backend/main.py:1-20]]."
                    ),
                    tool_calls=[],
                )
            )
        ]
    )

    mock_gw = AgyGatewayClient()
    mock_gw.complete_with_tools = AsyncMock(side_effect=[tool_resp, final_resp])  # type: ignore[method-assign]

    async def collect() -> list[str]:
        chunks: list[str] = []
        async for chunk in stream_chat_response(
            workspace_id=ws_id,
            user_message="What breaks if I change the orders table?",
            audience="architect",
            focused_node_id=orders_id,
            gateway=mock_gw,
        ):
            chunks.append(chunk)
        return chunks

    events = _parse_sse(asyncio.run(collect()))
    event_names = [name for name, _ in events]
    assert event_names.count("tool_call") == 2
    assert event_names.count("tool_result") == 2
    assert "token" in event_names
    assert event_names[-1] == "done"

    tool_calls = [payload["tool"] for name, payload in events if name == "tool_call"]
    assert tool_calls == ["compute_impact", "read_code_slice"]

    tool_results = [str(payload["summary"]) for name, payload in events if name == "tool_result"]
    assert "upstream" in tool_results[0]
    assert "backend/main.py:1-20" in tool_results[1]

    full_text = "".join(str(payload["text"]) for name, payload in events if name == "token")
    assert f"[[node:{orders_id}|orders]]" in full_text
    assert f"[[file:{repo_id}:backend/main.py:1-20]]" in full_text


def test_chat_falls_back_on_tools_unsupported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "DATA_DIR", str(tmp_path))
    init_db()

    ws_id = "ws-fb-1234567890"
    repo_id = "repo-fb-12345678"
    with db_session() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, name, created_at) VALUES (?, 'FallbackDemo', '2026-01-01T00:00:00Z')",
            (ws_id,),
        )
        conn.execute(
            """
            INSERT INTO repositories (id, workspace_id, name, source_type, source_uri, local_clone_path, created_at)
            VALUES (?, ?, 'sample_repo', 'local', ?, ?, '2026-01-01T00:00:00Z')
            """,
            (repo_id, ws_id, str(FIXTURE_REPO), str(FIXTURE_REPO)),
        )

    offline_gw = AgyGatewayClient()
    monkeypatch.setattr(offline_gw, "check_health", AsyncMock(return_value=False))
    asyncio.run(run_workspace_analysis(ws_id, force_rebuild=True, gateway=offline_gw))

    mock_gw = AgyGatewayClient()
    mock_gw.complete_with_tools = AsyncMock(side_effect=ToolsUnsupportedError("tools not supported"))  # type: ignore[method-assign]
    mock_gw.complete_text = AsyncMock(return_value="Fallback RAG answer about orders.")  # type: ignore[method-assign]

    async def collect() -> list[str]:
        chunks: list[str] = []
        async for chunk in stream_chat_response(
            workspace_id=ws_id,
            user_message="How do orders work?",
            audience="end_user",
            gateway=mock_gw,
        ):
            chunks.append(chunk)
        return chunks

    events = _parse_sse(asyncio.run(collect()))
    text = "".join(str(payload["text"]) for name, payload in events if name == "token")
    assert "Fallback RAG answer" in text
    assert events[-1][0] == "done"
