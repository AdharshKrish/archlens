"""Canonical Pydantic models and enums for ArchLens."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class NodeType(str, Enum):
    """Canonical graph node types shared with the frontend."""

    REPO = "repo"
    SERVICE = "service"
    LAYER = "layer"
    MODULE = "module"
    API_ENDPOINT = "api_endpoint"
    EVENT_TOPIC = "event_topic"
    DB_TABLE = "db_table"
    EXTERNAL_SERVICE = "external_service"
    GROUP = "group"
    USER_FEATURE = "user_feature"
    JOURNEY_STEP = "journey_step"


class EdgeType(str, Enum):
    """Canonical graph edge types shared with the frontend."""

    CONTAINS = "contains"
    HTTP_CALL = "http_call"
    EVENT_PUBLISH = "event_publish"
    EVENT_CONSUME = "event_consume"
    DB_READ = "db_read"
    DB_WRITE = "db_write"
    FOREIGN_KEY = "foreign_key"
    IMPORTS = "imports"
    IMPLEMENTS_FEATURE = "implements_feature"
    JOURNEY_NEXT = "journey_next"
    CROSS_REPO_CALL = "cross_repo_call"
    BUNDLED = "bundled"


class AuthBadge(str, Enum):
    """Authentication classification for API endpoints and edges."""

    PUBLIC = "public"
    JWT = "jwt"
    OAUTH = "oauth"
    API_KEY = "api_key"
    ROLE_ADMIN = "role_admin"
    SERVICE_INTERNAL = "service_internal"
    UNKNOWN = "unknown"


class DriftType(str, Enum):
    """Types of drift detected between docs/specs and code."""

    UNDOCUMENTED_ENDPOINT = "undocumented_endpoint"
    STALE_DOC_ENDPOINT = "stale_doc_endpoint"
    SCHEMA_DRIFT = "schema_drift"
    AUTH_MISMATCH = "auth_mismatch"


class DriftSeverity(str, Enum):
    """Severity level for architecture/documentation drift issues."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class HealthResponse(BaseModel):
    """Public health check payload (contains only non-sensitive booleans)."""

    status: str = "ok"
    gh_cli_available: bool
    sqlite_vec_available: bool
    auth_required: bool
    agy_gateway_reachable: bool
    llm_configured: bool
    github_app_configured: bool = False


class GitHubRepoItem(BaseModel):
    """Accessible repository discovered via the server-configured GitHub App."""

    full_name: str
    private: bool = True
    default_branch: str = "main"
    description: str = ""
    html_url: str = ""


class WorkspaceCreate(BaseModel):
    """Request body for creating a workspace."""

    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class WorkspaceResponse(BaseModel):
    """Workspace summary returned by workspace endpoints."""

    id: str
    name: str
    description: str = ""
    status: str = "idle"
    repo_count: int = 0
    last_analyzed_at: str | None = None
    created_at: str


class RepositoryResponse(BaseModel):
    """Public repository record (never exposes secrets or raw PEM content)."""

    id: str
    workspace_id: str
    name: str
    source_type: Literal["local", "github"]
    source_uri: str
    local_clone_path: str
    auth_mode: Literal["none", "github_app"] = "none"
    github_app_id: str | None = None
    has_pem: bool = False
    last_commit_sha: str | None = None
    created_at: str


class RepoAuthTestResponse(BaseModel):
    """Result of testing GitHub App credentials against owner/repo."""

    ok: bool
    owner: str
    repo: str
    message: str
    installation_id: int | None = None


class AnalyzeRequest(BaseModel):
    """Request body for triggering workspace analysis."""

    force_rebuild: bool = False


class AnalyzeTriggerResponse(BaseModel):
    """Response returned when an analysis job starts."""

    job_id: str
    workspace_id: str
    status: str = "analyzing"


class AnalyzeProgressEvent(BaseModel):
    """SSE payload emitted during repository analysis."""

    stage: str
    progress_pct: int = Field(ge=0, le=100)
    message: str
    done: bool = False
    error: str | None = None


