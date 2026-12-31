import { AlertTriangle, X, FileText, Code2, Crosshair } from 'lucide-react';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';

export function DriftPanel() {
  const { driftPanelOpen, setDriftPanelOpen, driftIssues, focusAndRevealNode } =
    useWorkspaceStore();

  if (!driftPanelOpen) return null;

  const severityCls: Record<string, string> = {
    high: 'border-rose-500/40 bg-rose-500/15 text-rose-200',
    medium: 'border-amber-500/40 bg-amber-500/15 text-amber-200',
    low: 'border-sky-500/40 bg-sky-500/15 text-sky-200',
  };

  return (
    <aside className="flex h-full w-80 shrink-0 flex-col border-r border-borderSubtle bg-surface">
      <div className="flex items-center justify-between border-b border-borderSubtle px-3.5 py-3">
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-amber-300" />
          <span className="text-xs font-semibold text-slate-100">
            Drift &amp; Doc-Sync ({driftIssues.length})
          </span>
        </div>
        <button
          type="button"
          onClick={() => setDriftPanelOpen(false)}
          className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className="flex-1 space-y-2.5 overflow-y-auto p-3">
        {driftIssues.length === 0 ? (
          <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
            Zero drift detected between specs, schemas, and code.
          </div>
        ) : (
          driftIssues.map((issue) => (
            <div
              key={issue.id}
              className="rounded-xl border border-borderSubtle bg-panel p-3 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className={`rounded border px-1.5 py-0.5 text-[10px] font-bold uppercase ${severityCls[issue.severity] ?? severityCls.low}`}
                >
                  {issue.severity}
                </span>
                <span className="text-[10px] text-slate-400">
                  {issue.drift_type.replace(/_/g, ' ')}
                </span>
              </div>
              <div className="mt-1.5 font-semibold text-slate-100">{issue.title}</div>
              <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                {issue.description}
              </p>
              <div className="mt-2 space-y-1 text-[10px] text-slate-300">
                {issue.doc_ref && (
                  <div className="flex items-center gap-1 truncate font-mono text-sky-300">
                    <FileText className="h-3 w-3 shrink-0" />
                    {issue.doc_ref}
                  </div>
                )}
                {issue.code_ref && (
                  <div className="flex items-center gap-1 truncate font-mono text-amber-300">
                    <Code2 className="h-3 w-3 shrink-0" />
                    {issue.code_ref}
                  </div>
                )}
              </div>
              {issue.node_id && (
                <button
                  type="button"
                  onClick={() =>
                    void focusAndRevealNode(issue.node_id!, {
                      view: 'technical',
                      subView: 'system',
                    })
                  }
                  className="mt-2 inline-flex items-center gap-1 rounded-md border border-sky-500/40 bg-sky-500/10 px-2 py-1 text-[10px] font-medium text-sky-200 hover:bg-sky-500/20"
                >
                  <Crosshair className="h-3 w-3" />
                  Focus on Canvas
                </button>
              )}
            </div>
          ))
        )}
      </div>
    </aside>
  );
}
