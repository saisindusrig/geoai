import type {
  PropagateMutationResponse,
  Studio2DViewKind,
  Studio2DViewPayload,
  StudioId,
  StudioJurisdiction,
  StudioManifestResponse,
  StudioRunPayload,
  ViewportEngineMode,
} from "@/lib/site-assistant";
import { STUDIO_REGISTRY, type StudioWorkflowStage } from "@/lib/studio-registry";

export interface StudioWorkflowSlice {
  activeStudio: StudioId;
  activeWorkflowStage: StudioWorkflowStage;
  viewportMode: ViewportEngineMode;
  studioJurisdiction: StudioJurisdiction;
  active2dViewKind: Studio2DViewKind;
  active2dView: Studio2DViewPayload | null;
  studioManifest: StudioManifestResponse | null;
  studioResults: Partial<Record<StudioId, StudioRunPayload>>;
  dirtyDagNodes: string[];
  lastPropagationRecord: PropagateMutationResponse | null;
  studioDrawerOpen: boolean;
  advancedDrawerOpen: boolean;
  bottomDrawerOpen: boolean;
  bottomDrawerTab: "schedules" | "history" | "activity";
  activeScheduleId: string | null;
  archRenderMode: "shaded" | "clay" | "hidden_line" | "pbr" | "daylight" | "room_zones";
  storeySliceIndex: number | null;
  structuralOverlayMode: "none" | "dcr" | "bmd" | "sfd" | "axial" | "modal" | "shell_contour";
  modalShapeScale: number;
  mepfSystemFilter: string;
  cadProjection: "perspective" | "orthographic";
  showGridlines: boolean;
  showStoreyPlanes: boolean;
  studioPinnedFromUrl: boolean;
  federatedUnderlayOpacity: number;
  studioLayerVisibility: Record<StudioId, boolean>;
  setActiveStudio: (studio: StudioId, opts?: { syncViewport?: boolean; pin?: boolean }) => void;
  setActiveWorkflowStage: (stage: StudioWorkflowStage) => void;
  setViewportMode: (mode: ViewportEngineMode) => void;
  setStudioJurisdiction: (jurisdiction: StudioJurisdiction) => void;
  setActive2dViewKind: (kind: Studio2DViewKind) => void;
  setActive2dView: (view: Studio2DViewPayload | null) => void;
  setStudioManifest: (manifest: StudioManifestResponse | null) => void;
  setStudioResult: (studio: StudioId, payload: StudioRunPayload) => void;
  setDirtyDagNodes: (nodes: string[]) => void;
  setLastPropagationRecord: (record: PropagateMutationResponse | null) => void;
  setStudioDrawerOpen: (open: boolean) => void;
  setAdvancedDrawerOpen: (open: boolean) => void;
  setBottomDrawerOpen: (open: boolean) => void;
  setBottomDrawerTab: (tab: "schedules" | "history" | "activity") => void;
  setActiveScheduleId: (id: string | null) => void;
  setArchRenderMode: (
    mode: "shaded" | "clay" | "hidden_line" | "pbr" | "daylight" | "room_zones",
  ) => void;
  setStoreySliceIndex: (index: number | null) => void;
  setStructuralOverlayMode: (
    mode: "none" | "dcr" | "bmd" | "sfd" | "axial" | "modal" | "shell_contour",
  ) => void;
  setModalShapeScale: (scale: number) => void;
  setMepfSystemFilter: (filter: string) => void;
  setCadProjection: (projection: "perspective" | "orthographic") => void;
  setShowGridlines: (show: boolean) => void;
  setShowStoreyPlanes: (show: boolean) => void;
  setFederatedUnderlayOpacity: (opacity: number) => void;
  setStudioLayerVisibility: (studio: StudioId, visible: boolean) => void;
  resetStudioState: () => void;
}

export const INITIAL_STUDIO_WORKFLOW_STATE = {
  activeStudio: "architecture" as StudioId,
  activeWorkflowStage: "plan" as StudioWorkflowStage,
  viewportMode: "cad3d" as ViewportEngineMode,
  studioJurisdiction: "IN" as StudioJurisdiction,
  active2dViewKind: "plan" as Studio2DViewKind,
  active2dView: null as Studio2DViewPayload | null,
  studioManifest: null as StudioManifestResponse | null,
  studioResults: {} as Partial<Record<StudioId, StudioRunPayload>>,
  dirtyDagNodes: [] as string[],
  lastPropagationRecord: null as PropagateMutationResponse | null,
  studioDrawerOpen: false,
  advancedDrawerOpen: false,
  bottomDrawerOpen: false,
  bottomDrawerTab: "schedules" as "schedules" | "history" | "activity",
  activeScheduleId: null as string | null,
  archRenderMode: "shaded" as const,
  storeySliceIndex: null as number | null,
  structuralOverlayMode: "none" as const,
  modalShapeScale: 1.0,
  mepfSystemFilter: "all",
  cadProjection: "perspective" as const,
  showGridlines: true,
  showStoreyPlanes: false,
  studioPinnedFromUrl: false,
  federatedUnderlayOpacity: 0.35,
  studioLayerVisibility: {
    architecture: true,
    structural: true,
    mepf: true,
    civil: true,
  } as Record<StudioId, boolean>,
};

type SetState<T> = (
  partial: Partial<T> | ((state: T) => Partial<T>),
) => void;

