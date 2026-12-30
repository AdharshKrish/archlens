"""FastAPI application entry point for ArchLens."""

from __future__ import annotations

import logging
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth import get_expected_token, require_api_token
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
    if not get_expected_token():
        logger.warning(
            "SECURITY WARNING: ARCHLENS_API_TOKEN is empty! "
            "All /api/* endpoints are currently unauthenticated. "
            "Set ARCHLENS_API_TOKEN before exposing this server via Cloudflare Tunnel."
        )
    else:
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
        auth_required=bool(get_expected_token()),
        agy_gateway_reachable=reachable,
        llm_configured=gateway.is_configured,
        github_app_configured=gh_app_configured,
    )


@app.get("/api/auth/verify", tags=["health"], dependencies=_auth_deps)
async def verify_auth() -> dict[str, bool]:
    """Lightweight protected probe validating Authorization: Bearer <token>."""
    return {"authenticated": True}
