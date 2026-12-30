import { useEffect, useState } from 'react';
import { FileCode2, Loader2, X } from 'lucide-react';
import { api } from '../../api/client';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';
import type { FilePeekResponse } from '../../types/graph';

export function CodePeekDrawer() {
  const { activeWorkspaceId, codePeekTarget, openCodePeek } = useWorkspaceStore();
  const [slice, setSlice] = useState<FilePeekResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeWorkspaceId || !codePeekTarget) return;
    let active = true;
    setLoading(true);
    setError(null);

    const viewStart = Math.max(1, codePeekTarget.startLine - 15);
    const viewEnd = codePeekTarget.endLine + 25;

    void api
      .peekFile(activeWorkspaceId, codePeekTarget.repoId, codePeekTarget.path, viewStart, viewEnd)
      .then((res) => {
        if (active) {
          setSlice(res);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Failed to load code slice.');
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [activeWorkspaceId, codePeekTarget]);

  if (!codePeekTarget) return null;

  const lines = slice ? slice.content.split('\n') : [];

  return (
    <div className="fixed inset-y-0 right-0 z-40 flex w-full max-w-2xl flex-col border-l border-borderSubtle bg-surface shadow-2xl">
      <div className="flex items-center justify-between border-b border-borderSubtle px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          <FileCode2 className="h-4 w-4 shrink-0 text-sky-300" />
          <div className="min-w-0">
            <div className="truncate font-mono text-xs font-semibold text-slate-100">
              {codePeekTarget.path}
            </div>
            <div className="text-[10px] text-slate-400">
              Lines {codePeekTarget.startLine}–{codePeekTarget.endLine}
              {slice ? ` • ${slice.language} • ${slice.total_lines} total lines` : ''}
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => openCodePeek(null)}
          className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-auto bg-canvas font-mono text-xs">
        {loading && (
          <div className="flex items-center gap-2 p-6 text-slate-400">
            <Loader2 className="h-4 w-4 animate-spin text-sky-400" />
            Loading file slice...
          </div>
        )}
        {error && <div className="p-6 text-rose-300">{error}</div>}
        {!loading && !error && slice && (
          <table className="w-full border-collapse">
            <tbody>
              {lines.map((line, idx) => {
                const lineNum = slice.start_line + idx;
                const isHighlighted =
                  lineNum >= codePeekTarget.startLine && lineNum <= codePeekTarget.endLine;
                return (
                  <tr
                    key={lineNum}
                    className={isHighlighted ? 'bg-sky-500/15' : 'hover:bg-slate-900/60'}
                  >
                    <td className="w-12 select-none border-r border-borderSubtle/60 px-2.5 py-0.5 text-right text-[11px] text-slate-500">
                      {lineNum}
                    </td>
                    <td className="whitespace-pre px-3 py-0.5 text-slate-200">{line || ' '}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
