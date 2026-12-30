"""Incremental repository file walker with SHA-256 change detection."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        "dist",
        "build",
        ".next",
        ".venv",
        "venv",
        "__pycache__",
        "target",
        "vendor",
        ".pytest_cache",
        ".mypy_cache",
        ".idea",
        ".vscode",
        "coverage",
    }
)

SKIP_FILES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "bun.lockb",
        "poetry.lock",
        "Cargo.lock",
        "composer.lock",
        "Gemfile.lock",
        "go.sum",
        ".DS_Store",
    }
)

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".svgz",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".wasm",
        ".pyc",
        ".pyo",
        ".class",
        ".jar",
        ".ttf",
        ".otf",
        ".woff",
        ".woff2",
        ".mp3",
        ".mp4",
        ".mov",
        ".wav",
        ".sqlite",
        ".db",
        ".pem",
        ".key",
    }
)

LANGUAGE_BY_EXT: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".sql": "sql",
    ".prisma": "prisma",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".toml": "toml",
    ".md": "markdown",
    ".mdx": "markdown",
    ".sh": "bash",
    ".dockerfile": "dockerfile",
    ".html": "html",
    ".css": "css",
}

MAX_FILE_BYTES = 512 * 1024


@dataclass
class IndexedFile:
    """Metadata for a single indexed repository file."""

    rel_path: str
    abs_path: Path
    sha256: str
    language: str | None
    line_count: int


@dataclass
class IndexResult:
    """Output of incremental SHA-256 indexing for a repository."""

    repo_id: str
    all_files: list[IndexedFile] = field(default_factory=list)
    changed_files: list[IndexedFile] = field(default_factory=list)
    deleted_files: list[str] = field(default_factory=list)


def detect_language(path: Path) -> str | None:
    """Infer a canonical language identifier from a filename or extension."""
    name_lower = path.name.lower()
    if name_lower == "dockerfile" or name_lower.startswith("dockerfile."):
        return "dockerfile"
    if name_lower == ".env.example":
        return "dotenv"
    return LANGUAGE_BY_EXT.get(path.suffix.lower())


def is_probably_binary(raw_bytes: bytes) -> bool:
    """Detect binary content by scanning the leading bytes for null bytes."""
    sample = raw_bytes[:4096]
    return b"\x00" in sample


def should_skip_file(path: Path) -> bool:
    """Return True for lockfiles, secret files, binaries, and oversized files."""
    if path.name in SKIP_FILES:
        return True
    if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
        return True
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        size = path.stat().st_size
    except OSError:
        return True
    if size > MAX_FILE_BYTES:
        return True
    return False


def walk_and_index_repo(
    conn: sqlite3.Connection,
    repo_id: str,
    repo_root: Path | str,
    force_rebuild: bool = False,
) -> IndexResult:
    """Walk repo_root, diff SHA-256 hashes against file_index, and persist updates."""
    root = Path(repo_root).resolve()
    result = IndexResult(repo_id=repo_id)
    now = datetime.now(timezone.utc).isoformat()

    existing_rows = conn.execute(
        "SELECT id, rel_path, sha256 FROM file_index WHERE repo_id = ?",
        (repo_id,),
    ).fetchall()
    existing_map: dict[str, tuple[str, str]] = {
        str(row["rel_path"]): (str(row["id"]), str(row["sha256"]))
        for row in existing_rows
    }
    seen_paths: set[str] = set()

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        current_dir = Path(dirpath)
        for filename in sorted(filenames):
            full_path = current_dir / filename
            if not full_path.is_file() or should_skip_file(full_path):
                continue
            try:
                raw_bytes = full_path.read_bytes()
            except OSError:
                continue
            if is_probably_binary(raw_bytes):
                continue

            rel_path = full_path.relative_to(root).as_posix()
            digest = hashlib.sha256(raw_bytes).hexdigest()
            text = raw_bytes.decode("utf-8", errors="ignore")
            line_count = text.count("\n") + (1 if text else 0)
            lang = detect_language(full_path)

            entry = IndexedFile(
                rel_path=rel_path,
                abs_path=full_path,
                sha256=digest,
                language=lang,
                line_count=line_count,
            )
            result.all_files.append(entry)
            seen_paths.add(rel_path)

            prev = existing_map.get(rel_path)
            if force_rebuild or prev is None or prev[1] != digest:
                result.changed_files.append(entry)
                if prev is None:
                    conn.execute(
                        """
                        INSERT INTO file_index (id, repo_id, rel_path, sha256, language, line_count, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (str(uuid.uuid4()), repo_id, rel_path, digest, lang, line_count, now),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE file_index
                        SET sha256 = ?, language = ?, line_count = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (digest, lang, line_count, now, prev[0]),
                    )

    for rel_path, (row_id, _old_sha) in existing_map.items():
        if rel_path not in seen_paths:
            result.deleted_files.append(rel_path)
            conn.execute("DELETE FROM file_index WHERE id = ?", (row_id,))

    return result
