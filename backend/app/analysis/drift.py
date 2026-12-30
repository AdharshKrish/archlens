"""Drift detector comparing Stage 1 docs/specs against Stage 2 static code/schema."""

from __future__ import annotations

import uuid

from app.analysis.stage1_docs import DeclaredEndpoint, Stage1Result
from app.analysis.stage2_static import ExtractedEndpoint, ExtractedTable, OrmTableSpec
from app.analysis.stitcher import normalize_path
from app.models import AuthBadge, DriftIssue, DriftSeverity, DriftType


def detect_drift(
    workspace_id: str,
    stage1_results: list[Stage1Result],
    code_endpoints: list[ExtractedEndpoint],
    sql_tables: list[ExtractedTable],
    orm_tables: list[OrmTableSpec],
) -> list[DriftIssue]:
    """Compare declared OpenAPI/docs and SQL schemas against extracted code and ORM models."""
    issues: list[DriftIssue] = []
    has_any_spec = any(s1.has_openapi_spec for s1 in stage1_results)

    declared_map: dict[tuple[str, str], DeclaredEndpoint] = {}
    for s1 in stage1_results:
        for dep in s1.declared_endpoints:
            key = (dep.method.upper(), normalize_path(dep.path))
            declared_map[key] = dep

    code_map: dict[tuple[str, str], ExtractedEndpoint] = {}
    for cep in code_endpoints:
        key = (cep.method.upper(), normalize_path(cep.path))
        code_map[key] = cep

    if has_any_spec:
        for key, cep in sorted(code_map.items()):
            if key not in declared_map:
                issues.append(
                    DriftIssue(
                        id=str(uuid.uuid4()),
                        workspace_id=workspace_id,
                        drift_type=DriftType.UNDOCUMENTED_ENDPOINT,
                        severity=DriftSeverity.MEDIUM,
                        title=f"Undocumented endpoint: {cep.method} {cep.path}",
                        description=(
                            f"Route {cep.method} {cep.path} exists in code ({cep.file_path}:{cep.start_line}) "
                            "but is missing from the OpenAPI specification."
                        ),
                        node_id=cep.node_id,
                        doc_ref=None,
                        code_ref=f"{cep.file_path}:{cep.start_line}",
                    )
                )

        for key, dep in sorted(declared_map.items()):
            if key not in code_map:
                issues.append(
                    DriftIssue(
                        id=str(uuid.uuid4()),
                        workspace_id=workspace_id,
                        drift_type=DriftType.STALE_DOC_ENDPOINT,
                        severity=DriftSeverity.HIGH,
                        title=f"Stale documented endpoint: {dep.method} {dep.path}",
                        description=(
                            f"OpenAPI spec declares {dep.method} {dep.path} ({dep.doc_ref}) "
                            "but no matching route handler was found in source code."
                        ),
                        node_id=None,
                        doc_ref=dep.doc_ref,
                        code_ref=None,
                    )
                )

        for key in sorted(set(declared_map.keys()) & set(code_map.keys())):
            dep = declared_map[key]
            cep = code_map[key]
            if dep.auth_badge == AuthBadge.UNKNOWN or cep.auth_badge == AuthBadge.UNKNOWN:
                continue
            if dep.auth_badge != cep.auth_badge:
                issues.append(
                    DriftIssue(
                        id=str(uuid.uuid4()),
                        workspace_id=workspace_id,
                        drift_type=DriftType.AUTH_MISMATCH,
                        severity=DriftSeverity.HIGH,
                        title=f"Auth mismatch on {cep.method} {cep.path}",
                        description=(
                            f"OpenAPI declares '{dep.auth_badge.value}' security ({dep.doc_ref}) "
                            f"while code enforces '{cep.auth_badge.value}' ({cep.file_path}:{cep.start_line})."
                        ),
                        node_id=cep.node_id,
                        doc_ref=dep.doc_ref,
                        code_ref=f"{cep.file_path}:{cep.start_line}",
                    )
                )

    sql_map: dict[str, ExtractedTable] = {t.name.lower(): t for t in sql_tables}
    for orm in orm_tables:
        sql_tbl = sql_map.get(orm.table_name.lower())
        if sql_tbl is None:
            continue
        sql_cols = {c.name.lower() for c in sql_tbl.columns}
        orm_cols = {c.lower() for c in orm.columns}
        only_in_orm = sorted(orm_cols - sql_cols)
        only_in_sql = sorted(sql_cols - orm_cols)
        if only_in_orm or only_in_sql:
            details: list[str] = []
            if only_in_orm:
                details.append(f"in ORM only: {', '.join(only_in_orm)}")
            if only_in_sql:
                details.append(f"in SQL only: {', '.join(only_in_sql)}")
            issues.append(
                DriftIssue(
                    id=str(uuid.uuid4()),
                    workspace_id=workspace_id,
                    drift_type=DriftType.SCHEMA_DRIFT,
                    severity=DriftSeverity.MEDIUM,
                    title=f"Schema drift on table '{sql_tbl.name}'",
                    description=f"Column mismatch between SQL DDL and ORM model ({'; '.join(details)}).",
                    node_id=sql_tbl.node_id,
                    doc_ref=f"{sql_tbl.file_path}:{sql_tbl.start_line}",
                    code_ref=f"{orm.file_path}:{orm.start_line}",
                )
            )

    return issues
