import { useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Code2, Search, Sparkles, UserRound } from 'lucide-react';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';

export function HowToGuideView() {
  const { features, focusAndRevealNode, focusNodesOnCanvas } = useWorkspaceStore();
  const [query, setQuery] = useState('');

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = q
      ? features.filter(
          (f) =>
            f.title.toLowerCase().includes(q) ||
            f.domain.toLowerCase().includes(q) ||
            f.summary.toLowerCase().includes(q) ||
            f.how_to_markdown.toLowerCase().includes(q)
        )
      : features;
    const map = new Map<string, typeof features>();
    for (const feat of filtered) {
      const list = map.get(feat.domain) || [];
      list.push(feat);
      map.set(feat.domain, list);
    }
    return Array.from(map.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [features, query]);

  return (
    <div className="h-full overflow-y-auto bg-canvas p-6">
      <div className="mx-auto max-w-4xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-bold text-slate-100">Auto-Generated End-User Manual</h1>
            <p className="text-xs text-slate-400">
              Domain-grouped product documentation linked directly to the live architecture canvas
            </p>
          </div>
          <div className="relative w-full max-w-xs">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter features..."
              className="w-full rounded-lg border border-borderSubtle bg-panel py-2 pl-8 pr-3 text-xs text-slate-100 placeholder:text-slate-500 focus:border-teal-500 focus:outline-none"
            />
          </div>
        </div>

        {grouped.length === 0 ? (
          <div className="rounded-xl border border-borderSubtle bg-panel p-6 text-center text-xs text-slate-400">
            No matching features found. Analyze a workspace to populate the How-To Guide.
          </div>
        ) : (
          grouped.map(([domain, items]) => (
            <section key={domain} className="space-y-3">
              <h2 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-teal-300">
                <Sparkles className="h-3.5 w-3.5" />
                {domain}
              </h2>
              <div className="space-y-3">
                {items.map((feat) => (
                  <article
                    key={feat.id}
                    className="rounded-xl border border-borderSubtle bg-panel p-5 shadow-sm"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <h3 className="text-sm font-semibold text-slate-100">{feat.title}</h3>
                        <span className="mt-1 inline-flex items-center gap-1 rounded bg-surface px-2 py-0.5 text-[10px] text-slate-300">
                          <UserRound className="h-3 w-3 text-teal-300" />
                          {feat.persona}
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            void focusAndRevealNode(feat.node_id, {
                              view: 'end_user',
                              subView: 'features',
                            })
                          }
                          className="rounded-md border border-teal-500/40 bg-teal-500/10 px-2.5 py-1 text-[11px] font-medium text-teal-200 hover:bg-teal-500/20"
                        >
                          Show on Map
                        </button>
                        {feat.linked_tech_node_ids.length > 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              void focusNodesOnCanvas(feat.linked_tech_node_ids, 'technical', 'system')
                            }
                            className="inline-flex items-center gap-1 rounded-md border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 text-[11px] font-medium text-sky-200 hover:bg-sky-500/20"
                          >
                            <Code2 className="h-3 w-3" />
                            Technical Impl
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="prose prose-invert prose-xs mt-3 max-w-none text-xs leading-relaxed text-slate-300 [&_code]:rounded [&_code]:bg-canvas [&_code]:px-1 [&_code]:py-0.5 [&_code]:font-mono [&_code]:text-sky-300 [&_h3]:text-sm [&_h3]:font-semibold [&_h3]:text-slate-100 [&_ul]:list-disc [&_ul]:pl-5">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {feat.how_to_markdown || feat.summary}
                      </ReactMarkdown>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          ))
        )}
      </div>
    </div>
  );
}
