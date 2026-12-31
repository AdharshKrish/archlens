# ArchLens Technical Architecture & Engineering Documentation

Last updated: **2026-12-31**  
Audience: Developers, architects, and self-hosting operators.  
For end-user workflows and UI instructions, see [USER_GUIDE.md](USER_GUIDE.md). For status and planned work, see [ROADMAP.md](ROADMAP.md).

---

## 1. System Architecture

ArchLens uses a **single-origin self-hosted** design: the FastAPI server on the **Ubuntu host** (`127.0.0.1:8789`) serves both the compiled React SPA (`frontend/dist/`) and the `/api/*` endpoints behind a single **Cloudflare Tunnel** hostname (`https://archlens.kanini.online`). All repository cloning, private credentials, SQLite storage, and LLM calls remain strictly inside the host.

```mermaid
flowchart LR
  subgraph Public["Public Web (Browser)"]
    UI["ArchLens SPA<br/>(React 19 + Vite + React Flow)<br/>Same-Origin"]
  end

  subgraph Edge["Cloudflare Edge"]
    CF["Cloudflare Tunnel<br/>archlens.kanini.online<br/>(+ optional Zero Trust Access)"]
  end

  subgraph Host["Ubuntu Server (127.0.0.1 only)"]
    API["FastAPI Backend + Static SPA<br/>127.0.0.1:8789<br/>(archlens-backend.service)"]
    DB[("SQLite WAL<br/>FTS5 + sqlite-vec/NumPy<br/>/home/ask/archlens/data/archlens.db")]
    SECRETS[("Secrets Dir (0700)<br/>GitHub App .pem (0600)")]
    CLONES[("Shallow Repo Clones<br/>data/clones/")]
    AGY["agy-gateway<br/>127.0.0.1:8787/v1<br/>(OpenAI-compatible)"]
    OLLAMA["Ollama (optional)<br/>127.0.0.1:11434/v1<br/>nomic-embed-text"]
    GH["gh CLI + git"]
  end

  GitHub["GitHub API & Repos"]

  UI -- "HTTPS + Bearer Token<br/>+ fetch() SSE<br/>+ optional CF Access cookie" --> CF
  CF -- "HTTP 127.0.0.1:8789" --> API
  API --> DB
  API --> SECRETS
  API --> CLONES
  API -- "AsyncOpenAI (stream=False default)" --> AGY
  API -. "Optional embeddings" .-> OLLAMA
  API --> GH
  GH -- "1-hr ghs_ installation token" --> GitHub
```

### Key Architectural Principles
1. **Deterministic first, LLM second**: Stage 1 (docs/specs) and Stage 2 (AST/SQL/route/data-flow parsing) establish ground-truth `node_id`s and exact file/line coordinates. Stage 3 LLM synthesis and RAG chat may only enrich, group, and cite verified graph entities.
2. **Public-repository safe**: Zero secrets, `.env` files, `.pem` keys, SQLite databases, or cloned repositories are ever tracked in Git or sent to the frontend.
3. **Cross-origin SSE without `EventSource`**: Native browser `EventSource` cannot attach `Authorization: Bearer` headers across origins. Every stream uses `fetch()` + `response.body.getReader()` + line-buffered SSE parsing.
4. **Resilient offline degradation**: Missing `agy-gateway`, unsupported tool calling (`ToolsUnsupportedError`), missing `sqlite-vec`, missing `tree-sitter` grammars, and unreachable Ollama all fall back cleanly without crashing analysis or chat.

---

## 2. Repository Structure

