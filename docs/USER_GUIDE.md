# ArchLens User Guide

Last updated: **2026-12-31**  
Audience: Developers, product managers, tech leads, new team members, and stakeholders exploring a codebase.  
For architecture, API specs, and server setup, see [TECHNICAL.md](TECHNICAL.md). For progress and planned features, see [ROADMAP.md](ROADMAP.md).

---

## 1. What ArchLens Does

ArchLens turns any codebase—or group of related repositories—into an interactive, searchable map with **two synchronized perspectives**:

- **Technical View** — see how services, API endpoints, background events, databases, and external integrations connect, where documentation disagrees with code, what authentication protects each route, and what breaks if you change something.
- **End-User View** — see what the product actually *does* in plain language: grouped features, step-by-step user journeys, and a searchable How-To manual. Every feature links right back to the code and tables behind it.
- **AI Assistant (RAG Chat)** — ask questions in either *Architect* or *End-User* tone and get answers backed by clickable badges that jump directly to nodes on the map or open the exact lines of code.

---

## 2. Getting Started: Connecting to the Server

When you open ArchLens in your browser (`https://archlens.kanini.online`), Cloudflare Zero Trust Access signs you in automatically via the **ASK Admin Access** policy—no token popup is required. Check the **Connection Pill** in the top-right bar:

- **Green (`LLM OK`)**: Connected to your backend and AI engine.
- **Green (`Offline`)**: Connected to your backend; deterministic maps, search, drift, impact, and code peek all work, while LLM synthesis uses deterministic fallbacks until the AI gateway is reachable.
- **Red**: Your Cloudflare Access session expired or backend is unreachable. Refresh the page to sign in again, or click the pill only if connecting to a custom server.

In **Backend Connection Settings** *(only needed for local/custom servers, not normal `archlens.kanini.online` use)*:
1. **Backend API Base URL**: Leave blank for the default same-origin deployment (`https://archlens.kanini.online` or local Vite dev proxy). Enter a custom URL only if connecting to a different backend server.
2. **API Bearer Token**: Paste your server's `ARCHLENS_API_TOKEN`.
3. **Remember token on this browser**: Unchecked keeps the token only for the current browser tab (`sessionStorage`). Check it only on your personal device to persist across restarts.
4. **Cloudflare Access Cookie Mode**: Leave enabled if your backend sits behind Cloudflare Zero Trust Access.
   - *Tip*: If you see a network or CORS error with this enabled, open `<backend-url>/api/health` once in a new tab to complete Cloudflare sign-in, then return and retry **Test Connection**.
5. Click **Test Connection**, confirm the green status readout (including whether the server GitHub App is configured), then click **Save & Connect**.

---

## 3. Creating a Workspace & Adding Repositories

Click **+ New / Add Repo** in the top bar to open **Workspace & Repository Setup**:

1. **Create a Workspace**: Give it a name (e.g., `Commerce Platform`) and optional description, then click **Create**. You can add multiple repositories to one workspace so ArchLens stitches cross-repo HTTP calls, shared event topics, and shared database tables together.
2. **Add One or More Repositories** using any of three tabs:
   - **Private GitHub (Server App)** *(shown automatically when the server has a GitHub App configured)*: Browse or filter all repositories the server's GitHub App can access, check one or more (including private repos), and click **Add Selected**. Expand **Use custom GitHub App** if you ever need to enter a separate App ID and upload a `.pem` key (click **Test Auth** first to verify).
   - **Public GitHub**: Enter `owner/repo` or a full `https://github.com/owner/repo` URL.
   - **Local Folder**: Enter an absolute folder path on the backend server (for example, `/home/ask/my-app`).
3. **Run Hybrid Analysis**:
   - Click **Analyze Workspace** (check **Force rebuild** to re-index unchanged files).
   - Watch the live progress bar move through:
     1. *Ingestion* (clone/pull & index files)
     2. *Stage 1* (README, docs, OpenAPI, Docker Compose, manifests)
     3. *Stage 2* (code structure, routes, auth rules, SQL tables & foreign keys, data flow)
     4. *Stitch* (cross-service links & event topics)
     5. *Drift* (doc/spec vs code mismatches)
     6. *Stage 3* (plain-language summaries, features, journeys & guided tours)
     7. *Persist* (save workspace & search index)

