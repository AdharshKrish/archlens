"""GitHub App RS256 JWT authentication and gh CLI clone/pull helper."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx
import jwt

from app.config import settings

logger = logging.getLogger(__name__)

_GITHUB_URL_RE = re.compile(
    r"^(?:https?://github\.com/|git@github\.com:)?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
_GITHUB_API_BASE = "https://api.github.com"
_GITHUB_API_VERSION = "2022-11-28"
_ENV_PEM_SENTINEL = "__env__"


class GitHubAuthError(RuntimeError):
    """Structured error carrying an HTTP status code for GitHub App failures."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def parse_github_repo(source_uri: str) -> tuple[str, str]:
    """Extract (owner, repo) from 'owner/repo', HTTPS, or SSH GitHub URLs."""
    cleaned = source_uri.strip()
    match = _GITHUB_URL_RE.match(cleaned)
    if not match:
        raise GitHubAuthError(
            f"Invalid GitHub repository reference '{cleaned}'. Expected 'owner/repo' or GitHub URL.",
            status_code=400,
        )
    owner, repo = match.group(1), match.group(2)
    return owner, repo


def save_private_key_pem(repo_id: str, pem_bytes: bytes) -> Path:
    """Persist an uploaded .pem key under DATA_DIR/secrets with strict 0600 mode."""
    safe_repo_id = re.sub(r"[^A-Za-z0-9_-]", "", repo_id)
    if not safe_repo_id:
        raise GitHubAuthError("Invalid repository ID for secret storage.", status_code=400)

    pem_text = pem_bytes.decode("utf-8", errors="ignore").strip()
    if "PRIVATE KEY" not in pem_text:
        raise GitHubAuthError(
            "Uploaded file does not appear to be a valid PEM private key.",
            status_code=400,
        )

    settings.secrets_dir.mkdir(parents=True, exist_ok=True)
    target = settings.secrets_dir / f"{safe_repo_id}.pem"
    target.write_bytes(pem_bytes)
    os.chmod(target, 0o600)
    return target


def load_private_key_pem(pem_path: str | Path | None) -> str:
    """Load private key PEM text from disk without logging its contents."""
    if pem_path is None or str(pem_path) == _ENV_PEM_SENTINEL:
        resolved = settings.GITHUB_APP_PRIVATE_KEY_PATH.strip()
        if not resolved:
            raise GitHubAuthError(
                "No GitHub App private key path is configured on the server.",
                status_code=400,
            )
        path = Path(resolved).expanduser().resolve()
    else:
        path = Path(pem_path).expanduser().resolve()

    if not path.is_file():
        raise GitHubAuthError(
            "Configured GitHub App private key file does not exist on disk.",
            status_code=400,
        )
    return path.read_text(encoding="utf-8")


