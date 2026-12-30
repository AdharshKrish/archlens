"""Export complete technical and end-user documentation bundles as Markdown or HTML."""

from __future__ import annotations

import html
import json

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from app.db import db_session

router = APIRouter(prefix="/api/workspaces/{workspace_id}/export", tags=["export"])


def _build_markdown_bundle(workspace_id: str) -> tuple[str, str]:
    with db_session() as conn:
        ws = conn.execute(
            "SELECT name, description, last_analyzed_at FROM workspaces WHERE id = ?",
            (workspace_id,),
        ).fetchone()
        if ws is None:
            raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found.")
        nodes = conn.execute(
            "SELECT node_type, label, layer, auth_badge, summary, file_path FROM graph_nodes WHERE workspace_id = ? ORDER BY node_type, label",
            (workspace_id,),
        ).fetchall()
        edges = conn.execute(
            "SELECT source_id, target_id, edge_type, label FROM graph_edges WHERE workspace_id = ? ORDER BY edge_type",
            (workspace_id,),
        ).fetchall()
        drifts = conn.execute(
            "SELECT drift_type, severity, title, description, doc_ref, code_ref FROM drift_issues WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
        features = conn.execute(
            "SELECT domain, persona, title, summary, how_to_markdown FROM user_features WHERE workspace_id = ? ORDER BY domain, title",
            (workspace_id,),
        ).fetchall()
        tours = conn.execute(
            "SELECT title, audience, description, steps_json FROM guided_tours WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()

    ws_name = str(ws["name"])
    lines: list[str] = [
        f"# {ws_name} — ArchLens Architecture & User Documentation",
        "",
        str(ws["description"] or "Generated automatically by ArchLens."),
        "",
        f"**Last analyzed:** {ws['last_analyzed_at'] or 'Not yet analyzed'}",
        "",
        "## 1. Technical Inventory",
        "",
        "| Type | Name | Layer | Auth | Summary |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for n in nodes:
        summary = str(n["summary"] or "").replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| `{n['node_type']}` | **{n['label']}** | {n['layer'] or '-'} | `{n['auth_badge']}` | {summary} |"
        )

    lines.extend(["", "## 2. Connections & Data Flow", ""])
    for e in edges[:200]:
        lines.append(f"- `{e['source_id']}` —**{e['edge_type']}** ({e['label'] or ''})→ `{e['target_id']}`")

    lines.extend(["", "## 3. Drift & Doc-Sync Issues", ""])
    if drifts:
        for d in drifts:
            lines.append(
                f"- **[{str(d['severity']).upper()}] {d['title']}** (`{d['drift_type']}`): {d['description']}"
            )
    else:
        lines.append("No drift issues detected.")

    lines.extend(["", "## 4. End-User Feature Catalog & How-To Guide", ""])
    if features:
        for f in features:
            lines.extend(
                [
                    f"### {f['title']} ({f['domain']} — {f['persona']})",
                    "",
                    str(f["how_to_markdown"] or f["summary"]),
                    "",
                ]
            )
    else:
        lines.append("No end-user features synthesized yet.")

    lines.extend(["", "## 5. Guided Tours", ""])
    for t in tours:
        lines.append(f"### {t['title']} ({t['audience']})")
        lines.append(str(t["description"]))
        steps = json.loads(t["steps_json"] or "[]")
        for idx, step in enumerate(steps, start=1):
            lines.append(f"{idx}. **{step.get('title', '')}** (`{step.get('node_id', '')}`): {step.get('narration', '')}")
        lines.append("")

    return ws_name, "\n".join(lines)


def _render_html_bundle(ws_name: str, markdown_body: str) -> str:
    escaped_title = html.escape(ws_name)
    escaped_md = html.escape(markdown_body)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{escaped_title} — ArchLens Bundle</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 0; background: #0b1120; color: #e2e8f0; }}
    header {{ padding: 24px 32px; background: #111827; border-bottom: 1px solid #1f2937; }}
    main {{ max-width: 1080px; margin: 24px auto; padding: 0 24px 48px; }}
    pre {{ white-space: pre-wrap; line-height: 1.55; background: #0f172a; border: 1px solid #1e293b; border-radius: 10px; padding: 20px; font-family: ui-monospace, SFMono-Regular, monospace; font-size: 13px; }}
  </style>
</head>
<body>
  <header>
    <h1 style="margin:0;font-size:20px;">{escaped_title} — ArchLens Documentation Bundle</h1>
  </header>
  <main>
    <pre>{escaped_md}</pre>
  </main>
</body>
</html>
"""


@router.get("/bundle")
def export_bundle(
    workspace_id: str,
    format: str = Query(default="markdown", pattern="^(markdown|html)$"),
) -> Response:
    """Download complete technical + end-user docs bundle as Markdown or standalone HTML."""
    ws_name, md = _build_markdown_bundle(workspace_id)
    safe_slug = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in ws_name.lower()).strip("-") or "archlens"
    if format == "html":
        html_doc = _render_html_bundle(ws_name, md)
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_slug}-archlens.html"'},
        )
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_slug}-archlens.md"'},
    )
