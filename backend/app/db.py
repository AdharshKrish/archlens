"""SQLite WAL database layer with FTS5 and sqlite-vec (NumPy cosine fallback)."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)

_sqlite_vec_available: bool = False

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    status TEXT DEFAULT 'idle',
    last_analyzed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repositories (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_uri TEXT NOT NULL,
    local_clone_path TEXT NOT NULL,
    auth_mode TEXT DEFAULT 'none',
    github_app_id TEXT,
    github_pem_path TEXT,
    last_commit_sha TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS file_index (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    rel_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    language TEXT,
    line_count INTEGER DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE(repo_id, rel_path)
);

CREATE TABLE IF NOT EXISTS graph_nodes (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    repo_id TEXT REFERENCES repositories(id) ON DELETE CASCADE,
    parent_id TEXT,
    node_type TEXT NOT NULL,
    label TEXT NOT NULL,
    layer TEXT,
    summary TEXT DEFAULT '',
    auth_badge TEXT DEFAULT 'unknown',
    file_path TEXT,
    start_line INTEGER,
    end_line INTEGER,
    metadata_json TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS graph_edges (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    edge_type TEXT NOT NULL,
    label TEXT DEFAULT '',
    metadata_json TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS drift_issues (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    drift_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    node_id TEXT,
    doc_ref TEXT,
    code_ref TEXT
);

CREATE TABLE IF NOT EXISTS user_features (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    node_id TEXT NOT NULL,
    domain TEXT NOT NULL,
    persona TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    how_to_markdown TEXT NOT NULL,
    linked_tech_node_ids_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS guided_tours (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    audience TEXT NOT NULL,
    description TEXT NOT NULL,
    steps_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS doc_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    repo_id TEXT,
    node_id TEXT,
    source_kind TEXT NOT NULL,
    file_path TEXT,
    start_line INTEGER,
    end_line INTEGER,
    content TEXT NOT NULL,
    embedding_blob BLOB
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    content,
    workspace_id UNINDEXED,
    chunk_id UNINDEXED
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    audience TEXT NOT NULL,
    focused_node_id TEXT,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_nodes_workspace ON graph_nodes(workspace_id);
CREATE INDEX IF NOT EXISTS idx_edges_workspace ON graph_edges(workspace_id);
CREATE INDEX IF NOT EXISTS idx_edges_source ON graph_edges(workspace_id, source_id);
CREATE INDEX IF NOT EXISTS idx_edges_target ON graph_edges(workspace_id, target_id);
CREATE INDEX IF NOT EXISTS idx_chunks_workspace ON doc_chunks(workspace_id);
CREATE INDEX IF NOT EXISTS idx_drift_workspace ON drift_issues(workspace_id);
CREATE INDEX IF NOT EXISTS idx_features_workspace ON user_features(workspace_id);
CREATE INDEX IF NOT EXISTS idx_tours_workspace ON guided_tours(workspace_id);
CREATE INDEX IF NOT EXISTS idx_chat_workspace ON chat_messages(workspace_id);
"""


def _try_load_sqlite_vec(conn: sqlite3.Connection) -> bool:
    """Attempt to load sqlite-vec extension; return False if unavailable."""
    try:
        import sqlite_vec

        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        conn.execute("SELECT vec_version()").fetchone()
        return True
    except (ImportError, AttributeError, sqlite3.OperationalError, OSError) as exc:
        logger.info("sqlite-vec unavailable (%s); using NumPy cosine fallback.", exc)
        try:
            conn.enable_load_extension(False)
        except (AttributeError, sqlite3.Error):
            logger.debug("enable_load_extension(False) skipped on connection.")
        return False


def is_sqlite_vec_available() -> bool:
    """Return whether sqlite-vec loaded successfully in this process."""
    return _sqlite_vec_available


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a WAL-mode SQLite connection with foreign keys and optional sqlite-vec."""
    target = db_path or settings.db_path
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    _try_load_sqlite_vec(conn)
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a SQLite connection that commits on success."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Ensure data directories exist, probe sqlite-vec, and create schema."""
    global _sqlite_vec_available
    target = db_path or settings.db_path
    target.parent.mkdir(parents=True, exist_ok=True)
    if db_path is None:
        settings.secrets_dir.mkdir(parents=True, exist_ok=True)
        settings.clones_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(target), check_same_thread=False, timeout=30.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        _sqlite_vec_available = _try_load_sqlite_vec(conn)
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        logger.info(
            "SQLite database initialized at %s (sqlite_vec=%s).",
            target,
            _sqlite_vec_available,
        )
    finally:
        conn.close()


