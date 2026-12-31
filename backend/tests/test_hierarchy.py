"""Unit tests for deterministic query-time hierarchical graph aggregation."""

from __future__ import annotations

from app.analysis.hierarchy import (
    MAX_GROUPS_PER_LAYER,
    build_hierarchical_graph,
    format_bundle_label,
)
from app.models import AuthBadge, EdgeType, GraphEdge, GraphNode, NodeType

WS = "ws-hier"
REPO = "repo-1"
REPO_NAMES = {REPO: "acme/platform"}


def _node(
    nid: str,
    node_type: NodeType,
    label: str,
    *,
    layer: str | None = None,
    file_path: str | None = None,
    parent_id: str | None = None,
    auth: AuthBadge = AuthBadge.UNKNOWN,
    repo_id: str | None = REPO,
) -> GraphNode:
    return GraphNode(
        id=nid,
        workspace_id=WS,
        repo_id=repo_id,
        parent_id=parent_id,
        node_type=node_type,
        label=label,
        layer=layer,
        auth_badge=auth,
        file_path=file_path,
    )


def _edge(eid: str, src: str, dst: str, etype: EdgeType) -> GraphEdge:
    return GraphEdge(
        id=eid,
        workspace_id=WS,
        source_id=src,
        target_id=dst,
        edge_type=etype,
    )


def _assert_parent_before_child(nodes: list[GraphNode]) -> None:
    seen: set[str] = set()
    for n in nodes:
        if n.parent_id is not None:
            assert n.parent_id in seen, f"Child {n.id} appeared before parent {n.parent_id}"
        seen.add(n.id)


def _build_synthetic_150_node_graph() -> tuple[list[GraphNode], list[GraphEdge]]:
    nodes: list[GraphNode] = [
        _node("repo:acme", NodeType.REPO, "acme/platform"),
        _node("svc:backend", NodeType.SERVICE, "backend", parent_id="repo:acme"),
        _node("svc:frontend", NodeType.SERVICE, "frontend", parent_id="repo:acme"),
    ]
    edges: list[GraphEdge] = [
        _edge("c:1", "repo:acme", "svc:backend", EdgeType.CONTAINS),
        _edge("c:2", "repo:acme", "svc:frontend", EdgeType.CONTAINS),
    ]

    # 14 distinct API route prefixes * 3 endpoints = 42 API endpoints (triggers anti-sprawl cap > 8)
    route_groups = [
        "auth", "users", "billing", "orders", "invoices", "webhooks", "projects",
        "teams", "roles", "reports", "analytics", "search", "notifications", "settings",
    ]
    api_ids: list[str] = []
    for rg in route_groups:
        for method, suffix in [("GET", ""), ("POST", ""), ("DELETE", "/{id}")]:
            nid = f"ep:{rg}:{method}:{suffix}"
            nodes.append(
                _node(
                    nid,
                    NodeType.API_ENDPOINT,
                    f"{method} /api/{rg}{suffix}",
                    parent_id="svc:backend",
                    auth=AuthBadge.JWT if rg != "auth" else AuthBadge.PUBLIC,
                    file_path=f"backend/app/routers/{rg}.py",
                )
            )
            edges.append(_edge(f"c:{nid}", "svc:backend", nid, EdgeType.CONTAINS))
            api_ids.append(nid)

    # 12 distinct frontend component directories * 3 files = 36 presentation modules (cap > 8)
    ui_dirs = [
        "dashboard", "billing", "orders", "users", "settings", "charts",
        "tables", "forms", "modals", "nav", "auth", "onboarding",
    ]
    ui_ids: list[str] = []
    for d in ui_dirs:
        for i in range(3):
            nid = f"ui:{d}:{i}"
            nodes.append(
                _node(
                    nid,
                    NodeType.MODULE,
                    f"{d}_{i}.tsx",
                    parent_id="svc:frontend",
                    file_path=f"frontend/src/components/{d}/View{i}.tsx",
                )
            )
            edges.append(_edge(f"c:{nid}", "svc:frontend", nid, EdgeType.CONTAINS))
            ui_ids.append(nid)

    # 12 distinct backend business directories * 4 files = 48 business modules (cap > 8)
    biz_dirs = [
        "pricing", "tax", "fraud", "shipping", "inventory", "coupons",
        "workflows", "scheduler", "auditing", "exports", "imports", "notifications",
    ]
    biz_ids: list[str] = []
    for d in biz_dirs:
        for i in range(4):
            nid = f"biz:{d}:{i}"
            nodes.append(
                _node(
                    nid,
                    NodeType.MODULE,
                    f"{d}_{i}.py",
                    parent_id="svc:backend",
                    file_path=f"backend/app/{d}/mod{i}.py",
                )
            )
            edges.append(_edge(f"c:{nid}", "svc:backend", nid, EdgeType.CONTAINS))
            biz_ids.append(nid)

    # 16 DB tables (triggers > 12 prefix split)
    table_names = [
        "user_accounts", "user_sessions", "user_profiles", "user_roles",
        "order_items", "order_headers", "order_events", "order_notes",
        "billing_plans", "billing_invoices", "billing_payments", "billing_refunds",
        "audit_logs", "feature_flags", "api_keys", "webhook_deliveries",
    ]
    db_ids: list[str] = []
    for t in table_names:
        nid = f"tbl:{t}"
        nodes.append(_node(nid, NodeType.DB_TABLE, t, file_path="backend/app/db/schema.sql"))
        db_ids.append(nid)

    # 5 external services + 3 event topics => 42 + 36 + 48 + 16 + 5 + 3 = 150 leaf nodes
    ext_ids: list[str] = []
    for ext in ["stripe", "sendgrid", "twilio", "s3", "slack"]:
        nid = f"ext:{ext}"
        nodes.append(_node(nid, NodeType.EXTERNAL_SERVICE, ext, repo_id=None))
        ext_ids.append(nid)

    topic_ids: list[str] = []
    for topic in ["orders.created", "billing.paid", "users.signup"]:
        nid = f"topic:{topic}"
        nodes.append(_node(nid, NodeType.EVENT_TOPIC, topic))
        topic_ids.append(nid)

    # Wire cross-layer edges
    for i, ui_id in enumerate(ui_ids):
        edges.append(_edge(f"http:ui:{i}", ui_id, api_ids[i % len(api_ids)], EdgeType.HTTP_CALL))
    for i, api_id in enumerate(api_ids):
        edges.append(_edge(f"imp:api:{i}", api_id, biz_ids[i % len(biz_ids)], EdgeType.IMPORTS))
        edges.append(_edge(f"dbr:api:{i}", api_id, db_ids[i % len(db_ids)], EdgeType.DB_READ))
        if i % 2 == 0:
            edges.append(_edge(f"dbw:api:{i}", api_id, db_ids[(i + 1) % len(db_ids)], EdgeType.DB_WRITE))
    for i, biz_id in enumerate(biz_ids[:12]):
        edges.append(_edge(f"ext:biz:{i}", biz_id, ext_ids[i % len(ext_ids)], EdgeType.HTTP_CALL))
        edges.append(_edge(f"pub:biz:{i}", biz_id, topic_ids[i % len(topic_ids)], EdgeType.EVENT_PUBLISH))
    for i in range(0, len(db_ids) - 1, 2):
        edges.append(_edge(f"fk:{i}", db_ids[i], db_ids[i + 1], EdgeType.FOREIGN_KEY))

    return (nodes, edges)


