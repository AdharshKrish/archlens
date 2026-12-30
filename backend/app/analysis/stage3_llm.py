"""Stage 3: agy-gateway structured synthesis (layers, features, journeys, tours) + offline fallback."""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from app.llm.client import AgyGatewayClient, GatewayError
from app.models import (
    AuthBadge,
    EdgeType,
    GraphEdge,
    GraphNode,
    GuidedTour,
    NodeType,
    TourStep,
    UserFeature,
)

logger = logging.getLogger(__name__)


class _LayerAssignment(BaseModel):
    node_id: str
    layer: Literal["presentation", "api", "business", "data", "external", "user"]
    summary: str = ""


class _LayerSynthesisResponse(BaseModel):
    assignments: list[_LayerAssignment] = Field(default_factory=list)


class _FeatureDraft(BaseModel):
    domain: str
    persona: str = "End User"
    title: str
    summary: str
    how_to_markdown: str
    linked_tech_node_ids: list[str] = Field(default_factory=list)


class _JourneyStepDraft(BaseModel):
    title: str
    summary: str
    persona: str = "End User"
    linked_tech_node_ids: list[str] = Field(default_factory=list)


class _FeatureSynthesisResponse(BaseModel):
    features: list[_FeatureDraft] = Field(default_factory=list)
    journey_steps: list[_JourneyStepDraft] = Field(default_factory=list)


class _TourStepDraft(BaseModel):
    node_id: str
    title: str
    narration: str
    view: Literal["technical", "end_user"] = "technical"
    sub_view: str = "system"


class _TourDraft(BaseModel):
    title: str
    audience: Literal["technical", "end_user"]
    description: str
    steps: list[_TourStepDraft] = Field(default_factory=list)


class _TourSynthesisResponse(BaseModel):
    tours: list[_TourDraft] = Field(default_factory=list)


@dataclass
class Stage3Result:
    """Synthesized enrichments, end-user view nodes/edges, features, and tours."""

    updated_nodes: list[GraphNode] = field(default_factory=list)
    new_nodes: list[GraphNode] = field(default_factory=list)
    new_edges: list[GraphEdge] = field(default_factory=list)
    features: list[UserFeature] = field(default_factory=list)
    tours: list[GuidedTour] = field(default_factory=list)
    used_fallback: bool = False
    warning: str | None = None


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_") or "item"


def _group_endpoints_by_domain(nodes: list[GraphNode]) -> dict[str, list[GraphNode]]:
    groups: dict[str, list[GraphNode]] = {}
    for node in nodes:
        if node.node_type != NodeType.API_ENDPOINT:
            continue
        raw_path = str(node.metadata.get("path") or node.label)
        parts = [p for p in raw_path.strip("/").split("/") if p and not p.startswith("{")]
        if parts and parts[0].lower() in ("api", "v1", "v2"):
            parts = parts[1:]
        domain = parts[0].title() if parts else "General"
        groups.setdefault(domain, []).append(node)
    return groups


