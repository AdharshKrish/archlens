import type {
  AnalyzeProgressEvent,
  AnalyzeTriggerResponse,
  ChatMessageRecord,
  ConnectionConfig,
  DetailLevel,
  DriftIssue,
  FilePeekResponse,
  GitHubRepoItem,
  GraphResponse,
  GuidedTour,
  HealthResponse,
  ImpactResult,
  RepoAuthTestResponse,
  RepositoryResponse,
  SSEEvent,
  SearchHit,
  SubView,
  TraceResult,
  UserFeature,
  ViewMode,
  WorkspaceResponse,
} from '../types/graph';

const KEY_BASE_URL = 'archlens_api_base_url';
const KEY_CF_CREDS = 'archlens_cf_credentials';
const KEY_TOKEN = 'archlens_api_token';
const KEY_REMEMBER = 'archlens_remember_token';

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

let cachedRuntimeBaseUrl: string | null = null;
let cachedRuntimeIncludeCreds: boolean = false;
let onUnauthorizedCallback: ((message: string) => void) | null = null;

export function registerUnauthorizedHandler(cb: (message: string) => void): void {
  onUnauthorizedCallback = cb;
}

function isLocalHostname(): boolean {
  const host = window.location.hostname;
  return host === 'localhost' || host === '127.0.0.1';
}

export async function loadRuntimeConfig(): Promise<ConnectionConfig> {
  if (cachedRuntimeBaseUrl === null) {
    if (isLocalHostname()) {
      cachedRuntimeBaseUrl = '';
      cachedRuntimeIncludeCreds = false;
    } else {
      try {
        const resp = await fetch(`${import.meta.env.BASE_URL}config.json`, {
          cache: 'no-store',
        });
        if (resp.ok) {
          const parsed = (await resp.json()) as {
            apiBaseUrl?: string;
            includeCredentials?: boolean;
          };
          cachedRuntimeBaseUrl = (parsed.apiBaseUrl || '').replace(/\/+$/, '');
          cachedRuntimeIncludeCreds = Boolean(parsed.includeCredentials);
        } else {
          cachedRuntimeBaseUrl = '';
          cachedRuntimeIncludeCreds = false;
        }
      } catch {
        cachedRuntimeBaseUrl = '';
        cachedRuntimeIncludeCreds = false;
      }
    }
  }

  const savedBase = localStorage.getItem(KEY_BASE_URL);
  const savedCfRaw = localStorage.getItem(KEY_CF_CREDS);
  const savedCf = savedCfRaw !== null ? savedCfRaw === 'true' : cachedRuntimeIncludeCreds;
  const rememberToken = localStorage.getItem(KEY_REMEMBER) === 'true';
  const savedToken = rememberToken
    ? localStorage.getItem(KEY_TOKEN) || ''
    : sessionStorage.getItem(KEY_TOKEN) || localStorage.getItem(KEY_TOKEN) || '';

  return {
    apiBaseUrl: savedBase !== null ? savedBase.replace(/\/+$/, '') : cachedRuntimeBaseUrl,
    apiToken: savedToken,
    includeCredentials: savedCf,
    rememberToken,
  };
}

export function saveConnectionConfig(cfg: ConnectionConfig): void {
  const cleanUrl = cfg.apiBaseUrl.trim().replace(/\/+$/, '');
  localStorage.setItem(KEY_BASE_URL, cleanUrl);
  localStorage.setItem(KEY_CF_CREDS, String(cfg.includeCredentials));
  localStorage.setItem(KEY_REMEMBER, String(cfg.rememberToken));

  if (cfg.rememberToken) {
    localStorage.setItem(KEY_TOKEN, cfg.apiToken.trim());
    sessionStorage.removeItem(KEY_TOKEN);
  } else {
    sessionStorage.setItem(KEY_TOKEN, cfg.apiToken.trim());
    localStorage.removeItem(KEY_TOKEN);
  }
}

export function getActiveConnectionConfig(): ConnectionConfig {
  const savedBase = localStorage.getItem(KEY_BASE_URL);
  const savedCfRaw = localStorage.getItem(KEY_CF_CREDS);
  const rememberToken = localStorage.getItem(KEY_REMEMBER) === 'true';
  const apiToken = rememberToken
    ? localStorage.getItem(KEY_TOKEN) || ''
    : sessionStorage.getItem(KEY_TOKEN) || localStorage.getItem(KEY_TOKEN) || '';
  return {
    apiBaseUrl: (savedBase !== null ? savedBase : cachedRuntimeBaseUrl || '').replace(/\/+$/, ''),
    apiToken,
    includeCredentials:
      savedCfRaw !== null ? savedCfRaw === 'true' : cachedRuntimeIncludeCreds,
    rememberToken,
  };
}

export function encodeNodeIdPath(nodeId: string): string {
  return nodeId
    .split('/')
    .map((segment) => encodeURIComponent(segment))
    .join('/');
}