def test_format_bundle_label() -> None:
    assert format_bundle_label({"http_call": 8}) == "8 HTTP"
    assert format_bundle_label({"db_write": 5}) == "5 DB writes"
    assert format_bundle_label({"db_write": 1}) == "1 DB write"
    assert format_bundle_label({"db_read": 3, "db_write": 2}) == "3 reads · 2 writes"
    assert format_bundle_label({"imports": 4}) == "4 imports"
    assert format_bundle_label({"http_call": 2, "db_read": 3, "imports": 1}) == "3 DB reads · 2 HTTP · +1 more"


def test_150_node_sprawl_collapses_within_caps_and_orders_parents_first() -> None:
    nodes, edges = _build_synthetic_150_node_graph()
    out_nodes, out_edges, leaf_to_group, group_to_layer, stats = build_hierarchical_graph(
        nodes=nodes,
        edges=edges,
        drift_node_ids={"ep:orders:POST:"},
        repo_names=REPO_NAMES,
        sub_view="system",
        detail="overview",
    )

    assert stats.total_leaf_nodes == 150
    assert stats.visible_layers == 5
    layer_nodes = [n for n in out_nodes if n.node_type == NodeType.LAYER]
    group_nodes = [n for n in out_nodes if n.node_type == NodeType.GROUP]
    leaf_nodes = [n for n in out_nodes if n.node_type not in (NodeType.LAYER, NodeType.GROUP)]

    assert len(layer_nodes) == 5
    assert len(leaf_nodes) == 0  # overview collapses all groups
    assert not any(n.node_type == NodeType.REPO for n in out_nodes)
    assert not any(n.node_type == NodeType.SERVICE for n in out_nodes)

    # Anti-sprawl cap: <= 8 groups per layer strictly enforced
    groups_per_layer: dict[str, int] = {}
    for g in group_nodes:
        assert "/" not in g.id
        assert g.parent_id == group_to_layer[g.id]
        groups_per_layer[g.layer or ""] = groups_per_layer.get(g.layer or "", 0) + 1
    assert all(count <= MAX_GROUPS_PER_LAYER for count in groups_per_layer.values())
    assert stats.visible_groups == len(group_nodes)
    assert stats.visible_edges == len(out_edges)

    # Every leaf ID is mapped to a valid emitted group
    assert len(leaf_to_group) == 150
    emitted_group_ids = {g.id for g in group_nodes}
    assert set(leaf_to_group.values()).issubset(emitted_group_ids)

    # Every edge connects emitted nodes with no self-loops
    emitted_node_ids = {n.id for n in out_nodes}
    for e in out_edges:
        assert e.source_id in emitted_node_ids
        assert e.target_id in emitted_node_ids
        assert e.source_id != e.target_id
        assert e.edge_type == EdgeType.BUNDLED
        assert e.metadata["count"] >= 1
        assert e.metadata["raw_edge_ids"]

    # Drift count propagated to both group and layer
    drifted_group = next(g for g in group_nodes if "ep:orders:POST:" in g.metadata["child_ids"])
    assert drifted_group.metadata["drift_count"] == 1
    api_layer = next(ln for ln in layer_nodes if ln.id == "layer:api")
    assert api_layer.metadata["drift_count"] == 1

    # Strict parent-before-child ordering
    _assert_parent_before_child(out_nodes)