---

## 4. Exploring the Technical View

Switch the center toggle to **Technical** to access four sub-views:

| Sub-View | Best For | What You See |
| :--- | :--- | :--- |
| **System & Layers** | Big-picture onboarding | Grouped repository and service containers (click the chevron on any container to collapse/expand details like a C4 diagram), modules, endpoints, event topics, DB tables, and external services |
| **Data Flow** | Following side effects | Left-to-right runtime links showing HTTP calls, event publish/subscribe, and database reads/writes |
| **API & Events** | Integration & contract review | Services, API endpoints, event topics, and external dependencies |
| **Database ERD** | Schema understanding | Database tables with every column, data type, **PK** (key icon), **FK** (link icon), and foreign-key arrows |

### Quick Node Actions
Click any node on the canvas to show the floating action bar in the bottom-left corner:
- **Inspect Code**: Opens the **Code Peek Drawer** right at the file and line range where that endpoint, table, or module is defined.
- **Impact**: Highlights everything upstream and downstream that would be affected if this component changed.
- **Trace** *(on API endpoints)*: Animates the forward request lifecycle (HTTP calls → events → database reads/writes).
- **Ask**: Opens **RAG Chat** pre-focused on the selected node.

*(Endpoint cards also expose one-click **Trace Flow** and **Impact** buttons right inside the card.)*

---

## 5. Exploring the End-User View

Switch the center toggle to **End-User** to translate technical structure into product functionality:

| Sub-View | What It Gives You |
| :--- | :--- |
| **Feature Map** | Cards grouped by domain and persona summarizing each capability. Click **Show Technical Implementation (N)** on any feature card to jump straight to Technical View zoomed onto the exact endpoints, tables, and topics powering it. |
| **User Journeys** | Left-to-right sequence of steps showing how a user moves through the product end to end. |
| **How-To Guide** | A searchable, domain-grouped product manual rendered from the analysis. Use the **Filter features...** box to narrow results, **Show on Map** to locate the feature visually, or **Technical Impl** to inspect its backend components. |

---

## 6. Overlays, Impact, Tours & Search

### Auth Lens (Security Overlay)
Click **Auth Lens** in the top bar (Technical View) to display security badges across endpoints and external dependencies:
- **`public`** (open endpoint)
- **`jwt`** / **`oauth`** (user token required)
- **`api_key`** (key/secret header)
- **`admin`** (elevated admin role)
- **`internal`** (service-to-service)
- **`unknown`** (review recommended)

External egress and cross-repository edges also turn **orange dashed** so data leaving the service boundary stands out immediately.

### Drift & Doc-Sync Badges
Click **Drift** in the top bar (shows a count badge when mismatches exist) to highlight affected nodes and open the left **Drift & Doc-Sync** slide-over listing:
- **Stale documented endpoint** (`HIGH`): Listed in OpenAPI/docs, missing from source code.
- **Auth mismatch** (`HIGH`): OpenAPI security differs from what the route handler actually enforces.
- **Undocumented endpoint** (`MEDIUM`): Exists in code, missing from OpenAPI.
- **Schema drift** (`MEDIUM`): Column mismatch between SQL DDL and ORM models.

Click **Focus on Canvas** on any issue with a linked node to zoom straight to it.

### Blast-Radius Impact Mode
Click **Impact** on any node (for example, a database table like `orders`):
- Unrelated nodes fade into the background.
- The **origin** glows amber, **upstream** callers highlight rose, and **downstream** dependencies highlight blue.
- A floating banner summarizes *"X upstream, Y downstream, Z end-user feature(s) affected"*. Click **View Features** to jump directly to the impacted end-user capabilities in End-User View.
- Click `×` on the banner to clear the highlight.

### Request Path Tracer
Click **Trace Flow** on an API endpoint to animate the outgoing flow across HTTP calls, events, and database reads/writes and show the total hop levels and visited nodes in the top banner. Click `×` to exit trace mode.