```text
archlens/
├── .env.example                          # Safe environment template (no secrets)
├── .gitignore                            # Excludes .env, *.pem, data/, *.db*, .venv/, node_modules/, dist/
├── README.md                             # Project landing page & quick start
├── deploy/
│   ├── archlens-backend.service          # User systemd unit bound to 127.0.0.1:8789
│   └── cloudflared-config.example.yml    # Single-origin tunnel ingress template
├── docs/
│   ├── ROADMAP.md                        # Progress tracker, activation checklist & roadmap
│   ├── TECHNICAL.md                      # This file (architecture, schema, API, ops)
│   └── USER_GUIDE.md                     # End-user functionality & product manual
├── backend/
│   ├── pytest.ini                        # pythonpath = . and testpaths = tests
│   ├── requirements.txt                  # Pinned Python 3.11+ dependencies
│   ├── app/
│   │   ├── main.py                       # FastAPI app, lifespan DB init, CORSMiddleware, /api/health, /api/auth/verify
│   │   ├── config.py                     # Pydantic Settings (env vars & derived paths)
│   │   ├── auth.py                       # Constant-time Bearer token dependency
│   │   ├── db.py                         # SQLite WAL schema, FTS5, sqlite-vec + NumPy fallback
│   │   ├── models.py                     # Canonical Pydantic models & enums
│   │   ├── llm/client.py                 # AgyGatewayClient (JSON retry, tool calls, streaming, embeddings)
│   │   ├── ingestion/
│   │   │   ├── github_auth.py            # RS256 JWT, installation tokens, repo discovery, gh CLI clone/pull
│   │   │   └── indexer.py                # File walker, ignore rules, SHA-256 incremental file_index
│   │   ├── analysis/
│   │   │   ├── pipeline.py               # Async orchestrator, job pub/sub SSE, SQLite persistence
│   │   │   ├── stage1_docs.py            # Markdown, OpenAPI, AsyncAPI, Compose, K8s, manifests, .env.example keys
│   │   │   ├── stage2_static.py          # tree-sitter-language-pack AST, routes/auth, sqlglot/ORM, data flow
│   │   │   ├── stitcher.py               # Path normalization, HTTP/cross-repo/event/egress stitching
│   │   │   ├── drift.py                  # Stage 1 vs Stage 2 drift detector
│   │   │   ├── impact.py                 # Reverse/forward BFS impact & forward request path tracer
│   │   │   └── stage3_llm.py             # 3 structured LLM calls + deterministic offline fallback
│   │   ├── chat/rag.py                   # 5-tool bounded RAG loop + path-traversal guard + RRF fallback
│   │   └── routers/
│   │       ├── workspaces.py             # Workspace CRUD, repo attach, test-auth, analyze, SSE, /api/github/repos
│   │       ├── graph.py                  # /graph, /impact/{node_id:path}, /trace/{node_id:path}, /drift, /features, /tours, /search
│   │       ├── files.py                  # /files/peek bounded source slice
│   │       ├── chat.py                   # /chat SSE & /chat/history
│   │       └── export.py                 # /export/bundle?format=markdown|html
│   └── tests/
│       ├── fixtures/sample_repo/         # Multi-file fixture with intentional drift cases
│       ├── test_github_auth.py           # JWT, mocked exchange, GH_TOKEN injection, Bearer auth, DB/indexer
│       ├── test_pipeline.py              # Deterministic Stage 1–2, stitch, drift, offline Stage 3, impact, trace
│       ├── test_chat_tools.py            # 5-tool SSE loop, path-traversal block, ToolsUnsupportedError fallback
│       └── test_api.py                   # Full TestClient lifecycle, CORS preflight, auth enforcement
└── frontend/
    ├── package.json                      # React 19, @xyflow/react, elkjs, zustand, cmdk, html-to-image, react-markdown
    ├── vite.config.ts                    # base: process.env.VITE_BASE_PATH || './', /api -> 127.0.0.1:8789
    ├── tailwind.config.js                # Tailwind v3 dark palette
    ├── public/config.json                # Runtime API baseUrl + includeCredentials: true
    └── src/
        ├── main.tsx                      # React entry + @xyflow/react/dist/style.css import
        ├── App.tsx                       # Shell layout, keyboard shortcuts (Cmd/Ctrl+K, Escape)
        ├── types/graph.ts                # TypeScript mirror of backend/app/models.py
        ├── api/client.ts                 # Runtime config, auth headers, segment encoding, fetch SSE parser
        ├── store/useWorkspaceStore.ts    # Zustand state store & actions
        ├── utils/
        │   ├── elkLayout.ts              # ELKjs layered/compound/ERD layout (elk.bundled.js)
        │   └── mermaidExport.ts          # Flowchart & erDiagram syntax generator
        └── components/
            ├── CommandPalette.tsx        # cmdk global search
            ├── layout/                   # TopBar, SubViewTabs, ConnectionModal, OnboardingModal
            ├── canvas/                   # GraphCanvas, TourPlayerBar, DriftPanel, nodes/*
            ├── enduser/HowToGuideView.tsx
            └── drawers/                  # CodePeekDrawer, ChatPanel
```

---

## 3. Canonical Data Model & SQLite Schema

