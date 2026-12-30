"""End-to-end analysis pipeline orchestrator emitting SSE progress events."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.analysis.drift import detect_drift
from app.analysis.stage1_docs import Stage1Result, run_stage1_docs
from app.analysis.stage2_static import (
    EventLink,
    ExtractedEndpoint,
    ExtractedTable,
    OrmTableSpec,
    OutboundCall,
    run_stage2_static,
)
from app.analysis.stage3_llm import run_stage3_synthesis
from app.analysis.stitcher import stitch_graph
from app.db import db_session, insert_chunk
from app.ingestion.github_auth import GitHubAppAuthenticator
from app.ingestion.indexer import walk_and_index_repo
from app.llm.client import AgyGatewayClient
from app.models import AnalyzeProgressEvent, GraphEdge, GraphNode

logger = logging.getLogger(__name__)


@dataclass
class AnalysisJobState:
    """In-memory progress state for a running or completed analysis job."""

    job_id: str
    workspace_id: str
    events: list[AnalyzeProgressEvent] = field(default_factory=list)
    done: bool = False
    error: str | None = None
    _subscribers: list[asyncio.Queue[AnalyzeProgressEvent]] = field(default_factory=list)

    def publish(self, event: AnalyzeProgressEvent) -> None:
        self.events.append(event)
        if event.done:
            self.done = True
            self.error = event.error
        for queue in list(self._subscribers):
            queue.put_nowait(event)

    def subscribe(self) -> asyncio.Queue[AnalyzeProgressEvent]:
        queue: asyncio.Queue[AnalyzeProgressEvent] = asyncio.Queue()
        for existing in self.events:
            queue.put_nowait(existing)
        self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[AnalyzeProgressEvent]) -> None:
        if queue in self._subscribers:
            self._subscribers.remove(queue)


_ACTIVE_JOBS: dict[str, AnalysisJobState] = {}


def get_job_state(workspace_id: str) -> AnalysisJobState | None:
    """Return the latest analysis job state for a workspace."""
    return _ACTIVE_JOBS.get(workspace_id)


def start_analysis_job(workspace_id: str, force_rebuild: bool = False) -> AnalysisJobState:
    """Register a job and schedule run_workspace_analysis in the background."""
    job = AnalysisJobState(job_id=str(uuid.uuid4()), workspace_id=workspace_id)
    _ACTIVE_JOBS[workspace_id] = job
    asyncio.create_task(_execute_job(job, force_rebuild=force_rebuild))
    return job


async def _execute_job(job: AnalysisJobState, force_rebuild: bool) -> None:
    try:
        await run_workspace_analysis(
            job.workspace_id,
            force_rebuild=force_rebuild,
            on_progress=job.publish,
        )
    except Exception as exc:
        logger.exception("Analysis failed for workspace %s", job.workspace_id)
        with db_session() as conn:
            conn.execute(
                "UPDATE workspaces SET status = 'error' WHERE id = ?",
                (job.workspace_id,),
            )
        job.publish(
            AnalyzeProgressEvent(
                stage="error",
                progress_pct=100,
                message=f"Analysis failed: {exc}",
                done=True,
                error=str(exc),
            )
        )


def _persist_analysis(
    workspace_id: str,
    nodes: list[GraphNode],
    edges: list[GraphEdge],
    drift_issues: list[Any],
    features: list[Any],
    tours: list[Any],
    chunks: list[dict[str, Any]],
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with db_session() as conn:
        conn.execute("DELETE FROM graph_nodes WHERE workspace_id = ?", (workspace_id,))
        conn.execute("DELETE FROM graph_edges WHERE workspace_id = ?", (workspace_id,))
        conn.execute("DELETE FROM drift_issues WHERE workspace_id = ?", (workspace_id,))
        conn.execute("DELETE FROM user_features WHERE workspace_id = ?", (workspace_id,))
        conn.execute("DELETE FROM guided_tours WHERE workspace_id = ?", (workspace_id,))
        conn.execute("DELETE FROM chunks_fts WHERE workspace_id = ?", (workspace_id,))
        conn.execute("DELETE FROM doc_chunks WHERE workspace_id = ?", (workspace_id,))

        for node in nodes:
            conn.execute(
                """
                INSERT OR REPLACE INTO graph_nodes (
                    id, workspace_id, repo_id, parent_id, node_type, label,
                    layer, summary, auth_badge, file_path, start_line, end_line, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node.id,
                    workspace_id,
                    node.repo_id,
                    node.parent_id,
                    node.node_type.value,
                    node.label,
                    node.layer,
                    node.summary,
                    node.auth_badge.value,
                    node.file_path,
                    node.start_line,
                    node.end_line,
                    json.dumps(node.metadata, ensure_ascii=False),
                ),
            )

        for edge in edges:
            conn.execute(
                """
                INSERT OR REPLACE INTO graph_edges (
                    id, workspace_id, source_id, target_id, edge_type, label, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    edge.id,
                    workspace_id,
                    edge.source_id,
                    edge.target_id,
                    edge.edge_type.value,
                    edge.label,
                    json.dumps(edge.metadata, ensure_ascii=False),
                ),
            )

        for issue in drift_issues:
            conn.execute(
                """
                INSERT INTO drift_issues (
                    id, workspace_id, drift_type, severity, title, description, node_id, doc_ref, code_ref
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    issue.id,
                    workspace_id,
                    issue.drift_type.value,
                    issue.severity.value,
                    issue.title,
                    issue.description,
                    issue.node_id,
                    issue.doc_ref,
                    issue.code_ref,
                ),
            )

        for feat in features:
            conn.execute(
                """
                INSERT INTO user_features (
                    id, workspace_id, node_id, domain, persona, title, summary,
                    how_to_markdown, linked_tech_node_ids_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    feat.id,
                    workspace_id,
                    feat.node_id,
                    feat.domain,
                    feat.persona,
                    feat.title,
                    feat.summary,
                    feat.how_to_markdown,
                    json.dumps(feat.linked_tech_node_ids, ensure_ascii=False),
                ),
            )

        for tour in tours:
            conn.execute(
                """
                INSERT INTO guided_tours (
                    id, workspace_id, title, audience, description, steps_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    tour.id,
                    workspace_id,
                    tour.title,
                    tour.audience,
                    tour.description,
                    json.dumps([s.model_dump() for s in tour.steps], ensure_ascii=False),
                ),
            )

        for ch in chunks:
            insert_chunk(
                conn,
                workspace_id=workspace_id,
                source_kind=ch["source_kind"],
                content=ch["content"],
                repo_id=ch.get("repo_id"),
                node_id=ch.get("node_id"),
                file_path=ch.get("file_path"),
                start_line=ch.get("start_line"),
                end_line=ch.get("end_line"),
                embedding=ch.get("embedding"),
            )

        conn.execute(
            "UPDATE workspaces SET status = 'ready', last_analyzed_at = ? WHERE id = ?",
            (now, workspace_id),
        )


