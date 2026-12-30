"""Stage 2: Deterministic AST, route/auth, SQL/ORM ERD, and data-flow extraction."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp
from tree_sitter_language_pack import process as ts_process

from app.analysis.stage1_docs import DocChunkDraft, Stage1Result
from app.ingestion.indexer import IndexedFile
from app.models import AuthBadge, EdgeType, GraphEdge, GraphNode, NodeType

logger = logging.getLogger(__name__)

_TS_LANG_MAP: dict[str, str] = {
    "python": "python",
    "typescript": "typescript",
    "tsx": "tsx",
    "javascript": "javascript",
    "go": "go",
    "rust": "rust",
    "java": "java",
    "kotlin": "kotlin",
    "ruby": "ruby",
    "php": "php",
    "csharp": "c_sharp",
}

_PY_ROUTE_RE = re.compile(
    r"""^\s*@[A-Za-z_][A-Za-z0-9_]*\.(get|post|put|patch|delete|options|head|route)\(\s*["']([^"']+)["']([^)]*)\)""",
    re.MULTILINE,
)
_JS_ROUTE_RE = re.compile(
    r"""\b(?:app|router|server|fastify|api)\.(get|post|put|patch|delete|all)\(\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_NEST_ROUTE_RE = re.compile(
    r"""@(Get|Post|Put|Patch|Delete)\(\s*["']?([^"')]*?)["']?\s*\)""",
)
_GO_ROUTE_RE = re.compile(
    r"""\b[A-Za-z_][A-Za-z0-9_]*\.(GET|POST|PUT|PATCH|DELETE)\(\s*["']([^"']+)["']""",
)
_GO_HANDLE_RE = re.compile(r"""http\.HandleFunc\(\s*["']([^"']+)["']""")
_RUST_ATTR_RE = re.compile(r"""#\[(get|post|put|patch|delete)\(\s*["']([^"']+)["']""", re.IGNORECASE)
_RUST_ROUTE_RE = re.compile(r"""\.route\(\s*["']([^"']+)["']\s*,\s*(get|post|put|patch|delete)\(""", re.IGNORECASE)

_FETCH_RE = re.compile(
    r"""\bfetch\(\s*([`'"])([^`'"]+)\1(?:\s*,\s*\{([^}]{0,260})\})?""",
    re.DOTALL,
)
_AXIOS_RE = re.compile(
    r"""\b(?:axios|http|httpx|requests|client)\.(get|post|put|patch|delete)\(\s*([`'"])([^`'"]+)\2""",
    re.IGNORECASE,
)
_HTTP_METHOD_PROP_RE = re.compile(r"""\bmethod\s*:\s*["'](GET|POST|PUT|PATCH|DELETE)["']""", re.IGNORECASE)

_SQL_READ_RE = re.compile(r"""\b(?:FROM|JOIN)\s+[`"']?([A-Za-z_][A-Za-z0-9_]*)[`"']?""", re.IGNORECASE)
_SQL_WRITE_RE = re.compile(
    r"""\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+[`"']?([A-Za-z_][A-Za-z0-9_]*)[`"']?""",
    re.IGNORECASE,
)

_EVENT_PUB_RE = re.compile(
    r"""\b(?:publish_event|publish|emit|produce|send_event)\(\s*["']([A-Za-z0-9_.:-]+)["']""",
    re.IGNORECASE,
)
_EVENT_SUB_RE = re.compile(
    r"""\b(?:subscribe|consume|on_event|consumer)\(\s*["']([A-Za-z0-9_.:-]+)["']""",
    re.IGNORECASE,
)

_PRISMA_MODEL_RE = re.compile(r"""model\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}""", re.DOTALL)
_SQLALCHEMY_TABLE_RE = re.compile(
    r"""class\s+([A-Za-z_][A-Za-z0-9_]*)\([^)]*(?:Base|Model)[^)]*\)\s*:([\s\S]{0,1200}?)(?=\nclass\s|\Z)""",
)
_SQLALCHEMY_COL_RE = re.compile(r"""^\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:mapped_column|Column)\(""", re.MULTILINE)
_SQLALCHEMY_NAME_RE = re.compile(r"""__tablename__\s*=\s*["']([^"']+)["']""")

_PY_DEF_FALLBACK_RE = re.compile(r"""^(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(""", re.MULTILINE)
_PY_CLASS_FALLBACK_RE = re.compile(r"""^class\s+([A-Za-z_][A-Za-z0-9_]*)\b""", re.MULTILINE)
_JS_FUNC_FALLBACK_RE = re.compile(
    r"""^(?:export\s+)?(?:async\s+)?(?:function|class)\s+([A-Za-z_][A-Za-z0-9_]*)\b""",
    re.MULTILINE,
)

_SQL_STOPWORDS = frozenset(
    {
        "select",
        "where",
        "values",
        "set",
        "table",
        "dual",
        "null",
        "true",
        "false",
        "inner",
        "left",
        "right",
        "outer",
        "on",
        "as",
        "and",
        "or",
        "now",
        "current_timestamp",
    }
)


@dataclass
class ExtractedEndpoint:
    """Verified endpoint discovered in source code."""

    node_id: str
    repo_id: str
    method: str
    path: str
    auth_badge: AuthBadge
    file_path: str
    start_line: int
    end_line: int


@dataclass
class TableColumn:
    """Column metadata extracted from SQL DDL or ORM models."""

    name: str
    col_type: str
    is_pk: bool = False
    is_nullable: bool = True
    fk_target: str | None = None


@dataclass
class ExtractedTable:
    """Database table extracted from SQL DDL migrations."""

    name: str
    node_id: str
    columns: list[TableColumn] = field(default_factory=list)
    file_path: str = ""
    start_line: int = 1


@dataclass
class OrmTableSpec:
    """ORM model table specification used for schema_drift comparison."""

    table_name: str
    columns: list[str] = field(default_factory=list)
    file_path: str = ""
    start_line: int = 1


@dataclass
class OutboundCall:
    """Outbound HTTP call detected in source code."""

    repo_id: str
    source_node_id: str
    method: str
    target_url: str
    file_path: str
    line: int


@dataclass
class EventLink:
    """Message broker publish or consume call detected in source code."""

    repo_id: str
    source_node_id: str
    direction: str  # publish | consume
    topic: str
    file_path: str
    line: int


@dataclass
class Stage2Result:
    """Aggregated deterministic graph entities from Stage 2."""

    nodes: list[GraphNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)
    code_chunks: list[DocChunkDraft] = field(default_factory=list)
    endpoints: list[ExtractedEndpoint] = field(default_factory=list)
    tables: list[ExtractedTable] = field(default_factory=list)
    orm_tables: list[OrmTableSpec] = field(default_factory=list)
    outbound_calls: list[OutboundCall] = field(default_factory=list)
    event_links: list[EventLink] = field(default_factory=list)


def _ws_prefix(workspace_id: str) -> str:
    return workspace_id[:8]


def _classify_auth_badge(snippet: str) -> AuthBadge:
    lower = snippet.lower()
    if any(k in lower for k in ("require_admin", "role_admin", "is_admin", "admin_only", "roles('admin')")):
        return AuthBadge.ROLE_ADMIN
    if any(k in lower for k in ("oauth", "oauth2")):
        return AuthBadge.OAUTH
    if any(k in lower for k in ("api_key", "apikey", "x-api-key", "verify_api_key")):
        return AuthBadge.API_KEY
    if any(k in lower for k in ("service_internal", "internal_auth", "mtls")):
        return AuthBadge.SERVICE_INTERNAL
    if any(
        k in lower
        for k in (
            "get_current_user",
            "jwt",
            "httpbearer",
            "require_auth",
            "authmiddleware",
            "authenticate",
            "verify_token",
            "jwtauth",
            "bearer",
            "depends(bearer",
        )
    ):
        return AuthBadge.JWT
    return AuthBadge.PUBLIC


def _line_number_at(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _extract_python_block(lines: list[str], start_idx_0: int) -> tuple[str, int]:
    """Return function snippet and 1-indexed end line following a route decorator."""
    end_idx = min(len(lines), start_idx_0 + 22)
    def_seen = False
    for idx in range(start_idx_0, min(len(lines), start_idx_0 + 60)):
        line = lines[idx]
        if not def_seen:
            if line.lstrip().startswith(("def ", "async def ")):
                def_seen = True
            continue
        if line.strip() and not line.startswith((" ", "\t")):
            if not line.lstrip().startswith((")", "]", "}")):
                end_idx = idx
                break
        end_idx = idx + 1
    return "\n".join(lines[start_idx_0:end_idx]), max(start_idx_0 + 1, end_idx)


def _extract_ast_summary(text: str, language: str | None) -> tuple[list[dict[str, Any]], list[str]]:
    """Run tree-sitter-language-pack process() with safe regex fallback."""
    symbols: list[dict[str, Any]] = []
    imports: list[str] = []
    ts_lang = _TS_LANG_MAP.get(language or "")
    if ts_lang:
        try:
            result = ts_process(text, {"language": ts_lang})
            for item in getattr(result, "structure", []) or []:
                span = getattr(item, "span", None)
                symbols.append(
                    {
                        "name": str(getattr(item, "name", "")),
                        "kind": str(getattr(item, "kind", "")).lower(),
                        "start_line": int(getattr(span, "start_line", 1)) if span else 1,
                        "end_line": int(getattr(span, "end_line", 1)) if span else 1,
                        "signature": str(getattr(item, "signature", "") or ""),
                    }
                )
            for imp in getattr(result, "imports", []) or []:
                src = str(getattr(imp, "source", "")).strip()
                if src:
                    imports.append(src)
            return symbols, imports
        except Exception as exc:
            logger.debug("tree-sitter fallback for language=%s: %s", ts_lang, exc)

    if language == "python":
        for match in _PY_CLASS_FALLBACK_RE.finditer(text):
            ln = _line_number_at(text, match.start())
            symbols.append({"name": match.group(1), "kind": "class", "start_line": ln, "end_line": ln, "signature": ""})
        for match in _PY_DEF_FALLBACK_RE.finditer(text):
            ln = _line_number_at(text, match.start())
            symbols.append({"name": match.group(1), "kind": "function", "start_line": ln, "end_line": ln, "signature": ""})
    elif language in ("typescript", "tsx", "javascript"):
        for match in _JS_FUNC_FALLBACK_RE.finditer(text):
            ln = _line_number_at(text, match.start())
            symbols.append({"name": match.group(1), "kind": "function", "start_line": ln, "end_line": ln, "signature": ""})
    return symbols, imports


def _infer_service_key(rel_path: str, declared_names: list[str]) -> str:
    parts = Path(rel_path).parts
    if len(parts) > 1:
        top = parts[0].lower()
        for name in declared_names:
            if name.lower() == top or (name.lower() == "api" and top == "backend"):
                return name.lower()
        return top
    return "root"


def _parse_sql_file(
    workspace_id: str,
    repo_id: str,
    rel_path: str,
    text: str,
) -> tuple[list[ExtractedTable], list[GraphEdge]]:
    prefix = _ws_prefix(workspace_id)
    tables: list[ExtractedTable] = []
    fk_edges: list[GraphEdge] = []

    try:
        statements = sqlglot.parse(text, read="postgres")
    except Exception:
        statements = []

    parsed_names: set[str] = set()
    for stmt in statements:
        if not isinstance(stmt, exp.Create) or str(stmt.args.get("kind", "")).upper() != "TABLE":
            continue
        schema_expr = stmt.this
        if not isinstance(schema_expr, exp.Schema):
            continue
        table_expr = schema_expr.this
        table_name = table_expr.name.lower() if hasattr(table_expr, "name") else ""
        if not table_name:
            continue
        parsed_names.add(table_name)
        table_node_id = f"{prefix}:db_table:{table_name}"
        columns: list[TableColumn] = []
        fk_refs: list[tuple[str, str]] = []

        for elem in schema_expr.expressions:
            if isinstance(elem, exp.ColumnDef):
                col_name = elem.name
                col_type = elem.kind.sql() if elem.kind else "TEXT"
                is_pk = False
                is_nullable = True
                fk_target: str | None = None
                for constraint in elem.constraints:
                    c_kind = constraint.kind
                    if isinstance(c_kind, exp.PrimaryKeyColumnConstraint):
                        is_pk = True
                        is_nullable = False
                    elif isinstance(c_kind, exp.NotNullColumnConstraint):
                        is_nullable = False
                    elif isinstance(c_kind, exp.Reference):
                        ref_table_node = c_kind.find(exp.Table)
                        if ref_table_node and ref_table_node.name:
                            fk_target = ref_table_node.name.lower()
                            fk_refs.append((col_name, fk_target))
                columns.append(
                    TableColumn(
                        name=col_name,
                        col_type=col_type,
                        is_pk=is_pk,
                        is_nullable=is_nullable,
                        fk_target=fk_target,
                    )
                )
            elif isinstance(elem, exp.ForeignKey):
                ref = elem.find(exp.Reference)
                if ref:
                    ref_table = ref.find(exp.Table)
                    if ref_table and ref_table.name:
                        cols = [c.name for c in elem.expressions if hasattr(c, "name")]
                        fk_refs.append((",".join(cols) or "fk", ref_table.name.lower()))

        line_match = re.search(rf"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?{re.escape(table_name)}\b", text, re.IGNORECASE)
        start_line = _line_number_at(text, line_match.start()) if line_match else 1
        tables.append(
            ExtractedTable(
                name=table_name,
                node_id=table_node_id,
                columns=columns,
                file_path=rel_path,
                start_line=start_line,
            )
        )
        for col_name, target_table in fk_refs:
            target_node_id = f"{prefix}:db_table:{target_table}"
            fk_edges.append(
                GraphEdge(
                    id=f"{prefix}:fk:{table_name}:{col_name}:{target_table}",
                    workspace_id=workspace_id,
                    source_id=table_node_id,
                    target_id=target_node_id,
                    edge_type=EdgeType.FOREIGN_KEY,
                    label=f"{col_name} -> {target_table}",
                    metadata={"column": col_name, "repo_id": repo_id},
                )
            )

    if not tables:
        for match in re.finditer(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"']?([A-Za-z_][A-Za-z0-9_]*)[`\"']?\s*\(([^;]+)\)",
            text,
            re.IGNORECASE | re.DOTALL,
        ):
            table_name = match.group(1).lower()
            if table_name in parsed_names:
                continue
            body = match.group(2)
            table_node_id = f"{prefix}:db_table:{table_name}"
            columns = []
            for raw_line in body.split(","):
                stripped = raw_line.strip()
                if not stripped:
                    continue
                upper = stripped.upper()
                if upper.startswith(("CONSTRAINT ", "PRIMARY ", "FOREIGN ", "UNIQUE ", "CHECK ")):
                    continue
                parts = stripped.split()
                col_name = parts[0].strip("`\"'")
                col_type = parts[1] if len(parts) > 1 else "TEXT"
                fk_match = re.search(r"REFERENCES\s+[`\"']?([A-Za-z_][A-Za-z0-9_]*)", stripped, re.IGNORECASE)
                fk_target = fk_match.group(1).lower() if fk_match else None
                columns.append(
                    TableColumn(
                        name=col_name,
                        col_type=col_type,
                        is_pk="PRIMARY KEY" in upper,
                        is_nullable="NOT NULL" not in upper,
                        fk_target=fk_target,
                    )
                )
                if fk_target:
                    fk_edges.append(
                        GraphEdge(
                            id=f"{prefix}:fk:{table_name}:{col_name}:{fk_target}",
                            workspace_id=workspace_id,
                            source_id=table_node_id,
                            target_id=f"{prefix}:db_table:{fk_target}",
                            edge_type=EdgeType.FOREIGN_KEY,
                            label=f"{col_name} -> {fk_target}",
                            metadata={"column": col_name, "repo_id": repo_id},
                        )
                    )
            tables.append(
                ExtractedTable(
                    name=table_name,
                    node_id=table_node_id,
                    columns=columns,
                    file_path=rel_path,
                    start_line=_line_number_at(text, match.start()),
                )
            )
    return tables, fk_edges


def _extract_orm_models(rel_path: str, language: str | None, text: str) -> list[OrmTableSpec]:
    specs: list[OrmTableSpec] = []
    if language == "prisma" or rel_path.lower().endswith(".prisma"):
        for match in _PRISMA_MODEL_RE.finditer(text):
            model_name = match.group(1).lower()
            body = match.group(2)
            cols = []
            for line in body.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("//") or stripped.startswith("@@"):
                    continue
                parts = stripped.split()
                if len(parts) >= 2:
                    cols.append(parts[0])
            specs.append(
                OrmTableSpec(
                    table_name=model_name,
                    columns=cols,
                    file_path=rel_path,
                    start_line=_line_number_at(text, match.start()),
                )
            )
    elif language == "python" and "__tablename__" in text:
        for match in _SQLALCHEMY_TABLE_RE.finditer(text):
            body = match.group(2)
            name_match = _SQLALCHEMY_NAME_RE.search(body)
            if not name_match:
                continue
            cols = [m.group(1) for m in _SQLALCHEMY_COL_RE.finditer(body)]
            specs.append(
                OrmTableSpec(
                    table_name=name_match.group(1).lower(),
                    columns=cols,
                    file_path=rel_path,
                    start_line=_line_number_at(text, match.start()),
                )
            )
    return specs


def _extract_sql_table_refs(snippet: str, known_tables: set[str]) -> tuple[set[str], set[str]]:
    reads: set[str] = set()
    writes: set[str] = set()
    for match in _SQL_READ_RE.finditer(snippet):
        candidate = match.group(1).lower()
        if candidate not in _SQL_STOPWORDS and (not known_tables or candidate in known_tables):
            reads.add(candidate)
    for match in _SQL_WRITE_RE.finditer(snippet):
        candidate = match.group(1).lower()
        if candidate not in _SQL_STOPWORDS and (not known_tables or candidate in known_tables):
            writes.add(candidate)
    return reads, writes


def run_stage2_static(
    workspace_id: str,
    repo_id: str,
    repo_name: str,
    files: list[IndexedFile],
    stage1: Stage1Result,
) -> Stage2Result:
    """Run deterministic AST, route/auth, SQL/ORM ERD, and data-flow extraction."""
    prefix = _ws_prefix(workspace_id)
    repo_short = repo_id[:8]
    out = Stage2Result()
    nodes_by_id: dict[str, GraphNode] = {}
    edges_by_id: dict[str, GraphEdge] = {}

    def add_node(node: GraphNode) -> None:
        nodes_by_id[node.id] = node

    def add_edge(edge: GraphEdge) -> None:
        edges_by_id[edge.id] = edge

    repo_node_id = f"{prefix}:repo:{repo_short}"
    add_node(
        GraphNode(
            id=repo_node_id,
            workspace_id=workspace_id,
            repo_id=repo_id,
            node_type=NodeType.REPO,
            label=repo_name,
            layer="api",
            summary=f"Repository {repo_name}",
            metadata={"frameworks": stage1.frameworks, "env_keys": stage1.env_keys},
        )
    )

    declared_svc_names = [s.name for s in stage1.declared_services]
    service_nodes: dict[str, str] = {}
    for svc in stage1.declared_services:
        svc_key = svc.name.lower()
        if svc.kind in ("database", "queue", "cache"):
            node_type = NodeType.EXTERNAL_SERVICE if svc.kind != "database" else NodeType.SERVICE
            layer = "data"
        else:
            node_type = NodeType.SERVICE
            layer = "presentation" if svc.kind == "frontend" else "api"
        svc_node_id = f"{prefix}:service:{repo_short}:{svc_key}"
        service_nodes[svc_key] = svc_node_id
        add_node(
            GraphNode(
                id=svc_node_id,
                workspace_id=workspace_id,
                repo_id=repo_id,
                parent_id=repo_node_id,
                node_type=node_type,
                label=svc.name,
                layer=layer,
                summary=f"{svc.kind.title()} service ({svc.image or svc.build or 'local'})",
                file_path=svc.source_file or None,
                metadata={
                    "kind": svc.kind,
                    "image": svc.image,
                    "build": svc.build,
                    "ports": svc.ports,
                    "depends_on": svc.depends_on,
                    "frameworks": stage1.frameworks if svc.kind == "service" else [],
                },
            )
        )
        add_edge(
            GraphEdge(
                id=f"{prefix}:contains:{repo_short}:{svc_key}",
                workspace_id=workspace_id,
                source_id=repo_node_id,
                target_id=svc_node_id,
                edge_type=EdgeType.CONTAINS,
                label="contains",
            )
        )

    for sdk_name in stage1.external_sdks:
        sdk_slug = re.sub(r"[^a-z0-9]+", "_", sdk_name.lower()).strip("_")
        ext_id = f"{prefix}:external_service:{sdk_slug}"
        add_node(
            GraphNode(
                id=ext_id,
                workspace_id=workspace_id,
                repo_id=repo_id,
                node_type=NodeType.EXTERNAL_SERVICE,
                label=sdk_name,
                layer="external",
                summary=f"External SDK/service dependency: {sdk_name}",
                auth_badge=AuthBadge.API_KEY,
                metadata={"sdk": sdk_name},
            )
        )

    # First pass: parse SQL DDL so known table names are ready for code data-flow linking.
    known_tables: set[str] = set()
    for item in files:
        if item.language == "sql" or item.rel_path.lower().endswith(".sql"):
            try:
                sql_text = item.abs_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            tables, fk_edges = _parse_sql_file(workspace_id, repo_id, item.rel_path, sql_text)
            for table in tables:
                known_tables.add(table.name)
                out.tables.append(table)
                add_node(
                    GraphNode(
                        id=table.node_id,
                        workspace_id=workspace_id,
                        repo_id=repo_id,
                        node_type=NodeType.DB_TABLE,
                        label=table.name,
                        layer="data",
                        summary=f"Database table '{table.name}' ({len(table.columns)} columns)",
                        file_path=table.file_path,
                        start_line=table.start_line,
                        metadata={
                            "columns": [
                                {
                                    "name": c.name,
                                    "type": c.col_type,
                                    "is_pk": c.is_pk,
                                    "is_nullable": c.is_nullable,
                                    "fk_target": c.fk_target,
                                }
                                for c in table.columns
                            ]
                        },
                    )
                )
            for fk in fk_edges:
                add_edge(fk)

    # Second pass: source files (AST, routes/auth, ORM, outbound calls, DB read/write, events).
    file_imports: list[tuple[str, str]] = []
    module_by_stem: dict[str, str] = {}

    for item in files:
        if item.language not in (
            "python",
            "typescript",
            "tsx",
            "javascript",
            "go",
            "rust",
            "prisma",
        ):
            continue
        try:
            text = item.abs_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        out.orm_tables.extend(_extract_orm_models(item.rel_path, item.language, text))
        if item.language == "prisma":
            continue

        svc_key = _infer_service_key(item.rel_path, declared_svc_names)
        svc_node_id = service_nodes.get(svc_key)
        if svc_node_id is None:
            svc_node_id = f"{prefix}:service:{repo_short}:{svc_key}"
            service_nodes[svc_key] = svc_node_id
            layer = "presentation" if svc_key in ("frontend", "web", "ui", "client") else "api"
            add_node(
                GraphNode(
                    id=svc_node_id,
                    workspace_id=workspace_id,
                    repo_id=repo_id,
                    parent_id=repo_node_id,
                    node_type=NodeType.SERVICE,
                    label=svc_key,
                    layer=layer,
                    summary=f"Discovered module group '{svc_key}'",
                    metadata={"kind": "frontend" if layer == "presentation" else "service"},
                )
            )
            add_edge(
                GraphEdge(
                    id=f"{prefix}:contains:{repo_short}:{svc_key}",
                    workspace_id=workspace_id,
                    source_id=repo_node_id,
                    target_id=svc_node_id,
                    edge_type=EdgeType.CONTAINS,
                    label="contains",
                )
            )

        mod_node_id = f"{prefix}:module:{repo_short}:{item.rel_path}"
        symbols, imports = _extract_ast_summary(text, item.language)
        layer = "presentation" if svc_key in ("frontend", "web", "ui", "client") else "business"
        add_node(
            GraphNode(
                id=mod_node_id,
                workspace_id=workspace_id,
                repo_id=repo_id,
                parent_id=svc_node_id,
                node_type=NodeType.MODULE,
                label=Path(item.rel_path).name,
                layer=layer,
                summary=f"{item.rel_path} ({len(symbols)} symbols)",
                file_path=item.rel_path,
                start_line=1,
                end_line=max(1, item.line_count),
                metadata={
                    "language": item.language,
                    "symbols": symbols[:40],
                    "imports": imports[:40],
                },
            )
        )
        add_edge(
            GraphEdge(
                id=f"{prefix}:contains:{repo_short}:{item.rel_path}",
                workspace_id=workspace_id,
                source_id=svc_node_id,
                target_id=mod_node_id,
                edge_type=EdgeType.CONTAINS,
                label="contains",
            )
        )

        module_by_stem[Path(item.rel_path).stem] = mod_node_id
        for imp in imports:
            file_imports.append((mod_node_id, imp))

        out.code_chunks.append(
            DocChunkDraft(
                repo_id=repo_id,
                source_kind="code",
                file_path=item.rel_path,
                start_line=1,
                end_line=max(1, item.line_count),
                content=f"File: {item.rel_path}\n{text[:3200]}",
            )
        )

        lines = text.splitlines()

        # Route extraction by language
        discovered_routes: list[tuple[str, str, int, int, str]] = []
        if item.language == "python":
            for match in _PY_ROUTE_RE.finditer(text):
                method_raw = match.group(1).upper()
                if method_raw == "ROUTE":
                    methods_m = re.search(r"methods\s*=\s*\[([^\]]+)\]", match.group(3))
                    method = (
                        re.findall(r"['\"]([A-Za-z]+)['\"]", methods_m.group(1))[0].upper()
                        if methods_m
                        else "GET"
                    )
                else:
                    method = method_raw
                route_path = match.group(2)
                start_line = _line_number_at(text, match.start())
                snippet, end_line = _extract_python_block(lines, start_line - 1)
                discovered_routes.append((method, route_path, start_line, end_line, snippet))
        elif item.language in ("typescript", "tsx", "javascript"):
            for match in _JS_ROUTE_RE.finditer(text):
                start_line = _line_number_at(text, match.start())
                end_line = min(len(lines), start_line + 18)
                snippet = "\n".join(lines[start_line - 1 : end_line])
                discovered_routes.append((match.group(1).upper(), match.group(2), start_line, end_line, snippet))
            for match in _NEST_ROUTE_RE.finditer(text):
                start_line = _line_number_at(text, match.start())
                end_line = min(len(lines), start_line + 18)
                snippet = "\n".join(lines[start_line - 1 : end_line])
                route_path = "/" + match.group(2).lstrip("/") if match.group(2) else "/"
                discovered_routes.append((match.group(1).upper(), route_path, start_line, end_line, snippet))
        elif item.language == "go":
            for match in _GO_ROUTE_RE.finditer(text):
                start_line = _line_number_at(text, match.start())
                end_line = min(len(lines), start_line + 14)
                discovered_routes.append(
                    (match.group(1).upper(), match.group(2), start_line, end_line, "\n".join(lines[start_line - 1 : end_line]))
                )
            for match in _GO_HANDLE_RE.finditer(text):
                start_line = _line_number_at(text, match.start())
                end_line = min(len(lines), start_line + 14)
                discovered_routes.append(
                    ("GET", match.group(1), start_line, end_line, "\n".join(lines[start_line - 1 : end_line]))
                )
        elif item.language == "rust":
            for match in _RUST_ATTR_RE.finditer(text):
                start_line = _line_number_at(text, match.start())
                end_line = min(len(lines), start_line + 18)
                discovered_routes.append(
                    (match.group(1).upper(), match.group(2), start_line, end_line, "\n".join(lines[start_line - 1 : end_line]))
                )
            for match in _RUST_ROUTE_RE.finditer(text):
                start_line = _line_number_at(text, match.start())
                end_line = min(len(lines), start_line + 18)
                discovered_routes.append(
                    (match.group(2).upper(), match.group(1), start_line, end_line, "\n".join(lines[start_line - 1 : end_line]))
                )

        endpoint_spans: list[tuple[int, int, str]] = []
        for method, route_path, start_line, end_line, snippet in discovered_routes:
            badge = _classify_auth_badge(snippet)
            ep_node_id = f"{prefix}:api_endpoint:{repo_short}:{method}:{route_path}"
            endpoint_spans.append((start_line, end_line, ep_node_id))
            out.endpoints.append(
                ExtractedEndpoint(
                    node_id=ep_node_id,
                    repo_id=repo_id,
                    method=method,
                    path=route_path,
                    auth_badge=badge,
                    file_path=item.rel_path,
                    start_line=start_line,
                    end_line=end_line,
                )
            )
            add_node(
                GraphNode(
                    id=ep_node_id,
                    workspace_id=workspace_id,
                    repo_id=repo_id,
                    parent_id=svc_node_id,
                    node_type=NodeType.API_ENDPOINT,
                    label=f"{method} {route_path}",
                    layer="api",
                    summary=f"{method} {route_path} ({badge.value})",
                    auth_badge=badge,
                    file_path=item.rel_path,
                    start_line=start_line,
                    end_line=end_line,
                    metadata={"method": method, "path": route_path},
                )
            )
            add_edge(
                GraphEdge(
                    id=f"{prefix}:contains:{svc_node_id}:{ep_node_id}",
                    workspace_id=workspace_id,
                    source_id=svc_node_id,
                    target_id=ep_node_id,
                    edge_type=EdgeType.CONTAINS,
                    label="exposes",
                )
            )

            # DB read/write edges scoped to this endpoint handler
            reads, writes = _extract_sql_table_refs(snippet, known_tables)
            for tbl in sorted(reads):
                tbl_id = f"{prefix}:db_table:{tbl}"
                add_edge(
                    GraphEdge(
                        id=f"{prefix}:db_read:{ep_node_id}:{tbl}",
                        workspace_id=workspace_id,
                        source_id=ep_node_id,
                        target_id=tbl_id,
                        edge_type=EdgeType.DB_READ,
                        label="reads",
                    )
                )
            for tbl in sorted(writes):
                tbl_id = f"{prefix}:db_table:{tbl}"
                add_edge(
                    GraphEdge(
                        id=f"{prefix}:db_write:{ep_node_id}:{tbl}",
                        workspace_id=workspace_id,
                        source_id=ep_node_id,
                        target_id=tbl_id,
                        edge_type=EdgeType.DB_WRITE,
                        label="writes",
                    )
                )

        def _owner_node_for_line(ln: int) -> str:
            for s_ln, e_ln, ep_id in endpoint_spans:
                if s_ln <= ln <= e_ln:
                    return ep_id
            return mod_node_id

        # Outbound HTTP calls
        for match in _FETCH_RE.finditer(text):
            url = match.group(2)
            options = match.group(3) or ""
            m_match = _HTTP_METHOD_PROP_RE.search(options)
            method = m_match.group(1).upper() if m_match else "GET"
            ln = _line_number_at(text, match.start())
            out.outbound_calls.append(
                OutboundCall(
                    repo_id=repo_id,
                    source_node_id=_owner_node_for_line(ln),
                    method=method,
                    target_url=url,
                    file_path=item.rel_path,
                    line=ln,
                )
            )
        for match in _AXIOS_RE.finditer(text):
            ln = _line_number_at(text, match.start())
            out.outbound_calls.append(
                OutboundCall(
                    repo_id=repo_id,
                    source_node_id=_owner_node_for_line(ln),
                    method=match.group(1).upper(),
                    target_url=match.group(3),
                    file_path=item.rel_path,
                    line=ln,
                )
            )

        # Event pub/sub calls
        for match in _EVENT_PUB_RE.finditer(text):
            ln = _line_number_at(text, match.start())
            topic = match.group(1)
            src_id = _owner_node_for_line(ln)
            out.event_links.append(
                EventLink(
                    repo_id=repo_id,
                    source_node_id=src_id,
                    direction="publish",
                    topic=topic,
                    file_path=item.rel_path,
                    line=ln,
                )
            )
        for match in _EVENT_SUB_RE.finditer(text):
            ln = _line_number_at(text, match.start())
            topic = match.group(1)
            src_id = _owner_node_for_line(ln)
            out.event_links.append(
                EventLink(
                    repo_id=repo_id,
                    source_node_id=src_id,
                    direction="consume",
                    topic=topic,
                    file_path=item.rel_path,
                    line=ln,
                )
            )

    # Resolve simple internal import edges
    for src_mod_id, imp_text in file_imports:
        for stem, target_mod_id in module_by_stem.items():
            if target_mod_id == src_mod_id or len(stem) < 3:
                continue
            if re.search(rf"\b{re.escape(stem)}\b", imp_text):
                add_edge(
                    GraphEdge(
                        id=f"{prefix}:imports:{src_mod_id}:{target_mod_id}",
                        workspace_id=workspace_id,
                        source_id=src_mod_id,
                        target_id=target_mod_id,
                        edge_type=EdgeType.IMPORTS,
                        label="imports",
                    )
                )

    out.nodes = list(nodes_by_id.values())
    out.edges = list(edges_by_id.values())
    return out