### 3.1 Enums (`backend/app/models.py` & `frontend/src/types/graph.ts`)
- **`NodeType`**: `repo` | `service` | `layer` | `module` | `api_endpoint` | `event_topic` | `db_table` | `external_service` | `user_feature` | `journey_step`
- **`EdgeType`**: `contains` | `http_call` | `event_publish` | `event_consume` | `db_read` | `db_write` | `foreign_key` | `imports` | `implements_feature` | `journey_next` | `cross_repo_call`
- **`AuthBadge`**: `public` | `jwt` | `oauth` | `api_key` | `role_admin` | `service_internal` | `unknown`
- **`DriftType`**: `undocumented_endpoint` | `stale_doc_endpoint` | `schema_drift` | `auth_mismatch`
- **`DriftSeverity`**: `high` | `medium` | `low`

### 3.2 Node ID Scoping
Because `graph_nodes.id` is a global SQLite primary key across all workspaces, deterministic node IDs are prefixed with the first 8 characters of `workspace_id` (`ws8`) and `repo_id` (`repo8`) where applicable:
- Repo: `{ws8}:repo:{repo8}`
- Service: `{ws8}:service:{repo8}:{service_key}`
- Module: `{ws8}:module:{repo8}:{rel_path}`
- Endpoint: `{ws8}:api_endpoint:{repo8}:{METHOD}:{path}`
- Event topic: `{ws8}:event_topic:{topic_slug}`
- DB table: `{ws8}:db_table:{table_name}`
- External service: `{ws8}:external_service:{slug}`
- User feature: `{ws8}:user_feature:{slug}`
- Journey step: `{ws8}:journey_step:{kind}:{order}`

Because endpoint IDs contain `/` characters, FastAPI routes use `{node_id:path}` and the frontend encodes each `/`-delimited segment independently (`nodeId.split('/').map(encodeURIComponent).join('/')`) so proxies/Cloudflare do not choke on `%2F`.

### 3.3 SQLite Tables (`backend/app/db.py`)
Database runs with `PRAGMA journal_mode=WAL;` and `PRAGMA foreign_keys=ON;`.

| Table | Purpose | Key Columns |
| :--- | :--- | :--- |
| `workspaces` | Workspace registry & status | `id`, `name`, `description`, `status`, `last_analyzed_at`, `created_at` |
| `repositories` | Attached local/GitHub repos | `id`, `workspace_id`, `source_type`, `source_uri`, `local_clone_path`, `auth_mode`, `github_app_id`, `github_pem_path` (`__env__` or path — never raw PEM), `last_commit_sha` |
| `file_index` | Incremental SHA-256 index | `id`, `repo_id`, `rel_path`, `sha256`, `language`, `line_count`, `updated_at` (`UNIQUE(repo_id, rel_path)`) |
| `graph_nodes` | All technical & end-user nodes | `id`, `workspace_id`, `repo_id`, `parent_id`, `node_type`, `label`, `layer`, `summary`, `auth_badge`, `file_path`, `start_line`, `end_line`, `metadata_json` |
| `graph_edges` | Directed relationships | `id`, `workspace_id`, `source_id`, `target_id`, `edge_type`, `label`, `metadata_json` |
| `drift_issues` | Doc/spec vs code mismatches | `id`, `workspace_id`, `drift_type`, `severity`, `title`, `description`, `node_id`, `doc_ref`, `code_ref` |
| `user_features` | End-user catalog & How-To MD | `id`, `workspace_id`, `node_id`, `domain`, `persona`, `title`, `summary`, `how_to_markdown`, `linked_tech_node_ids_json` |
| `guided_tours` | Ordered canvas walkthroughs | `id`, `workspace_id`, `title`, `audience`, `description`, `steps_json` |
| `doc_chunks` | Indexed doc/code excerpts | `id` (autoinc), `workspace_id`, `repo_id`, `node_id`, `source_kind`, `file_path`, `start_line`, `end_line`, `content`, `embedding_blob` (`float32` bytes) |
| `chunks_fts` | SQLite FTS5 virtual table | `content`, `workspace_id UNINDEXED`, `chunk_id UNINDEXED` |
| `chat_messages` | Persisted chat transcripts | `id`, `workspace_id`, `role`, `audience`, `focused_node_id`, `content`, `created_at` |

**Vector search**: On startup, `init_db()` attempts `sqlite_vec.load(conn)` and probes `SELECT vec_version()`. If loaded, vector queries use `vec_distance_cosine(embedding_blob, ?)`; otherwise `search_chunks_vector()` falls back seamlessly to pure-NumPy cosine similarity over `float32` BLOBs.

