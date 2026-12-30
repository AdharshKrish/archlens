"""5-tool bounded LLM tool-calling RAG chat loop with FTS5 + Vector RRF fallback."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.analysis.impact import compute_impact, trace_request_path
from app.db import db_session, search_chunks_fts, search_chunks_vector
from app.llm.client import AgyGatewayClient, GatewayError, ToolsUnsupportedError

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 5
MAX_CODE_SLICE_LINES = 150

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_graph",
            "description": "Search graph nodes and indexed docs/code chunks in this workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query text"},
                    "node_type": {
                        "type": "string",
                        "description": "Optional node type filter (e.g., api_endpoint, db_table, service, user_feature)",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_node_neighbors",
            "description": "Return incoming and outgoing edges, neighbor summaries, and linked drift issues for a node.",
            "parameters": {
                "type": "object",
                "properties": {
                    "node_id": {"type": "string", "description": "Exact graph node ID"},
                },
                "required": ["node_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compute_impact",
            "description": "Compute upstream callers, downstream dependencies, and affected end-user features for a node.",
            "parameters": {
                "type": "object",
                "properties": {
                    "node_id": {"type": "string", "description": "Exact graph node ID"},
                },
                "required": ["node_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trace_request_path",
            "description": "Trace forward request/data-flow hops starting from an endpoint or service node.",
            "parameters": {
                "type": "object",
                "properties": {
                    "endpoint_node_id": {"type": "string", "description": "Starting endpoint node ID"},
                },
                "required": ["endpoint_node_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_code_slice",
            "description": "Safely read up to 150 lines from a repository file inside the workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_id": {"type": "string", "description": "Repository ID"},
                    "file_path": {"type": "string", "description": "Relative path inside the repository"},
                    "start_line": {"type": "integer", "description": "1-indexed start line"},
                    "end_line": {"type": "integer", "description": "1-indexed end line (inclusive)"},
                },
                "required": ["repo_id", "file_path", "start_line", "end_line"],
            },
        },
    },
]


def safe_read_repo_slice(
    repo_root: Path | str,
    rel_path: str,
    start_line: int,
    end_line: int,
    max_lines: int = MAX_CODE_SLICE_LINES,
) -> tuple[str, int, int, int]:
    """Read a bounded line slice ensuring resolved path stays strictly inside repo_root."""
    root = Path(repo_root).resolve()
    candidate = (root / rel_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise PermissionError(f"Path traversal blocked for '{rel_path}'.") from exc

    if not candidate.is_file():
        raise FileNotFoundError(f"File not found inside repository: {rel_path}")

    lines = candidate.read_text(encoding="utf-8", errors="ignore").splitlines()
    total = len(lines)
    if total == 0:
        return "", 1, 1, 0

    safe_start = max(1, min(int(start_line), total))
    safe_end = max(safe_start, min(int(end_line), safe_start + max_lines - 1, total))
    slice_text = "\n".join(lines[safe_start - 1 : safe_end])
    return slice_text, safe_start, safe_end, total


def _execute_tool(
    workspace_id: str,
    tool_name: str,
    args: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Execute one of the 5 read-only graph/code tools and return (summary, payload)."""
    with db_session() as conn:
        if tool_name == "search_graph":
            query = str(args.get("query", "")).strip()
            node_type = args.get("node_type")
            like = f"%{query}%"
            if node_type:
                node_rows = conn.execute(
                    """
                    SELECT id, node_type, label, layer, auth_badge, summary, file_path, start_line
                    FROM graph_nodes
                    WHERE workspace_id = ? AND node_type = ?
                      AND (label LIKE ? OR summary LIKE ? OR id LIKE ?)
                    LIMIT 15
                    """,
                    (workspace_id, str(node_type), like, like, like),
                ).fetchall()
            else:
                node_rows = conn.execute(
                    """
                    SELECT id, node_type, label, layer, auth_badge, summary, file_path, start_line
                    FROM graph_nodes
                    WHERE workspace_id = ?
                      AND (label LIKE ? OR summary LIKE ? OR id LIKE ?)
                    LIMIT 15
                    """,
                    (workspace_id, like, like, like),
                ).fetchall()
            chunks = search_chunks_fts(conn, workspace_id, query, limit=6)
            payload = {
                "nodes": [dict(r) for r in node_rows],
                "chunks": [
                    {
                        "repo_id": c["repo_id"],
                        "file_path": c["file_path"],
                        "start_line": c["start_line"],
                        "end_line": c["end_line"],
                        "excerpt": str(c["content"])[:400],
                    }
                    for c in chunks
                ],
            }
            summary = f"Found {len(payload['nodes'])} nodes and {len(payload['chunks'])} chunks for '{query}'."
            return summary, payload

        if tool_name == "get_node_neighbors":
            node_id = str(args.get("node_id", ""))
            node = conn.execute(
                "SELECT * FROM graph_nodes WHERE workspace_id = ? AND id = ?",
                (workspace_id, node_id),
            ).fetchone()
            if node is None:
                return f"Node '{node_id}' not found.", {"error": f"Node '{node_id}' not found."}
            out_edges = conn.execute(
                """
                SELECT e.edge_type, e.label, n.id, n.label AS target_label, n.node_type, n.summary
                FROM graph_edges e
                LEFT JOIN graph_nodes n ON n.id = e.target_id
                WHERE e.workspace_id = ? AND e.source_id = ?
                LIMIT 30
                """,
                (workspace_id, node_id),
            ).fetchall()
            in_edges = conn.execute(
                """
                SELECT e.edge_type, e.label, n.id, n.label AS source_label, n.node_type, n.summary
                FROM graph_edges e
                LEFT JOIN graph_nodes n ON n.id = e.source_id
                WHERE e.workspace_id = ? AND e.target_id = ?
                LIMIT 30
                """,
                (workspace_id, node_id),
            ).fetchall()
            drifts = conn.execute(
                "SELECT drift_type, severity, title, description FROM drift_issues WHERE workspace_id = ? AND node_id = ?",
                (workspace_id, node_id),
            ).fetchall()
            payload = {
                "node": dict(node),
                "outgoing": [dict(r) for r in out_edges],
                "incoming": [dict(r) for r in in_edges],
                "drift_issues": [dict(r) for r in drifts],
            }
            summary = f"{len(payload['incoming'])} incoming, {len(payload['outgoing'])} outgoing, {len(payload['drift_issues'])} drift issues."
            return summary, payload

        if tool_name == "compute_impact":
            node_id = str(args.get("node_id", ""))
            res = compute_impact(conn, workspace_id, node_id)
            summary = (
                f"{len(res.upstream_ids)} upstream, {len(res.downstream_ids)} downstream, "
                f"{len(res.affected_feature_ids)} affected features."
            )
            return summary, res.model_dump()

        if tool_name == "trace_request_path":
            ep_id = str(args.get("endpoint_node_id", ""))
            res = trace_request_path(conn, workspace_id, ep_id)
            summary = f"Traced {len(res.hops)} hop levels across {len(res.visited_node_ids)} nodes."
            return summary, res.model_dump()

        if tool_name == "read_code_slice":
            repo_id = str(args.get("repo_id", ""))
            file_path = str(args.get("file_path", ""))
            start_line = int(args.get("start_line", 1))
            end_line = int(args.get("end_line", start_line + 40))
            repo = conn.execute(
                "SELECT id, local_clone_path FROM repositories WHERE workspace_id = ? AND id = ?",
                (workspace_id, repo_id),
            ).fetchone()
            if repo is None:
                return f"Repository '{repo_id}' not found.", {"error": f"Repository '{repo_id}' not found."}
            try:
                content, s_ln, e_ln, total = safe_read_repo_slice(
                    repo["local_clone_path"], file_path, start_line, end_line
                )
            except (PermissionError, FileNotFoundError) as exc:
                return str(exc), {"error": str(exc)}
            payload = {
                "repo_id": repo_id,
                "file_path": file_path,
                "start_line": s_ln,
                "end_line": e_ln,
                "total_lines": total,
                "content": content,
            }
            return f"Read {file_path}:{s_ln}-{e_ln} ({total} total lines).", payload

    return f"Unknown tool '{tool_name}'.", {"error": f"Unknown tool '{tool_name}'."}