class GitHubAppAuthenticator:
    """Authenticates private GitHub repositories via GitHub App installation tokens."""

    def __init__(
        self,
        app_id: str | None = None,
        private_key_pem: str | None = None,
        pem_path: str | Path | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.app_id = (app_id or settings.GITHUB_APP_ID).strip()
        self._private_key_pem = private_key_pem
        self._pem_path = pem_path
        self._http_client = http_client

    def _resolve_pem(self) -> str:
        if self._private_key_pem:
            return self._private_key_pem
        return load_private_key_pem(self._pem_path)

    @staticmethod
    def mint_jwt(app_id: str, private_key_pem: str) -> str:
        """Mint a short-lived RS256 GitHub App JWT (valid ~9 minutes)."""
        clean_app_id = str(app_id).strip()
        if not clean_app_id:
            raise GitHubAuthError("GitHub App ID is required.", status_code=400)
        now = int(time.time())
        payload = {
            "iat": now - 60,
            "exp": now + 540,
            "iss": clean_app_id,
        }
        try:
            token = jwt.encode(payload, private_key_pem, algorithm="RS256")
            return str(token)
        except Exception as exc:
            raise GitHubAuthError(
                f"Failed to sign GitHub App JWT: {exc}",
                status_code=400,
            ) from exc

    def _exchange_installation_token(
        self,
        owner: str,
        repo: str,
        jwt_token: str,
        client: httpx.Client,
    ) -> tuple[str, int]:
        """Look up installation ID for owner/repo and exchange for a 1-hour ghs_ token."""
        headers = {
            "Authorization": f"Bearer {jwt_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": _GITHUB_API_VERSION,
        }
        lookup_url = f"{_GITHUB_API_BASE}/repos/{owner}/{repo}/installation"
        inst_resp = client.get(lookup_url, headers=headers)
        if inst_resp.status_code == 401:
            raise GitHubAuthError(
                "GitHub rejected the App JWT. Verify the App ID and private key match.",
                status_code=403,
            )
        if inst_resp.status_code == 404:
            raise GitHubAuthError(
                f"GitHub App is not installed on {owner}/{repo} or repository does not exist.",
                status_code=403,
            )
        if inst_resp.status_code >= 400:
            raise GitHubAuthError(
                f"GitHub installation lookup failed for {owner}/{repo} (HTTP {inst_resp.status_code}).",
                status_code=403 if inst_resp.status_code == 403 else 400,
            )

        installation_id = int(inst_resp.json()["id"])
        token_url = f"{_GITHUB_API_BASE}/app/installations/{installation_id}/access_tokens"
        tok_resp = client.post(token_url, headers=headers)
        if tok_resp.status_code >= 400:
            raise GitHubAuthError(
                f"Failed to mint installation access token (HTTP {tok_resp.status_code}).",
                status_code=403 if tok_resp.status_code in (401, 403) else 400,
            )
        access_token = str(tok_resp.json()["token"])
        return access_token, installation_id

    def get_installation_token(self, owner: str, repo: str) -> str:
        """Return a short-lived 1-hour ghs_ installation access token for owner/repo."""
        token, _installation_id = self.get_installation_token_with_id(owner, repo)
        return token

    def get_installation_token_with_id(self, owner: str, repo: str) -> tuple[str, int]:
        """Return (installation_token, installation_id) for owner/repo."""
        if not self.app_id:
            raise GitHubAuthError("GitHub App ID is required.", status_code=400)
        pem = self._resolve_pem()
        jwt_token = self.mint_jwt(self.app_id, pem)
        if self._http_client is not None:
            return self._exchange_installation_token(owner, repo, jwt_token, self._http_client)
        with httpx.Client(timeout=15.0) as client:
            return self._exchange_installation_token(owner, repo, jwt_token, client)

    def list_accessible_repositories(self) -> list[dict[str, Any]]:
        """List all repositories accessible across installations of this GitHub App."""
        if not self.app_id:
            raise GitHubAuthError("GitHub App ID is not configured on the server.", status_code=400)
        pem = self._resolve_pem()
        jwt_token = self.mint_jwt(self.app_id, pem)
        jwt_headers = {
            "Authorization": f"Bearer {jwt_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": _GITHUB_API_VERSION,
        }

        def _fetch(client: httpx.Client) -> list[dict[str, Any]]:
            inst_resp = client.get(f"{_GITHUB_API_BASE}/app/installations", headers=jwt_headers)
            if inst_resp.status_code >= 400:
                raise GitHubAuthError(
                    f"Failed to list GitHub App installations (HTTP {inst_resp.status_code}).",
                    status_code=403 if inst_resp.status_code in (401, 403) else 400,
                )
            installations = inst_resp.json()
            repos_by_name: dict[str, dict[str, Any]] = {}
            for inst in installations:
                inst_id = inst.get("id")
                if inst_id is None:
                    continue
                tok_resp = client.post(
                    f"{_GITHUB_API_BASE}/app/installations/{inst_id}/access_tokens",
                    headers=jwt_headers,
                )
                if tok_resp.status_code >= 400:
                    continue
                inst_token = str(tok_resp.json()["token"])
                repo_headers = {
                    "Authorization": f"Bearer {inst_token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": _GITHUB_API_VERSION,
                }
                page = 1
                while page <= 10:
                    r_resp = client.get(
                        f"{_GITHUB_API_BASE}/installation/repositories",
                        params={"per_page": 100, "page": page},
                        headers=repo_headers,
                    )
                    if r_resp.status_code >= 400:
                        break
                    batch = r_resp.json().get("repositories", [])
                    for item in batch:
                        full_name = str(item.get("full_name", "")).strip()
                        if not full_name:
                            continue
                        repos_by_name[full_name] = {
                            "full_name": full_name,
                            "private": bool(item.get("private", True)),
                            "default_branch": str(item.get("default_branch") or "main"),
                            "description": str(item.get("description") or ""),
                            "html_url": str(item.get("html_url") or f"https://github.com/{full_name}"),
                        }
                    if len(batch) < 100:
                        break
                    page += 1
            return [repos_by_name[k] for k in sorted(repos_by_name.keys(), key=str.lower)]

        if self._http_client is not None:
            return _fetch(self._http_client)
        with httpx.Client(timeout=20.0) as client:
            return _fetch(client)

    def test_auth(self, owner: str, repo: str) -> tuple[bool, str, int | None]:
        """Verify GitHub App credentials without persisting secrets or tokens."""
        try:
            _token, installation_id = self.get_installation_token_with_id(owner, repo)
            return True, f"Authenticated to {owner}/{repo} via GitHub App.", installation_id
        except GitHubAuthError as exc:
            return False, str(exc), None
        except httpx.HTTPError as exc:
            return False, f"Network error contacting GitHub API: {exc}", None

    def clone_or_pull_repo(self, repo_record: dict[str, Any], target_dir: Path | str) -> str:
        """Clone (depth 1) or pull a GitHub repo via gh CLI and return commit SHA."""
        owner, repo = parse_github_repo(str(repo_record["source_uri"]))
        target = Path(target_dir).resolve()
        auth_mode = repo_record.get("auth_mode", "none")

        env = dict(os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"

        if auth_mode == "github_app":
            app_id = (repo_record.get("github_app_id") or self.app_id or settings.GITHUB_APP_ID).strip()
            pem_path = repo_record.get("github_pem_path") or self._pem_path
            auth = GitHubAppAuthenticator(
                app_id=app_id,
                private_key_pem=self._private_key_pem,
                pem_path=pem_path,
                http_client=self._http_client,
            )
            env["GH_TOKEN"] = auth.get_installation_token(owner, repo)

        if (target / ".git").is_dir():
            fetch_cmd = [
                "git",
                "-C",
                str(target),
                "-c",
                "credential.helper=!gh auth git-credential",
                "fetch",
                "--depth",
                "1",
                "origin",
            ]
            self._run_cmd(fetch_cmd, env=env, context=f"git fetch {owner}/{repo}")
            reset_cmd = ["git", "-C", str(target), "reset", "--hard", "FETCH_HEAD"]
            self._run_cmd(reset_cmd, env=env, context=f"git reset {owner}/{repo}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            clone_cmd = [
                "gh",
                "repo",
                "clone",
                f"{owner}/{repo}",
                str(target),
                "--",
                "--depth",
                "1",
            ]
            self._run_cmd(clone_cmd, env=env, context=f"gh repo clone {owner}/{repo}")

        sha_proc = self._run_cmd(
            ["git", "-C", str(target), "rev-parse", "HEAD"],
            env=env,
            context=f"git rev-parse {owner}/{repo}",
        )
        return sha_proc.stdout.strip()

    @staticmethod
    def _run_cmd(
        cmd: list[str],
        env: dict[str, str],
        context: str,
    ) -> subprocess.CompletedProcess[str]:
        """Run a git/gh command safely without leaking GH_TOKEN in error messages."""
        try:
            proc = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=180,
            )
        except FileNotFoundError as exc:
            raise GitHubAuthError(
                f"Required CLI tool '{cmd[0]}' is not installed on the server.",
                status_code=500,
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise GitHubAuthError(f"Command timed out during {context}.", status_code=504) from exc

        if proc.returncode != 0:
            stderr_clean = (proc.stderr or proc.stdout or "").strip()
            token = env.get("GH_TOKEN", "")
            if token:
                stderr_clean = stderr_clean.replace(token, "[REDACTED]")
            logger.warning("%s failed (rc=%d): %s", context, proc.returncode, stderr_clean[:300])
            raise GitHubAuthError(
                f"{context} failed: {stderr_clean[:300] or 'non-zero exit code'}",
                status_code=400,
            )
        return proc