### Interactive Guided Tours
Click **Tours** in the top bar and choose one of the generated walkthroughs (for example, *5-Minute Architecture Overview*, *End-to-End Request & Data Flow*, or *End-User Feature Walkthrough*).
- A floating **Tour Player Bar** appears at the bottom with narration, step counter (`1 / N`), **Prev**, **Next**, and **Exit**.
- Stepping automatically switches between Technical/End-User views as needed and smoothly pans to each stop.

### Global Search (Command Palette)
Press **`Cmd + K`** (macOS) or **`Ctrl + K`** (Windows/Linux)—or click the magnifying glass—to search across nodes, API endpoints, database tables, end-user features, drift issues, and indexed file excerpts. Selecting a hit switches to the best view and zooms right to it.

### Code Peek Drawer
Triggered from **Inspect Code** or any clickable file badge in Chat:
- Displays syntax-friendly monospace source code with line numbers.
- Highlights the exact referenced `start_line..end_line` range along with surrounding context.
- Press **`Escape`** or click `×` to close.

---

## 7. Using ArchLens RAG Chat

Click **Chat** in the top-right bar to open the docked assistant panel:
- **Architect / End-User Toggle**: Switch between concrete engineering explanations and plain-language product explanations.
- **Focused Context Chip**: Selecting a node and clicking **Ask** attaches `Focused: <Node>` to your question so the assistant starts from that component and its neighbors. Click `×` on the chip to broaden context.
- **Live Tool Activity Pills**: While answering, the assistant inspects your actual workspace using read-only tools (searching the graph, checking neighbors, computing impact, tracing paths, and reading bounded slices of source code). Click the tool counter to expand the summary of what it checked.
- **Clickable Citations**:
  - **Blue node chips** (e.g., `orders`, `GET /api/orders`) pan and zoom the canvas to that node.
  - **Amber file chips** (e.g., `backend/main.py:32-36`) open the **Code Peek Drawer** highlighted at those exact lines.
- Chat history is saved per workspace and reloads automatically when you reopen the panel.

---

## 8. Exporting & Sharing

Click **Export** in the top bar to capture or download the current workspace:
- **Export PNG** / **Export SVG**: Snapshot the active diagram viewport.
- **Copy Mermaid**: Copy valid Mermaid `flowchart` or `erDiagram` syntax (falls back to downloading a `.mmd` file if clipboard permission is blocked).
- **Markdown Bundle**: Download a complete document containing the technical inventory, connections, drift report, end-user How-To guide, and guided tours.
- **Static HTML Bundle**: Download a self-contained dark-themed HTML documentation file you can share without running ArchLens.

---

## 9. Common Workflows & Troubleshooting

| Goal / Issue | What To Do |
| :--- | :--- |
| *New engineer onboarding* | Open **Tours → 5-Minute Architecture Overview**, then switch to **End-User → How-To Guide**. |
| *Checking risk before a DB migration* | Go to **Technical → Database ERD**, click the table → **Impact**, review affected upstream APIs, click **View Features**, and ask **Chat** to inspect the SQL queries. |
| *Finding doc/code mismatches* | Switch to **Technical**, turn on **Drift**, inspect **HIGH** items first in the Drift panel, and click **Focus on Canvas**. |
| *Backend pill shows Red or `401`* | Click the **Connection Pill**, confirm URL & Bearer token, and click **Test Connection**. |
| *Network error with Cloudflare Access enabled* | Open `<backend-url>/api/health` once in a new tab to sign in to Cloudflare Access, then retry. |
| *Fewer endpoints found on a Java/C#/Ruby repo* | Current Stage 2 route parsers target Python, JS/TS, Go, and Rust; repo docs and structure are still indexed (see [ROADMAP.md](ROADMAP.md) for upcoming language extractors). |
| *AI replies say offline / no tool calls* | Check the top-right pill: if it shows `Offline`, the backend's local AI gateway is temporarily unreachable. Deterministic graphs, impact, trace, drift, search, and code peek continue working normally. |