def encode_embedding(vector: list[float] | np.ndarray) -> bytes:
    """Serialize a float embedding vector as little-endian float32 bytes."""
    return np.asarray(vector, dtype=np.float32).tobytes()


def decode_embedding(blob: bytes) -> np.ndarray:
    """Deserialize a float32 BLOB into a 1-D NumPy array."""
    return np.frombuffer(blob, dtype=np.float32)


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Compute cosine similarity between two 1-D float32 arrays."""
    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a == 0.0 or norm_b == 0.0 or vec_a.shape != vec_b.shape:
        return 0.0
    return float(np.dot(vec_a, vec_b) / (norm_a * norm_b))


def search_chunks_fts(
    conn: sqlite3.Connection,
    workspace_id: str,
    query: str,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Search indexed doc/code chunks using SQLite FTS5 with safe query quoting."""
    cleaned_terms = [
        "".join(ch for ch in token if ch.isalnum() or ch in {"_", "-"})
        for token in query.strip().split()
    ]
    tokens = [t for t in cleaned_terms if t]
    if not tokens:
        return []
    fts_query = " OR ".join(f'"{t}"*' for t in tokens[:10])
    try:
        rows = conn.execute(
            """
            SELECT dc.id, dc.workspace_id, dc.repo_id, dc.node_id, dc.source_kind,
                   dc.file_path, dc.start_line, dc.end_line, dc.content,
                   bm25(chunks_fts) AS score
            FROM chunks_fts
            JOIN doc_chunks dc ON dc.id = CAST(chunks_fts.chunk_id AS INTEGER)
            WHERE chunks_fts MATCH ? AND chunks_fts.workspace_id = ?
            ORDER BY score ASC
            LIMIT ?
            """,
            (fts_query, workspace_id, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        like_pattern = f"%{tokens[0]}%"
        rows = conn.execute(
            """
            SELECT id, workspace_id, repo_id, node_id, source_kind,
                   file_path, start_line, end_line, content, 0.0 AS score
            FROM doc_chunks
            WHERE workspace_id = ? AND content LIKE ?
            LIMIT ?
            """,
            (workspace_id, like_pattern, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def search_chunks_vector(
    conn: sqlite3.Connection,
    workspace_id: str,
    query_embedding: list[float],
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Search embedded chunks using sqlite-vec when loaded or NumPy fallback."""
    query_vec = np.asarray(query_embedding, dtype=np.float32)
    query_blob = query_vec.tobytes()

    if _sqlite_vec_available:
        try:
            rows = conn.execute(
                """
                SELECT id, workspace_id, repo_id, node_id, source_kind,
                       file_path, start_line, end_line, content,
                       (1.0 - vec_distance_cosine(embedding_blob, ?)) AS similarity
                FROM doc_chunks
                WHERE workspace_id = ? AND embedding_blob IS NOT NULL
                ORDER BY similarity DESC
                LIMIT ?
                """,
                (query_blob, workspace_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]
        except sqlite3.OperationalError as exc:
            logger.debug("Falling back to NumPy vector search: %s", exc)

    rows = conn.execute(
        """
        SELECT id, workspace_id, repo_id, node_id, source_kind,
               file_path, start_line, end_line, content, embedding_blob
        FROM doc_chunks
        WHERE workspace_id = ? AND embedding_blob IS NOT NULL
        """,
        (workspace_id,),
    ).fetchall()
    scored: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        blob = row["embedding_blob"]
        if not blob:
            continue
        sim = cosine_similarity(query_vec, decode_embedding(blob))
        item = {k: row[k] for k in row.keys() if k != "embedding_blob"}
        item["similarity"] = sim
        scored.append((sim, item))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:limit]]


def insert_chunk(
    conn: sqlite3.Connection,
    workspace_id: str,
    source_kind: str,
    content: str,
    repo_id: str | None = None,
    node_id: str | None = None,
    file_path: str | None = None,
    start_line: int | None = None,
    end_line: int | None = None,
    embedding: list[float] | None = None,
) -> int:
    """Insert a chunk into doc_chunks and mirror its text into chunks_fts."""
    blob = encode_embedding(embedding) if embedding is not None else None
    cursor = conn.execute(
        """
        INSERT INTO doc_chunks (
            workspace_id, repo_id, node_id, source_kind,
            file_path, start_line, end_line, content, embedding_blob
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            workspace_id,
            repo_id,
            node_id,
            source_kind,
            file_path,
            start_line,
            end_line,
            content,
            blob,
        ),
    )
    chunk_id = int(cursor.lastrowid)
    conn.execute(
        "INSERT INTO chunks_fts (content, workspace_id, chunk_id) VALUES (?, ?, ?)",
        (content, workspace_id, str(chunk_id)),
    )
    return chunk_id