class GraphNode(BaseModel):
    """Canonical graph node serialized to the frontend and stored in SQLite."""

    id: str
    workspace_id: str
    repo_id: str | None = None
    parent_id: str | None = None
    node_type: NodeType
    label: str
    layer: str | None = None
    summary: str = ""
    auth_badge: AuthBadge = AuthBadge.UNKNOWN
    file_path: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(BaseModel):
    """Canonical graph edge serialized to the frontend and stored in SQLite."""

    id: str
    workspace_id: str
    source_id: str
    target_id: str
    edge_type: EdgeType
    label: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphStats(BaseModel):
    """Summary metrics for raw vs. hierarchically grouped graph responses."""

    total_leaf_nodes: int
    total_raw_edges: int
    visible_groups: int
    visible_layers: int
    visible_edges: int


class GraphResponse(BaseModel):
    """Graph payload for a given view and sub-view."""

    view: str
    sub_view: str
    detail: Literal["overview", "grouped", "full"] = "full"
    drill_group_id: str | None = None
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    leaf_to_group: dict[str, str] = Field(default_factory=dict)
    group_to_layer: dict[str, str] = Field(default_factory=dict)
    stats: GraphStats | None = None


class DriftIssue(BaseModel):
    """Single detected drift mismatch between documentation and code."""

    id: str
    workspace_id: str
    drift_type: DriftType
    severity: DriftSeverity
    title: str
    description: str
    node_id: str | None = None
    doc_ref: str | None = None
    code_ref: str | None = None


class UserFeature(BaseModel):
    """End-user feature entry linked to verified technical nodes."""

    id: str
    workspace_id: str
    node_id: str
    domain: str
    persona: str
    title: str
    summary: str
    how_to_markdown: str
    linked_tech_node_ids: list[str] = Field(default_factory=list)


class TourStep(BaseModel):
    """Single stop inside an interactive guided tour."""

    node_id: str
    title: str
    narration: str
    view: Literal["technical", "end_user"] = "technical"
    sub_view: str = "system"


class GuidedTour(BaseModel):
    """Guided tour definition referencing verified node IDs."""

    id: str
    workspace_id: str
    title: str
    audience: Literal["technical", "end_user"]
    description: str
    steps: list[TourStep] = Field(default_factory=list)


class ImpactResult(BaseModel):
    """Blast-radius impact computation result."""

    origin_node_id: str
    upstream_ids: list[str] = Field(default_factory=list)
    downstream_ids: list[str] = Field(default_factory=list)
    affected_feature_ids: list[str] = Field(default_factory=list)
    highlighted_edge_ids: list[str] = Field(default_factory=list)
    hop_distances: dict[str, int] = Field(default_factory=dict)


class TraceHop(BaseModel):
    """One BFS hop level along a traced request path."""

    level: int
    node_ids: list[str] = Field(default_factory=list)
    edge_ids: list[str] = Field(default_factory=list)


class TraceResult(BaseModel):
    """Ordered request/data-flow path trace result."""

    start_node_id: str
    hops: list[TraceHop] = Field(default_factory=list)
    visited_node_ids: list[str] = Field(default_factory=list)
    highlighted_edge_ids: list[str] = Field(default_factory=list)


class SearchHit(BaseModel):
    """Global search hit returned by /api/workspaces/{id}/search."""

    kind: Literal["node", "feature", "chunk", "drift"]
    id: str
    label: str
    subtitle: str = ""
    node_type: str | None = None
    file_path: str | None = None
    start_line: int | None = None


class FilePeekResponse(BaseModel):
    """Code slice returned for the Code Peek Drawer."""

    repo_id: str
    path: str
    language: str
    start_line: int
    end_line: int
    total_lines: int
    content: str


class ChatRequest(BaseModel):
    """Request body for tool-calling RAG chat."""

    message: str = Field(..., min_length=1, max_length=8000)
    audience: Literal["architect", "end_user"] = "architect"
    focused_node_id: str | None = None


class ChatMessageRecord(BaseModel):
    """Persisted chat message record."""

    id: str
    workspace_id: str
    role: Literal["user", "assistant"]
    audience: Literal["architect", "end_user"]
    focused_node_id: str | None = None
    content: str
    created_at: str