function buildUrl(path: string, overrideBaseUrl?: string): string {
  const base = (overrideBaseUrl ?? getActiveConnectionConfig().apiBaseUrl).replace(/\/+$/, '');
  const normPath = path.startsWith('/') ? path : `/${path}`;
  return `${base}${normPath}`;
}

function buildHeaders(
  cfg: ConnectionConfig,
  extra?: HeadersInit,
  isJson = false
): Record<string, string> {
  const headers: Record<string, string> = {};
  if (extra) {
    const incoming = new Headers(extra);
    incoming.forEach((value, key) => {
      headers[key] = value;
    });
  }
  if (isJson && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  if (cfg.apiToken.trim()) {
    headers.Authorization = `Bearer ${cfg.apiToken.trim()}`;
  }
  return headers;
}

async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  overrideCfg?: ConnectionConfig
): Promise<T> {
  const cfg = overrideCfg ?? getActiveConnectionConfig();
  const isFormData = init.body instanceof FormData;
  const hasJsonBody = typeof init.body === 'string';

  let resp: Response;
  try {
    resp = await fetch(buildUrl(path, cfg.apiBaseUrl), {
      ...init,
      headers: buildHeaders(cfg, init.headers, hasJsonBody && !isFormData),
      credentials: cfg.includeCredentials ? 'include' : 'same-origin',
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : 'Unable to reach backend server.';
    throw new ApiError(`Network error contacting backend: ${msg}`, 0);
  }

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = (await resp.json()) as { detail?: string };
      if (errBody.detail) detail = errBody.detail;
    } catch {
      const text = await resp.text().catch(() => '');
      if (text) detail = text.slice(0, 200);
    }
    if (resp.status === 401 && !overrideCfg && onUnauthorizedCallback) {
      onUnauthorizedCallback(detail);
    }
    throw new ApiError(detail, resp.status);
  }

  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

export async function streamSSE(
  path: string,
  options: { method?: string; body?: unknown; signal?: AbortSignal },
  onEvent: (ev: SSEEvent) => void
): Promise<void> {
  const cfg = getActiveConnectionConfig();
  const resp = await fetch(buildUrl(path, cfg.apiBaseUrl), {
    method: options.method || 'GET',
    headers: buildHeaders(
      cfg,
      { Accept: 'text/event-stream' },
      options.body !== undefined
    ),
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    credentials: cfg.includeCredentials ? 'include' : 'same-origin',
    signal: options.signal,
  });

  if (!resp.ok || !resp.body) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      detail = resp.statusText || detail;
    }
    if (resp.status === 401 && onUnauthorizedCallback) {
      onUnauthorizedCallback(detail);
    }
    throw new ApiError(detail, resp.status);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let currentEvent = 'message';
  let dataLines: string[] = [];

  const flush = () => {
    if (dataLines.length > 0) {
      onEvent({ event: currentEvent, data: dataLines.join('\n') });
    }
    currentEvent = 'message';
    dataLines = [];
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop() ?? '';

    for (const rawLine of lines) {
      const line = rawLine.replace(/\r$/, '');
      if (!line) {
        flush();
        continue;
      }
      if (line.startsWith(':')) continue;
      if (line.startsWith('event:')) {
        currentEvent = line.slice(6).trim() || 'message';
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
  }
  flush();
}

export const api = {
  health: (overrideCfg?: ConnectionConfig) =>
    apiFetch<HealthResponse>('/api/health', {}, overrideCfg),

  listWorkspaces: (overrideCfg?: ConnectionConfig) =>
    apiFetch<WorkspaceResponse[]>('/api/workspaces', {}, overrideCfg),

  createWorkspace: (name: string, description = '') =>
    apiFetch<WorkspaceResponse>('/api/workspaces', {
      method: 'POST',
      body: JSON.stringify({ name, description }),
    }),

  deleteWorkspace: (workspaceId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/workspaces/${workspaceId}`, {
      method: 'DELETE',
    }),

  listRepos: (workspaceId: string) =>
    apiFetch<RepositoryResponse[]>(`/api/workspaces/${workspaceId}/repos`),

  deleteRepo: (workspaceId: string, repoId: string) =>
    apiFetch<{ deleted: boolean; repo_id: string }>(
      `/api/workspaces/${workspaceId}/repos/${repoId}`,
      { method: 'DELETE' }
    ),

  listGitHubRepos: () => apiFetch<GitHubRepoItem[]>('/api/github/repos'),

  addRepoJson: (
    workspaceId: string,
    payload: {
      source_type: 'local' | 'github';
      source_uri: string;
      name?: string;
      auth_mode?: 'none' | 'github_app';
      github_app_id?: string;
      use_env_pem?: boolean;
    }
  ) =>
    apiFetch<RepositoryResponse>(`/api/workspaces/${workspaceId}/repos`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  addRepoMultipart: (workspaceId: string, formData: FormData) =>
    apiFetch<RepositoryResponse>(`/api/workspaces/${workspaceId}/repos`, {
      method: 'POST',
      body: formData,
    }),

  testRepoAuth: (workspaceId: string, formData: FormData) =>
    apiFetch<RepoAuthTestResponse>(`/api/workspaces/${workspaceId}/repos/test-auth`, {
      method: 'POST',
      body: formData,
    }),

  triggerAnalyze: (workspaceId: string, forceRebuild = false) =>
    apiFetch<AnalyzeTriggerResponse>(`/api/workspaces/${workspaceId}/analyze`, {
      method: 'POST',
      body: JSON.stringify({ force_rebuild: forceRebuild }),
    }),

  streamAnalyze: (
    workspaceId: string,
    onProgress: (ev: AnalyzeProgressEvent) => void,
    signal?: AbortSignal
  ) =>
    streamSSE(`/api/workspaces/${workspaceId}/analyze/stream`, { signal }, (raw) => {
      try {
        onProgress(JSON.parse(raw.data) as AnalyzeProgressEvent);
      } catch {
        // Ignore malformed heartbeat frames
      }
    }),

  getGraph: (
    workspaceId: string,
    view: ViewMode,
    subView: SubView,
    options?: {
      detail?: DetailLevel;
      expandedGroups?: string[];
      drillGroupId?: string | null;
    }
  ) => {
    const apiSubView = subView === 'guide' ? 'features' : subView;
    const params = new URLSearchParams({
      view,
      sub_view: apiSubView,
    });
    const supportsDetail =
      view === 'technical' &&
      (apiSubView === 'system' || apiSubView === 'data_flow' || apiSubView === 'api_map');
    if (options?.detail) {
      params.set('detail', options.detail);
    } else if (supportsDetail) {
      params.set('detail', 'overview');
    }
    if (options?.expandedGroups && options.expandedGroups.length > 0) {
      params.set('expanded_groups', options.expandedGroups.join(','));
    }
    if (options?.drillGroupId) {
      params.set('drill_group_id', options.drillGroupId);
    }
    return apiFetch<GraphResponse>(
      `/api/workspaces/${workspaceId}/graph?${params.toString()}`
    );
  },

  getImpact: (workspaceId: string, nodeId: string) =>
    apiFetch<ImpactResult>(
      `/api/workspaces/${workspaceId}/impact/${encodeNodeIdPath(nodeId)}`
    ),

  getTrace: (workspaceId: string, nodeId: string) =>
    apiFetch<TraceResult>(
      `/api/workspaces/${workspaceId}/trace/${encodeNodeIdPath(nodeId)}`
    ),

  getDrift: (workspaceId: string) =>
    apiFetch<DriftIssue[]>(`/api/workspaces/${workspaceId}/drift`),

  getFeatures: (workspaceId: string) =>
    apiFetch<UserFeature[]>(`/api/workspaces/${workspaceId}/features`),

  getTours: (workspaceId: string) =>
    apiFetch<GuidedTour[]>(`/api/workspaces/${workspaceId}/tours`),

  search: (workspaceId: string, query: string) =>
    apiFetch<SearchHit[]>(
      `/api/workspaces/${workspaceId}/search?q=${encodeURIComponent(query)}`
    ),

  peekFile: (
    workspaceId: string,
    repoId: string,
    path: string,
    startLine: number,
    endLine: number
  ) => {
    const params = new URLSearchParams({
      repo_id: repoId,
      path,
      start_line: String(startLine),
      end_line: String(endLine),
    });
    return apiFetch<FilePeekResponse>(
      `/api/workspaces/${workspaceId}/files/peek?${params.toString()}`
    );
  },

  getChatHistory: (workspaceId: string) =>
    apiFetch<ChatMessageRecord[]>(`/api/workspaces/${workspaceId}/chat/history`),

  streamChat: (
    workspaceId: string,
    payload: {
      message: string;
      audience: 'architect' | 'end_user';
      focused_node_id: string | null;
    },
    onEvent: (ev: SSEEvent) => void,
    signal?: AbortSignal
  ) =>
    streamSSE(
      `/api/workspaces/${workspaceId}/chat`,
      { method: 'POST', body: payload, signal },
      onEvent
    ),

  downloadExportBundle: async (
    workspaceId: string,
    format: 'markdown' | 'html',
    filenameBase: string
  ): Promise<void> => {
    const cfg = getActiveConnectionConfig();
    const resp = await fetch(
      buildUrl(`/api/workspaces/${workspaceId}/export/bundle?format=${format}`, cfg.apiBaseUrl),
      {
        headers: buildHeaders(cfg),
        credentials: cfg.includeCredentials ? 'include' : 'same-origin',
      }
    );
    if (!resp.ok) {
      throw new ApiError(`Export failed (HTTP ${resp.status})`, resp.status);
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${filenameBase}-archlens.${format === 'html' ? 'html' : 'md'}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
