"""Multi-repo and cross-layer HTTP, event topic, and DB edge stitcher."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from app.analysis.stage2_static import EventLink, ExtractedEndpoint, OutboundCall
from app.models import AuthBadge, EdgeType, GraphEdge, GraphNode, NodeType

_PARAM_PATTERNS = (
    re.compile(r"\$\{[^}]+\}"),
    re.compile(r"<(?:[a-zA-Z_]+:)?[^>]+>"),
    re.compile(r"\{[^}]+\}"),
    re.compile(r":[A-Za-z_][A-Za-z0-9_]*"),
)


def normalize_path(raw_path: str) -> str:
    """Normalize HTTP path parameters (:id, {id}, <int:id>, ${id}) to {param}."""
    cleaned = raw_path.strip()
    if cleaned.startswith(("http://", "https://")):
        cleaned = urlparse(cleaned).path or "/"
    cleaned = cleaned.split("?", 1)[0].split("#", 1)[0]
    for pattern in _PARAM_PATTERNS:
        cleaned = pattern.sub("{param}", cleaned)
    cleaned = re.sub(r"/{2,}", "/", cleaned)
    if not cleaned.startswith("/"):
        cleaned = "/" + cleaned
    if len(cleaned) > 1 and cleaned.endswith("/"):
        cleaned = cleaned.rstrip("/")
    return cleaned


def _is_external_url(url: str) -> str | None:
    if not url.startswith(("http://", "https://")):
        return None
    host = (urlparse(url).hostname or "").lower()
    if not host or host in ("localhost", "127.0.0.1", "0.0.0.0"):
        return None
    return host


def stitch_graph(
    workspace_id: str,
    nodes: list[GraphNode],
    edges: list[GraphEdge],
    endpoints: list[ExtractedEndpoint],
    outbound_calls: list[OutboundCall],
    event_links: list[EventLink],
) -> tuple[list[GraphNode], list[GraphEdge]]:
    """Link outbound HTTP calls, event topics, and external hosts across services/repos."""
    prefix = workspace_id[:8]
    node_map: dict[str, GraphNode] = {n.id: n for n in nodes}
    edge_map: dict[str, GraphEdge] = {e.id: e for e in edges}

    endpoint_index: dict[tuple[str, str], list[ExtractedEndpoint]] = {}
    for ep in endpoints:
        norm = normalize_path(ep.path)
        endpoint_index.setdefault((ep.method.upper(), norm), []).append(ep)

    for call in outbound_calls:
        norm_target = normalize_path(call.target_url)
        matched = endpoint_index.get((call.method.upper(), norm_target), [])
        if matched:
            for target_ep in matched:
                if target_ep.node_id == call.source_node_id:
                    continue
                is_cross_repo = target_ep.repo_id != call.repo_id
                edge_type = EdgeType.CROSS_REPO_CALL if is_cross_repo else EdgeType.HTTP_CALL
                edge_id = f"{prefix}:{edge_type.value}:{call.source_node_id}:{target_ep.node_id}"
                edge_map[edge_id] = GraphEdge(
                    id=edge_id,
                    workspace_id=workspace_id,
                    source_id=call.source_node_id,
                    target_id=target_ep.node_id,
                    edge_type=edge_type,
                    label=f"{call.method} {norm_target}",
                    metadata={
                        "file_path": call.file_path,
                        "line": call.line,
                        "cross_repo": is_cross_repo,
                    },
                )
        else:
            ext_host = _is_external_url(call.target_url)
            if ext_host:
                host_slug = re.sub(r"[^a-z0-9]+", "_", ext_host).strip("_")
                ext_id = f"{prefix}:external_service:{host_slug}"
                if ext_id not in node_map:
                    node_map[ext_id] = GraphNode(
                        id=ext_id,
                        workspace_id=workspace_id,
                        repo_id=call.repo_id,
                        node_type=NodeType.EXTERNAL_SERVICE,
                        label=ext_host,
                        layer="external",
                        summary=f"External HTTP host: {ext_host}",
                        auth_badge=AuthBadge.UNKNOWN,
                        metadata={"host": ext_host, "egress": True},
                    )
                edge_id = f"{prefix}:http_egress:{call.source_node_id}:{ext_id}"
                edge_map[edge_id] = GraphEdge(
                    id=edge_id,
                    workspace_id=workspace_id,
                    source_id=call.source_node_id,
                    target_id=ext_id,
                    edge_type=EdgeType.HTTP_CALL,
                    label=f"{call.method} {ext_host}",
                    metadata={"egress": True, "file_path": call.file_path, "line": call.line},
                )

    for link in event_links:
        topic_slug = re.sub(r"[^a-z0-9_.-]+", "_", link.topic.lower()).strip("_")
        topic_node_id = f"{prefix}:event_topic:{topic_slug}"
        if topic_node_id not in node_map:
            node_map[topic_node_id] = GraphNode(
                id=topic_node_id,
                workspace_id=workspace_id,
                repo_id=link.repo_id,
                node_type=NodeType.EVENT_TOPIC,
                label=link.topic,
                layer="data",
                summary=f"Event topic '{link.topic}'",
                metadata={"topic": link.topic},
            )
        if link.direction == "publish":
            edge_id = f"{prefix}:event_pub:{link.source_node_id}:{topic_node_id}"
            edge_map[edge_id] = GraphEdge(
                id=edge_id,
                workspace_id=workspace_id,
                source_id=link.source_node_id,
                target_id=topic_node_id,
                edge_type=EdgeType.EVENT_PUBLISH,
                label=f"pub {link.topic}",
                metadata={"file_path": link.file_path, "line": link.line},
            )
        else:
            edge_id = f"{prefix}:event_sub:{topic_node_id}:{link.source_node_id}"
            edge_map[edge_id] = GraphEdge(
                id=edge_id,
                workspace_id=workspace_id,
                source_id=topic_node_id,
                target_id=link.source_node_id,
                edge_type=EdgeType.EVENT_CONSUME,
                label=f"sub {link.topic}",
                metadata={"file_path": link.file_path, "line": link.line},
            )

    return list(node_map.values()), list(edge_map.values())