export function createStudioWorkflowSlice<T extends StudioWorkflowSlice>(
  set: SetState<T>,
): StudioWorkflowSlice {
  return {
    ...INITIAL_STUDIO_WORKFLOW_STATE,
    setActiveStudio: (studio, opts) =>
      set((s) => {
        const def = STUDIO_REGISTRY[studio];
        const syncViewport = opts?.syncViewport !== false;
        const keep2dOrSplit =
          s.viewportMode === "split_2d_3d" || s.viewportMode === "canvas_2d";
        const nextViewport =
          syncViewport && !keep2dOrSplit ? def.defaultViewportEngine : s.viewportMode;
        const resultForStudio = s.studioResults[studio];
        const matchedView =
          resultForStudio?.views_2d?.find((v) => v.kind === def.default2DViewKind) ??
          resultForStudio?.views_2d?.[0] ??
          null;
        return {
          activeStudio: studio,
          viewportMode: nextViewport,
          active2dViewKind: def.default2DViewKind,
          active2dView: matchedView,
          activeScheduleId: resultForStudio?.schedules?.[0]?.schedule_id ?? null,
          studioPinnedFromUrl: Boolean(opts?.pin),
        } as Partial<T>;
      }),
    setActiveWorkflowStage: (activeWorkflowStage) =>
      set({ activeWorkflowStage } as Partial<T>),
    setViewportMode: (viewportMode) => set({ viewportMode } as Partial<T>),
    setStudioJurisdiction: (studioJurisdiction) =>
      set({ studioJurisdiction } as Partial<T>),
    setActive2dViewKind: (active2dViewKind) =>
      set((s) => {
        if (
          s.active2dView &&
          s.active2dView.kind === active2dViewKind &&
          s.active2dView.studio_id === s.activeStudio
        ) {
          return { active2dViewKind } as Partial<T>;
        }
        const result = s.studioResults[s.activeStudio];
        const matched =
          result?.views_2d?.find((v) => v.kind === active2dViewKind) ?? null;
        return { active2dViewKind, active2dView: matched } as Partial<T>;
      }),
    setActive2dView: (active2dView) => set({ active2dView } as Partial<T>),
    setStudioManifest: (studioManifest) =>
      set((s) => ({
        studioManifest,
        dirtyDagNodes: studioManifest?.dirty_dag_nodes ?? s.dirtyDagNodes,
      }) as Partial<T>),
    setStudioResult: (studio, payload) =>
      set((s) => {
        const nextResults = { ...s.studioResults, [studio]: payload };
        const firstView =
          payload.views_2d?.find((v) => v.kind === s.active2dViewKind) ??
          payload.views_2d?.[0] ??
          null;
        return {
          studioResults: nextResults,
          dirtyDagNodes: payload.dirty_dag_nodes ?? s.dirtyDagNodes,
          ...(s.activeStudio === studio
            ? {
                active2dView: firstView,
                active2dViewKind: firstView?.kind ?? s.active2dViewKind,
                activeScheduleId:
                  payload.schedules?.[0]?.schedule_id ?? s.activeScheduleId,
              }
            : {}),
        } as Partial<T>;
      }),
    setDirtyDagNodes: (dirtyDagNodes) => set({ dirtyDagNodes } as Partial<T>),
    setLastPropagationRecord: (lastPropagationRecord) =>
      set((s) => ({
        lastPropagationRecord,
        dirtyDagNodes: lastPropagationRecord?.dirty_nodes ?? s.dirtyDagNodes,
      }) as Partial<T>),
    setStudioDrawerOpen: (studioDrawerOpen) =>
      set({
        studioDrawerOpen,
        bottomDrawerOpen: studioDrawerOpen,
      } as Partial<T>),
    setAdvancedDrawerOpen: (advancedDrawerOpen) =>
      set({ advancedDrawerOpen } as Partial<T>),
    setBottomDrawerOpen: (bottomDrawerOpen) =>
      set({
        bottomDrawerOpen,
        studioDrawerOpen: bottomDrawerOpen,
      } as Partial<T>),
    setBottomDrawerTab: (bottomDrawerTab) =>
      set({ bottomDrawerTab } as Partial<T>),
    setActiveScheduleId: (activeScheduleId) =>
      set({ activeScheduleId } as Partial<T>),
    setArchRenderMode: (archRenderMode) => set({ archRenderMode } as Partial<T>),
    setStoreySliceIndex: (storeySliceIndex) =>
      set({ storeySliceIndex } as Partial<T>),
    setStructuralOverlayMode: (structuralOverlayMode) =>
      set({ structuralOverlayMode } as Partial<T>),
    setModalShapeScale: (modalShapeScale) =>
      set({
        modalShapeScale: Number.isFinite(modalShapeScale)
          ? Math.max(0, Math.min(5, modalShapeScale))
          : 1.0,
      } as Partial<T>),
    setMepfSystemFilter: (mepfSystemFilter) =>
      set({ mepfSystemFilter } as Partial<T>),
    setCadProjection: (cadProjection) => set({ cadProjection } as Partial<T>),
    setShowGridlines: (showGridlines) => set({ showGridlines } as Partial<T>),
    setShowStoreyPlanes: (showStoreyPlanes) =>
      set({ showStoreyPlanes } as Partial<T>),
    setFederatedUnderlayOpacity: (federatedUnderlayOpacity) =>
      set({
        federatedUnderlayOpacity: Number.isFinite(federatedUnderlayOpacity)
          ? Math.max(0, Math.min(1, federatedUnderlayOpacity))
          : 0.35,
      } as Partial<T>),
    setStudioLayerVisibility: (studio, visible) =>
      set((s) => ({
        studioLayerVisibility: {
          ...s.studioLayerVisibility,
          [studio]: visible,
        },
      }) as Partial<T>),
    resetStudioState: () => set({ ...INITIAL_STUDIO_WORKFLOW_STATE } as Partial<T>),
  };
}
