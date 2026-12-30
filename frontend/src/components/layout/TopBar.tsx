import { useEffect, useRef, useState } from 'react';
import { toPng, toSvg } from 'html-to-image';
import {
  AlertTriangle,
  BookOpen,
  Compass,
  Download,
  MessageSquare,
  Plus,
  Search,
  Shield,
  Wifi,
  WifiOff,
  Cpu,
  Users,
  ChevronDown,
  FileText,
  FileCode,
  Image as ImageIcon,
  Copy,
} from 'lucide-react';
import { api } from '../../api/client';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';
import { exportGraphToMermaid } from '../../utils/mermaidExport';

export function TopBar() {
  const {
    workspaces,
    activeWorkspaceId,
    selectWorkspace,
    viewMode,
    setViewMode,
    subView,
    rawNodes,
    rawEdges,
    authLens,
    setAuthLens,
    driftOverlay,
    setDriftOverlay,
    driftIssues,
    setDriftPanelOpen,
    driftPanelOpen,
    tours,
    startTour,
    connected,
    health,
    connectionConfig,
    setConnectionModalOpen,
    setOnboardingModalOpen,
    setCommandPaletteOpen,
    chatOpen,
    setChatOpen,
    showToast,
  } = useWorkspaceStore();

  const [tourOpen, setTourOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const tourRef = useRef<HTMLDivElement>(null);
  const exportRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (tourRef.current && !tourRef.current.contains(e.target as Node)) setTourOpen(false);
      if (exportRef.current && !exportRef.current.contains(e.target as Node)) setExportOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);

  const activeWorkspace = workspaces.find((w) => w.id === activeWorkspaceId);
  const hostLabel = (() => {
    if (!connectionConfig.apiBaseUrl) return window.location.host || 'local-proxy';
    try {
      return new URL(connectionConfig.apiBaseUrl).host;
    } catch {
      return connectionConfig.apiBaseUrl;
    }
  })();

  const handleImageExport = async (kind: 'png' | 'svg') => {
    setExportOpen(false);
    const el = document.querySelector('.react-flow__viewport') as HTMLElement | null;
    if (!el) {
      showToast('No active diagram viewport to export.');
      return;
    }
    try {
      const dataUrl =
        kind === 'png'
          ? await toPng(el, { backgroundColor: '#060a14', pixelRatio: 2 })
          : await toSvg(el, { backgroundColor: '#060a14' });
      const a = document.createElement('a');
      a.href = dataUrl;
      a.download = `${activeWorkspace?.name || 'archlens'}-${subView}.${kind}`;
      a.click();
      showToast(`Exported ${kind.toUpperCase()} diagram.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Image export failed.');
    }
  };

  const handleMermaidCopy = async () => {
    setExportOpen(false);
    const syntax = exportGraphToMermaid(rawNodes, rawEdges, subView);
    try {
      await navigator.clipboard.writeText(syntax);
      showToast('Copied Mermaid diagram syntax to clipboard.');
    } catch {
      const blob = new Blob([syntax], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${activeWorkspace?.name || 'archlens'}.mmd`;
      a.click();
      URL.revokeObjectURL(url);
      showToast('Downloaded Mermaid .mmd file.');
    }
  };

  const handleBundleDownload = async (format: 'markdown' | 'html') => {
    setExportOpen(false);
    if (!activeWorkspaceId) {
      showToast('Select a workspace first.');
      return;
    }
    try {
      const slug = (activeWorkspace?.name || 'archlens').toLowerCase().replace(/[^a-z0-9]+/g, '-');
      await api.downloadExportBundle(activeWorkspaceId, format, slug);
      showToast(`Downloaded ${format.toUpperCase()} documentation bundle.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Bundle download failed.');
    }
  };

  return (
    <header className="flex h-13 shrink-0 items-center justify-between gap-2 border-b border-borderSubtle bg-surface px-3 py-2">
      {/* Left: Brand & Workspace selector */}
      <div className="flex min-w-0 items-center gap-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-sky-500 to-indigo-600 text-xs font-black text-white shadow">
            AL
          </div>
          <span className="hidden text-sm font-bold tracking-tight text-slate-100 sm:inline">
            ArchLens
          </span>
        </div>

        <div className="h-5 w-px bg-borderSubtle" />

        <select
          value={activeWorkspaceId ?? ''}
          onChange={(e) => void selectWorkspace(e.target.value || null)}
          className="h-8 max-w-[180px] rounded-md border border-borderSubtle bg-panel px-2 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
          aria-label="Workspace selector"
        >
          {workspaces.length === 0 && <option value="">No workspaces</option>}
          {workspaces.map((ws) => (
            <option key={ws.id} value={ws.id}>
              {ws.name} ({ws.repo_count})
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={() => setOnboardingModalOpen(true)}
          className="inline-flex h-8 items-center gap-1 rounded-md border border-sky-500/40 bg-sky-500/15 px-2.5 text-xs font-medium text-sky-200 transition hover:bg-sky-500/25"
        >
          <Plus className="h-3.5 w-3.5" />
          <span className="hidden md:inline">New / Add Repo</span>
        </button>
      </div>

      {/* Center: Dual-perspective toggle & Overlays */}
      <div className="flex items-center gap-2">
        <div className="flex rounded-lg border border-borderSubtle bg-canvas p-0.5">
          <button
            type="button"
            onClick={() => void setViewMode('technical')}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition ${
              viewMode === 'technical'
                ? 'bg-sky-500/20 text-sky-200 shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Cpu className="h-3.5 w-3.5" />
            Technical
          </button>
          <button
            type="button"
            onClick={() => void setViewMode('end_user')}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition ${
              viewMode === 'end_user'
                ? 'bg-teal-500/20 text-teal-200 shadow-sm'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Users className="h-3.5 w-3.5" />
            End-User
          </button>
        </div>

        {viewMode === 'technical' && (
          <div className="hidden items-center gap-1.5 lg:flex">
            <button
              type="button"
              onClick={() => setAuthLens(!authLens)}
              className={`inline-flex h-8 items-center gap-1 rounded-md border px-2 text-xs font-medium transition ${
                authLens
                  ? 'border-indigo-400/60 bg-indigo-500/20 text-indigo-200'
                  : 'border-borderSubtle bg-panel text-slate-300 hover:bg-slate-800'
              }`}
              title="Toggle Auth & Security Overlay"
            >
              <Shield className="h-3.5 w-3.5" />
              Auth Lens
            </button>

            <button
              type="button"
              onClick={() => {
                const next = !driftOverlay;
                setDriftOverlay(next);
                if (next && driftIssues.length > 0 && !driftPanelOpen) {
                  setDriftPanelOpen(true);
                }
              }}
              className={`inline-flex h-8 items-center gap-1 rounded-md border px-2 text-xs font-medium transition ${
                driftOverlay
                  ? 'border-amber-400/60 bg-amber-500/20 text-amber-200'
                  : 'border-borderSubtle bg-panel text-slate-300 hover:bg-slate-800'
              }`}
              title="Toggle Drift Badges & Panel"
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              Drift
              {driftIssues.length > 0 && (
                <span className="rounded bg-amber-500/30 px-1 text-[10px] font-bold text-amber-100">
                  {driftIssues.length}
                </span>
              )}
            </button>
          </div>
        )}

        {/* Tours menu */}
        <div className="relative" ref={tourRef}>
          <button
            type="button"
            onClick={() => setTourOpen((v) => !v)}
            className="inline-flex h-8 items-center gap-1 rounded-md border border-borderSubtle bg-panel px-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <Compass className="h-3.5 w-3.5 text-emerald-300" />
            <span className="hidden xl:inline">Tours</span>
            <ChevronDown className="h-3 w-3 text-slate-400" />
          </button>
          {tourOpen && (
            <div className="absolute right-0 top-9 z-50 w-72 rounded-xl border border-borderSubtle bg-panel p-1.5 shadow-2xl">
              <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Interactive Guided Tours
              </div>
              {tours.length === 0 ? (
                <div className="px-2 py-3 text-xs text-slate-400">Analyze a workspace to generate tours.</div>
              ) : (
                tours.map((tour) => (
                  <button
                    key={tour.id}
                    type="button"
                    onClick={() => {
                      setTourOpen(false);
                      void startTour(tour);
                    }}
                    className="flex w-full flex-col rounded-lg px-2.5 py-2 text-left transition hover:bg-slate-800"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-100">{tour.title}</span>
                      <span className="rounded bg-slate-700/70 px-1.5 py-0.5 text-[9px] uppercase text-slate-300">
                        {tour.audience === 'end_user' ? 'user' : 'tech'}
                      </span>
                    </div>
                    <span className="mt-0.5 line-clamp-2 text-[11px] text-slate-400">
                      {tour.description}
                    </span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>
      </div>

      {/* Right: Connection Pill, Search, Export, Chat */}
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => setConnectionModalOpen(true)}
          className={`hidden h-8 items-center gap-1.5 rounded-full border px-2.5 text-[11px] font-medium transition md:inline-flex ${
            connected
              ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200 hover:bg-emerald-500/20'
              : 'border-rose-500/50 bg-rose-500/15 text-rose-200 hover:bg-rose-500/25'
          }`}
          title="Configure backend connection & auth token"
        >
          {connected ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
          <span className="max-w-[140px] truncate">{hostLabel}</span>
          {connected && (
            <span className={`rounded px-1 text-[9px] ${health?.agy_gateway_reachable ? 'bg-emerald-500/30 text-emerald-100' : 'bg-amber-500/30 text-amber-100'}`}>
              {health?.agy_gateway_reachable ? 'LLM OK' : 'Offline'}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setCommandPaletteOpen(true)}
          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-borderSubtle bg-panel px-2 text-xs text-slate-300 hover:bg-slate-800"
          title="Global search (Cmd/Ctrl + K)"
        >
          <Search className="h-3.5 w-3.5" />
          <kbd className="hidden rounded border border-slate-700 bg-canvas px-1 text-[10px] text-slate-400 lg:inline">
            ⌘K
          </kbd>
        </button>

        <div className="relative" ref={exportRef}>
          <button
            type="button"
            onClick={() => setExportOpen((v) => !v)}
            className="inline-flex h-8 items-center gap-1 rounded-md border border-borderSubtle bg-panel px-2 text-xs text-slate-200 hover:bg-slate-800"
            title="Export diagram or documentation bundle"
          >
            <Download className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">Export</span>
          </button>
          {exportOpen && (
            <div className="absolute right-0 top-9 z-50 w-52 rounded-xl border border-borderSubtle bg-panel p-1.5 shadow-2xl">
              <button
                type="button"
                onClick={() => void handleImageExport('png')}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
              >
                <ImageIcon className="h-3.5 w-3.5 text-sky-300" />
                Export PNG
              </button>
              <button
                type="button"
                onClick={() => void handleImageExport('svg')}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
              >
                <FileCode className="h-3.5 w-3.5 text-indigo-300" />
                Export SVG
              </button>
              <button
                type="button"
                onClick={() => void handleMermaidCopy()}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
              >
                <Copy className="h-3.5 w-3.5 text-teal-300" />
                Copy Mermaid
              </button>
              <div className="my-1 h-px bg-borderSubtle" />
              <button
                type="button"
                onClick={() => void handleBundleDownload('markdown')}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
              >
                <FileText className="h-3.5 w-3.5 text-amber-300" />
                Markdown Bundle
              </button>
              <button
                type="button"
                onClick={() => void handleBundleDownload('html')}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
              >
                <BookOpen className="h-3.5 w-3.5 text-emerald-300" />
                Static HTML Bundle
              </button>
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={() => setChatOpen(!chatOpen)}
          className={`inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium transition ${
            chatOpen
              ? 'border-sky-400/60 bg-sky-500/20 text-sky-100'
              : 'border-borderSubtle bg-panel text-slate-200 hover:bg-slate-800'
          }`}
        >
          <MessageSquare className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Chat</span>
        </button>
      </div>
    </header>
  );
}
