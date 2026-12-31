# ArchLens

**Unified Dual-Perspective Codebase Visualizer** — static React + TypeScript SPA on **GitHub Pages** backed by an Ubuntu **FastAPI** engine connected locally to **`agy-gateway`** (`http://127.0.0.1:8787/v1`).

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

- **Backend**: Live on `127.0.0.1:8789` via user systemd (`archlens-backend.service`), connected to `agy-gateway` (`gemini-helium-medium`) and Vault-backed GitHub App (`github_app_configured: true`, 38 accessible repos / 6 private discovered).
- **Tests & QA**: `14/14` backend pytest passing, `tsc --noEmit` + Vite GitHub Pages build clean, headless Playwright QA passed with `0` page/5xx/post-connect console errors.
- **Remaining manual steps**: Set GitHub Pages source to **GitHub Actions** (`Settings → Pages`) and add Cloudflare Tunnel Public Hostname `archlens-api.kanini.online` → `http://127.0.0.1:8789`. See [ROADMAP.md](docs/ROADMAP.md#remaining-manual-activation-checklist).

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
1. **Ubuntu Server**: Configure `/home/ask/archlens/.env` (mode `0600`), install `deploy/archlens-backend.service` under `~/.config/systemd/user/`, and run `systemctl --user enable --now archlens-backend`.
2. **GitHub App (optional for private repos)**: Minimal permissions (`Contents: Read-only`, `Metadata: Read-only`). Configure `GITHUB_APP_ID` + `GITHUB_APP_PRIVATE_KEY_PATH` in `.env` to unlock `GET /api/github/repos` and the one-click repo picker in the UI.
3. **Cloudflare Tunnel**: Route `archlens-api.kanini.online` → `http://127.0.0.1:8789`. If using Cloudflare Zero Trust Access, enable **Bypass OPTIONS requests to origin** under `Access → Applications → Advanced settings → CORS`. `frontend/public/config.json` ships `"includeCredentials": true`.
4. **GitHub Pages**: Set **Settings → Pages → Source** to **GitHub Actions**; `.github/workflows/deploy-pages.yml` builds `frontend/` with `VITE_BASE_PATH: "./"` and deploys `frontend/dist`.

Full operational details, API contract, and troubleshooting live in [docs/TECHNICAL.md](docs/TECHNICAL.md).