---

## 4. Analysis Pipeline & RAG Engine

### 4.1 Hybrid Pipeline (`backend/app/analysis/pipeline.py`)
`start_analysis_job(workspace_id, force_rebuild)` runs `run_workspace_analysis()` asynchronously and broadcasts `AnalyzeProgressEvent` frames (`10% → 100%`) to any SSE subscribers:

1. **Ingestion (`10%`)**:
   - GitHub repos clone (`--depth 1`) via `gh repo clone` or pull via `git -c credential.helper=!gh auth git-credential fetch --depth 1 origin` + `reset --hard FETCH_HEAD`.
   - `walk_and_index_repo()` skips `.git`, `node_modules`, `dist`, `build`, `.next`, `.venv`, `venv`, `__pycache__`, `target`, `vendor`, lockfiles, `.env` (allows `.env.example`), binaries (extension + null-byte check), and files > 512 KB.
2. **Stage 1 — Docs-First Context (`30%`, `stage1_docs.py`)**:
   - Heading-chunks `README.md`, `ARCHITECTURE.md`, and `docs/**/*.md` into `doc_chunks`.
   - Parses OpenAPI/Swagger specs (endpoints + security schemes → `AuthBadge`), AsyncAPI channels, `docker-compose*.yml`, Kubernetes manifests (`Deployment`, `Service`, `Ingress`, `StatefulSet`), package manifests (`package.json`, `requirements.txt`, `pyproject.toml`, `go.mod`, `Cargo.toml`), and `.env.example` (**key names only**, never values).
3. **Stage 2 — Deterministic Code & Schema Analysis (`50%`, `stage2_static.py`)**:
   - Calls `tree_sitter_language_pack.process(source_code, {"language": ts_lang})` with regex fallback for symbols & imports.
   - Extracts routes and infers `AuthBadge` across Python (FastAPI/Flask), JS/TS (Express/Fastify/Hono/NestJS), Go (Gin/Echo/Chi/`net/http`), and Rust (Axum/Actix).
   - Parses `.sql` DDL via `sqlglot.parse(..., read="postgres")` (+ regex fallback) for `db_table` nodes and `foreign_key` edges. Extracts Prisma & SQLAlchemy ORM models for `schema_drift`.
   - Detects outbound HTTP calls (`fetch`, `axios`, `httpx`, `requests`), SQL `db_read`/`db_write` table references, event pub/sub calls, and simple internal imports.
4. **Stitcher (`65%`, `stitcher.py`)**:
   - Normalizes path params (`:id`, `{id}`, `<int:id>`, `${id}` → `{param}`).
   - Links outbound HTTP calls to matching endpoints (`http_call` within same repo, `cross_repo_call` across repos) and external URLs to `external_service` nodes (`metadata.egress = true`).
   - Connects event publishers/consumers to shared `event_topic` nodes.
5. **Drift Detector (`75%`, `drift.py`)**:
   - `undocumented_endpoint` (`medium`): route in code, missing in OpenAPI.
   - `stale_doc_endpoint` (`high`): endpoint in OpenAPI, missing in code.
   - `auth_mismatch` (`high`): OpenAPI security badge differs from code `auth_badge`.
   - `schema_drift` (`medium`): column mismatch between SQL DDL and ORM model.
6. **Stage 3 — LLM Synthesis (`85%`, `stage3_llm.py`)**:
   - Probes `agy-gateway` `/health`; if reachable, executes 3 compressed `complete_json()` calls validated against Pydantic schemas (retrying once with validation errors):
     1. Architectural layers & one-sentence node summaries.
     2. Domain-grouped `user_features` (`how_to_markdown`, validated `linked_tech_node_ids`) and linear `journey_step` workflow.
     3. Three guided tours (`5-Minute Architecture Overview`, `End-to-End Request & Data Flow`, `End-User Feature Walkthrough`) filtered to verified `node_id`s only.
   - If unreachable or returning invalid JSON, runs `_build_heuristic_features_and_tours()` so workspaces stay 100% usable.
7. **Optional Embeddings & Persist (`95% → 100%`)**:
   - Calls `EMBEDDING_BASE_URL` only when `EMBEDDING_ENABLED=true`.
   - Replaces previous workspace graph/drift/features/tours/chunks atomically in SQLite and sets workspace status to `ready`.

