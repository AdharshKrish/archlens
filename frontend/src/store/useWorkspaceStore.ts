import { create } from 'zustand';
import {
  api,
  loadRuntimeConfig,
  registerUnauthorizedHandler,
  saveConnectionConfig,
} from '../api/client';
import type {
  CodePeekTarget,
  ConnectionConfig,
  DriftIssue,
  GraphEdgeData,
  GraphNodeData,
  GuidedTour,
  HealthResponse,
  ImpactResult,
  RepositoryResponse,
  SubView,
  TraceResult,
  UserFeature,
  ViewMode,
  WorkspaceResponse,
} from '../types/graph';

interface WorkspaceState {
  connectionConfig: ConnectionConfig;
  health: HealthResponse | null;
  connected: boolean;
  connectionError: string | null;

  workspaces: WorkspaceResponse[];
  activeWorkspaceId: string | null;
  repos: RepositoryResponse[];

  viewMode: ViewMode;
  subView: SubView;
  rawNodes: GraphNodeData[];
  rawEdges: GraphEdgeData[];
  graphLoading: boolean;
  collapsedIds: Set<string>;

  authLens: boolean;
  driftOverlay: boolean;
  driftIssues: DriftIssue[];
  features: UserFeature[];
  tours: GuidedTour[];

  impactResult: ImpactResult | null;
  tracedPath: TraceResult | null;
  activeTour: GuidedTour | null;
  tourStepIndex: number;

  selectedNodeId: string | null;
  pendingFocusNodeIds: string[];
  focusedChatNodeId: string | null;
  codePeekTarget: CodePeekTarget | null;

  driftPanelOpen: boolean;
  chatOpen: boolean;
  commandPaletteOpen: boolean;
  connectionModalOpen: boolean;
  onboardingModalOpen: boolean;

  toastMessage: string | null;

  bootstrap: () => Promise<void>;
  updateConnection: (cfg: ConnectionConfig) => Promise<boolean>;
  refreshHealth: () => Promise<boolean>;
  fetchWorkspaces: () => Promise<void>;
  selectWorkspace: (workspaceId: string | null) => Promise<void>;
  refreshWorkspaceData: () => Promise<void>;
  loadGraph: (view?: ViewMode, subView?: SubView) => Promise<void>;

  setViewMode: (mode: ViewMode) => Promise<void>;
  setSubView: (subView: SubView) => Promise<void>;
  toggleCollapse: (nodeId: string) => void;
  setAuthLens: (enabled: boolean) => void;
  setDriftOverlay: (enabled: boolean) => void;

  runImpact: (nodeId: string) => Promise<void>;
  clearImpact: () => void;
  runTrace: (nodeId: string) => Promise<void>;
  clearTrace: () => void;

  startTour: (tour: GuidedTour) => Promise<void>;
  nextTourStep: () => Promise<void>;
  prevTourStep: () => Promise<void>;
  exitTour: () => void;

  selectNode: (nodeId: string | null) => void;
  focusNodesOnCanvas: (nodeIds: string[], targetView?: ViewMode, targetSubView?: SubView) => Promise<void>;
  clearPendingFocus: () => void;
  setFocusedChatNodeId: (nodeId: string | null) => void;
  openCodePeek: (target: CodePeekTarget | null) => void;

  setDriftPanelOpen: (open: boolean) => void;
  setChatOpen: (open: boolean) => void;
  setCommandPaletteOpen: (open: boolean) => void;
  setConnectionModalOpen: (open: boolean) => void;
  setOnboardingModalOpen: (open: boolean) => void;
  showToast: (msg: string | null) => void;
}

const DEFAULT_SUB_VIEW: Record<ViewMode, SubView> = {
  technical: 'system',
  end_user: 'features',
};

