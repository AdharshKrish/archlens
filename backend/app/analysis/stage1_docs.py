"""Stage 1: Docs-first context pass (Markdown, OpenAPI, AsyncAPI, Docker Compose, K8s, manifests)."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.ingestion.indexer import IndexedFile
from app.models import AuthBadge

logger = logging.getLogger(__name__)

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_ENV_KEY_RE = re.compile(r"^(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=")
_REQ_NAME_RE = re.compile(r"^([A-Za-z0-9_.-]+)")

_KNOWN_FRAMEWORKS: dict[str, str] = {
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "sqlalchemy": "SQLAlchemy",
    "pydantic": "Pydantic",
    "express": "Express",
    "fastify": "Fastify",
    "@nestjs/core": "NestJS",
    "hono": "Hono",
    "react": "React",
    "next": "Next.js",
    "vite": "Vite",
    "vue": "Vue",
    "prisma": "Prisma",
    "@prisma/client": "Prisma",
    "typeorm": "TypeORM",
    "gin-gonic/gin": "Gin",
    "labstack/echo": "Echo",
    "go-chi/chi": "Chi",
    "gorm.io/gorm": "GORM",
    "axum": "Axum",
    "actix-web": "Actix Web",
    "sqlx": "SQLx",
}

_KNOWN_EXTERNAL_SDKS: dict[str, str] = {
    "stripe": "Stripe",
    "twilio": "Twilio",
    "sendgrid": "SendGrid",
    "@sendgrid/mail": "SendGrid",
    "boto3": "AWS S3/SDK",
    "@aws-sdk/client-s3": "AWS S3",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "firebase": "Firebase",
    "supabase": "Supabase",
    "@supabase/supabase-js": "Supabase",
    "sentry-sdk": "Sentry",
    "@sentry/node": "Sentry",
}


@dataclass
class DeclaredEndpoint:
    """API endpoint declared in an OpenAPI or Swagger specification."""

    repo_id: str
    method: str
    path: str
    summary: str
    auth_badge: AuthBadge
    security_schemes: list[str]
    doc_ref: str


@dataclass
class DeclaredService:
    """Service/infra entry declared in Docker Compose or Kubernetes manifests."""

    repo_id: str
    name: str
    kind: str  # service | database | queue | cache | frontend
    image: str | None = None
    build: str | None = None
    depends_on: list[str] = field(default_factory=list)
    ports: list[str] = field(default_factory=list)
    source_file: str = ""


@dataclass
class DocChunkDraft:
    """Heading-chunked document excerpt ready for doc_chunks + FTS5 insertion."""

    repo_id: str
    source_kind: str
    file_path: str
    start_line: int
    end_line: int
    content: str


@dataclass
class Stage1Result:
    """Structured output from Stage 1 docs-first analysis."""

    repo_id: str
    declared_endpoints: list[DeclaredEndpoint] = field(default_factory=list)
    declared_channels: list[dict[str, str]] = field(default_factory=list)
    declared_services: list[DeclaredService] = field(default_factory=list)
    external_sdks: list[str] = field(default_factory=list)
    env_keys: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    doc_chunks: list[DocChunkDraft] = field(default_factory=list)
    has_openapi_spec: bool = False


def _classify_infra_kind(name: str, image: str | None) -> str:
    probe = f"{name} {image or ''}".lower()
    if any(k in probe for k in ("postgres", "mysql", "mariadb", "mongo", "cockroach", "sqlite", "db")):
        return "database"
    if any(k in probe for k in ("kafka", "rabbitmq", "nats", "sqs", "pulsar", "queue")):
        return "queue"
    if any(k in probe for k in ("redis", "memcached", "valkey", "cache")):
        return "cache"
    if any(k in probe for k in ("frontend", "web", "ui", "client", "nginx")):
        return "frontend"
    return "service"


def _map_security_to_badge(
    security_list: list[dict[str, Any]] | None,
    scheme_defs: dict[str, Any],
) -> tuple[AuthBadge, list[str]]:
    if security_list is None:
        return AuthBadge.UNKNOWN, []
    if len(security_list) == 0:
        return AuthBadge.PUBLIC, []

    names: list[str] = []
    for entry in security_list:
        if isinstance(entry, dict):
            names.extend(str(k) for k in entry.keys())

    lower_joined = " ".join(names).lower()
    for name in names:
        spec = scheme_defs.get(name, {})
        if isinstance(spec, dict):
            scheme_type = str(spec.get("type", "")).lower()
            scheme = str(spec.get("scheme", "")).lower()
            bearer_fmt = str(spec.get("bearerFormat", "")).lower()
            if scheme_type == "oauth2" or scheme_type == "openidconnect":
                return AuthBadge.OAUTH, names
            if scheme_type == "apikey":
                return AuthBadge.API_KEY, names
            if scheme_type == "http" and (scheme == "bearer" or "jwt" in bearer_fmt):
                if "admin" in lower_joined:
                    return AuthBadge.ROLE_ADMIN, names
                return AuthBadge.JWT, names

    if "admin" in lower_joined:
        return AuthBadge.ROLE_ADMIN, names
    if "oauth" in lower_joined:
        return AuthBadge.OAUTH, names
    if "jwt" in lower_joined or "bearer" in lower_joined:
        return AuthBadge.JWT, names
    if "key" in lower_joined or "token" in lower_joined:
        return AuthBadge.API_KEY, names
    return AuthBadge.UNKNOWN, names


def _chunk_markdown(repo_id: str, rel_path: str, text: str) -> list[DocChunkDraft]:
    lines = text.splitlines()
    if not lines:
        return []
    chunks: list[DocChunkDraft] = []
    start = 1
    buffer: list[str] = []
    for idx, line in enumerate(lines, start=1):
        if _HEADING_RE.match(line) and buffer:
            content = "\n".join(buffer).strip()
            if content:
                chunks.append(
                    DocChunkDraft(
                        repo_id=repo_id,
                        source_kind="doc",
                        file_path=rel_path,
                        start_line=start,
                        end_line=idx - 1,
                        content=content[:3000],
                    )
                )
            start = idx
            buffer = [line]
        else:
            buffer.append(line)

    if buffer:
        content = "\n".join(buffer).strip()
        if content:
            chunks.append(
                DocChunkDraft(
                    repo_id=repo_id,
                    source_kind="doc",
                    file_path=rel_path,
                    start_line=start,
                    end_line=len(lines),
                    content=content[:3000],
                )
            )
    return chunks


def _load_structured_doc(path: Path, text: str) -> list[Any]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            data = json.loads(text)
            return [data]
        except json.JSONDecodeError:
            return []
    if suffix in (".yaml", ".yml"):
        try:
            return [doc for doc in yaml.safe_load_all(text) if isinstance(doc, dict)]
        except yaml.YAMLError:
            return []
    return []


def _parse_openapi(repo_id: str, rel_path: str, doc: dict[str, Any], out: Stage1Result) -> None:
    out.has_openapi_spec = True
    components = doc.get("components") if isinstance(doc.get("components"), dict) else {}
    scheme_defs = components.get("securitySchemes") if isinstance(components.get("securitySchemes"), dict) else {}
    if not scheme_defs and isinstance(doc.get("securityDefinitions"), dict):
        scheme_defs = doc["securityDefinitions"]
    global_security = doc.get("security") if isinstance(doc.get("security"), list) else None

    paths = doc.get("paths")
    if not isinstance(paths, dict):
        return

    valid_methods = {"get", "post", "put", "patch", "delete", "options", "head"}
    for route_path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        for method, op in path_item.items():
            method_lower = str(method).lower()
            if method_lower not in valid_methods or not isinstance(op, dict):
                continue
            op_security = op["security"] if "security" in op else global_security
            badge, schemes = _map_security_to_badge(op_security, scheme_defs)
            summary = str(op.get("summary") or op.get("description") or "").strip()
            out.declared_endpoints.append(
                DeclaredEndpoint(
                    repo_id=repo_id,
                    method=method_lower.upper(),
                    path=str(route_path),
                    summary=summary[:240],
                    auth_badge=badge,
                    security_schemes=schemes,
                    doc_ref=f"{rel_path}:{method_lower.upper()} {route_path}",
                )
            )


def _parse_asyncapi(repo_id: str, rel_path: str, doc: dict[str, Any], out: Stage1Result) -> None:
    channels = doc.get("channels")
    if not isinstance(channels, dict):
        return
    for channel_name, spec in channels.items():
        if not isinstance(spec, dict):
            continue
        for direction in ("publish", "subscribe"):
            if direction in spec:
                out.declared_channels.append(
                    {
                        "repo_id": repo_id,
                        "topic": str(channel_name),
                        "direction": direction,
                        "doc_ref": f"{rel_path}:{channel_name}",
                    }
                )


def _parse_docker_compose(repo_id: str, rel_path: str, doc: dict[str, Any], out: Stage1Result) -> None:
    services = doc.get("services")
    if not isinstance(services, dict):
        return
    for svc_name, cfg in services.items():
        if not isinstance(cfg, dict):
            continue
        image = str(cfg["image"]) if "image" in cfg and cfg["image"] else None
        build_raw = cfg.get("build")
        build = (
            str(build_raw)
            if isinstance(build_raw, str)
            else (str(build_raw.get("context", "")) if isinstance(build_raw, dict) else None)
        )
        deps_raw = cfg.get("depends_on")
        if isinstance(deps_raw, list):
            deps = [str(d) for d in deps_raw]
        elif isinstance(deps_raw, dict):
            deps = [str(k) for k in deps_raw.keys()]
        else:
            deps = []
        ports = [str(p) for p in cfg.get("ports", [])] if isinstance(cfg.get("ports"), list) else []
        out.declared_services.append(
            DeclaredService(
                repo_id=repo_id,
                name=str(svc_name),
                kind=_classify_infra_kind(str(svc_name), image),
                image=image,
                build=build,
                depends_on=deps,
                ports=ports,
                source_file=rel_path,
            )
        )


def _parse_k8s_manifest(repo_id: str, rel_path: str, doc: dict[str, Any], out: Stage1Result) -> None:
    kind = str(doc.get("kind", ""))
    if kind not in {"Deployment", "Service", "Ingress", "StatefulSet"}:
        return
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    name = str(meta.get("name", "")).strip()
    if not name:
        return
    image: str | None = None
    if kind in {"Deployment", "StatefulSet"}:
        spec = doc.get("spec") if isinstance(doc.get("spec"), dict) else {}
        tmpl = spec.get("template") if isinstance(spec.get("template"), dict) else {}
        pod_spec = tmpl.get("spec") if isinstance(tmpl.get("spec"), dict) else {}
        containers = pod_spec.get("containers") if isinstance(pod_spec.get("containers"), list) else []
        if containers and isinstance(containers[0], dict):
            image = str(containers[0].get("image", "")) or None
    out.declared_services.append(
        DeclaredService(
            repo_id=repo_id,
            name=name,
            kind=_classify_infra_kind(name, image),
            image=image,
            source_file=rel_path,
        )
    )


def _register_dependency(dep_name: str, frameworks: set[str], sdks: set[str]) -> None:
    normalized = dep_name.strip().lower()
    if normalized in _KNOWN_FRAMEWORKS:
        frameworks.add(_KNOWN_FRAMEWORKS[normalized])
    if normalized in _KNOWN_EXTERNAL_SDKS:
        sdks.add(_KNOWN_EXTERNAL_SDKS[normalized])


def _parse_manifest(filename: str, text: str, frameworks: set[str], sdks: set[str]) -> None:
    lower = filename.lower()
    if lower == "package.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return
        for section in ("dependencies", "devDependencies"):
            deps = data.get(section)
            if isinstance(deps, dict):
                for key in deps.keys():
                    _register_dependency(str(key), frameworks, sdks)
    elif lower == "requirements.txt":
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("-"):
                continue
            match = _REQ_NAME_RE.match(stripped)
            if match:
                _register_dependency(match.group(1), frameworks, sdks)
    elif lower in ("pyproject.toml", "cargo.toml", "go.mod"):
        lower_text = text.lower()
        for key, label in _KNOWN_FRAMEWORKS.items():
            if key in lower_text:
                frameworks.add(label)
        for key, label in _KNOWN_EXTERNAL_SDKS.items():
            if key in lower_text:
                sdks.add(label)


def run_stage1_docs(repo_id: str, files: list[IndexedFile]) -> Stage1Result:
    """Execute Stage 1 docs-first extraction over indexed repository files."""
    out = Stage1Result(repo_id=repo_id)
    frameworks: set[str] = set()
    sdks: set[str] = set()
    env_keys: set[str] = set()

    for item in files:
        rel_lower = item.rel_path.lower()
        name_lower = Path(item.rel_path).name.lower()
        try:
            text = item.abs_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        is_markdown = name_lower in ("readme.md", "architecture.md") or (
            rel_lower.startswith("docs/") and name_lower.endswith((".md", ".mdx"))
        )
        if is_markdown:
            out.doc_chunks.extend(_chunk_markdown(repo_id, item.rel_path, text))
            continue

        if name_lower == ".env.example":
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                match = _ENV_KEY_RE.match(stripped)
                if match:
                    env_keys.add(match.group(1))
            continue

        if name_lower in ("package.json", "requirements.txt", "pyproject.toml", "cargo.toml", "go.mod"):
            _parse_manifest(name_lower, text, frameworks, sdks)
            continue

        if name_lower.endswith((".yaml", ".yml", ".json")):
            docs = _load_structured_doc(item.abs_path, text)
            for doc in docs:
                if not isinstance(doc, dict):
                    continue
                if "openapi" in doc or "swagger" in doc:
                    _parse_openapi(repo_id, item.rel_path, doc, out)
                    out.doc_chunks.append(
                        DocChunkDraft(
                            repo_id=repo_id,
                            source_kind="doc",
                            file_path=item.rel_path,
                            start_line=1,
                            end_line=max(1, item.line_count),
                            content=text[:3000],
                        )
                    )
                elif "asyncapi" in doc:
                    _parse_asyncapi(repo_id, item.rel_path, doc, out)
                elif "compose" in name_lower and "services" in doc:
                    _parse_docker_compose(repo_id, item.rel_path, doc, out)
                elif "apiVersion" in doc and "kind" in doc:
                    _parse_k8s_manifest(repo_id, item.rel_path, doc, out)

    out.frameworks = sorted(frameworks)
    out.external_sdks = sorted(sdks)
    out.env_keys = sorted(env_keys)
    return out
