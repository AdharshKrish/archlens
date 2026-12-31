"""Authentication dependency supporting Cloudflare Access JWT and Bearer token."""

from __future__ import annotations

import hmac
import logging
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

logger = logging.getLogger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)


def get_expected_token() -> str:
    """Return the configured API bearer token (empty string disables Bearer auth)."""
    return settings.ARCHLENS_API_TOKEN.strip()


def get_cf_access_team_domain() -> str:
    """Return normalized Cloudflare Access team domain (e.g. team.cloudflareaccess.com)."""
    raw = settings.CF_ACCESS_TEAM_DOMAIN.strip()
    if raw.startswith("https://"):
        raw = raw[len("https://") :]
    elif raw.startswith("http://"):
        raw = raw[len("http://") :]
    return raw.strip("/")


def get_cf_access_aud() -> str:
    """Return configured Cloudflare Access application AUD tag."""
    return settings.CF_ACCESS_AUD.strip()


def is_cf_access_configured() -> bool:
    """Return True when both CF Access team domain and AUD tag are configured."""
    return bool(get_cf_access_team_domain() and get_cf_access_aud())


def is_auth_configured() -> bool:
    """Return True when either CF Access JWT verification or Bearer token auth is enabled."""
    return bool(get_expected_token() or is_cf_access_configured())


@lru_cache(maxsize=4)
def _get_jwk_client(jwks_url: str) -> jwt.PyJWKClient:
    """Return a cached PyJWKClient for Cloudflare Access signing certificates."""
    return jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=3600, timeout=5)


def verify_cf_access_jwt(token: str) -> dict[str, object]:
    """Cryptographically verify a Cloudflare Access CF-Access-Jwt-Assertion header."""
    team_domain = get_cf_access_team_domain()
    aud = get_cf_access_aud()
    jwks_url = f"https://{team_domain}/cdn-cgi/access/certs"
    issuer = f"https://{team_domain}"
    signing_key = _get_jwk_client(jwks_url).get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        audience=aud,
        issuer=issuer,
        options={"require": ["exp", "iat", "aud", "iss"]},
    )


def require_api_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> None:
    """Enforce Cloudflare Access JWT and/or Authorization Bearer token when configured.

    Always allows OPTIONS preflight requests and GET /api/health.
    When Cloudflare Access is configured, valid `Cf-Access-Jwt-Assertion` headers pass
    automatically so browser users behind Access never have to paste a Bearer token.
    Bearer token auth remains accepted when configured for CLI/script/local access.
    """
    if request.method == "OPTIONS" or request.url.path == "/api/health":
        return

    expected = get_expected_token()
    cf_enabled = is_cf_access_configured()

    if not expected and not cf_enabled:
        return

    # 1. Accept valid Cloudflare Access JWT injected at the edge
    if cf_enabled:
        cf_jwt = request.headers.get("cf-access-jwt-assertion", "").strip()
        if cf_jwt:
            try:
                verify_cf_access_jwt(cf_jwt)
                return
            except Exception as exc:  # noqa: BLE001
                logger.warning("Rejected invalid Cloudflare Access JWT: %s", exc)
                if not expected or credentials is None:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid or expired Cloudflare Access session.",
                    ) from exc

    # 2. Accept valid Bearer token (constant-time comparison)
    if expected and credentials is not None and credentials.scheme.lower() == "bearer":
        if hmac.compare_digest(
            credentials.credentials.encode("utf-8"), expected.encode("utf-8")
        ):
            return
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    detail = (
        "Missing Cloudflare Access session or Authorization Bearer token."
        if cf_enabled and expected
        else (
            "Missing Cloudflare Access session."
            if cf_enabled
            else "Missing or invalid Authorization Bearer token."
        )
    )
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"} if expected else None,
    )