def _build_heuristic_features_and_tours(
    workspace_id: str,
    nodes: list[GraphNode],
    edges: list[GraphEdge],
) -> tuple[list[GraphNode], list[GraphEdge], list[UserFeature], list[GuidedTour]]:
    """Deterministic fallback generating features, journeys, and 3 guided tours."""
    prefix = workspace_id[:8]
    new_nodes: list[GraphNode] = []
    new_edges: list[GraphEdge] = []
    features: list[UserFeature] = []

    domain_groups = _group_endpoints_by_domain(nodes)
    node_map = {n.id: n for n in nodes}

    if not domain_groups:
        services = [n for n in nodes if n.node_type in (NodeType.SERVICE, NodeType.MODULE)]
        if services:
            domain_groups["Core System"] = services[:5]

    for domain, ep_nodes in sorted(domain_groups.items()):
        slug = _slugify(domain)
        feat_node_id = f"{prefix}:user_feature:{slug}"
        ep_ids = [n.id for n in ep_nodes]

        # Include directly connected tables for richer impact linking.
        connected_ids = set(ep_ids)
        for edge in edges:
            if edge.source_id in ep_ids and edge.target_id in node_map:
                if node_map[edge.target_id].node_type in (NodeType.DB_TABLE, NodeType.EVENT_TOPIC):
                    connected_ids.add(edge.target_id)

        endpoint_bullets = "\n".join(f"- `{n.label}` ({n.auth_badge.value})" for n in ep_nodes)
        requires_auth = any(n.auth_badge not in (AuthBadge.PUBLIC, AuthBadge.UNKNOWN) for n in ep_nodes)
        persona = "Authenticated User" if requires_auth else "Visitor"
        summary = f"Manage and interact with {domain.lower()} capabilities ({len(ep_nodes)} endpoints)."
        how_to = (
            f"### Using {domain}\n\n"
            f"{summary}\n\n"
            f"**Access Level:** {persona}\n\n"
            f"**Connected Operations:**\n{endpoint_bullets}\n"
        )
        feat_node = GraphNode(
            id=feat_node_id,
            workspace_id=workspace_id,
            node_type=NodeType.USER_FEATURE,
            label=f"{domain} Management",
            layer="user",
            summary=summary,
            auth_badge=AuthBadge.JWT if requires_auth else AuthBadge.PUBLIC,
            metadata={"domain": domain, "persona": persona, "linked_tech_node_ids": sorted(connected_ids)},
        )
        new_nodes.append(feat_node)
        features.append(
            UserFeature(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                node_id=feat_node_id,
                domain=domain,
                persona=persona,
                title=f"{domain} Management",
                summary=summary,
                how_to_markdown=how_to,
                linked_tech_node_ids=sorted(connected_ids),
            )
        )
        for tech_id in sorted(connected_ids):
            new_edges.append(
                GraphEdge(
                    id=f"{prefix}:impl:{feat_node_id}:{tech_id}",
                    workspace_id=workspace_id,
                    source_id=feat_node_id,
                    target_id=tech_id,
                    edge_type=EdgeType.IMPLEMENTS_FEATURE,
                    label="uses",
                )
            )

    # Heuristic journey steps
    journey_steps: list[GraphNode] = []
    ordered_domains = sorted(domain_groups.items())
    for idx, (domain, ep_nodes) in enumerate(ordered_domains[:5], start=1):
        step_id = f"{prefix}:journey_step:default:{idx}"
        step_node = GraphNode(
            id=step_id,
            workspace_id=workspace_id,
            node_type=NodeType.JOURNEY_STEP,
            label=f"{idx}. Access {domain}",
            layer="user",
            summary=f"User interacts with {ep_nodes[0].label} and related {domain.lower()} flows.",
            metadata={
                "order": idx,
                "persona": "End User",
                "linked_tech_node_ids": [n.id for n in ep_nodes[:3]],
            },
        )
        journey_steps.append(step_node)
        new_nodes.append(step_node)
        if idx > 1:
            prev_id = journey_steps[idx - 2].id
            new_edges.append(
                GraphEdge(
                    id=f"{prefix}:jnext:{prev_id}:{step_id}",
                    workspace_id=workspace_id,
                    source_id=prev_id,
                    target_id=step_id,
                    edge_type=EdgeType.JOURNEY_NEXT,
                    label="next",
                )
            )

    # Build 3 verified guided tours
    services = [n for n in nodes if n.node_type == NodeType.SERVICE]
    endpoints = [n for n in nodes if n.node_type == NodeType.API_ENDPOINT]
    tables = [n for n in nodes if n.node_type == NodeType.DB_TABLE]
    topics = [n for n in nodes if n.node_type == NodeType.EVENT_TOPIC]

    overview_steps = [
        TourStep(
            node_id=n.id,
            title=n.label,
            narration=n.summary or f"Core {n.node_type.value} component.",
            view="technical",
            sub_view="system",
        )
        for n in (services[:3] + endpoints[:1] + tables[:2])
    ]
    flow_steps = [
        TourStep(
            node_id=n.id,
            title=n.label,
            narration=f"Traces runtime flow through {n.label}.",
            view="technical",
            sub_view="data_flow",
        )
        for n in (endpoints[:2] + topics[:1] + tables[:2])
    ]
    feature_nodes = [n for n in new_nodes if n.node_type == NodeType.USER_FEATURE]
    enduser_steps = [
        TourStep(
            node_id=n.id,
            title=n.label,
            narration=n.summary,
            view="end_user",
            sub_view="features",
        )
        for n in (feature_nodes[:4] + journey_steps[:2])
    ]

    tours = [
        GuidedTour(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            title="5-Minute Architecture Overview",
            audience="technical",
            description="High-level tour of core services, APIs, and primary database tables.",
            steps=overview_steps,
        ),
        GuidedTour(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            title="End-to-End Request & Data Flow",
            audience="technical",
            description="Follows incoming requests through endpoints, events, and persistent storage.",
            steps=flow_steps,
        ),
        GuidedTour(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            title="End-User Feature Walkthrough",
            audience="end_user",
            description="Guided introduction to the product capabilities exposed to end users.",
            steps=enduser_steps,
        ),
    ]
    return new_nodes, new_edges, features, tours