async def run_workspace_analysis(
    workspace_id: str,
    force_rebuild: bool = False,
    on_progress: Any | None = None,
    gateway: AgyGatewayClient | None = None,
) -> dict[str, int]:
    """Run full hybrid analysis (Stage 1, Stage 2, Stitch, Drift, Stage 3) for a workspace."""

    def emit(stage: str, pct: int, message: str, done: bool = False, error: str | None = None) -> None:
        if on_progress is not None:
            on_progress(
                AnalyzeProgressEvent(
                    stage=stage,
                    progress_pct=pct,
                    message=message,
                    done=done,
                    error=error,
                )
            )

    with db_session() as conn:
        ws = conn.execute("SELECT id, name FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if ws is None:
            raise ValueError(f"Workspace '{workspace_id}' not found.")
        repos = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM repositories WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchall()
        ]
        conn.execute("UPDATE workspaces SET status = 'analyzing' WHERE id = ?", (workspace_id,))

    if not repos:
        _persist_analysis(workspace_id, [], [], [], [], [], [])
        emit("done", 100, "No repositories added yet; workspace is ready.", done=True)
        return {"nodes": 0, "edges": 0, "drift": 0, "features": 0, "tours": 0}

    emit("ingestion", 10, f"Syncing and indexing {len(repos)} repository(ies)...")

    stage1_results: list[Stage1Result] = []
    all_nodes: list[GraphNode] = []
    all_edges: list[GraphEdge] = []
    all_endpoints: list[ExtractedEndpoint] = []
    all_tables: list[ExtractedTable] = []
    all_orm_tables: list[OrmTableSpec] = []
    all_outbound: list[OutboundCall] = []
    all_events: list[EventLink] = []
    raw_chunks: list[dict[str, Any]] = []

    for repo in repos:
        repo_id = str(repo["id"])
        repo_name = str(repo["name"])
        target_dir = Path(str(repo["local_clone_path"]))
        if repo["source_type"] == "github":
            auth = GitHubAppAuthenticator(
                app_id=repo.get("github_app_id"),
                pem_path=repo.get("github_pem_path"),
            )
            sha = await asyncio.to_thread(auth.clone_or_pull_repo, repo, target_dir)
            with db_session() as conn:
                conn.execute(
                    "UPDATE repositories SET last_commit_sha = ? WHERE id = ?",
                    (sha, repo_id),
                )

        if not target_dir.is_dir():
            raise FileNotFoundError(f"Repository directory does not exist: {target_dir}")

        with db_session() as conn:
            index_result = walk_and_index_repo(conn, repo_id, target_dir, force_rebuild=force_rebuild)

        emit("stage1_docs", 30, f"Stage 1: Parsing docs & specs for {repo_name}...")
        s1 = run_stage1_docs(repo_id, index_result.all_files)
        stage1_results.append(s1)
        for ch in s1.doc_chunks:
            raw_chunks.append(
                {
                    "repo_id": ch.repo_id,
                    "source_kind": ch.source_kind,
                    "file_path": ch.file_path,
                    "start_line": ch.start_line,
                    "end_line": ch.end_line,
                    "content": ch.content,
                }
            )

        emit("stage2_static", 50, f"Stage 2: Running AST, route/auth & SQL analysis on {repo_name}...")
        s2 = run_stage2_static(workspace_id, repo_id, repo_name, index_result.all_files, s1)
        all_nodes.extend(s2.nodes)
        all_edges.extend(s2.edges)
        all_endpoints.extend(s2.endpoints)
        all_tables.extend(s2.tables)
        all_orm_tables.extend(s2.orm_tables)
        all_outbound.extend(s2.outbound_calls)
        all_events.extend(s2.event_links)
        for ch in s2.code_chunks:
            raw_chunks.append(
                {
                    "repo_id": ch.repo_id,
                    "source_kind": ch.source_kind,
                    "file_path": ch.file_path,
                    "start_line": ch.start_line,
                    "end_line": ch.end_line,
                    "content": ch.content,
                }
            )

    emit("stitch", 65, "Stitching cross-service HTTP, event topic & database edges...")
    stitched_nodes, stitched_edges = stitch_graph(
        workspace_id=workspace_id,
        nodes=all_nodes,
        edges=all_edges,
        endpoints=all_endpoints,
        outbound_calls=all_outbound,
        event_links=all_events,
    )

    emit("drift", 75, "Detecting documentation, auth, and schema drift...")
    drift_issues = detect_drift(
        workspace_id=workspace_id,
        stage1_results=stage1_results,
        code_endpoints=all_endpoints,
        sql_tables=all_tables,
        orm_tables=all_orm_tables,
    )

    emit("stage3_llm", 85, "Stage 3: Synthesizing layers, end-user features & guided tours...")
    client = gateway or AgyGatewayClient()
    stage3 = await run_stage3_synthesis(workspace_id, stitched_nodes, stitched_edges, gateway=client)

    final_nodes = stage3.updated_nodes + stage3.new_nodes
    final_edges = stitched_edges + stage3.new_edges

    # Optional Ollama embeddings (cleanly skipped if disabled or unreachable)
    if raw_chunks:
        texts = [c["content"][:1500] for c in raw_chunks[:120]]
        embeddings = await client.embed_texts(texts)
        if embeddings and len(embeddings) == len(texts):
            for idx, vec in enumerate(embeddings):
                raw_chunks[idx]["embedding"] = vec

    emit("persist", 95, "Saving graph, drift report, features, tours & search index...")
    _persist_analysis(
        workspace_id=workspace_id,
        nodes=final_nodes,
        edges=final_edges,
        drift_issues=drift_issues,
        features=stage3.features,
        tours=stage3.tours,
        chunks=raw_chunks,
    )

    done_msg = (
        f"Analysis complete: {len(final_nodes)} nodes, {len(final_edges)} edges, "
        f"{len(drift_issues)} drift issues, {len(stage3.features)} features."
    )
    if stage3.warning:
        done_msg += f" ({stage3.warning})"
    emit("done", 100, done_msg, done=True)
    return {
        "nodes": len(final_nodes),
        "edges": len(final_edges),
        "drift": len(drift_issues),
        "features": len(stage3.features),
        "tours": len(stage3.tours),
    }
