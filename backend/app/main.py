"""FastAPI application entry point for ArchLens."""

from __future__ import annotations

import logging
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.auth import is_auth_configured, is_cf_access_configured, get_expected_token, require_api_token
from app.config import settings
from app.db import init_db, is_sqlite_vec_available
from app.llm.client import AgyGatewayClient
from app.models import HealthResponse
from app.routers import chat, export, files, graph, workspaces

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize SQLite schema and emit startup security warnings."""
    init_db()
    if not is_auth_configured():
        logger.warning(
            "SECURITY WARNING: Neither CF_ACCESS_AUD nor ARCHLENS_API_TOKEN is set! "
            "All /api/* endpoints are currently unauthenticated."
        )
    else:
        if is_cf_access_configured():
            logger.info("Cloudflare Access JWT verification enabled for /api/* routes.")
        if get_expected_token():
            logger.info("Bearer token authentication enabled for /api/* routes.")
    yield


app = FastAPI(
    title="ArchLens API",
    version="0.1.0",
    description="Unified Dual-Perspective Codebase Visualizer backend.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "CF-Access-Client-Id",
        "CF-Access-Client-Secret",
        "CF-Access-Jwt-Assertion",
    ],
)

_auth_deps = [Depends(require_api_token)]
app.include_router(workspaces.router, dependencies=_auth_deps)
app.include_router(workspaces.github_router, dependencies=_auth_deps)
app.include_router(graph.router, dependencies=_auth_deps)
app.include_router(files.router, dependencies=_auth_deps)
app.include_router(chat.router, dependencies=_auth_deps)
app.include_router(export.router, dependencies=_auth_deps)


@app.get("/api/health", response_model=HealthResponse, tags=["health"])
async def health_check() -> HealthResponse:
    """Unauthenticated health probe exposing only non-sensitive booleans."""
    gateway = AgyGatewayClient()
    reachable = await gateway.check_health(timeout=2.0)
    gh_pem_raw = settings.GITHUB_APP_PRIVATE_KEY_PATH.strip()
    gh_app_configured = bool(
        settings.GITHUB_APP_ID.strip()
        and gh_pem_raw
        and Path(gh_pem_raw).expanduser().is_file()
    )
    return HealthResponse(
        status="ok",
        gh_cli_available=shutil.which("gh") is not None,
        sqlite_vec_available=is_sqlite_vec_available(),
        auth_required=is_auth_configured(),
        agy_gateway_reachable=reachable,
        llm_configured=gateway.is_configured,
        github_app_configured=gh_app_configured,
    )


@app.get("/api/auth/verify", tags=["health"], dependencies=_auth_deps)
async def verify_auth() -> dict[str, bool]:
    """Lightweight protected probe validating Authorization: Bearer <token>."""
    return {"authenticated": True}


_SPA_EXCLUDED_PREFIXES = ("api/", "docs", "redoc", "openapi.json")


@app.get("/{full_path:path}", include_in_schema=False)
async def serve_spa(full_path: str) -> FileResponse:
    """Serve the built React SPA and static assets from the same origin."""
    normalized = full_path.lstrip("/")
    if normalized == "api" or normalized.startswith(_SPA_EXCLUDED_PREFIXES):
        raise HTTPException(status_code=404, detail="Not found")

    dist_dir = settings.frontend_dist_path
    index_file = dist_dir / "index.html"
    if not index_file.is_file():
        raise HTTPException(
            status_code=404,
            detail="Frontend build not found. Run 'npm run build' in frontend/.",
        )

    if normalized:
        try:
            candidate = (dist_dir / normalized).resolve()
            rel = candidate.relative_to(dist_dir)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail="Forbidden") from exc

        if candidate.is_file():
            headers = {}
            if rel.as_posix() in {"index.html", "config.json"}:
                headers["Cache-Control"] = "no-store"
            elif rel.as_posix().startswith("assets/"):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return FileResponse(candidate, headers=headers)

        # Missing static assets (e.g. .js/.css/.map/.png) should return 404, not index.html
        if normalized.startswith("assets/"):
            raise HTTPException(status_code=404, detail="Asset not found")

    return FileResponse(index_file, headers={"Cache-Control": "no-store"})