async def run_stage3_synthesis(
    workspace_id: str,
    nodes: list[GraphNode],
    edges: list[GraphEdge],
    gateway: AgyGatewayClient | None = None,
) -> Stage3Result:
    """Enrich verified graph nodes via 3 structured LLM calls with offline fallback."""
    client = gateway or AgyGatewayClient()
    verified_ids = {n.id for n in nodes}
    prefix = workspace_id[:8]

    reachable = await client.check_health(timeout=2.0) if client.is_configured else False
    if not reachable:
        new_nodes, new_edges, features, tours = _build_heuristic_features_and_tours(
            workspace_id, nodes, edges
        )
        return Stage3Result(
            updated_nodes=nodes,
            new_nodes=new_nodes,
            new_edges=new_edges,
            features=features,
            tours=tours,
            used_fallback=True,
            warning="agy-gateway unreachable; generated deterministic heuristic layers, features, and tours.",
        )

    compact_nodes = [
        {
            "id": n.id,
            "type": n.node_type.value,
            "label": n.label,
            "layer": n.layer,
            "auth": n.auth_badge.value,
            "summary": n.summary[:120],
        }
        for n in nodes[:80]
    ]
    compact_edges = [
        {"source": e.source_id, "target": e.target_id, "type": e.edge_type.value}
        for e in edges[:100]
        if e.edge_type != EdgeType.CONTAINS
    ]

    updated_nodes_map = {n.id: n.model_copy(deep=True) for n in nodes}
    warning: str | None = None

    # Call 1: Architectural Layers & Summaries
    try:
        layer_resp = await client.complete_json(
            system_prompt=(
                "You are a principal software architect. Assign accurate architectural layers "
                "('presentation','api','business','data','external','user') and crisp one-sentence "
                "summaries to ONLY the provided node_ids. Never invent node IDs."
            ),
            user_prompt=f"Nodes:\n{compact_nodes}\n\nEdges:\n{compact_edges}",
            response_model=_LayerSynthesisResponse,
        )
        for assign in layer_resp.assignments:
            if assign.node_id in updated_nodes_map:
                updated_nodes_map[assign.node_id].layer = assign.layer
                if assign.summary.strip():
                    updated_nodes_map[assign.node_id].summary = assign.summary.strip()[:280]
    except GatewayError as exc:
        logger.warning("Stage 3 Call 1 failed (%s); keeping deterministic layers.", exc)
        warning = f"LLM layer synthesis skipped: {exc}"

    updated_nodes = list(updated_nodes_map.values())

    # Call 2: End-User Features & Journeys
    new_nodes: list[GraphNode] = []
    new_edges: list[GraphEdge] = []
    features: list[UserFeature] = []
    try:
        feat_resp = await client.complete_json(
            system_prompt=(
                "You are a product architect. Group the verified technical nodes into concise "
                "end-user features (with domain, persona, markdown How-To guide) and a linear "
                "end-user journey. Only reference node IDs from the provided list."
            ),
            user_prompt=f"Verified nodes:\n{compact_nodes}\n\nRelations:\n{compact_edges}",
            response_model=_FeatureSynthesisResponse,
        )
        for feat in feat_resp.features:
            valid_tech = [tid for tid in feat.linked_tech_node_ids if tid in verified_ids]
            feat_node_id = f"{prefix}:user_feature:{_slugify(feat.title)}"
            new_nodes.append(
                GraphNode(
                    id=feat_node_id,
                    workspace_id=workspace_id,
                    node_type=NodeType.USER_FEATURE,
                    label=feat.title[:80],
                    layer="user",
                    summary=feat.summary[:280],
                    metadata={
                        "domain": feat.domain,
                        "persona": feat.persona,
                        "linked_tech_node_ids": valid_tech,
                    },
                )
            )
            features.append(
                UserFeature(
                    id=str(uuid.uuid4()),
                    workspace_id=workspace_id,
                    node_id=feat_node_id,
                    domain=feat.domain,
                    persona=feat.persona,
                    title=feat.title,
                    summary=feat.summary,
                    how_to_markdown=feat.how_to_markdown,
                    linked_tech_node_ids=valid_tech,
                )
            )
            for tid in valid_tech:
                new_edges.append(
                    GraphEdge(
                        id=f"{prefix}:impl:{feat_node_id}:{tid}",
                        workspace_id=workspace_id,
                        source_id=feat_node_id,
                        target_id=tid,
                        edge_type=EdgeType.IMPLEMENTS_FEATURE,
                        label="uses",
                    )
                )

        prev_step_id: str | None = None
        for idx, step in enumerate(feat_resp.journey_steps, start=1):
            step_id = f"{prefix}:journey_step:llm:{idx}"
            valid_tech = [tid for tid in step.linked_tech_node_ids if tid in verified_ids]
            new_nodes.append(
                GraphNode(
                    id=step_id,
                    workspace_id=workspace_id,
                    node_type=NodeType.JOURNEY_STEP,
                    label=f"{idx}. {step.title[:60]}",
                    layer="user",
                    summary=step.summary[:240],
                    metadata={"order": idx, "persona": step.persona, "linked_tech_node_ids": valid_tech},
                )
            )
            if prev_step_id is not None:
                new_edges.append(
                    GraphEdge(
                        id=f"{prefix}:jnext:{prev_step_id}:{step_id}",
                        workspace_id=workspace_id,
                        source_id=prev_step_id,
                        target_id=step_id,
                        edge_type=EdgeType.JOURNEY_NEXT,
                        label="next",
                    )
                )
            prev_step_id = step_id
    except GatewayError as exc:
        logger.warning("Stage 3 Call 2 failed (%s); falling back to heuristic features.", exc)
        fb_nodes, fb_edges, fb_features, fb_tours = _build_heuristic_features_and_tours(
            workspace_id, updated_nodes, edges
        )
        return Stage3Result(
            updated_nodes=updated_nodes,
            new_nodes=fb_nodes,
            new_edges=fb_edges,
            features=fb_features,
            tours=fb_tours,
            used_fallback=True,
            warning=f"LLM feature synthesis failed; used heuristic fallback: {exc}",
        )

    if not features:
        fb_nodes, fb_edges, fb_features, fb_tours = _build_heuristic_features_and_tours(
            workspace_id, updated_nodes, edges
        )
        return Stage3Result(
            updated_nodes=updated_nodes,
            new_nodes=fb_nodes,
            new_edges=fb_edges,
            features=fb_features,
            tours=fb_tours,
            used_fallback=True,
            warning="LLM returned empty features; used heuristic fallback.",
        )

    all_valid_ids = verified_ids | {n.id for n in new_nodes}
    tours: list[GuidedTour] = []
    try:
        tour_resp = await client.complete_json(
            system_prompt=(
                "Generate exactly 3 guided tours: "
                "(1) '5-Minute Architecture Overview' (technical), "
                "(2) 'End-to-End Request & Data Flow' (technical), "
                "(3) 'End-User Feature Walkthrough' (end_user). "
                "Every step MUST use an exact node_id from the provided list."
            ),
            user_prompt=(
                f"Tech nodes:\n{compact_nodes}\n\n"
                f"Feature nodes:\n{[{'id': n.id, 'label': n.label, 'summary': n.summary} for n in new_nodes]}"
            ),
            response_model=_TourSynthesisResponse,
        )
        for tour in tour_resp.tours:
            valid_steps = [
                TourStep(
                    node_id=s.node_id,
                    title=s.title,
                    narration=s.narration,
                    view=s.view,
                    sub_view=s.sub_view,
                )
                for s in tour.steps
                if s.node_id in all_valid_ids
            ]
            if valid_steps:
                tours.append(
                    GuidedTour(
                        id=str(uuid.uuid4()),
                        workspace_id=workspace_id,
                        title=tour.title,
                        audience=tour.audience,
                        description=tour.description,
                        steps=valid_steps,
                    )
                )
    except GatewayError as exc:
        logger.warning("Stage 3 Call 3 failed (%s); using heuristic tours.", exc)
        warning = f"LLM tour synthesis skipped: {exc}"

    if not tours:
        _fn, _fe, _ff, tours = _build_heuristic_features_and_tours(
            workspace_id, updated_nodes, edges
        )

    return Stage3Result(
        updated_nodes=updated_nodes,
        new_nodes=new_nodes,
        new_edges=new_edges,
        features=features,
        tours=tours,
        used_fallback=False,
        warning=warning,
    )
