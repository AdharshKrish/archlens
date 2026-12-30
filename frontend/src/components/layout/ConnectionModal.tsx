import { useEffect, useState } from 'react';
import { CheckCircle2, Loader2, Server, ShieldAlert, X, XCircle } from 'lucide-react';
import { api } from '../../api/client';
import { useWorkspaceStore } from '../../store/useWorkspaceStore';
import type { ConnectionConfig, HealthResponse } from '../../types/graph';

export function ConnectionModal() {
  const {
    connectionModalOpen,
    setConnectionModalOpen,
    connectionConfig,
    connectionError,
    updateConnection,
  } = useWorkspaceStore();

  const [baseUrl, setBaseUrl] = useState(connectionConfig.apiBaseUrl);
  const [token, setToken] = useState(connectionConfig.apiToken);
  const [includeCreds, setIncludeCreds] = useState(connectionConfig.includeCredentials);
  const [rememberToken, setRememberToken] = useState(connectionConfig.rememberToken);

  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    message: string;
    health?: HealthResponse;
    workspaceCount?: number;
  } | null>(null);

  useEffect(() => {
    if (connectionModalOpen) {
      setBaseUrl(connectionConfig.apiBaseUrl);
      setToken(connectionConfig.apiToken);
      setIncludeCreds(connectionConfig.includeCredentials);
      setRememberToken(connectionConfig.rememberToken);
      setTestResult(null);
    }
  }, [connectionModalOpen, connectionConfig]);

  if (!connectionModalOpen) return null;

  const candidateCfg: ConnectionConfig = {
    apiBaseUrl: baseUrl.trim().replace(/\/+$/, ''),
    apiToken: token.trim(),
    includeCredentials: includeCreds,
    rememberToken,
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const health = await api.health(candidateCfg);
      const workspaces = await api.listWorkspaces(candidateCfg);
      setTestResult({
        ok: true,
        message: `Connected! ${workspaces.length} workspace(s) available.`,
        health,
        workspaceCount: workspaces.length,
      });
    } catch (err) {
      let message = err instanceof Error ? err.message : 'Connection test failed.';
      if (
        candidateCfg.includeCredentials &&
        (message.toLowerCase().includes('network error') ||
          message.toLowerCase().includes('failed to fetch'))
      ) {
        message +=
          ' If behind Cloudflare Access, open the backend /api/health URL once in a new tab to sign in and ensure Cloudflare Access CORS has Bypass OPTIONS + SameSite=None enabled.';
      }
      setTestResult({
        ok: false,
        message,
      });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async () => {
    setTesting(true);
    const ok = await updateConnection(candidateCfg);
    setTesting(false);
    if (!ok) {
      setTestResult({
        ok: false,
        message: 'Saved settings, but backend health check did not succeed.',
      });
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-borderSubtle bg-panel shadow-2xl">
        <div className="flex items-center justify-between border-b border-borderSubtle px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="rounded-lg bg-sky-500/15 p-2 text-sky-300">
              <Server className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-100">Backend Connection Settings</h2>
              <p className="text-[11px] text-slate-400">
                Configure your FastAPI server URL and Bearer token
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setConnectionModalOpen(false)}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 px-5 py-4">
          {connectionError && (
            <div className="flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{connectionError}</span>
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              Backend API Base URL
            </label>
            <input
              type="text"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="Leave empty for local Vite /api proxy, or https://archlens-api.kanini.online"
              className="w-full rounded-lg border border-borderSubtle bg-canvas px-3 py-2 font-mono text-xs text-slate-100 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              API Bearer Token (`ARCHLENS_API_TOKEN`)
            </label>
            <input
              type="password"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste token if backend auth is enabled"
              className="w-full rounded-lg border border-borderSubtle bg-canvas px-3 py-2 font-mono text-xs text-slate-100 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>

          <div className="space-y-2">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={rememberToken}
                onChange={(e) => setRememberToken(e.target.checked)}
                className="rounded border-borderSubtle bg-canvas text-sky-500 focus:ring-0"
              />
              Remember token on this browser (`localStorage` instead of `sessionStorage`)
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={includeCreds}
                onChange={(e) => setIncludeCreds(e.target.checked)}
                className="rounded border-borderSubtle bg-canvas text-sky-500 focus:ring-0"
              />
              Cloudflare Access Cookie Mode (`credentials: &apos;include&apos;`)
            </label>
          </div>

          {testResult && (
            <div
              className={`rounded-lg border p-3 text-xs ${
                testResult.ok
                  ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200'
                  : 'border-rose-500/40 bg-rose-500/10 text-rose-200'
              }`}
            >
              <div className="flex items-center gap-2 font-medium">
                {testResult.ok ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                ) : (
                  <XCircle className="h-4 w-4 shrink-0" />
                )}
                <span>{testResult.message}</span>
              </div>
              {testResult.health && (
                <div className="mt-2 grid grid-cols-2 gap-1.5 text-[11px] text-slate-300">
                  <span>agy-gateway: {testResult.health.agy_gateway_reachable ? 'OK' : 'Unreachable'}</span>
                  <span>gh CLI: {testResult.health.gh_cli_available ? 'OK' : 'Missing'}</span>
                  <span>sqlite-vec: {testResult.health.sqlite_vec_available ? 'Active' : 'NumPy fallback'}</span>
                  <span>Auth required: {testResult.health.auth_required ? 'Yes' : 'No'}</span>
                  <span>GitHub App: {testResult.health.github_app_configured ? 'Configured' : 'Manual'}</span>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-borderSubtle px-5 py-3">
          <button
            type="button"
            onClick={() => void handleTest()}
            disabled={testing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-borderSubtle bg-surface px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
          >
            {testing && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Test Connection
          </button>
          <button
            type="button"
            onClick={() => void handleSave()}
            disabled={testing}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-sky-400 disabled:opacity-50"
          >
            Save &amp; Connect
          </button>
        </div>
      </div>
    </div>
  );
}
