"""Deterministic query-time hierarchical graph aggregation for ArchLens.

Transforms flat workspace nodes and edges into a clean 3-tier hierarchy:
  canonical layer (<= 5) -> smart cluster group (<= 8 per layer) -> leaf node
with automatic edge roll-up, sub-view filtering, expand/collapse state, and
drill-in isolation. No database migrations or LLM calls required.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Literal

from app.models import AuthBadge, EdgeType, GraphEdge, GraphNode, GraphStats, NodeType

CANONICAL_LAYERS: tuple[tuple[str, str], ...] = (
    ("presentation", "Presentation / UI"),
    ("api", "API & Entrypoints"),
    ("business", "Business Logic"),
    ("data", "Data & Storage"),
    ("external", "External & Integrations"),
)
LAYER_ORDER: dict[str, int] = {key: idx for idx, (key, _) in enumerate(CANONICAL_LAYERS)}
LAYER_LABELS: dict[str, str] = dict(CANONICAL_LAYERS)

MAX_GROUPS_PER_LAYER = 8

_DATA_PATH_RE = re.compile(r"(?:^|/)(?:db|models|migrations|schema|sql|repositories)(?:/|\.|$)")
_API_PATH_RE = re.compile(r"(?:^|/)(?:routers|routes|controllers|handlers|endpoints|api)(?:/|\.|$)")
_PRESENTATION_PREFIXES: tuple[str, ...] = (
    "frontend/",
    "web/",
    "ui/",
    "mobile/",
    "client/",
    "src/components/",
    "src/pages/",
    "src/views/",
)
_PRESENTATION_SUFFIXES: tuple[str, ...] = (".tsx", ".jsx", ".vue")
_BOILERPLATE_PREFIXES: tuple[str, ...] = (
    "src/",
    "app/",
    "backend/",
    "frontend/",
    "packages/",
    "internal/",
    "cmd/",
    "lib/",
)
_HTTP_METHOD_RE = re.compile(r"^(?:GET|POST|PUT|PATCH|DELETE|OPTIONS|HEAD|WS|ANY)\s+", re.IGNORECASE)
_SLUG_INVALID_RE = re.compile(r"[^a-z0-9_-]+")
_MULTI_UNDERSCORE_RE = re.compile(r"_+")

_RUNTIME_EDGE_TYPES: frozenset[EdgeType] = frozenset(
    {
        EdgeType.HTTP_CALL,
        EdgeType.CROSS_REPO_CALL,
        EdgeType.EVENT_PUBLISH,
        EdgeType.EVENT_CONSUME,
        EdgeType.DB_READ,
        EdgeType.DB_WRITE,
    }
)
_TECHNICAL_SYSTEM_EDGE_TYPES: frozenset[EdgeType] = frozenset(
    {
        EdgeType.HTTP_CALL,
        EdgeType.CROSS_REPO_CALL,
        EdgeType.EVENT_PUBLISH,
        EdgeType.EVENT_CONSUME,
        EdgeType.DB_READ,
        EdgeType.DB_WRITE,
        EdgeType.FOREIGN_KEY,
        EdgeType.IMPORTS,
    }
)
_EXCLUDED_NON_TECH_TYPES: frozenset[NodeType] = frozenset(
    {
        NodeType.USER_FEATURE,
        NodeType.JOURNEY_STEP,
        NodeType.LAYER,
        NodeType.GROUP,
    }
)
_WRAPPER_CHILD_TYPES: frozenset[NodeType] = frozenset(
    {
        NodeType.MODULE,
        NodeType.SERVICE,
        NodeType.REPO,
        NodeType.LAYER,
    }
)
_DATA_FLOW_NODE_TYPES: frozenset[NodeType] = frozenset(
    {
        NodeType.API_ENDPOINT,
        NodeType.EVENT_TOPIC,
        NodeType.DB_TABLE,
        NodeType.EXTERNAL_SERVICE,
    }
)
_API_PRIMARY_NODE_TYPES: frozenset[NodeType] = frozenset(
    {
        NodeType.API_ENDPOINT,
        NodeType.EVENT_TOPIC,
    }
)


@dataclass
class _GroupBucket:
    id: str
    layer: str
    cluster_key: str
    label: str
    repo_ids: set[str] = field(default_factory=set)
    repo_names: set[str] = field(default_factory=set)
    child_ids: list[str] = field(default_factory=list)


def _slugify(value: str, default: str = "core") -> str:
    """Convert any identifier or path segment into a deterministic, URL-safe slug without slashes."""
    lowered = value.strip().lower().replace("/", "_")
    cleaned = _SLUG_INVALID_RE.sub("_", lowered)
    cleaned = _MULTI_UNDERSCORE_RE.sub("_", cleaned).strip("_")
    return cleaned or default


def _normalize_path(file_path: str | None) -> str:
    if not file_path:
        return ""
    norm = file_path.replace("\\", "/").strip()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.lstrip("/")


def _strip_boilerplate_prefixes(norm_path: str) -> str:
    current = norm_path
    changed = True
    while changed and current:
        changed = False
        low = current.lower()
        for prefix in _BOILERPLATE_PREFIXES:
            if low.startswith(prefix):
                current = current[len(prefix) :]
                changed = True
                break
    return current


def _pluralize(count: int, singular: str, plural: str | None = None) -> str:
    if count == 1:
        return f"1 {singular}"
    return f"{count} {plural or singular + 's'}"


def format_bundle_label(by_type: dict[str, int]) -> str:
    """Format a compact, human-readable label for a bundled edge."""
    filtered = {k: v for k, v in by_type.items() if v > 0}
    if not filtered:
        return "0 edges"

    keys = set(filtered.keys())
    if keys == {EdgeType.DB_READ.value, EdgeType.DB_WRITE.value}:
        reads = filtered[EdgeType.DB_READ.value]
        writes = filtered[EdgeType.DB_WRITE.value]
        return f"{_pluralize(reads, 'read')} · {_pluralize(writes, 'write')}"

    def _fmt(edge_type: str, count: int) -> str:
        if edge_type == EdgeType.HTTP_CALL.value:
            return f"{count} HTTP"
        if edge_type == EdgeType.CROSS_REPO_CALL.value:
            return f"{count} cross-repo"
        if edge_type == EdgeType.EVENT_PUBLISH.value:
            return _pluralize(count, "publish", "publishes")
        if edge_type == EdgeType.EVENT_CONSUME.value:
            return _pluralize(count, "consume")
        if edge_type == EdgeType.DB_READ.value:
            return _pluralize(count, "DB read")
        if edge_type == EdgeType.DB_WRITE.value:
            return _pluralize(count, "DB write")
        if edge_type == EdgeType.FOREIGN_KEY.value:
            return _pluralize(count, "FK")
        if edge_type == EdgeType.IMPORTS.value:
            return _pluralize(count, "import")
        return _pluralize(count, edge_type.replace("_", " "))

    if len(filtered) == 1:
        only_type, only_count = next(iter(filtered.items()))
        return _fmt(only_type, only_count)

    ordered = sorted(filtered.items(), key=lambda kv: (-kv[1], kv[0]))
    parts = [_fmt(k, v) for k, v in ordered[:2]]
    if len(ordered) > 2:
        extra = sum(v for _, v in ordered[2:])
        parts.append(f"+{extra} more")
    return " · ".join(parts)


def _filter_leaf_nodes(nodes: list[GraphNode], edges: list[GraphEdge]) -> list[GraphNode]:
    """Exclude non-technical nodes, synthetic repo nodes, and monolith service wrappers."""
    tech_nodes = [n for n in nodes if n.node_type not in _EXCLUDED_NON_TECH_TYPES]
    node_map = {n.id: n for n in tech_nodes}

    children_by_parent: dict[str, set[str]] = defaultdict(set)
    for n in tech_nodes:
        if n.parent_id and n.parent_id in node_map and n.parent_id != n.id:
            children_by_parent[n.parent_id].add(n.id)
    for e in edges:
        if (
            e.edge_type == EdgeType.CONTAINS
            and e.source_id in node_map
            and e.target_id in node_map
            and e.source_id != e.target_id
        ):
            children_by_parent[e.source_id].add(e.target_id)

    wrapper_ids: set[str] = set()
    for n in tech_nodes:
        if n.node_type == NodeType.REPO:
            wrapper_ids.add(n.id)
            continue
        if n.node_type == NodeType.SERVICE:
            child_ids = children_by_parent.get(n.id)
            if not child_ids:
                continue
            has_file_path = bool((n.file_path or "").strip())
            all_structural_children = all(
                node_map[cid].node_type in _WRAPPER_CHILD_TYPES for cid in child_ids
            )
            if not has_file_path or all_structural_children:
                wrapper_ids.add(n.id)

    return [n for n in tech_nodes if n.id not in wrapper_ids]


def _assign_layer(node: GraphNode) -> str:
    """Map a leaf node deterministically to one of the 5 canonical architecture layers."""
    raw_layer = (node.layer or "").strip().lower()
    fp = _normalize_path(node.file_path).lower()

    if node.node_type == NodeType.EXTERNAL_SERVICE or raw_layer == "external":
        return "external"
    if node.node_type == NodeType.DB_TABLE or raw_layer == "data" or (fp and _DATA_PATH_RE.search(fp)):
        return "data"
    if (
        node.node_type in (NodeType.API_ENDPOINT, NodeType.EVENT_TOPIC)
        or raw_layer == "api"
        or (fp and _API_PATH_RE.search(fp))
    ):
        return "api"
    if (
        raw_layer == "presentation"
        or (fp and fp.startswith(_PRESENTATION_PREFIXES))
        or (fp and fp.endswith(_PRESENTATION_SUFFIXES))
    ):
        return "presentation"
    return "business"


def _derive_route_cluster(label: str) -> tuple[str, str]:
    """Normalize an API endpoint label into a route prefix cluster (key, label)."""
    stripped = _HTTP_METHOD_RE.sub("", label.strip())
    path_only = stripped.split("?", 1)[0].split("#", 1)[0].strip()
    segments = [seg for seg in path_only.split("/") if seg]
    if not segments:
        return ("core_routes", "Core Routes")
    first = segments[0].lower()
    if first in {"health", "healthz", "ready", "readyz", "metrics"}:
        return ("core_routes", "Core Routes")
    if first in {"api", "v1", "v2", "v3"}:
        if len(segments) >= 2:
            second = segments[1].lower()
            if second in {"health", "healthz", "ready", "readyz"}:
                return ("core_routes", "Core Routes")
            if not (second.startswith("{") or second.startswith(":")):
                prefix = f"/{segments[0]}/{segments[1]}"
                return (prefix, prefix)
        prefix = f"/{segments[0]}"
        return (prefix, prefix)
    prefix = f"/{segments[0]}"
    return (prefix, prefix)


def _derive_db_table_cluster(
    node: GraphNode,
    table_count_in_scope: int,
    prefix_counts: Counter[str],
) -> tuple[str, str]:
    if table_count_in_scope <= 12:
        return ("database_tables", "Database Tables")
    clean = node.label.strip().lower()
    if "_" in clean:
        prefix = clean.split("_", 1)[0]
        if prefix and prefix_counts[prefix] >= 2:
            return (f"tables_{prefix}", f"Tables: {prefix}_*")
    return ("database_tables", "Database Tables")


def _derive_module_cluster(node: GraphNode, layer: str) -> tuple[str, str]:
    norm = _normalize_path(node.file_path)
    if norm:
        stripped = _strip_boilerplate_prefixes(norm)
        parts = [p for p in stripped.split("/") if p]
        if len(parts) <= 1:
            return ("core", "core")
        dir_parts = parts[:-1]
        cluster = "/".join(dir_parts[:2])
        return (cluster, cluster)
    if node.node_type == NodeType.SERVICE:
        return ("services", "Services")
    return (layer, LAYER_LABELS[layer])


def _apply_anti_sprawl_cap(
    groups: dict[str, _GroupBucket],
    leaf_to_group: dict[str, str],
) -> None:
    """Ensure every canonical layer has at most MAX_GROUPS_PER_LAYER groups."""
    by_layer: dict[str, list[_GroupBucket]] = defaultdict(list)
    for bucket in groups.values():
        by_layer[bucket.layer].append(bucket)

    for layer_key, layer_buckets in by_layer.items():
        if len(layer_buckets) <= MAX_GROUPS_PER_LAYER:
            continue

        other_id = f"group:{layer_key}:all:other"
        existing_other = groups.get(other_id)

        # Exclude pre-existing "other" bucket from being dropped during sort.
        candidates = [b for b in layer_buckets if b.id != other_id]
        candidates.sort(key=lambda b: (len(b.child_ids), b.label.lower(), b.id))

        keep_count = MAX_GROUPS_PER_LAYER - 1
        to_merge = candidates[: len(candidates) - keep_count]
        if not to_merge:
            continue

        if existing_other is None:
            existing_other = _GroupBucket(
                id=other_id,
                layer=layer_key,
                cluster_key="other",
                label=f"Other {LAYER_LABELS[layer_key]}",
            )
            groups[other_id] = existing_other

        for bucket in to_merge:
            existing_other.child_ids.extend(bucket.child_ids)
            existing_other.repo_ids.update(bucket.repo_ids)
            existing_other.repo_names.update(bucket.repo_names)
            for leaf_id in bucket.child_ids:
                leaf_to_group[leaf_id] = other_id
            del groups[bucket.id]

        existing_other.child_ids.sort()


def _dominant_auth_badge(nodes: list[GraphNode]) -> tuple[AuthBadge, dict[str, int]]:
    auth_counts: Counter[str] = Counter()
    for n in nodes:
        if n.auth_badge and n.auth_badge != AuthBadge.UNKNOWN:
            auth_counts[n.auth_badge.value] += 1
    if not auth_counts:
        return (AuthBadge.UNKNOWN, {})
    summary = dict(sorted(auth_counts.items()))
    top_badge, _ = sorted(auth_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    return (AuthBadge(top_badge), summary)


def _edge_allowed_for_sub_view(
    edge: GraphEdge,
    sub_view: str,
    api_primary_group_ids: set[str],
    leaf_to_group: dict[str, str],
) -> bool:
    if edge.edge_type not in _TECHNICAL_SYSTEM_EDGE_TYPES:
        return False
    if sub_view == "data_flow":
        return edge.edge_type in _RUNTIME_EDGE_TYPES
    if sub_view == "api_map":
        if edge.edge_type in _RUNTIME_EDGE_TYPES:
            return True
        src_g = leaf_to_group.get(edge.source_id)
        dst_g = leaf_to_group.get(edge.target_id)
        return src_g in api_primary_group_ids or dst_g in api_primary_group_ids
    return True


def build_hierarchical_graph(
    nodes: list[GraphNode],
    edges: list[GraphEdge],
    drift_node_ids: set[str],
    repo_names: dict[str, str],
    sub_view: str = "system",
    detail: Literal["overview", "grouped"] = "overview",
    expanded_groups: set[str] | None = None,
    drill_group_id: str | None = None,
) -> tuple[list[GraphNode], list[GraphEdge], dict[str, str], dict[str, str], GraphStats]:
    """Build a deterministic 3-tier hierarchical graph response.

    Returns:
        (ordered_nodes, emitted_edges, leaf_to_group, group_to_layer, stats)
    """
    expanded = set(expanded_groups or ())
    leaf_nodes = _filter_leaf_nodes(nodes, edges)
    if not leaf_nodes:
        empty_stats = GraphStats(
            total_leaf_nodes=0,
            total_raw_edges=0,
            visible_groups=0,
            visible_layers=0,
            visible_edges=0,
        )
        return ([], [], {}, {}, empty_stats)

    workspace_id = leaf_nodes[0].workspace_id
    leaf_map: dict[str, GraphNode] = {n.id: n for n in leaf_nodes}

    # Valid non-contains raw edges across workspace leaf nodes
    all_raw_edges: list[GraphEdge] = [
        e
        for e in edges
        if e.edge_type in _TECHNICAL_SYSTEM_EDGE_TYPES
        and e.source_id in leaf_map
        and e.target_id in leaf_map
        and e.source_id != e.target_id
    ]

    # Step 2: Assign canonical layer per leaf node
    leaf_layer: dict[str, str] = {n.id: _assign_layer(n) for n in leaf_nodes}

    # Precompute db_table counts & prefix frequencies per (layer, repo_id) for optional splitting
    db_counts_by_scope: Counter[tuple[str, str]] = Counter()
    db_prefix_counts_by_scope: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for n in leaf_nodes:
        if n.node_type == NodeType.DB_TABLE:
            scope = (leaf_layer[n.id], n.repo_id or "")
            db_counts_by_scope[scope] += 1
            clean = n.label.strip().lower()
            if "_" in clean:
                db_prefix_counts_by_scope[scope][clean.split("_", 1)[0]] += 1

    # Step 3: Derive cluster groups per (layer, repo_id)
    groups: dict[str, _GroupBucket] = {}
    leaf_to_group: dict[str, str] = {}

    for n in sorted(leaf_nodes, key=lambda item: (leaf_layer[item.id], item.repo_id or "", item.id)):
        layer_key = leaf_layer[n.id]
        repo_id = n.repo_id or ""
        repo_label = repo_names.get(repo_id, repo_id) if repo_id else "shared"
        repo_slug = _slugify(repo_label, default="shared")

        if n.node_type == NodeType.API_ENDPOINT:
            cluster_key, cluster_label = _derive_route_cluster(n.label)
        elif n.node_type == NodeType.EVENT_TOPIC:
            cluster_key, cluster_label = ("event_topics", "Event Topics & Queues")
        elif n.node_type == NodeType.DB_TABLE:
            scope = (layer_key, repo_id)
            cluster_key, cluster_label = _derive_db_table_cluster(
                n,
                db_counts_by_scope[scope],
                db_prefix_counts_by_scope[scope],
            )
        elif n.node_type == NodeType.EXTERNAL_SERVICE:
            cluster_key, cluster_label = ("external_integrations", "External Integrations")
        else:
            cluster_key, cluster_label = _derive_module_cluster(n, layer_key)

        cluster_slug = _slugify(cluster_key, default="core")
        group_id = f"group:{layer_key}:{repo_slug}:{cluster_slug}"

        bucket = groups.get(group_id)
        if bucket is None:
            bucket = _GroupBucket(
                id=group_id,
                layer=layer_key,
                cluster_key=cluster_key,
                label=cluster_label,
            )
            groups[group_id] = bucket
        bucket.child_ids.append(n.id)
        if repo_id:
            bucket.repo_ids.add(repo_id)
            bucket.repo_names.add(repo_label)
        leaf_to_group[n.id] = group_id

    for bucket in groups.values():
        bucket.child_ids.sort()

    # Enforce strict <= 8 groups per canonical layer
    _apply_anti_sprawl_cap(groups, leaf_to_group)

    # Identify groups with API/event or data_flow primary nodes
    api_primary_group_ids: set[str] = {
        gid
        for gid, b in groups.items()
        if any(leaf_map[cid].node_type in _API_PRIMARY_NODE_TYPES for cid in b.child_ids)
    }

    # Step 4 & 6: Determine active groups (drill-in isolation takes precedence over sub-view filter)
    drill_active = bool(drill_group_id and drill_group_id in groups)
    if drill_active:
        assert drill_group_id is not None
        active_group_ids: set[str] = {drill_group_id}
        for e in all_raw_edges:
            src_g = leaf_to_group[e.source_id]
            dst_g = leaf_to_group[e.target_id]
            if src_g == drill_group_id:
                active_group_ids.add(dst_g)
            elif dst_g == drill_group_id:
                active_group_ids.add(src_g)
    else:
        if sub_view == "data_flow":
            kept: set[str] = {
                gid
                for gid, b in groups.items()
                if any(leaf_map[cid].node_type in _DATA_FLOW_NODE_TYPES for cid in b.child_ids)
            }
            for e in all_raw_edges:
                if e.edge_type in _RUNTIME_EDGE_TYPES:
                    kept.add(leaf_to_group[e.source_id])
                    kept.add(leaf_to_group[e.target_id])
            active_group_ids = kept if len(kept) >= 2 else set(groups.keys())
        elif sub_view == "api_map":
            kept = set(api_primary_group_ids)
            for e in all_raw_edges:
                src_g = leaf_to_group[e.source_id]
                dst_g = leaf_to_group[e.target_id]
                if src_g in api_primary_group_ids:
                    kept.add(dst_g)
                elif dst_g in api_primary_group_ids:
                    kept.add(src_g)
            active_group_ids = kept if len(kept) >= 2 else set(groups.keys())
        else:
            active_group_ids = set(groups.keys())

    # Determine expanded state per active group
    def _is_expanded(gid: str) -> bool:
        if drill_active:
            return gid == drill_group_id
        return detail == "grouped" or gid in expanded

    # Step 5: Edge roll-up & resolution across active groups
    edge_buckets: dict[tuple[str, str], list[GraphEdge]] = defaultdict(list)
    for e in all_raw_edges:
        src_g = leaf_to_group[e.source_id]
        dst_g = leaf_to_group[e.target_id]
        if src_g not in active_group_ids or dst_g not in active_group_ids:
            continue
        if drill_active:
            if src_g != drill_group_id and dst_g != drill_group_id:
                continue
        elif not _edge_allowed_for_sub_view(e, sub_view, api_primary_group_ids, leaf_to_group):
            continue

        vis_src = e.source_id if _is_expanded(src_g) else src_g
        vis_dst = e.target_id if _is_expanded(dst_g) else dst_g
        if vis_src == vis_dst:
            continue
        edge_buckets[(vis_src, vis_dst)].append(e)

    emitted_edges: list[GraphEdge] = []
    for (vis_src, vis_dst), bucket_edges in sorted(edge_buckets.items()):
        # Preserve exact raw edge when connecting two visible leaves with a single edge
        if len(bucket_edges) == 1 and vis_src in leaf_map and vis_dst in leaf_map:
            emitted_edges.append(bucket_edges[0])
            continue

        by_type_counter = Counter(e.edge_type.value for e in bucket_edges)
        by_type = dict(sorted(by_type_counter.items()))
        raw_ids = sorted(e.id for e in bucket_edges)
        emitted_edges.append(
            GraphEdge(
                id=f"bundled:{vis_src}->{vis_dst}",
                workspace_id=workspace_id,
                source_id=vis_src,
                target_id=vis_dst,
                edge_type=EdgeType.BUNDLED,
                label=format_bundle_label(by_type),
                metadata={
                    "count": len(bucket_edges),
                    "by_type": by_type,
                    "raw_edge_ids": raw_ids,
                },
            )
        )

    # Step 7: Build canonical layer nodes, group nodes, and visible leaf nodes
    active_buckets = sorted(
        (groups[gid] for gid in active_group_ids),
        key=lambda b: (LAYER_ORDER[b.layer], b.label.lower(), b.id),
    )

    layer_group_counts: Counter[str] = Counter()
    layer_leaf_counts: Counter[str] = Counter()
    layer_drift_counts: Counter[str] = Counter()

    group_nodes: list[GraphNode] = []
    visible_leaf_nodes: list[GraphNode] = []
    group_to_layer: dict[str, str] = {}

    for bucket in active_buckets:
        layer_key = bucket.layer
        layer_id = f"layer:{layer_key}"
        child_nodes = sorted(
            (leaf_map[cid] for cid in bucket.child_ids),
            key=lambda item: (item.label.lower(), item.id),
        )
        type_counts = dict(sorted(Counter(c.node_type.value for c in child_nodes).items()))
        dom_auth, auth_summary = _dominant_auth_badge(child_nodes)
        drift_count = sum(1 for c in child_nodes if c.id in drift_node_ids)
        preview_items = [c.label for c in child_nodes[:3]]
        is_exp = _is_expanded(bucket.id)
        is_drilled = bool(drill_active and bucket.id == drill_group_id)

        repo_name = (
            "Multiple"
            if len(bucket.repo_names) > 1
            else (next(iter(bucket.repo_names)) if bucket.repo_names else "shared")
        )
        repo_id_for_node = next(iter(bucket.repo_ids)) if len(bucket.repo_ids) == 1 else None

        summary = f"{len(child_nodes)} item{'s' if len(child_nodes) != 1 else ''}"
        if drift_count:
            summary = f"{summary} · {drift_count} drift"

        group_nodes.append(
            GraphNode(
                id=bucket.id,
                workspace_id=workspace_id,
                repo_id=repo_id_for_node,
                parent_id=layer_id,
                node_type=NodeType.GROUP,
                label=bucket.label,
                layer=layer_key,
                summary=summary,
                auth_badge=dom_auth,
                metadata={
                    "is_expanded": is_exp,
                    "is_drilled": is_drilled,
                    "cluster_key": bucket.cluster_key,
                    "repo_name": repo_name,
                    "child_count": len(child_nodes),
                    "child_ids": [c.id for c in child_nodes],
                    "child_type_counts": type_counts,
                    "auth_summary": auth_summary,
                    "drift_count": drift_count,
                    "preview_items": preview_items,
                },
            )
        )
        group_to_layer[bucket.id] = layer_id

        layer_group_counts[layer_key] += 1
        layer_leaf_counts[layer_key] += len(child_nodes)
        layer_drift_counts[layer_key] += drift_count

        if is_exp:
            for child in child_nodes:
                visible_leaf_nodes.append(
                    child.model_copy(
                        update={
                            "parent_id": bucket.id,
                            "metadata": {
                                **child.metadata,
                                "group_id": bucket.id,
                                "layer_id": layer_id,
                            },
                        }
                    )
                )

    layer_nodes: list[GraphNode] = []
    for layer_key, layer_label in CANONICAL_LAYERS:
        g_count = layer_group_counts[layer_key]
        if g_count == 0:
            continue
        l_count = layer_leaf_counts[layer_key]
        d_count = layer_drift_counts[layer_key]
        summary = f"{g_count} group{'s' if g_count != 1 else ''} · {l_count} item{'s' if l_count != 1 else ''}"
        if d_count:
            summary = f"{summary} · {d_count} drift"
        layer_nodes.append(
            GraphNode(
                id=f"layer:{layer_key}",
                workspace_id=workspace_id,
                repo_id=None,
                parent_id=None,
                node_type=NodeType.LAYER,
                label=layer_label,
                layer=layer_key,
                summary=summary,
                auth_badge=AuthBadge.UNKNOWN,
                metadata={
                    "layer_order": LAYER_ORDER[layer_key],
                    "group_count": g_count,
                    "leaf_count": l_count,
                    "drift_count": d_count,
                },
            )
        )

    # Step 8: Strict topological parent-before-child ordering
    ordered_nodes = [*layer_nodes, *group_nodes, *visible_leaf_nodes]
    stats = GraphStats(
        total_leaf_nodes=len(leaf_nodes),
        total_raw_edges=len(all_raw_edges),
        visible_groups=len(group_nodes),
        visible_layers=len(layer_nodes),
        visible_edges=len(emitted_edges),
    )
    return (ordered_nodes, emitted_edges, leaf_to_group, group_to_layer, stats)