def _build_preloaded_context(workspace_id: str, focused_node_id: str | None) -> str:
    with db_session() as conn:
        ws = conn.execute("SELECT name, description FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        counts = conn.execute(
            "SELECT node_type, COUNT(*) AS cnt FROM graph_nodes WHERE workspace_id = ? GROUP BY node_type",
            (workspace_id,),
        ).fetchall()
        repos = conn.execute(
            "SELECT id, name, source_uri FROM repositories WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
        lines = [
            f"Workspace: {ws['name'] if ws else workspace_id}",
            f"Repositories: {[{'id': r['id'], 'name': r['name']} for r in repos]}",
            f"Node counts: { {r['node_type']: r['cnt'] for r in counts} }",
        ]
        if focused_node_id:
            node = conn.execute(
                "SELECT id, node_type, label, layer, auth_badge, summary, file_path, start_line, end_line "
                "FROM graph_nodes WHERE workspace_id = ? AND id = ?",
                (workspace_id, focused_node_id),
            ).fetchone()
            if node:
                lines.append(f"Focused node: {dict(node)}")
                neighbors = conn.execute(
                    """
                    SELECT edge_type, source_id, target_id, label
                    FROM graph_edges
                    WHERE workspace_id = ? AND (source_id = ? OR target_id = ?)
                    LIMIT 20
                    """,
                    (workspace_id, focused_node_id, focused_node_id),
                ).fetchall()
                lines.append(f"Focused 1-hop edges: {[dict(r) for r in neighbors]}")
    return "\n".join(lines)


def _hybrid_rrf_retrieve(
    workspace_id: str,
    query: str,
    query_embedding: list[float] | None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion over FTS5 and optional vector search."""
    with db_session() as conn:
        fts_hits = search_chunks_fts(conn, workspace_id, query, limit=12)
        vec_hits = (
            search_chunks_vector(conn, workspace_id, query_embedding, limit=12)
            if query_embedding
            else []
        )
    scores: dict[int, float] = {}
    items: dict[int, dict[str, Any]] = {}
    k = 60.0
    for rank, hit in enumerate(fts_hits, start=1):
        cid = int(hit["id"])
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
        items[cid] = hit
    for rank, hit in enumerate(vec_hits, start=1):
        cid = int(hit["id"])
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
        items[cid] = hit
    ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
    return [items[cid] for cid, _ in ranked[:limit]]


def _persist_chat_message(
    workspace_id: str,
    role: str,
    audience: str,
    focused_node_id: str | None,
    content: str,
) -> str:
    msg_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO chat_messages (id, workspace_id, role, audience, focused_node_id, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (msg_id, workspace_id, role, audience, focused_node_id, content, now),
        )
    return msg_id


def _format_sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def stream_chat_response(
    workspace_id: str,
    user_message: str,
    audience: str = "architect",
    focused_node_id: str | None = None,
    gateway: AgyGatewayClient | None = None,
) -> AsyncIterator[str]:
    """Run the 5-tool RAG chat loop and yield SSE frames (tool_call, tool_result, token, done)."""
    client = gateway or AgyGatewayClient()
    _persist_chat_message(workspace_id, "user", audience, focused_node_id, user_message)

    context_summary = _build_preloaded_context(workspace_id, focused_node_id)
    audience_instruction = (
        "Answer as a principal software architect using concrete technical details."
        if audience == "architect"
        else "Answer in clear, plain language for an end user or product stakeholder."
    )
    system_prompt = (
        "You are ArchLens Assistant, grounded strictly in this codebase's verified graph and source files.\n"
        f"{audience_instruction}\n"
        "CITATION RULES (mandatory):\n"
        "- Cite graph nodes strictly as [[node:<node_id>|<Display Label>]].\n"
        "- Cite source files strictly as [[file:<repo_id>:<rel_path>:<start_line>-<end_line>]].\n"
        "Never invent node IDs, endpoints, or line numbers.\n\n"
        f"Pre-loaded Context:\n{context_summary}"
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    final_answer = ""
    use_fallback_rag = False

    for _round in range(MAX_TOOL_ROUNDS):
        try:
            response = await client.complete_with_tools(messages=messages, tools=TOOL_DEFINITIONS)
        except ToolsUnsupportedError:
            logger.info("Tool calling unsupported by upstream model; falling back to single-shot RRF RAG.")
            use_fallback_rag = True
            break
        except GatewayError as exc:
            logger.warning("Gateway error during chat (%s); using local RAG summary fallback.", exc)
            use_fallback_rag = True
            break

        assistant_msg = response.choices[0].message
        tool_calls = getattr(assistant_msg, "tool_calls", None) or []

        if not tool_calls:
            final_answer = (getattr(assistant_msg, "content", None) or "").strip()
            break

        # Append assistant tool call turn
        messages.append(
            {
                "role": "assistant",
                "content": getattr(assistant_msg, "content", None) or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in tool_calls
                ],
            }
        )

        for tc in tool_calls:
            t_name = tc.function.name
            try:
                raw_args = tc.function.arguments
                t_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except (json.JSONDecodeError, TypeError):
                t_args = {}

            yield _format_sse("tool_call", {"tool": t_name, "args": t_args})
            t_summary, t_payload = _execute_tool(workspace_id, t_name, t_args)
            yield _format_sse("tool_result", {"tool": t_name, "summary": t_summary})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": t_name,
                    "content": json.dumps(t_payload, ensure_ascii=False)[:10000],
                }
            )

    if use_fallback_rag or not final_answer:
        query_vecs = await client.embed_texts([user_message])
        q_vec = query_vecs[0] if query_vecs else None
        retrieved = _hybrid_rrf_retrieve(workspace_id, user_message, q_vec, limit=6)
        snippets = "\n\n".join(
            f"[{c.get('repo_id')}:{c.get('file_path')}:{c.get('start_line')}-{c.get('end_line')}]\n"
            f"{str(c.get('content', ''))[:600]}"
            for c in retrieved
        )
        fallback_messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"Relevant indexed excerpts:\n{snippets}\n\nQuestion: {user_message}",
            },
        ]
        try:
            final_answer = await client.complete_text(fallback_messages)
        except GatewayError as exc:
            final_answer = (
                f"LLM gateway is currently unavailable ({exc}). "
                f"Here are the top indexed excerpts matching your query:\n\n{snippets[:1500]}"
            )

    chunk_size = 32
    for idx in range(0, len(final_answer), chunk_size):
        yield _format_sse("token", {"text": final_answer[idx : idx + chunk_size]})

    msg_id = _persist_chat_message(workspace_id, "assistant", audience, focused_node_id, final_answer)
    yield _format_sse("done", {"message_id": msg_id})