### 4.2 Impact Analysis & Path Tracer (`backend/app/analysis/impact.py`)
- **`compute_impact(conn, workspace_id, node_id, max_depth=6)`**: Reverse BFS over `IMPACT_EDGE_TYPES` for `upstream_ids`, forward BFS for `downstream_ids`, plus follows `implements_feature` edges to identify `affected_feature_ids`, `highlighted_edge_ids`, and `hop_distances`.
- **`trace_request_path(conn, workspace_id, start_node_id, max_depth=8)`**: Forward BFS along `http_call`, `cross_repo_call`, `event_publish`, `event_consume`, `db_read`, and `db_write`, returning ordered `TraceHop` levels.

### 4.3 5-Tool RAG Chat Loop (`backend/app/chat/rag.py`)
Bounded to `MAX_TOOL_ROUNDS = 5` via `AgyGatewayClient.complete_with_tools(..., stream=False)`:

| Tool | Parameters | Purpose |
| :--- | :--- | :--- |
| `search_graph` | `query`, `node_type?` | Queries `graph_nodes` and `chunks_fts` |
| `get_node_neighbors` | `node_id` | Incoming/outgoing edges, neighbor summaries, linked `drift_issues` |
| `compute_impact` | `node_id` | Upstream callers, downstream deps, affected end-user features |
| `trace_request_path` | `endpoint_node_id` | Forward request/data-flow hop trace |
| `read_code_slice` | `repo_id`, `file_path`, `start_line`, `end_line` | Reads up to 150 lines with strict `relative_to(repo_root)` path-traversal check |

- **SSE events**: `tool_call` (`{tool, args}`), `tool_result` (`{tool, summary}`), `token` (`{text}`), `done` (`{message_id}`).
- **Mandatory citations**: `[[node:<node_id>|<Display Label>]]` and `[[file:<repo_id>:<rel_path>:<start_line>-<end_line>]]`.
- **Fallback**: On `ToolsUnsupportedError` or `GatewayError`, runs Reciprocal Rank Fusion (`k=60`) over FTS5 + optional vector search and finishes in a single completion (or returns indexed excerpts if gateway is offline).

---

## 5. REST & Fetch-SSE API Contract

Every route except `GET /api/health` requires `Authorization: Bearer <ARCHLENS_API_TOKEN>` (when configured).

| Method | Path | Query / Body | Response / Stream |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | — (public) | `{status, gh_cli_available, sqlite_vec_available, auth_required, agy_gateway_reachable, llm_configured, github_app_configured}` |
| `GET` | `/api/auth/verify` | — | `{authenticated: true}` |
| `GET` | `/api/github/repos` | — | `[{full_name, private, default_branch, description, html_url}]` |
| `GET` | `/api/workspaces` | — | `WorkspaceResponse[]` (with `repo_count`) |
| `POST` | `/api/workspaces` | `{name, description}` | `201 WorkspaceResponse` |
| `DELETE` | `/api/workspaces/{id}` | — | `{deleted: true}` (cleans managed clones & `.pem` files only) |
| `GET` | `/api/workspaces/{id}/repos` | — | `RepositoryResponse[]` (never exposes PEM) |
| `POST` | `/api/workspaces/{id}/repos` | JSON or `multipart/form-data` (`source_type`, `source_uri`, `auth_mode`, optional `github_app_id`, `pem_file`, `use_env_pem`) | `201 RepositoryResponse` |
| `POST` | `/api/workspaces/{id}/repos/test-auth` | JSON or multipart (`source_uri`, optional `github_app_id`, `pem_file`) | `RepoAuthTestResponse` |
| `POST` | `/api/workspaces/{id}/analyze` | `{force_rebuild: bool}` | `{job_id, workspace_id, status}` |
| `GET` | `/api/workspaces/{id}/analyze/stream` | — | SSE `data: {stage, progress_pct, message, done, error}` |
| `GET` | `/api/workspaces/{id}/graph` | `view=technical\|end_user`, `sub_view=system\|data_flow\|api_map\|erd\|features\|journeys` | `{view, sub_view, nodes, edges}` |
| `GET` | `/api/workspaces/{id}/impact/{node_id:path}` | — | `ImpactResult` |
| `GET` | `/api/workspaces/{id}/trace/{node_id:path}` | — | `TraceResult` |
| `GET` | `/api/workspaces/{id}/drift` | — | `DriftIssue[]` |
| `GET` | `/api/workspaces/{id}/features` | — | `UserFeature[]` |
| `GET` | `/api/workspaces/{id}/tours` | — | `GuidedTour[]` |
| `GET` | `/api/workspaces/{id}/search` | `q=...` | `SearchHit[]` (nodes, features, drift, FTS5 chunks) |
| `GET` | `/api/workspaces/{id}/files/peek` | `repo_id`, `path`, `start_line`, `end_line` | `FilePeekResponse` (403 on path traversal, max 300 lines) |
| `POST` | `/api/workspaces/{id}/chat` | `{message, audience, focused_node_id}` | SSE (`tool_call`, `tool_result`, `token`, `done`) |
| `GET` | `/api/workspaces/{id}/chat/history` | — | `ChatMessageRecord[]` |
| `GET` | `/api/workspaces/{id}/export/bundle` | `format=markdown\|html` | File attachment (`text/markdown` or standalone `text/html`) |