def test_expanded_group_reveals_children_and_resolves_leaf_to_group_edges() -> None:
    nodes, edges = _build_synthetic_150_node_graph()
    _, _, leaf_to_group, _, _ = build_hierarchical_graph(
        nodes=nodes,
        edges=edges,
        drift_node_ids=set(),
        repo_names=REPO_NAMES,
        sub_view="system",
        detail="overview",
    )
    target_leaf = "ep:auth:GET:"
    target_group = leaf_to_group[target_leaf]

    out_nodes, out_edges, _, _, _ = build_hierarchical_graph(
        nodes=nodes,
        edges=edges,
        drift_node_ids=set(),
        repo_names=REPO_NAMES,
        sub_view="system",
        detail="overview",
        expanded_groups={target_group},
    )

    group_node = next(n for n in out_nodes if n.id == target_group)
    assert group_node.metadata["is_expanded"] is True
    expanded_children = [n for n in out_nodes if n.parent_id == target_group]
    assert len(expanded_children) == group_node.metadata["child_count"]
    assert any(n.id == target_leaf for n in expanded_children)

    # At least one edge touches an expanded leaf and resolves to a collapsed group on the other side
    child_ids = set(group_node.metadata["child_ids"])
    group_ids = {n.id for n in out_nodes if n.node_type == NodeType.GROUP}
    leaf_to_collapsed_group = [
        e
        for e in out_edges
        if (e.source_id in child_ids and e.target_id in group_ids)
        or (e.target_id in child_ids and e.source_id in group_ids)
    ]
    assert leaf_to_collapsed_group
    _assert_parent_before_child(out_nodes)


def test_drill_group_id_isolates_group_and_one_hop_neighbors() -> None:
    nodes = [
        _node("ui:1", NodeType.MODULE, "Home.tsx", file_path="frontend/src/pages/Home.tsx"),
        _node("ep:1", NodeType.API_ENDPOINT, "GET /api/orders"),
        _node("ep:2", NodeType.API_ENDPOINT, "GET /api/orders/{id}"),
        _node("biz:1", NodeType.MODULE, "orders.py", file_path="backend/app/orders/service.py"),
        _node("tbl:1", NodeType.DB_TABLE, "orders"),
        _node("isolated:1", NodeType.MODULE, "orphan.py", file_path="backend/app/orphan/tool.py"),
        _node("isolated:2", NodeType.EXTERNAL_SERVICE, "unused_api", repo_id=None),
    ]
    edges = [
        _edge("e1", "ui:1", "ep:1", EdgeType.HTTP_CALL),
        _edge("e2", "ep:1", "biz:1", EdgeType.IMPORTS),
        _edge("e3", "biz:1", "tbl:1", EdgeType.DB_READ),
        _edge("e4", "isolated:1", "isolated:2", EdgeType.HTTP_CALL),
    ]

    _, _, l2g, _, _ = build_hierarchical_graph(nodes, edges, set(), REPO_NAMES, detail="overview")
    orders_group = l2g["ep:1"]

    drilled_nodes, drilled_edges, full_l2g, _, _ = build_hierarchical_graph(
        nodes,
        edges,
        set(),
        REPO_NAMES,
        detail="overview",
        expanded_groups={l2g["biz:1"]},  # Should stay collapsed in drill mode
        drill_group_id=orders_group,
    )

    emitted_groups = {n.id for n in drilled_nodes if n.node_type == NodeType.GROUP}
    assert emitted_groups == {orders_group, l2g["ui:1"], l2g["biz:1"]}
    assert l2g["tbl:1"] not in emitted_groups  # 2-hop away
    assert l2g["isolated:1"] not in emitted_groups
    assert l2g["isolated:2"] not in emitted_groups

    drilled_g = next(n for n in drilled_nodes if n.id == orders_group)
    assert drilled_g.metadata["is_drilled"] is True
    assert drilled_g.metadata["is_expanded"] is True
    biz_g = next(n for n in drilled_nodes if n.id == l2g["biz:1"])
    assert biz_g.metadata["is_expanded"] is False

    # full leaf_to_group still maps isolated nodes for auto-reveal
    assert "isolated:1" in full_l2g
    assert len(drilled_edges) == 2
    _assert_parent_before_child(drilled_nodes)


