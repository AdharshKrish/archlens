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
  DetailLevel,
  DriftIssue,
  GraphEdgeData,
  GraphNodeData,
  GraphStats,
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

export function isSwimlaneSubView(view: ViewMode, subView: SubView): boolean {
  return (
    view === 'technical' &&
    (subView === 'system' || subView === 'data_flow' || subView === 'api_map')
  );
}

let graphLoadSeq = 0;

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
  detailLevel: DetailLevel;
  expandedGroupIds: string[];
  drillGroupId: string | null;
  leafToGroup: Record<string, string>;
  groupToLayer: Record<string, string>;
  graphStats: GraphStats | null;
  resetViewNonce: number;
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
  setDetailLevel: (level: DetailLevel) => Promise<void>;
  toggleGroupExpanded: (groupId: string) => Promise<void>;
  setLayerExpanded: (layerId: string, expand: boolean) => Promise<void>;
  drillIntoGroup: (groupId: string | null) => Promise<void>;
  expandGroups: (groupIds: string[]) => Promise<void>;
  requestResetView: () => void;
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
  focusAndRevealNode: (
    nodeId: string,
    opts?: { view?: ViewMode; subView?: SubView }
  ) => Promise<void>;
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
  detailLevel: 'overview',
  expandedGroupIds: [],
  drillGroupId: null,
  leafToGroup: {},
  groupToLayer: {},
  graphStats: null,
  resetViewNonce: 0,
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
          leafToGroup: {},
          groupToLayer: {},
          graphStats: null,
          expandedGroupIds: [],
          drillGroupId: null,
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
      drillGroupId: null,
      expandedGroupIds: [],
      leafToGroup: {},
      groupToLayer: {},
      graphStats: null,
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
    const swimlane = isSwimlaneSubView(view, subView);
    const effectiveDetail: DetailLevel = swimlane ? get().detailLevel : 'full';
    const expandedGroups = swimlane ? get().expandedGroupIds : undefined;
    const drillGroupId = swimlane ? get().drillGroupId : undefined;
    const seq = ++graphLoadSeq;
    set({ graphLoading: true });
    try {
      const res = await api.getGraph(wsId, view, subView, {
        detail: effectiveDetail,
        expandedGroups,
        drillGroupId,
      });
      if (seq !== graphLoadSeq) return;
      set({
        rawNodes: res.nodes,
        rawEdges: res.edges,
        leafToGroup: res.leaf_to_group ?? {},
        groupToLayer: res.group_to_layer ?? {},
        graphStats: res.stats ?? null,
        graphLoading: false,
      });
    } catch (err) {
      if (seq !== graphLoadSeq) return;
      const msg = err instanceof Error ? err.message : 'Failed loading graph';
      get().showToast(msg);
      set({ graphLoading: false });
    }
  },

  setViewMode: async (mode) => {
    const subView = DEFAULT_SUB_VIEW[mode];
    set({
      viewMode: mode,
      subView,
      tracedPath: null,
      drillGroupId: null,
      expandedGroupIds: [],
    });
    await get().loadGraph(mode, subView);
  },

  setSubView: async (subView) => {
    set({
      subView,
      tracedPath: null,
      drillGroupId: null,
      expandedGroupIds: [],
    });
    if (subView !== 'guide') {
      await get().loadGraph(get().viewMode, subView);
    }
  },

  setDetailLevel: async (level) => {
    set((state) => ({
      detailLevel: level,
      drillGroupId: null,
      expandedGroupIds: level === 'overview' ? [] : state.expandedGroupIds,
    }));
    await get().loadGraph();
  },

  toggleGroupExpanded: async (groupId) => {
    const { detailLevel, expandedGroupIds, drillGroupId, rawNodes, groupToLayer } = get();
    if (detailLevel === 'grouped') {
      // Currently all groups are expanded; switch to overview with every other known group expanded.
      const allGroupIds = new Set<string>(Object.keys(groupToLayer));
      for (const n of rawNodes) {
        if (n.node_type === 'group') allGroupIds.add(n.id);
      }
      allGroupIds.delete(groupId);
      set({
        detailLevel: 'overview',
        drillGroupId: drillGroupId === groupId ? null : drillGroupId,
        expandedGroupIds: Array.from(allGroupIds),
      });
      await get().loadGraph();
      return;
    }

    if (detailLevel === 'full') {
      set({
        detailLevel: 'overview',
        drillGroupId: null,
        expandedGroupIds: [groupId],
      });
      await get().loadGraph();
      return;
    }

    const exists = expandedGroupIds.includes(groupId);
    const nextExpanded = exists
      ? expandedGroupIds.filter((id) => id !== groupId)
      : [...expandedGroupIds, groupId];
    set({
      expandedGroupIds: nextExpanded,
      drillGroupId: exists && drillGroupId === groupId ? null : drillGroupId,
    });
    await get().loadGraph();
  },

  setLayerExpanded: async (layerId, expand) => {
    const { rawNodes, groupToLayer, expandedGroupIds, detailLevel } = get();
    const layerGroupIdSet = new Set<string>();
    for (const n of rawNodes) {
      if (n.node_type === 'group' && n.parent_id === layerId) {
        layerGroupIdSet.add(n.id);
      }
    }
    for (const [gid, lid] of Object.entries(groupToLayer)) {
      if (lid === layerId) {
        layerGroupIdSet.add(gid);
      }
    }
    if (layerGroupIdSet.size === 0) return;

    if (expand) {
      if (detailLevel === 'grouped') return;
      const merged = new Set(expandedGroupIds);
      for (const gid of layerGroupIdSet) merged.add(gid);
      set({
        detailLevel: 'overview',
        drillGroupId: null,
        expandedGroupIds: Array.from(merged),
      });
      await get().loadGraph();
    } else {
      let base: string[];
      if (detailLevel === 'grouped') {
        const all = new Set<string>(Object.keys(groupToLayer));
        for (const n of rawNodes) {
          if (n.node_type === 'group') all.add(n.id);
        }
        base = Array.from(all);
      } else {
        base = expandedGroupIds;
      }
      const nextExpanded = base.filter((gid) => !layerGroupIdSet.has(gid));
      set({
        detailLevel: 'overview',
        drillGroupId: null,
        expandedGroupIds: nextExpanded,
      });
      await get().loadGraph();
    }
  },

  drillIntoGroup: async (groupId) => {
    const { detailLevel } = get();
    set({
      drillGroupId: groupId,
      detailLevel: detailLevel === 'full' ? 'overview' : detailLevel,
    });
    await get().loadGraph();
  },

  expandGroups: async (groupIds) => {
    const uniqueIncoming = Array.from(new Set(groupIds.filter(Boolean)));
    if (uniqueIncoming.length === 0) return;
    const { detailLevel, expandedGroupIds } = get();
    if (detailLevel === 'grouped') return;

    const merged = new Set(expandedGroupIds);
    let added = false;
    for (const gid of uniqueIncoming) {
      if (!merged.has(gid)) {
        merged.add(gid);
        added = true;
      }
    }
    const needsDetailChange = detailLevel === 'full';
    if (!added && !needsDetailChange) return;

    set({
      detailLevel: needsDetailChange ? 'overview' : detailLevel,
      expandedGroupIds: Array.from(merged),
    });
    await get().loadGraph();
  },

  requestResetView: () => set((state) => ({ resetViewNonce: state.resetViewNonce + 1 })),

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
      const { viewMode, subView, detailLevel, leafToGroup } = get();
      if (isSwimlaneSubView(viewMode, subView) && detailLevel === 'overview') {
        const groupsToExpand = new Set<string>();
        for (const visitedId of res.visited_node_ids) {
          const gid = leafToGroup[visitedId];
          if (gid) groupsToExpand.add(gid);
        }
        if (groupsToExpand.size > 0) {
          await get().expandGroups(Array.from(groupsToExpand));
        }
      }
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
      impactResult: null,
      tracedPath: null,
    });
    await get().focusAndRevealNode(step.node_id, {
      view: step.view,
      subView: step.sub_view as SubView,
    });
  },

  nextTourStep: async () => {
    const { activeTour, tourStepIndex } = get();
    if (!activeTour || tourStepIndex >= activeTour.steps.length - 1) return;
    const nextIdx = tourStepIndex + 1;
    const step = activeTour.steps[nextIdx];
    set({ tourStepIndex: nextIdx });
    await get().focusAndRevealNode(step.node_id, {
      view: step.view,
      subView: step.sub_view as SubView,
    });
  },

  prevTourStep: async () => {
    const { activeTour, tourStepIndex } = get();
    if (!activeTour || tourStepIndex <= 0) return;
    const prevIdx = tourStepIndex - 1;
    const step = activeTour.steps[prevIdx];
    set({ tourStepIndex: prevIdx });
    await get().focusAndRevealNode(step.node_id, {
      view: step.view,
      subView: step.sub_view as SubView,
    });
  },

  exitTour: () => set({ activeTour: null, tourStepIndex: 0 }),

  selectNode: (nodeId) => set({ selectedNodeId: nodeId }),

  focusAndRevealNode: async (nodeId, opts) => {
    const targetView = opts?.view ?? get().viewMode;
    const targetSubView = opts?.subView ?? get().subView;
    const changedView = targetView !== get().viewMode || targetSubView !== get().subView;

    if (changedView) {
      set({
        viewMode: targetView,
        subView: targetSubView,
        drillGroupId: null,
        expandedGroupIds: [],
      });
      await get().loadGraph(targetView, targetSubView);
    }

    if (isSwimlaneSubView(targetView, targetSubView) && get().detailLevel === 'overview') {
      const { leafToGroup, drillGroupId, expandedGroupIds } = get();
      const owningGroup = leafToGroup[nodeId];
      if (owningGroup) {
        const nextDrill = drillGroupId && drillGroupId !== owningGroup ? null : drillGroupId;
        const needsExpand = !expandedGroupIds.includes(owningGroup);
        if (nextDrill !== drillGroupId || needsExpand) {
          set({
            drillGroupId: nextDrill,
            expandedGroupIds: needsExpand ? [...expandedGroupIds, owningGroup] : expandedGroupIds,
          });
          await get().loadGraph(targetView, targetSubView);
        }
      }
    }

    set({ selectedNodeId: nodeId, pendingFocusNodeIds: [nodeId] });
  },

  focusNodesOnCanvas: async (nodeIds, targetView, targetSubView) => {
    if (nodeIds.length === 1) {
      await get().focusAndRevealNode(nodeIds[0], {
        view: targetView,
        subView: targetSubView,
      });
      return;
    }

    const view = targetView ?? get().viewMode;
    const subView = targetSubView ?? get().subView;
    const changedView = view !== get().viewMode || subView !== get().subView;
    if (changedView) {
      set({
        viewMode: view,
        subView,
        drillGroupId: null,
        expandedGroupIds: [],
      });
      await get().loadGraph(view, subView);
    }

    if (
      nodeIds.length > 0 &&
      isSwimlaneSubView(view, subView) &&
      get().detailLevel === 'overview'
    ) {
      const { leafToGroup, drillGroupId, expandedGroupIds } = get();
      const owningGroups = new Set<string>();
      for (const nid of nodeIds) {
        const gid = leafToGroup[nid];
        if (gid) owningGroups.add(gid);
      }
      if (owningGroups.size > 0) {
        const merged = new Set(expandedGroupIds);
        let added = false;
        for (const gid of owningGroups) {
          if (!merged.has(gid)) {
            merged.add(gid);
            added = true;
          }
        }
        const clearDrill =
          drillGroupId !== null && (!owningGroups.has(drillGroupId) || owningGroups.size > 1);
        if (added || clearDrill) {
          set({
            drillGroupId: clearDrill ? null : drillGroupId,
            expandedGroupIds: Array.from(merged),
          });
          await get().loadGraph(view, subView);
        }
      }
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