---

## 6. Security Model

- **Authentication**: `require_api_token` (`backend/app/auth.py`) accepts either a valid **Cloudflare Access RS256 JWT** (`Cf-Access-Jwt-Assertion` verified against `https://<CF_ACCESS_TEAM_DOMAIN>/cdn-cgi/access/certs` with `aud=CF_ACCESS_AUD` and `iss`) **or** a valid Bearer token (`hmac.compare_digest` against `ARCHLENS_API_TOKEN` for CLI/local scripts). `OPTIONS` preflights and `GET /api/health` bypass auth. Leaving both unset disables auth (startup warning logged).
- **CORS**: `allow_origins` parsed from `CORS_ORIGINS`, `allow_credentials=True`, methods `GET, POST, PUT, DELETE, OPTIONS`, headers `Authorization, Content-Type, X-API-Key, CF-Access-Client-Id, CF-Access-Client-Secret, CF-Access-Jwt-Assertion`.
- **Secrets at rest**:
  - `.env` mode `0600` (never committed).
  - Server default GitHub App PEM at `/home/ask/archlens/data/secrets/github-app-default.pem` (`0600` inside `0700` dir); uploaded per-repo PEMs at `DATA_DIR/secrets/{repo_id}.pem` (`0600`).
  - Only `github_app_id` and `github_pem_path` (or `'__env__'`) live in SQLite — never raw PEM content or `ghs_` tokens.
  - Subprocess error logs redact `GH_TOKEN`.
- **Path containment**: Both `files/peek` and chat `read_code_slice` resolve `(repo_root / rel_path).resolve()` and enforce `.relative_to(repo_root)`. Workspace deletion only removes clones strictly under `clones_dir` and PEMs strictly under `secrets_dir`.
- **`.env.example` safety**: Stage 1 extracts environment variable **key names only**, never values.

---

## 7. Frontend Architecture

- **Single-origin SPA serving**: `vite.config.ts` defaults to `base: process.env.VITE_BASE_PATH || '/'` and FastAPI serves `frontend/dist/` directly (`no-store` on `index.html` and `config.json`, `immutable` on `/assets/*`); no `BrowserRouter`.
- **Runtime config precedence** (`src/api/client.ts`):
  - On `localhost` / `127.0.0.1`: defaults to empty `apiBaseUrl` (uses Vite `/api` proxy to `127.0.0.1:8789`) and `includeCredentials: false`.
  - On non-local hosts (e.g., `archlens.kanini.online`): fetches `${import.meta.env.BASE_URL}config.json` (`{"apiBaseUrl": "", "includeCredentials": true}`) so API calls remain same-origin.
  - `localStorage` overrides (`archlens_api_base_url`, `archlens_cf_credentials`) win over defaults.
  - API token lives in `sessionStorage` by default, or `localStorage` when "Remember token on this browser" is checked.
- **ELKjs layout** (`src/utils/elkLayout.ts`): Imports `ELK from 'elkjs/lib/elk.bundled.js'` to avoid Vite worker failures. Uses `DOWN` + `INCLUDE_CHILDREN` hierarchy for `system`, `RIGHT` layered layout for `data_flow`/`api_map`/`journeys`, dynamic table height (`max(88, 64 + cols * 24)`) for `erd`, and emits parent nodes before children for React Flow.
- **Chat citation rendering** (`src/components/drawers/ChatPanel.tsx`): Parses `[[node:ID|Label]]` and `[[file:REPO:PATH:START-END]]` recursively inside `p`, `li`, `strong`, `em`, and `td` elements so citations wrapped in bold/italic markdown remain clickable.

