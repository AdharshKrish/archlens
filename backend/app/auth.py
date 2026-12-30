"""Bearer token authentication dependency for protected API routes."""

from __future__ import annotations

import hmac
import logging

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

logger = logging.getLogger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)


def get_expected_token() -> str:
    """Return the configured API bearer token (empty string disables auth)."""
    return settings.ARCHLENS_API_TOKEN.strip()


def require_api_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> None:
    """Enforce Authorization: Bearer <ARCHLENS_API_TOKEN> when configured.

    Always allows OPTIONS preflight requests and GET /api/health.
    Uses constant-time comparison to prevent timing side-channels.
    """
    if request.method == "OPTIONS" or request.url.path == "/api/health":
        return

    expected = get_expected_token()
    if not expected:
        return

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    provided = credentials.credentials
    if not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
