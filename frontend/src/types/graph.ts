export type NodeType =
  | 'repo'
  | 'service'
  | 'layer'
  | 'group'
  | 'module'
  | 'api_endpoint'
  | 'event_topic'
  | 'db_table'
  | 'external_service'
  | 'user_feature'
  | 'journey_step';

export type EdgeType =
  | 'contains'
  | 'http_call'
  | 'event_publish'
  | 'event_consume'
  | 'db_read'
  | 'db_write'
  | 'foreign_key'
  | 'imports'
  | 'implements_feature'
  | 'journey_next'
  | 'cross_repo_call'
  | 'bundled';

export type DetailLevel = 'overview' | 'grouped' | 'full';

export interface GraphStats {
  total_leaf_nodes: number;
  total_raw_edges: number;
  visible_groups: number;
  visible_layers: number;
  visible_edges: number;
}

export type AuthBadge =
  | 'public'
  | 'jwt'
  | 'oauth'
  | 'api_key'
  | 'role_admin'
  | 'service_internal'
  | 'unknown';

export type DriftType =
  | 'undocumented_endpoint'
  | 'stale_doc_endpoint'
  | 'schema_drift'
  | 'auth_mismatch';

export type DriftSeverity = 'high' | 'medium' | 'low';

export type ViewMode = 'technical' | 'end_user';

export type TechnicalSubView = 'system' | 'data_flow' | 'api_map' | 'erd';
export type EndUserSubView = 'features' | 'journeys' | 'guide';
export type SubView = TechnicalSubView | EndUserSubView;

export interface HealthResponse {
  status: string;
  gh_cli_available: boolean;
  sqlite_vec_available: boolean;
  auth_required: boolean;
  agy_gateway_reachable: boolean;
  llm_configured: boolean;
  github_app_configured?: boolean;
}

export interface GitHubRepoItem {
  full_name: string;
  private: boolean;
  default_branch: string;
  description: string;
  html_url: string;
}

export interface WorkspaceResponse {
  id: string;
  name: string;
  description: string;
  status: string;
  repo_count: number;
  last_analyzed_at: string | null;
  created_at: string;
}

export interface RepositoryResponse {
  id: string;
  workspace_id: string;
  name: string;
  source_type: 'local' | 'github';
  source_uri: string;
  local_clone_path: string;
  auth_mode: 'none' | 'github_app';
  github_app_id: string | null;
  has_pem: boolean;
  last_commit_sha: string | null;
  created_at: string;
}

export interface RepoAuthTestResponse {
  ok: boolean;
  owner: string;
  repo: string;
  message: string;
  installation_id: number | null;
}

export interface AnalyzeTriggerResponse {
  job_id: string;
  workspace_id: string;
  status: string;
}

export interface AnalyzeProgressEvent {
  stage: string;
  progress_pct: number;
  message: string;
  done: boolean;
  error: string | null;
}

export interface TableColumnMeta {
  name: string;
  type: string;
  is_pk: boolean;
  is_nullable: boolean;
  fk_target: string | null;
}

export interface GraphNodeData {
  id: string;
  workspace_id: string;
  repo_id: string | null;
  parent_id: string | null;
  node_type: NodeType;
  label: string;
  layer: string | null;
  summary: string;
  auth_badge: AuthBadge;
  file_path: string | null;
  start_line: number | null;
  end_line: number | null;
  metadata: Record<string, unknown>;
}

export interface GraphEdgeData {
  id: string;
  workspace_id: string;
  source_id: string;
  target_id: string;
  edge_type: EdgeType;
  label: string;
  metadata: Record<string, unknown>;
}

export interface GraphResponse {
  view: string;
  sub_view: string;
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
  detail?: DetailLevel;
  drill_group_id?: string | null;
  leaf_to_group?: Record<string, string>;
  group_to_layer?: Record<string, string>;
  stats?: GraphStats | null;
}

export interface DriftIssue {
  id: string;
  workspace_id: string;
  drift_type: DriftType;
  severity: DriftSeverity;
  title: string;
  description: string;
  node_id: string | null;
  doc_ref: string | null;
  code_ref: string | null;
}

export interface UserFeature {
  id: string;
  workspace_id: string;
  node_id: string;
  domain: string;
  persona: string;
  title: string;
  summary: string;
  how_to_markdown: string;
  linked_tech_node_ids: string[];
}

export interface TourStep {
  node_id: string;
  title: string;
  narration: string;
  view: ViewMode;
  sub_view: string;
}

export interface GuidedTour {
  id: string;
  workspace_id: string;
  title: string;
  audience: ViewMode;
  description: string;
  steps: TourStep[];
}

export interface ImpactResult {
  origin_node_id: string;
  upstream_ids: string[];
  downstream_ids: string[];
  affected_feature_ids: string[];
  highlighted_edge_ids: string[];
  hop_distances: Record<string, number>;
}

export interface TraceHop {
  level: number;
  node_ids: string[];
  edge_ids: string[];
}

export interface TraceResult {
  start_node_id: string;
  hops: TraceHop[];
  visited_node_ids: string[];
  highlighted_edge_ids: string[];
}

export interface SearchHit {
  kind: 'node' | 'feature' | 'chunk' | 'drift';
  id: string;
  label: string;
  subtitle: string;
  node_type: string | null;
  file_path: string | null;
  start_line: number | null;
}

export interface FilePeekResponse {
  repo_id: string;
  path: string;
  language: string;
  start_line: number;
  end_line: number;
  total_lines: number;
  content: string;
}

export interface ChatMessageRecord {
  id: string;
  workspace_id: string;
  role: 'user' | 'assistant';
  audience: 'architect' | 'end_user';
  focused_node_id: string | null;
  content: string;
  created_at: string;
}

export interface ToolActivity {
  tool: string;
  args?: Record<string, unknown>;
  summary?: string;
  done: boolean;
}

export interface CodePeekTarget {
  repoId: string;
  path: string;
  startLine: number;
  endLine: number;
}

export interface ConnectionConfig {
  apiBaseUrl: string;
  apiToken: string;
  includeCredentials: boolean;
  rememberToken: boolean;
}

export interface SSEEvent {
  event: string;
  data: string;
}