export const useWorkspaceStore = create<WorkspaceState>((set, get) => ({
  connectionConfig: {
    apiBaseUrl: '',
    apiToken: '',
    includeCredentials: false,
    rememberToken: false,
  },
  health: null,
  connected: false,
  connectionError: null,

  workspaces: [],
  activeWorkspaceId: null,
  repos: [],

  viewMode: 'technical',
  subView: 'system',
  rawNodes: [],
  rawEdges: [],
  graphLoading: false,
  collapsedIds: new Set<string>(),

  authLens: false,
  driftOverlay: false,
  driftIssues: [],
  features: [],
  tours: [],

  impactResult: null,
  tracedPath: null,
  activeTour: null,
  tourStepIndex: 0,

  selectedNodeId: null,
  pendingFocusNodeIds: [],
  focusedChatNodeId: null,
  codePeekTarget: null,

  driftPanelOpen: false,
  chatOpen: false,
  commandPaletteOpen: false,
  connectionModalOpen: false,
  onboardingModalOpen: false,

  toastMessage: null,

  bootstrap: async () => {
    registerUnauthorizedHandler((msg) => {
      set({
        connected: false,
        connectionError: `Authentication required (401): ${msg}`,
        connectionModalOpen: true,
      });
    });
    const cfg = await loadRuntimeConfig();
    set({ connectionConfig: cfg });
    const ok = await get().refreshHealth();
    if (ok) {
      await get().fetchWorkspaces();
    } else {
      set({ connectionModalOpen: true });
    }
  },

  updateConnection: async (cfg) => {
    saveConnectionConfig(cfg);
    set({ connectionConfig: cfg, connectionError: null });
    const ok = await get().refreshHealth();
    if (ok) {
      await get().fetchWorkspaces();
      set({ connectionModalOpen: false });
      get().showToast('Connected to ArchLens backend.');
    }
    return ok;
  },

  refreshHealth: async () => {
    try {
      const health = await api.health();
      set({ health, connected: true, connectionError: null });
      return true;
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Backend unreachable';
      set({ health: null, connected: false, connectionError: msg });
      return false;
    }
  },

  fetchWorkspaces: async () => {
    try {
      const workspaces = await api.listWorkspaces();
      const prevActive = get().activeWorkspaceId;
      const nextActive =
        prevActive && workspaces.some((w) => w.id === prevActive)
          ? prevActive
          : workspaces[0]?.id ?? null;
      set({ workspaces, activeWorkspaceId: nextActive, connected: true, connectionError: null });
      if (nextActive) {
        await get().refreshWorkspaceData();
      } else {
        set({
          repos: [],
          rawNodes: [],
          rawEdges: [],
          driftIssues: [],
          features: [],
          tours: [],
        });
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load workspaces';
      set({ connectionError: msg });
    }
  },

  selectWorkspace: async (workspaceId) => {
    set({
      activeWorkspaceId: workspaceId,
      impactResult: null,
      tracedPath: null,
      activeTour: null,
      selectedNodeId: null,
      focusedChatNodeId: null,
      collapsedIds: new Set<string>(),
    });
    if (workspaceId) {
      await get().refreshWorkspaceData();
    }
  },

  refreshWorkspaceData: async () => {
    const wsId = get().activeWorkspaceId;
    if (!wsId) return;
    set({ graphLoading: true });
    try {
      const [repos, driftIssues, features, tours] = await Promise.all([
        api.listRepos(wsId),
        api.getDrift(wsId),
        api.getFeatures(wsId),
        api.getTours(wsId),
      ]);
      set({ repos, driftIssues, features, tours });
      await get().loadGraph();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed loading workspace';
      get().showToast(msg);
      set({ graphLoading: false });
    }
  },

  loadGraph: async (viewArg, subViewArg) => {
    const wsId = get().activeWorkspaceId;
    if (!wsId) return;
    const view = viewArg ?? get().viewMode;
    const subView = subViewArg ?? get().subView;
    set({ graphLoading: true });
    try {
      const res = await api.getGraph(wsId, view, subView);
      set({ rawNodes: res.nodes, rawEdges: res.edges, graphLoading: false });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed loading graph';
      get().showToast(msg);
      set({ graphLoading: false });
    }
  },

  setViewMode: async (mode) => {
    const subView = DEFAULT_SUB_VIEW[mode];
    set({ viewMode: mode, subView, tracedPath: null });
    await get().loadGraph(mode, subView);
  },

  setSubView: async (subView) => {
    set({ subView, tracedPath: null });
    if (subView !== 'guide') {
      await get().loadGraph(get().viewMode, subView);
    }
  },

  toggleCollapse: (nodeId) => {
    const next = new Set(get().collapsedIds);
    if (next.has(nodeId)) {
      next.delete(nodeId);
    } else {
      next.add(nodeId);
    }
    set({ collapsedIds: next });
  },

  setAuthLens: (enabled) => set({ authLens: enabled }),
  setDriftOverlay: (enabled) => set({ driftOverlay: enabled }),

  runImpact: async (nodeId) => {
    const wsId = get().activeWorkspaceId;
    if (!wsId) return;
    try {
      const res = await api.getImpact(wsId, nodeId);
      set({ impactResult: res, tracedPath: null, selectedNodeId: nodeId });
    } catch (err) {
      get().showToast(err instanceof Error ? err.message : 'Impact analysis failed');
    }
  },

  clearImpact: () => set({ impactResult: null }),

  runTrace: async (nodeId) => {
    const wsId = get().activeWorkspaceId;
    if (!wsId) return;
    try {
      const res = await api.getTrace(wsId, nodeId);
      set({ tracedPath: res, impactResult: null, selectedNodeId: nodeId });
    } catch (err) {
      get().showToast(err instanceof Error ? err.message : 'Request trace failed');
    }
  },

  clearTrace: () => set({ tracedPath: null }),

  startTour: async (tour) => {
    if (tour.steps.length === 0) {
      get().showToast('This tour has no stops yet.');
      return;
    }
    const step = tour.steps[0];
    set({
      activeTour: tour,
      tourStepIndex: 0,
      viewMode: step.view,
      subView: step.sub_view as SubView,
      impactResult: null,
      tracedPath: null,
      selectedNodeId: step.node_id,
    });
    await get().loadGraph(step.view, step.sub_view as SubView);
    set({ pendingFocusNodeIds: [step.node_id] });
  },

  nextTourStep: async () => {
    const { activeTour, tourStepIndex } = get();
    if (!activeTour || tourStepIndex >= activeTour.steps.length - 1) return;
    const nextIdx = tourStepIndex + 1;
    const step = activeTour.steps[nextIdx];
    const needsLoad = get().viewMode !== step.view || get().subView !== step.sub_view;
    set({
      tourStepIndex: nextIdx,
      viewMode: step.view,
      subView: step.sub_view as SubView,
      selectedNodeId: step.node_id,
    });
    if (needsLoad) {
      await get().loadGraph(step.view, step.sub_view as SubView);
    }
    set({ pendingFocusNodeIds: [step.node_id] });
  },

  prevTourStep: async () => {
    const { activeTour, tourStepIndex } = get();
    if (!activeTour || tourStepIndex <= 0) return;
    const prevIdx = tourStepIndex - 1;
    const step = activeTour.steps[prevIdx];
    const needsLoad = get().viewMode !== step.view || get().subView !== step.sub_view;
    set({
      tourStepIndex: prevIdx,
      viewMode: step.view,
      subView: step.sub_view as SubView,
      selectedNodeId: step.node_id,
    });
    if (needsLoad) {
      await get().loadGraph(step.view, step.sub_view as SubView);
    }
    set({ pendingFocusNodeIds: [step.node_id] });
  },

  exitTour: () => set({ activeTour: null, tourStepIndex: 0 }),

  selectNode: (nodeId) => set({ selectedNodeId: nodeId }),

  focusNodesOnCanvas: async (nodeIds, targetView, targetSubView) => {
    const view = targetView ?? get().viewMode;
    const subView = targetSubView ?? get().subView;
    const changedView = view !== get().viewMode || subView !== get().subView;
    if (changedView) {
      set({ viewMode: view, subView });
      await get().loadGraph(view, subView);
    }
    if (nodeIds.length > 0) {
      set({ selectedNodeId: nodeIds[0], pendingFocusNodeIds: nodeIds });
    }
  },

  clearPendingFocus: () => set({ pendingFocusNodeIds: [] }),
  setFocusedChatNodeId: (nodeId) => set({ focusedChatNodeId: nodeId }),
  openCodePeek: (target) => set({ codePeekTarget: target }),

  setDriftPanelOpen: (open) => set({ driftPanelOpen: open }),
  setChatOpen: (open) => set({ chatOpen: open }),
  setCommandPaletteOpen: (open) => set({ commandPaletteOpen: open }),
  setConnectionModalOpen: (open) => set({ connectionModalOpen: open }),
  setOnboardingModalOpen: (open) => set({ onboardingModalOpen: open }),

  showToast: (msg) => {
    set({ toastMessage: msg });
    if (msg) {
      window.setTimeout(() => {
        if (get().toastMessage === msg) {
          set({ toastMessage: null });
        }
      }, 4000);
    }
  },
}));