---

## 8. Configuration & Deployment Reference

### Environment Variables (`/home/ask/archlens/.env`, mode `0600`)

| Variable | Default | Production Purpose |
| :--- | :--- | :--- |
| `ARCHLENS_API_TOKEN` | `""` | Strong Bearer secret protecting all `/api/*` routes |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | `https://archlens.kanini.online,http://localhost:5173` |
| `AGY_GATEWAY_URL` | `http://127.0.0.1:8787/v1` | Local `agy-gateway` OpenAI-compatible base URL |
| `AGY_GATEWAY_API_KEY` | `""` | Key matching `/home/ask/agy-gateway/.env` |
| `AGY_MODEL` | `default` | Active model ID from `/v1/models` (prod uses `gemini-helium-medium`) |
| `AGY_STREAMING` | `false` | Keep `false` unless native SSE streaming is verified on gateway |
| `EMBEDDING_ENABLED` | `false` | Set `true` only when Ollama is running |
| `EMBEDDING_BASE_URL` | `http://127.0.0.1:11434/v1` | Ollama OpenAI-compatible embeddings URL |
| `EMBEDDING_MODEL` | `nomic-embed-text` | Embedding model name |
| `DATA_DIR` | `./data` | Use absolute `/home/ask/archlens/data` under systemd |
| `FRONTEND_DIST_DIR` | `""` (defaults to `../frontend/dist`) | Optional override for built SPA directory |
| `GITHUB_APP_ID` | `""` | Server default GitHub App ID (sourced from Vault) |
| `GITHUB_APP_PRIVATE_KEY_PATH` | `""` | Path to `0600` `.pem` file |

### Systemd Operations (Ubuntu Host)
Unit file: `deploy/archlens-backend.service` → `~/.config/systemd/user/archlens-backend.service`.
```bash
systemctl --user status archlens-backend
systemctl --user restart archlens-backend
journalctl --user -u archlens-backend -n 100 --no-pager
curl -sf http://127.0.0.1:8789/api/health
```

### Cloudflare Tunnel & Zero Trust Access
The host runs a remotely managed `cloudflared` daemon (`/etc/cloudflared/token`).
- Public Hostname `archlens.kanini.online` (proxied CNAME → `<tunnel-id>.cfargotunnel.com`) routes to `HTTP` `http://127.0.0.1:8789`, serving both the SPA and `/api/*` from the same origin.
- If protected by Cloudflare Zero Trust Access, no cross-origin CORS or OPTIONS bypass is required because frontend and API share the same origin. `frontend/public/config.json` ships `"apiBaseUrl": ""` and `"includeCredentials": true`.

### Rebuilding & Updating the Deployed App
```bash
cd /home/ask/archlens/frontend && npm ci && npm run build
systemctl --user restart archlens-backend
```

---

## 9. Testing & Verification

```bash
# Backend unit & integration tests (16 tests)
cd /home/ask/archlens/backend && .venv/bin/pytest -v

# Frontend typecheck & production build
cd /home/ask/archlens/frontend && npx tsc --noEmit && npm run build
```

Test suites:
- `test_github_auth.py`: RS256 JWT claims, repo URL parsing, mocked installation exchange & errors, `0600` PEM storage, `GH_TOKEN` subprocess injection, Bearer `401`/`200`, DB FTS5/vector search, incremental SHA-256 indexer.
- `test_pipeline.py`: Path normalization, deterministic extraction on `sample_repo`, AuthBadges, SQL tables + FK, `db_read`/`db_write`, frontend→backend stitching, `order.created` event, all 3 drift classes, offline Stage 3 fallback, blast-radius impact, request trace.
- `test_chat_tools.py`: Path-traversal rejection, mocked tool loop (`compute_impact` + `read_code_slice`) SSE frame ordering, `ToolsUnsupportedError` RRF fallback.
- `test_api.py`: End-to-end `TestClient` covering auth, CORS preflight `OPTIONS`, workspace CRUD, local repo ingest, all graph views, `/impact/{node_id:path}`, `/trace/{node_id:path}`, `/drift`, `/features`, `/tours`, `/search`, `/files/peek` (including `403` traversal), `/export/bundle` (`markdown`/`html`), and `/chat/history`.
