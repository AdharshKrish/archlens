# ArchLens

**Unified Dual-Perspective Codebase Visualizer** — single-origin React + TypeScript SPA served directly by an Ubuntu **FastAPI** engine behind **Cloudflare Tunnel** (`https://archlens.kanini.online`), connected locally to **`agy-gateway`** (`http://127.0.0.1:8787/v1`).

ArchLens ingests local folders or GitHub repositories (public or private via GitHub App + `gh` CLI), runs hybrid **Docs → Static AST/SQL → Multi-Repo Stitch → Drift Detection → LLM Synthesis** analysis, and provides:
- **Technical Architecture View**: System & Layers (C4 collapse/expand), Data Flow, API & Events, Database ERD, Auth Lens, Drift Badges, Blast-Radius Impact, and Request Path Tracer.
- **End-User Functionality View**: Feature Map (with *"Show Technical Implementation"* bridge), User Journeys, and searchable How-To Guide.
- **5-Tool RAG Chat**: Bounded OpenAI tool-calling loop synced to the canvas with clickable `[[node:...]]` and `[[file:...]]` citations, streamed via fetch-based SSE.

---

## Documentation

| Document | Audience | Contents |
| :--- | :--- | :--- |
| [**User Guide**](docs/USER_GUIDE.md) | Developers, PMs, stakeholders, new hires | Connecting, adding repos, Technical & End-User views, overlays, impact, tours, RAG chat, exports, troubleshooting |
| [**Technical Documentation**](docs/TECHNICAL.md) | Engineers & operators | System architecture diagram, repo layout, SQLite schema, Stage 1–3 pipeline, 5-tool RAG loop, full REST/SSE API contract, security model, frontend internals, runbook |
| [**Roadmap & Progress**](docs/ROADMAP.md) | Project tracking | Completed milestones, live QA & private-repo metrics, remaining manual activation steps, v0.2–v0.4 roadmap, known limitations |

---

## Current Status

- **Server & Tunnel**: Live at `https://archlens.kanini.online` → Cloudflare Tunnel → `127.0.0.1:8789` (`archlens-backend.service`, serving both the built SPA and `/api/*` from the same origin).
- **Integrations**: Connected to `agy-gateway` (`gemini-helium-medium`) and Vault-backed GitHub App (`github_app_configured: true`, 38 accessible repos / 6 private discovered).
- **Tests & QA**: Backend pytest suite passing, `tsc --noEmit` + Vite production build clean, headless Playwright QA passed with `0` page/5xx/post-connect console errors. See [ROADMAP.md](docs/ROADMAP.md).

---

## Security Constraints (Public Repository Safe)

- **Never commit** `.env`, `*.pem`, `data/`, SQLite databases, or cloned repositories (enforced by `.gitignore`).
- GitHub App private keys live strictly under `DATA_DIR/secrets/` with mode `0600` (never stored in SQLite or logged).
- Every `/api/*` endpoint (except `GET /api/health`) requires `Authorization: Bearer <ARCHLENS_API_TOKEN>` when configured.
- All SSE streams use `fetch()` + `ReadableStream` (`getReader()`), never native `EventSource`.

---

## Quick Start

### Backend (Local Dev)
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp ../.env.example .env
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8789 --reload
```
Verify: `curl http://127.0.0.1:8789/api/health`  
Test: `cd backend && .venv/bin/pytest -v`

### Frontend (Local Dev)
```bash
cd frontend
npm install
npm run dev
```
On `localhost`, the frontend automatically uses Vite's `/api` proxy to `http://127.0.0.1:8789`.

### Production Deployment Summary
1. **Build Frontend**: Run `cd frontend && npm ci && npm run build` to populate `frontend/dist/`.
2. **Ubuntu Server**: Configure `/home/ask/archlens/.env` (mode `0600`), install `deploy/archlens-backend.service` under `~/.config/systemd/user/`, and run `systemctl --user enable --now archlens-backend`. FastAPI automatically serves `frontend/dist/` and `/api/*` from `127.0.0.1:8789`.
3. **GitHub App (optional for private repos)**: Minimal permissions (`Contents: Read-only`, `Metadata: Read-only`). Configure `GITHUB_APP_ID` + `GITHUB_APP_PRIVATE_KEY_PATH` in `.env` to unlock `GET /api/github/repos` and the one-click repo picker in the UI.
4. **Cloudflare Tunnel**: Route `archlens.kanini.online` → `http://127.0.0.1:8789` with a proxied CNAME to the tunnel. Same-origin serving removes cross-origin CORS and OPTIONS preflight setup even if Cloudflare Zero Trust Access is enabled. `frontend/public/config.json` ships `"apiBaseUrl": ""` and `"includeCredentials": true`.

Full operational details, API contract, and troubleshooting live in [docs/TECHNICAL.md](docs/TECHNICAL.md).
