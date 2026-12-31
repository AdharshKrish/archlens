# ArchLens Roadmap & Progress

Last updated: **2026-12-31**  
Repository: [`AdharshKrish/archlens`](https://github.com/AdharshKrish/archlens) (branch `main`)  
Production Service: `archlens-backend.service` (user `systemd`, `127.0.0.1:8789`, serves both SPA & `/api/*`)  
Public Endpoint (Cloudflare Tunnel): `https://archlens.kanini.online`

---

## Executive Status Snapshot

| Area | Status | Notes |
| :--- | :--- | :--- |
| Backend Core & Security | **Done** | FastAPI, Bearer auth (`hmac.compare_digest`), strict CORS, SQLite WAL + FTS5 + `sqlite-vec` |
| Deterministic Engine (Stages 1–2, Stitch, Drift, Impact) | **Done** | `tree-sitter-language-pack` `2.3.0`, `sqlglot`, regex fallbacks, BFS/DFS impact & trace |
| Live LLM Synthesis & 5-Tool RAG Chat | **Done** | Verified live against `agy-gateway` (`gemini-helium-medium`); offline fallback verified |
| GitHub App Auth & Vault Integration | **Done** | Vault-backed PEM (`0600`), `GET /api/github/repos` discovered 38 repos (6 private) |
| Frontend SPA (Dual-Perspective + Overlays + Chat) | **Done** | React 19, `@xyflow/react`, `elkjs` bundled, Tailwind v3, `cmdk`, `html-to-image` |
| Headless Playwright Visual & Functional QA | **Done** | 0 `pageerror`, 0 `5xx`, 0 post-connect `console.error` across all views & drawers |
| Single-Origin Self-Hosted Deployment (Cloudflare Tunnel) | **Done** | FastAPI serves built `frontend/dist/` + `/api/*` at `https://archlens.kanini.online`; GitHub Pages dropped |

---

## Completed Milestones

### Phase 1 — Repo Scaffold, Security/CORS, DB, LLM Client & GitHub App Auth (`c098cb4`)
- Strict `.gitignore` (blocks `.env`, `*.pem`, `data/`, `*.db*`, `.venv/`, `node_modules/`, `dist/`) and safe `.env.example`.
- Pydantic Settings (`config.py`), constant-time Bearer auth (`auth.py`), canonical enums & schemas (`models.py`).
- SQLite WAL database (`db.py`) with 10 relational tables, `chunks_fts` (FTS5), and `sqlite-vec` loader with NumPy cosine fallback.
- `AgyGatewayClient` (`llm/client.py`) targeting `http://127.0.0.1:8787/v1` with JSON retry, tool-calling wrapper, `ToolsUnsupportedError`, `AGY_STREAMING` flag, and optional Ollama embeddings hook.
- `GitHubAppAuthenticator` (`ingestion/github_auth.py`) with RS256 JWT minting, installation token exchange, `0600` PEM storage, `gh` CLI shallow clone/pull with `GH_TOKEN` injection, and secret redaction.
- Incremental SHA-256 repository indexer (`ingestion/indexer.py`).
- **Verification**: 8/8 tests in `test_github_auth.py` passed.

### Phases 2 & 3 — Deterministic Engine, Stage 3 Synthesis, 5-Tool RAG Chat & Full API (`c098cb4`)
- Sample multi-tier fixture repo (`backend/tests/fixtures/sample_repo/`) with intentional drift scenarios (`stale_doc_endpoint`, `undocumented_endpoint`, `auth_mismatch`).
- Stage 1 (`stage1_docs.py`): Markdown heading chunking, OpenAPI/Swagger, AsyncAPI, Docker Compose, Kubernetes manifests, package manifests, `.env.example` (key names only).
- Stage 2 (`stage2_static.py`): AST extraction via `tree-sitter-language-pack`, route & `AuthBadge` extraction (FastAPI/Flask, Express/Fastify/Hono/NestJS, Go, Rust), SQL DDL via `sqlglot` + ORM models (Prisma/SQLAlchemy), outbound HTTP / DB read-write / event pub-sub detection.
- Multi-repo edge stitcher (`stitcher.py`), drift detector (`drift.py`), BFS blast-radius & path tracer (`impact.py`).
- Stage 3 (`stage3_llm.py`): 3 compressed structured JSON calls (layers/summaries, features/journeys, 3 guided tours using only verified `node_id`s) plus full deterministic offline fallback.
- Pipeline orchestrator (`pipeline.py`) with in-memory pub/sub SSE progress streaming.
- 5-tool bounded RAG chat loop (`chat/rag.py`): `search_graph`, `get_node_neighbors`, `compute_impact`, `trace_request_path`, `read_code_slice` (strict path-traversal containment), mandatory `[[node:...]]` / `[[file:...]]` citations, and FTS5 + vector RRF fallback.
- All REST & fetch-SSE routers (`workspaces.py`, `graph.py`, `files.py`, `chat.py`, `export.py`) using `{node_id:path}` so IDs with `/` resolve cleanly.
- **Verification**: 14/14 backend tests passed across all 4 test suites (`test_api.py`, `test_chat_tools.py`, `test_github_auth.py`, `test_pipeline.py`).

### Phases 4, 5 & 6 — Complete Frontend, Deployment Artifacts & E2E Smoke Check (`c098cb4`)
- Vite + React 19 + TypeScript + Tailwind v3 SPA with relative `./` asset base for GitHub Pages (`vite.config.ts`) and zero `BrowserRouter` usage.
- Runtime `public/config.json` loader, Bearer auth, segment-encoded `{node_id:path}`, and fetch-based `streamSSE` (`src/api/client.ts`; zero native `EventSource`).
- Zustand store (`useWorkspaceStore.ts`), `elkjs/lib/elk.bundled.js` layout (`elkLayout.ts`), Mermaid exporter (`mermaidExport.ts`).
- Full UI: `TopBar`, `SubViewTabs`, `ConnectionModal`, `OnboardingModal`, `GraphCanvas`, 6 custom nodes (`ServiceNode`, `EndpointNode`, `DbTableNode`, `FeatureNode`, `JourneyStepNode`, `ExternalNode`), `DriftPanel`, `TourPlayerBar`, `HowToGuideView`, `CodePeekDrawer`, `ChatPanel`, `CommandPalette` (`Cmd/Ctrl + K`).
- Deployment files: `.github/workflows/deploy-pages.yml`, `deploy/cloudflared-config.example.yml`, `deploy/archlens-backend.service`, `README.md`.
- **Verification**: `tsc --noEmit` (0 errors), `VITE_BASE_PATH="./" npm run build` (clean relative `./assets/...`), live E2E smoke test on isolated ports passed.

### Final Hardening, Live QA & Go-Live Pass (`ed8f475`)
- Migrated permanently to `/home/ask/archlens` and free port **`8789`** (`8790` occupied on host).
- Verified live `agy-gateway` (`gemini-helium-medium`): Stage 3 produced 24 nodes, 54 edges, 3 drift issues, 4 LLM features, 3 verified tours; live 5-tool chat executed 6 autonomous tool calls (`search_graph`, `compute_impact`, `get_node_neighbors`, 3× `read_code_slice`) with clickable node & file citations.
- Headless Playwright QA (`1440×900`, cached Chromium) passed all views, C4 collapse/expand, Auth Lens, DriftPanel, Trace Flow, Impact Mode, Bridge Toggle, Guided Tours, Command Palette, Chat citations, and CodePeekDrawer.
  - **Bug fixed**: `ChatPanel.tsx` now renders citations recursively inside `strong`, `em`, and `td` markdown elements (live LLM wrapped `[[node:...]]` in `**bold**`).
  - **Polish applied**: `elkLayout.ts` increased spacing between parallel layers and orthogonal edges so edge labels read cleanly.
- Integrated HashiCorp Vault GitHub App credentials (`app_id=6368673`, PEM stored at `/home/ask/archlens/data/secrets/github-app-default.pem`, mode `0600`).
- Added `github_app_configured` to `GET /api/health`, added `GET /api/github/repos`, and added the one-click searchable multi-select GitHub App repo picker in `OnboardingModal.tsx`.
- Configured Cloudflare Access compatibility (`includeCredentials: true` in `frontend/public/config.json`, `CF-Access-Jwt-Assertion` CORS header in `backend/app/main.py`, helpful hint in `ConnectionModal.tsx`).
- Enabled and started `archlens-backend.service` (`systemctl --user`, `active`).
- Live private repo ingestion verified:
  - `AdharshKrish/ask-hq`: **170 nodes** (154 technical), **418 edges** (330 technical), **0 drift**, **10 features**, **3 tours**.
  - `AdharshKrish/Spring-Weather-API`: **5 nodes** (1 technical), **3 edges**, **0 drift**, **1 feature**, **3 tours**.
- Secret audit clean; created public repository `AdharshKrish/archlens` and pushed `main` (`ed8f475`).

### Single-Origin Server + Cloudflare Tunnel Pivot
- Replaced split GitHub Pages + `archlens-api.kanini.online` architecture with single-origin hosting at `https://archlens.kanini.online` matching `hq.kanini.online` and `quant.kanini.online`.
- Added `FRONTEND_DIST_DIR` setting (`config.py`) and safe SPA static file serving with cache headers (`no-store` for `index.html`/`config.json`, `immutable` for `/assets/*`), API route isolation, and path-traversal blocking (`main.py`).
- Switched `frontend/public/config.json` to `{"apiBaseUrl": "", "includeCredentials": true}` and `vite.config.ts` default `base` to `'/'`.
- Removed `.github/workflows/deploy-pages.yml` and updated `CORS_ORIGINS`, systemd unit description, tunnel template, and docs.
- Configured Cloudflare Tunnel ingress (`archlens.kanini.online` → `http://127.0.0.1:8789`) and proxied DNS CNAME via `cf` CLI.
- **Verification**: `15/15` backend tests passing (added `test_spa_static_serving_and_api_isolation`), clean `tsc --noEmit` + Vite build, and live HTTPS checks (`200` on `/`, `/config.json`, `/assets/*.js`, `/api/health`, `/api/auth/verify`; `401` on unauthenticated `/api/workspaces`).

---

## Optional / Post-Launch Actions

- [ ] **First Browser Sign-In**: Open `https://archlens.kanini.online`, click the top-right **Connection Pill**, enter `ARCHLENS_API_TOKEN` from `/home/ask/archlens/.env`, and click **Test Connection**.
- [ ] **Optional Cloudflare Zero Trust Access**: If you want SSO in front of the SPA HTML/assets (matching `hq.kanini.online` / `quant.kanini.online`), add a self-hosted Access application for `archlens.kanini.online` (no CORS/OPTIONS bypass needed with same-origin hosting).
- [ ] **Ingest Remaining Private Repos (Optional)**: `ask-mobile-ios-builder`, `ASK-Video-Encoder`, `ptu`, and `quantdesk` are already visible in the one-click picker.

---

## Future Roadmap

### v0.2 — Deeper Language & Static Analysis Coverage
- **Java / Spring Boot & Kotlin extractors**: Add `@RestController`, `@GetMapping`/`@PostMapping`/`@RequestMapping`, Spring Security `@PreAuthorize`, and JPA `@Entity` parsing (directly motivated by the sparse graph produced for `Spring-Weather-API`).
- **Additional ORM & schema extractors**: Expand `stage2_static.py` for Django models, TypeORM `@Entity`/`@Column`, and GORM structs to improve `schema_drift` coverage.
- **Cross-file symbol & call-graph resolution**: Resolve internal imports and helper function calls across files so DB reads/writes inside service/repository layers roll up to calling API endpoints automatically.
- **True incremental re-analysis**: Reuse cached AST/doc extraction for unchanged files (currently `file_index` tracks SHA-256 diffs, while Stage 2 re-runs across indexed files).
- **Automated unit tests for new Vault/GitHub discovery**: Add mocked pytest coverage for `list_accessible_repositories()` and `GET /api/github/repos`.

### v0.3 — Performance, Scale & Drift Operations
- **Frontend bundle code-splitting**: Use dynamic imports / Rollup `manualChunks` (`@xyflow/react`, `elkjs`, `react-markdown`, `lucide-react`) to reduce the single `~2.35 MB` (`~725 kB` gzip) JS chunk warning.
- **Large monorepo navigation**: Layer/domain filters, subgraph isolation, and collapsible repository groups for workspaces exceeding 300–500 nodes.
- **Enhanced Drift Workbench**: Filter drift issues by severity/type, mark accepted exceptions, and export drift reports as JSON/SARIF.
- **Scheduled / Webhook Re-Analysis**: Trigger incremental workspace refreshes automatically via GitHub App push webhooks or a systemd timer.
- **Export polish**: Include inline SVG/Mermaid diagrams directly inside the standalone HTML documentation bundle and allow downloading `.mmd` files alongside clipboard copy.

### v0.4 — Semantic RAG & Collaborative Workflows
- **Local Ollama Embeddings Benchmark**: Enable `EMBEDDING_ENABLED=true` with `nomic-embed-text` (`http://127.0.0.1:11434/v1`) and benchmark hybrid FTS5 + `sqlite-vec` RRF retrieval accuracy vs FTS5-only.
- **PR Blast-Radius Bot**: Post concise upstream/downstream/end-user-feature impact summaries on pull requests via the configured GitHub App.
- **Version Diff / Architecture Snapshots**: Store graph snapshots per commit SHA and visually diff added/removed endpoints, tables, and cross-repo edges.
- **Multi-User & Audit Enhancements**: Scoped workspace tokens and optional request audit logging for shared team deployments.

---

## Known Limitations

- **Stage 2 route coverage**: Best accuracy on Python (FastAPI/Flask), TypeScript/JavaScript (Express/Fastify/Hono/NestJS), Go (Gin/Echo/Chi/`net/http`), and Rust (Axum/Actix). Java/Spring Boot, C#, and Ruby/Rails currently get file/repo-level structure and Stage 1 docs only.
- **Single-process analysis job state**: `_ACTIVE_JOBS` in `pipeline.py` lives in memory inside the single `uvicorn --workers 1` process; restarting the backend mid-analysis resets in-flight SSE job subscriptions (persisted workspaces remain intact in SQLite).
- **Bundle chunk size**: `vite build` succeeds cleanly but emits Rollup's `> 500 kB` chunk warning because `elkjs` bundled layout and React Flow live in the main chunk.
- **Embeddings disabled by default**: `EMBEDDING_ENABLED=false` until local Ollama (`nomic-embed-text`) is explicitly enabled; FTS5 + 5-tool graph traversal handle RAG queries cleanly without vectors.
