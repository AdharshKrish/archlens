# ArchLens

**Unified Dual-Perspective Codebase Visualizer** — split-architecture SPA on **GitHub Pages** backed by an Ubuntu **FastAPI** engine connected locally to **`agy-gateway`** (`http://127.0.0.1:8787/v1`).

ArchLens ingests local folders or GitHub repositories (public or private via GitHub App + `gh` CLI), runs hybrid **Docs → Static AST/SQL → Multi-Repo Stitch → Drift Detection → LLM Synthesis** analysis, and renders both:
- **Technical Architecture View**: System & Layers, Data Flow, API & Events, Database ERD, Auth Lens, Drift Badges, Blast-Radius Impact, Request Path Tracer.
- **End-User Functionality View**: Feature Map (with *"Show Technical Implementation"* bridge), User Journeys, and searchable How-To Guide.
- **5-Tool RAG Chat**: Bounded OpenAI tool-calling loop synced to the canvas with clickable `[[node:...]]` and `[[file:...]]` citations, streamed via fetch-based SSE.

---

## Security Constraints (Public Repository Safe)

- **Never commit** `.env`, `*.pem`, `data/`, SQLite databases, or cloned repositories (enforced by `.gitignore`).
- GitHub App private keys uploaded via the UI are stored strictly under `DATA_DIR/secrets/{repo_id}.pem` with mode `0600` (never stored in SQLite or logged).
- Every `/api/*` endpoint (except `GET /api/health`) requires `Authorization: Bearer <ARCHLENS_API_TOKEN>` when configured.
- All SSE streams use `fetch()` + `ReadableStream` (`getReader()`), never native `EventSource`.

---

## 1. Local Development

### Backend
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp ../.env.example .env
# Edit .env (set ARCHLENS_API_TOKEN or leave blank for local-only dev)
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8789 --reload
```

Verify health:
```bash
curl http://127.0.0.1:8789/api/health
```

Run tests:
```bash
cd backend && .venv/bin/pytest -v
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

On `localhost`, the frontend automatically uses Vite's `/api` proxy to `http://127.0.0.1:8789` unless overridden in the **Connection Modal** (top-right pill).

---

## 2. Ubuntu Server Setup (`agy-gateway` + FastAPI + systemd)

1. Ensure **`agy-gateway`** is running locally on `http://127.0.0.1:8787` (`GET /health` returns HTTP 200).
2. Optional local embeddings: run Ollama on `http://127.0.0.1:11434` with `nomic-embed-text` and set `EMBEDDING_ENABLED=true`. If disabled or unreachable, ArchLens seamlessly uses SQLite FTS5 + graph traversal.
3. Clone this repository to `/home/ask/archlens`, create `backend/.venv`, install `backend/requirements.txt`, and create `/home/ask/archlens/.env` from `.env.example`:
   ```bash
   ARCHLENS_API_TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
   CORS_ORIGINS=https://<your-github-username>.github.io,http://localhost:5173
   AGY_GATEWAY_URL=http://127.0.0.1:8787/v1
   AGY_MODEL=default
   AGY_STREAMING=false
   ```
4. Install and start the user systemd unit (matching `agy-gateway.service`):
   ```bash
   mkdir -p ~/.config/systemd/user
   cp deploy/archlens-backend.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now archlens-backend
   ```

The service binds strictly to `127.0.0.1:8789` so external traffic enters only through Cloudflare Tunnel.

---

## 3. GitHub App Setup (Private Repositories)

Create a minimal GitHub App with:
- **Repository permissions**:
  - `Contents`: **Read-only**
  - `Metadata`: **Read-only**
- Install the App only on the private repositories you want ArchLens to analyze.
- Generate a `.pem` private key and note the numeric **App ID**.
- In ArchLens **New / Add Repo → Private GitHub App**, provide `owner/repo`, App ID, and either upload the `.pem` file (saved `0600` on the server) or configure `GITHUB_APP_ID` + `GITHUB_APP_PRIVATE_KEY_PATH` in `.env`. Click **Test Auth** before saving.

---

## 4. Cloudflare Tunnel Setup

1. If using a locally managed tunnel, copy `deploy/cloudflared-config.example.yml` to `/etc/cloudflared/config.yml` and route `archlens-api.kanini.online` → `http://127.0.0.1:8789`. For a Cloudflare Dashboard-managed tunnel (`/etc/cloudflared/token`), add a Public Hostname in **Zero Trust → Networks → Tunnels → Public Hostname**: `archlens-api.kanini.online` → HTTP `127.0.0.1:8789`.
2. Route DNS and start `cloudflared`.
3. **If wrapping with Cloudflare Zero Trust Access**:
   - Under `Access > Applications > Advanced settings > CORS`, enable **Bypass OPTIONS requests to origin**.
   - In the ArchLens **Connection Modal**, turn on **Cloudflare Access Cookie Mode**.

---

## 5. GitHub Pages Deployment

1. In your GitHub repo **Settings → Pages**, set **Source** to **GitHub Actions**.
2. Optionally edit `frontend/public/config.json` to set your default `apiBaseUrl`.
3. Push changes under `frontend/**` to `main` (or trigger **Deploy Frontend to GitHub Pages** manually via `workflow_dispatch`).
4. Open `https://<username>.github.io/<repo-name>/`, click the **Connection Pill**, enter your `ARCHLENS_API_TOKEN`, and click **Test Connection**.
