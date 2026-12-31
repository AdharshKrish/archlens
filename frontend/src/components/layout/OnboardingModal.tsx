import { useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FolderOpen,
  Github,
  KeyRound,
  Loader2,
  Lock,
  Play,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
  XCircle,
} from 'lucide-react';
import { api } from '../../api/client';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';
import type { AnalyzeProgressEvent, GitHubRepoItem } from '../../types/graph';

type SourceTab = 'local' | 'github_public' | 'github_app';

export function OnboardingModal() {
  const {
    onboardingModalOpen,
    setOnboardingModalOpen,
    activeWorkspaceId,
    workspaces,
    repos,
    health,
    fetchWorkspaces,
    selectWorkspace,
    refreshWorkspaceData,
    showToast,
  } = useWorkspaceStore();

  const serverAppConfigured = Boolean(health?.github_app_configured);

  const [wsName, setWsName] = useState('');
  const [wsDesc, setWsDesc] = useState('');
  const [creatingWs, setCreatingWs] = useState(false);

  const [tab, setTab] = useState<SourceTab>(serverAppConfigured ? 'github_app' : 'local');
  const [sourceUri, setSourceUri] = useState('');
  const [repoName, setRepoName] = useState('');
  const [appId, setAppId] = useState('');
  const [pemFile, setPemFile] = useState<File | null>(null);
  const [useEnvPem, setUseEnvPem] = useState(false);
  const [showCustomApp, setShowCustomApp] = useState(false);

  const [availableGhRepos, setAvailableGhRepos] = useState<GitHubRepoItem[]>([]);
  const [loadingGhRepos, setLoadingGhRepos] = useState(false);
  const [ghFilter, setGhFilter] = useState('');
  const [selectedGhRepos, setSelectedGhRepos] = useState<Set<string>>(new Set());
  const [ghRepoError, setGhRepoError] = useState<string | null>(null);

  const [addingRepo, setAddingRepo] = useState(false);
  const [testingAuth, setTestingAuth] = useState(false);
  const [authStatus, setAuthStatus] = useState<{ ok: boolean; message: string } | null>(null);

  const [analyzing, setAnalyzing] = useState(false);
  const [forceRebuild, setForceRebuild] = useState(false);
  const [progress, setProgress] = useState<AnalyzeProgressEvent | null>(null);
  const [confirmDeleteWs, setConfirmDeleteWs] = useState(false);
  const [deletingWs, setDeletingWs] = useState(false);
  const [confirmRemoveRepoId, setConfirmRemoveRepoId] = useState<string | null>(null);
  const [removingRepoId, setRemovingRepoId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setConfirmDeleteWs(false);
    setConfirmRemoveRepoId(null);
  }, [onboardingModalOpen, activeWorkspaceId]);

  useEffect(() => {
    if (onboardingModalOpen && serverAppConfigured) {
      setTab('github_app');
      setShowCustomApp(false);
      void loadServerGitHubRepos();
    }
  }, [onboardingModalOpen, serverAppConfigured]);

  const loadServerGitHubRepos = async () => {
    setLoadingGhRepos(true);
    setGhRepoError(null);
    try {
      const items = await api.listGitHubRepos();
      setAvailableGhRepos(items);
    } catch (err) {
      setGhRepoError(err instanceof Error ? err.message : 'Failed to list GitHub App repos.');
    } finally {
      setLoadingGhRepos(false);
    }
  };

  const filteredGhRepos = useMemo(() => {
    const q = ghFilter.trim().toLowerCase();
    if (!q) return availableGhRepos;
    return availableGhRepos.filter(
      (r) =>
        r.full_name.toLowerCase().includes(q) ||
        r.description.toLowerCase().includes(q)
    );
  }, [availableGhRepos, ghFilter]);

  const attachedGitHubUris = useMemo(
    () => new Set(repos.filter((r) => r.source_type === 'github').map((r) => r.source_uri.toLowerCase())),
    [repos]
  );

  if (!onboardingModalOpen) return null;

  const activeWs = workspaces.find((w) => w.id === activeWorkspaceId);

  const handleDeleteWorkspace = async () => {
    if (!activeWorkspaceId || !activeWs) return;
    setDeletingWs(true);
    try {
      const deletedName = activeWs.name;
      await api.deleteWorkspace(activeWorkspaceId);
      setConfirmDeleteWs(false);
      await fetchWorkspaces();
      const remaining = useWorkspaceStore.getState().workspaces;
      await selectWorkspace(remaining.length > 0 ? remaining[0].id : null);
      showToast(`Deleted workspace '${deletedName}'.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to delete workspace.');
    } finally {
      setDeletingWs(false);
    }
  };

  const handleRemoveRepo = async (repoId: string, repoLabel: string) => {
    if (!activeWorkspaceId) return;
    setRemovingRepoId(repoId);
    try {
      await api.deleteRepo(activeWorkspaceId, repoId);
      setConfirmRemoveRepoId(null);
      await fetchWorkspaces();
      await refreshWorkspaceData();
      showToast(`Removed '${repoLabel}'. Re-run Analyze to update cross-repo links and tours.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to remove repository.');
    } finally {
      setRemovingRepoId(null);
    }
  };

  const toggleGhRepo = (fullName: string) => {
    const next = new Set(selectedGhRepos);
    if (next.has(fullName)) {
      next.delete(fullName);
    } else {
      next.add(fullName);
    }
    setSelectedGhRepos(next);
  };

  const handleCreateWorkspace = async () => {
    if (!wsName.trim()) return;
    setCreatingWs(true);
    try {
      const ws = await api.createWorkspace(wsName.trim(), wsDesc.trim());
      setWsName('');
      setWsDesc('');
      await fetchWorkspaces();
      await selectWorkspace(ws.id);
      showToast(`Created workspace '${ws.name}'.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to create workspace.');
    } finally {
      setCreatingWs(false);
    }
  };

  const handleAddSelectedServerRepos = async () => {
    if (!activeWorkspaceId) {
      showToast('Create or select a workspace first.');
      return;
    }
    if (selectedGhRepos.size === 0) {
      showToast('Select at least one repository.');
      return;
    }
    setAddingRepo(true);
    try {
      const targets = Array.from(selectedGhRepos);
      for (const fullName of targets) {
        await api.addRepoJson(activeWorkspaceId, {
          source_type: 'github',
          source_uri: fullName,
          auth_mode: 'github_app',
          use_env_pem: true,
        });
      }
      setSelectedGhRepos(new Set());
      await fetchWorkspaces();
      await refreshWorkspaceData();
      showToast(`Added ${targets.length} repository(ies) via server GitHub App.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to add selected repositories.');
    } finally {
      setAddingRepo(false);
    }
  };

  const handleTestAuth = async () => {
    if (!activeWorkspaceId || !sourceUri.trim()) {
      setAuthStatus({ ok: false, message: 'Select a workspace and enter owner/repo first.' });
      return;
    }
    setTestingAuth(true);
    setAuthStatus(null);
    try {
      const fd = new FormData();
      fd.append('source_uri', sourceUri.trim());
      if (appId.trim()) fd.append('github_app_id', appId.trim());
      if (pemFile) fd.append('pem_file', pemFile);
      const res = await api.testRepoAuth(activeWorkspaceId, fd);
      setAuthStatus({ ok: res.ok, message: res.message });
    } catch (err) {
      setAuthStatus({
        ok: false,
        message: err instanceof Error ? err.message : 'Auth test failed.',
      });
    } finally {
      setTestingAuth(false);
    }
  };

  const handleAddRepo = async () => {
    if (!activeWorkspaceId) {
      showToast('Create or select a workspace first.');
      return;
    }
    if (!sourceUri.trim()) {
      showToast('Enter a folder path or GitHub repository.');
      return;
    }
    setAddingRepo(true);
    setAuthStatus(null);
    try {
      if (tab === 'github_app') {
        const fd = new FormData();
        fd.append('source_type', 'github');
        fd.append('source_uri', sourceUri.trim());
        if (repoName.trim()) fd.append('name', repoName.trim());
        fd.append('auth_mode', 'github_app');
        if (appId.trim()) fd.append('github_app_id', appId.trim());
        if (useEnvPem || serverAppConfigured) fd.append('use_env_pem', 'true');
        if (pemFile) fd.append('pem_file', pemFile);
        await api.addRepoMultipart(activeWorkspaceId, fd);
      } else {
        await api.addRepoJson(activeWorkspaceId, {
          source_type: tab === 'local' ? 'local' : 'github',
          source_uri: sourceUri.trim(),
          name: repoName.trim() || undefined,
          auth_mode: 'none',
        });
      }
      setSourceUri('');
      setRepoName('');
      setPemFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await fetchWorkspaces();
      await refreshWorkspaceData();
      showToast('Repository added to workspace.');
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to add repository.');
    } finally {
      setAddingRepo(false);
    }
  };

  const handleAnalyze = async () => {
    if (!activeWorkspaceId) return;
    setAnalyzing(true);
    setProgress({
      stage: 'starting',
      progress_pct: 5,
      message: 'Triggering analysis job...',
      done: false,
      error: null,
    });
    try {
      await api.triggerAnalyze(activeWorkspaceId, forceRebuild);
      await api.streamAnalyze(activeWorkspaceId, (ev) => {
        setProgress(ev);
      });
      await fetchWorkspaces();
      await refreshWorkspaceData();
      showToast('Workspace analysis completed.');
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Analysis failed.';
      setProgress({ stage: 'error', progress_pct: 100, message: msg, done: true, error: msg });
      showToast(msg);
    } finally {
      setAnalyzing(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-borderSubtle bg-panel shadow-2xl">
        <div className="flex items-center justify-between border-b border-borderSubtle px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">Workspace &amp; Repository Setup</h2>
            <p className="text-[11px] text-slate-400">
              Create a workspace, attach local folders or GitHub repos, and run hybrid analysis
            </p>
          </div>
          <button
            type="button"
            onClick={() => setOnboardingModalOpen(false)}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
          {/* Step 1: Create / manage workspace */}
          <section className="rounded-xl border border-borderSubtle bg-surface/60 p-3.5">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-semibold text-slate-200">
                1. Workspace
                {activeWs && (
                  <span className="ml-2 font-normal text-sky-300">(Active: {activeWs.name})</span>
                )}
              </div>
              {activeWs && (
                <div className="flex items-center gap-1.5">
                  {confirmDeleteWs ? (
                    <>
                      <span className="text-[10px] text-rose-200">Delete workspace?</span>
                      <button
                        type="button"
                        onClick={() => void handleDeleteWorkspace()}
                        disabled={deletingWs}
                        className="inline-flex items-center gap-1 rounded-md border border-rose-500/60 bg-rose-500/25 px-2 py-0.5 text-[10px] font-semibold text-rose-100 hover:bg-rose-500/35 disabled:opacity-50"
                      >
                        {deletingWs && <Loader2 className="h-2.5 w-2.5 animate-spin" />}
                        Confirm
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteWs(false)}
                        className="rounded-md border border-borderSubtle bg-canvas px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-800"
                      >
                        Cancel
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteWs(true)}
                      className="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-[10px] font-medium text-rose-200 hover:border-rose-400/60 hover:bg-rose-500/20"
                      title="Delete active workspace and its managed clones"
                    >
                      <Trash2 className="h-2.5 w-2.5" />
                      Delete Workspace
                    </button>
                  )}
                </div>
              )}
            </div>
            {workspaces.length > 1 && (
              <div className="mb-2">
                <select
                  value={activeWorkspaceId ?? ''}
                  onChange={(e) => void selectWorkspace(e.target.value || null)}
                  className="w-full rounded-lg border border-borderSubtle bg-canvas px-2.5 py-1.5 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
                >
                  {workspaces.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name} ({w.repo_count} repo{w.repo_count === 1 ? '' : 's'})
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <input
                type="text"
                value={wsName}
                onChange={(e) => setWsName(e.target.value)}
                placeholder="Workspace name"
                className="rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
              />
              <input
                type="text"
                value={wsDesc}
                onChange={(e) => setWsDesc(e.target.value)}
                placeholder="Optional description"
                className="rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
              />
              <button
                type="button"
                onClick={() => void handleCreateWorkspace()}
                disabled={creatingWs || !wsName.trim()}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-400 disabled:opacity-50"
              >
                {creatingWs ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Plus className="h-3.5 w-3.5" />
                )}
                Create
              </button>
            </div>
          </section>

          {/* Step 2: Add repo */}
          <section className="rounded-xl border border-borderSubtle bg-surface/60 p-3.5">
            <div className="mb-2.5 text-xs font-semibold text-slate-200">2. Add Repository</div>
            <div className="mb-3 flex flex-wrap gap-1.5">
              {(
                [
                  { id: 'github_app', label: serverAppConfigured ? 'Private GitHub (Server App)' : 'Private GitHub App', Icon: KeyRound },
                  { id: 'github_public', label: 'Public GitHub', Icon: Github },
                  { id: 'local', label: 'Local Folder', Icon: FolderOpen },
                ] as const
              ).map(({ id, label, Icon }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setTab(id);
                    setAuthStatus(null);
                    if (id === 'github_app' && serverAppConfigured && availableGhRepos.length === 0) {
                      void loadServerGitHubRepos();
                    }
                  }}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                    tab === id
                      ? 'border-sky-400/60 bg-sky-500/20 text-sky-200'
                      : 'border-borderSubtle bg-canvas text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </button>
              ))}
            </div>

            {tab === 'github_app' && serverAppConfigured && (
              <div className="mb-3 space-y-2.5 rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-200">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Use Server GitHub App (Configured)
                  </span>
                  <button
                    type="button"
                    onClick={() => void loadServerGitHubRepos()}
                    disabled={loadingGhRepos}
                    className="inline-flex items-center gap-1 rounded border border-borderSubtle bg-canvas px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-800"
                  >
                    <RefreshCw className={`h-2.5 w-2.5 ${loadingGhRepos ? 'animate-spin' : ''}`} />
                    Refresh
                  </button>
                </div>

                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
                  <input
                    type="text"
                    value={ghFilter}
                    onChange={(e) => setGhFilter(e.target.value)}
                    placeholder="Filter accessible repositories..."
                    className="w-full rounded-lg border border-borderSubtle bg-canvas py-1.5 pl-8 pr-3 text-xs text-slate-100 placeholder:text-slate-500 focus:border-emerald-500 focus:outline-none"
                  />
                </div>

                {ghRepoError && <div className="text-[11px] text-rose-300">{ghRepoError}</div>}

                <div className="max-h-44 space-y-1 overflow-y-auto rounded-lg border border-borderSubtle bg-canvas p-1.5">
                  {loadingGhRepos && availableGhRepos.length === 0 ? (
                    <div className="flex items-center gap-2 px-2 py-3 text-xs text-slate-400">
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-emerald-300" />
                      Loading repositories from GitHub App...
                    </div>
                  ) : filteredGhRepos.length === 0 ? (
                    <div className="px-2 py-3 text-center text-xs text-slate-400">
                      No matching repositories found.
                    </div>
                  ) : (
                    filteredGhRepos.map((repo) => {
                      const alreadyAdded = attachedGitHubUris.has(repo.full_name.toLowerCase());
                      const checked = selectedGhRepos.has(repo.full_name);
                      return (
                        <label
                          key={repo.full_name}
                          className={`flex items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-xs transition ${
                            alreadyAdded
                              ? 'cursor-default bg-slate-800/40 text-slate-400'
                              : checked
                                ? 'cursor-pointer bg-emerald-500/15 text-emerald-100'
                                : 'cursor-pointer hover:bg-slate-800/70 text-slate-200'
                          }`}
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            <input
                              type="checkbox"
                              checked={checked}
                              disabled={alreadyAdded}
                              onChange={() => toggleGhRepo(repo.full_name)}
                              className="rounded border-borderSubtle bg-surface text-emerald-500 focus:ring-0 disabled:opacity-40"
                            />
                            <div className="min-w-0">
                              <div className="truncate font-mono text-[11px] font-medium">
                                {repo.full_name}
                              </div>
                              {repo.description && (
                                <div className="truncate text-[10px] text-slate-400">
                                  {repo.description}
                                </div>
                              )}
                            </div>
                          </div>
                          <div className="flex shrink-0 items-center gap-1">
                            {alreadyAdded && (
                              <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[9px] font-medium text-emerald-300">
                                Added
                              </span>
                            )}
                            {repo.private && (
                              <span className="inline-flex items-center gap-0.5 rounded bg-slate-800 px-1.5 py-0.5 text-[9px] text-slate-300">
                                <Lock className="h-2.5 w-2.5" />
                                private
                              </span>
                            )}
                          </div>
                        </label>
                      );
                    })
                  )}
                </div>

                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setShowCustomApp((v) => !v)}
                    className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200"
                  >
                    {showCustomApp ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                    Use custom GitHub App
                  </button>

                  <button
                    type="button"
                    onClick={() => void handleAddSelectedServerRepos()}
                    disabled={addingRepo || !activeWorkspaceId || selectedGhRepos.size === 0}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                  >
                    {addingRepo ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
                    Add Selected ({selectedGhRepos.size})
                  </button>
                </div>
              </div>
            )}

            {(tab !== 'github_app' || !serverAppConfigured || showCustomApp) && (
              <div className="space-y-2.5">
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <input
                    type="text"
                    value={sourceUri}
                    onChange={(e) => setSourceUri(e.target.value)}
                    placeholder={
                      tab === 'local'
                        ? '/abs/path/to/repo'
                        : 'owner/repo or https://github.com/owner/repo'
                    }
                    className="sm:col-span-2 rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 font-mono text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                  />
                  <input
                    type="text"
                    value={repoName}
                    onChange={(e) => setRepoName(e.target.value)}
                    placeholder="Display name (opt)"
                    className="rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                  />
                </div>

                {tab === 'github_app' && (
                  <div className="space-y-2 rounded-lg border border-indigo-500/30 bg-indigo-500/5 p-3">
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <input
                        type="text"
                        value={appId}
                        onChange={(e) => setAppId(e.target.value)}
                        placeholder="GitHub App ID (numeric)"
                        className="rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 font-mono text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                      />
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept=".pem"
                        onChange={(e) => setPemFile(e.target.files?.[0] ?? null)}
                        className="rounded-lg border border-borderSubtle bg-canvas px-2 py-1 text-[11px] text-slate-300 file:mr-2 file:rounded file:border-0 file:bg-slate-700 file:px-2 file:py-0.5 file:text-[11px] file:text-slate-100"
                      />
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="flex items-center gap-1.5 text-[11px] text-slate-300">
                        <input
                          type="checkbox"
                          checked={useEnvPem}
                          onChange={(e) => setUseEnvPem(e.target.checked)}
                          className="rounded border-borderSubtle bg-canvas"
                        />
                        Use server default `.env` key (`GITHUB_APP_PRIVATE_KEY_PATH`)
                      </label>
                      <button
                        type="button"
                        onClick={() => void handleTestAuth()}
                        disabled={testingAuth}
                        className="inline-flex items-center gap-1 rounded-md border border-indigo-400/50 bg-indigo-500/15 px-2.5 py-1 text-[11px] font-medium text-indigo-200 hover:bg-indigo-500/25"
                      >
                        {testingAuth && <Loader2 className="h-3 w-3 animate-spin" />}
                        Test Auth
                      </button>
                    </div>
                    {authStatus && (
                      <div
                        className={`flex items-center gap-1.5 text-[11px] ${
                          authStatus.ok ? 'text-emerald-300' : 'text-rose-300'
                        }`}
                      >
                        {authStatus.ok ? (
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        ) : (
                          <XCircle className="h-3.5 w-3.5" />
                        )}
                        {authStatus.message}
                      </div>
                    )}
                  </div>
                )}

                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => void handleAddRepo()}
                    disabled={addingRepo || !activeWorkspaceId}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/25 disabled:opacity-50"
                  >
                    {addingRepo ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Plus className="h-3.5 w-3.5" />
                    )}
                    Add Repository
                  </button>
                </div>
              </div>
            )}

            {repos.length > 0 && (
              <div className="mt-3 space-y-1.5 border-t border-borderSubtle pt-2.5">
                <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Attached Repositories ({repos.length})
                </div>
                {repos.map((r) => {
                  const confirming = confirmRemoveRepoId === r.id;
                  const removing = removingRepoId === r.id;
                  return (
                    <div
                      key={r.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs"
                    >
                      <div className="min-w-0 flex-1">
                        <span className="font-semibold text-slate-200">{r.name}</span>
                        <span className="ml-2 truncate font-mono text-[10px] text-slate-400">
                          {r.source_uri}
                        </span>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                          {r.auth_mode === 'github_app' ? 'GitHub App' : r.source_type}
                        </span>
                        {confirming ? (
                          <>
                            <button
                              type="button"
                              onClick={() => void handleRemoveRepo(r.id, r.name)}
                              disabled={removing}
                              className="inline-flex items-center gap-1 rounded border border-rose-500/60 bg-rose-500/25 px-1.5 py-0.5 text-[10px] font-semibold text-rose-100 hover:bg-rose-500/35 disabled:opacity-50"
                            >
                              {removing && <Loader2 className="h-2.5 w-2.5 animate-spin" />}
                              Remove
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmRemoveRepoId(null)}
                              className="rounded border border-borderSubtle bg-surface px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-slate-800"
                            >
                              Cancel
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmRemoveRepoId(r.id)}
                            className="inline-flex items-center justify-center rounded border border-borderSubtle bg-surface p-1 text-slate-400 transition hover:border-rose-500/50 hover:bg-rose-500/15 hover:text-rose-200"
                            title={`Remove ${r.name} from workspace`}
                            aria-label={`Remove ${r.name}`}
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Step 3: Trigger analysis + live SSE progress */}
          <section className="rounded-xl border border-borderSubtle bg-surface/60 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs font-semibold text-slate-200">3. Run Hybrid Analysis</div>
                <div className="text-[11px] text-slate-400">
                  Docs + AST/SQL + Multi-repo Stitch + Drift + LLM Synthesis
                </div>
              </div>
              <div className="flex items-center gap-3">
                <label className="flex items-center gap-1.5 text-[11px] text-slate-300">
                  <input
                    type="checkbox"
                    checked={forceRebuild}
                    onChange={(e) => setForceRebuild(e.target.checked)}
                    className="rounded border-borderSubtle bg-canvas"
                  />
                  Force rebuild
                </label>
                <button
                  type="button"
                  onClick={() => void handleAnalyze()}
                  disabled={analyzing || !activeWorkspaceId || repos.length === 0}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                >
                  {analyzing ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Play className="h-3.5 w-3.5" />
                  )}
                  Analyze Workspace
                </button>
              </div>
            </div>

            {progress && (
              <div className="mt-3 space-y-1.5">
                <div className="flex items-center justify-between text-[11px]">
                  <span className={progress.error ? 'text-rose-300' : 'text-sky-200'}>
                    {progress.stage}: {progress.message}
                  </span>
                  <span className="font-mono text-slate-300">{progress.progress_pct}%</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-canvas">
                  <div
                    className={`h-full transition-all duration-300 ${
                      progress.error
                        ? 'bg-rose-500'
                        : progress.done
                          ? 'bg-emerald-400'
                          : 'bg-sky-400'
                    }`}
                    style={{ width: `${Math.min(100, Math.max(4, progress.progress_pct))}%` }}
                  />
                </div>
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