def test_data_flow_and_api_map_sub_views_focus_graph() -> None:
    nodes = [
        _node("ui:1", NodeType.MODULE, "App.tsx", file_path="frontend/src/App.tsx"),
        _node("ep:1", NodeType.API_ENDPOINT, "POST /api/orders"),
        _node("topic:1", NodeType.EVENT_TOPIC, "orders.created"),
        _node("tbl:1", NodeType.DB_TABLE, "orders"),
        _node("ext:1", NodeType.EXTERNAL_SERVICE, "stripe", repo_id=None),
        _node("util:a", NodeType.MODULE, "math.py", file_path="backend/app/utils/math.py"),
        _node("util:b", NodeType.MODULE, "text.py", file_path="backend/app/utils/text.py"),
        _node("orphan:1", NodeType.MODULE, "notes.py", file_path="backend/app/notes/helper.py"),
    ]
    edges = [
        _edge("e1", "ui:1", "ep:1", EdgeType.HTTP_CALL),
        _edge("e2", "ep:1", "tbl:1", EdgeType.DB_WRITE),
        _edge("e3", "ep:1", "topic:1", EdgeType.EVENT_PUBLISH),
        _edge("e4", "ep:1", "ext:1", EdgeType.HTTP_CALL),
        _edge("e5", "util:a", "util:b", EdgeType.IMPORTS),
        _edge("e6", "util:a", "orphan:1", EdgeType.IMPORTS),
    ]

    df_nodes, df_edges, l2g, _, _ = build_hierarchical_graph(
        nodes, edges, set(), REPO_NAMES, sub_view="data_flow", detail="overview"
    )
    df_groups = {n.id for n in df_nodes if n.node_type == NodeType.GROUP}
    assert l2g["ep:1"] in df_groups
    assert l2g["tbl:1"] in df_groups
    assert l2g["ext:1"] in df_groups
    assert l2g["ui:1"] in df_groups
    assert l2g["util:a"] not in df_groups
    assert l2g["orphan:1"] not in df_groups
    assert all("imports" not in e.metadata.get("by_type", {}) for e in df_edges)
    _assert_parent_before_child(df_nodes)

    api_nodes, api_edges, _, _, _ = build_hierarchical_graph(
        nodes, edges, set(), REPO_NAMES, sub_view="api_map", detail="overview"
    )
    api_groups = {n.id for n in api_nodes if n.node_type == NodeType.GROUP}
    assert l2g["ep:1"] in api_groups
    assert l2g["topic:1"] in api_groups
    assert l2g["ui:1"] in api_groups
    assert l2g["util:a"] not in api_groups
    assert l2g["orphan:1"] not in api_groups
    assert len(api_edges) >= 3
    _assert_parent_before_child(api_nodes)


def test_grouped_detail_emits_all_leaves_and_exact_single_leaf_edges() -> None:
    nodes = [
        _node("ui:1", NodeType.MODULE, "App.tsx", file_path="frontend/src/App.tsx"),
        _node("ep:1", NodeType.API_ENDPOINT, "GET /api/orders"),
    ]
    edges = [_edge("e:single", "ui:1", "ep:1", EdgeType.HTTP_CALL)]

    out_nodes, out_edges, _, _, stats = build_hierarchical_graph(
        nodes, edges, set(), REPO_NAMES, sub_view="system", detail="grouped"
    )
    assert stats.total_leaf_nodes == 2
    assert any(n.id == "ui:1" for n in out_nodes)
    assert any(n.id == "ep:1" for n in out_nodes)
    assert len(out_edges) == 1
    assert out_edges[0].id == "e:single"
    assert out_edges[0].edge_type == EdgeType.HTTP_CALL
    _assert_parent_before_child(out_nodes)
