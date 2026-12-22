import type { StudioId } from "@/lib/site-assistant";
import type {
  ModelDiffResponse,
  StudioOverviewResponse,
  StudioPresenceItem,
  StudioPublishHistoryItem,
  StudioRevalidationRunRecord,
  StudioWorkingStateResponse,
} from "@/lib/studio-collab-api";

export interface StudioActivityEntry {
  id: string;
  eventType: string;
  summary: string;
  studioId?: string | null;
  at: string;
}

export interface StudioCollaborationSlice {
  studioOverview: StudioOverviewResponse | null;
  studioWorkingStates: Partial<Record<StudioId, StudioWorkingStateResponse>>;
  studioPublishHistory: Partial<Record<StudioId, StudioPublishHistoryItem[]>>;
  studioPresenceList: StudioPresenceItem[];
  activeModelDiff: ModelDiffResponse | null;
  revalidationRuns: StudioRevalidationRunRecord[];
  studioActivityLog: StudioActivityEntry[];
  collabLoading: boolean;
  collabBusyAction: string | null;
  collabError: string | null;
  setStudioOverview: (overview: StudioOverviewResponse | null) => void;
  setStudioWorkingState: (
    studio: StudioId,
    state: StudioWorkingStateResponse | null,
  ) => void;
  setStudioPublishHistory: (
    studio: StudioId,
    items: StudioPublishHistoryItem[],
  ) => void;
  setStudioPresenceList: (items: StudioPresenceItem[]) => void;
  setActiveModelDiff: (diff: ModelDiffResponse | null) => void;
  setRevalidationRuns: (runs: StudioRevalidationRunRecord[]) => void;
  upsertRevalidationRun: (run: StudioRevalidationRunRecord) => void;
  pushStudioActivity: (entry: Omit<StudioActivityEntry, "id" | "at"> & { id?: string; at?: string }) => void;
  setCollabLoading: (loading: boolean) => void;
  setCollabBusyAction: (action: string | null) => void;
  setCollabError: (error: string | null) => void;
  resetStudioCollaboration: () => void;
}

export const INITIAL_STUDIO_COLLAB_STATE = {
  studioOverview: null as StudioOverviewResponse | null,
  studioWorkingStates: {} as Partial<Record<StudioId, StudioWorkingStateResponse>>,
  studioPublishHistory: {} as Partial<Record<StudioId, StudioPublishHistoryItem[]>>,
  studioPresenceList: [] as StudioPresenceItem[],
  activeModelDiff: null as ModelDiffResponse | null,
  revalidationRuns: [] as StudioRevalidationRunRecord[],
  studioActivityLog: [] as StudioActivityEntry[],
  collabLoading: false,
  collabBusyAction: null as string | null,
  collabError: null as string | null,
};

type SetState<T> = (
  partial: Partial<T> | ((state: T) => Partial<T>),
) => void;

export function createStudioCollaborationSlice<T extends StudioCollaborationSlice>(
  set: SetState<T>,
): StudioCollaborationSlice {
  return {
    ...INITIAL_STUDIO_COLLAB_STATE,
    setStudioOverview: (studioOverview) =>
      set({ studioOverview } as Partial<T>),
    setStudioWorkingState: (studio, state) =>
      set((s) => {
        const next = { ...s.studioWorkingStates };
        if (state) {
          next[studio] = state;
        } else {
          delete next[studio];
        }
        return { studioWorkingStates: next } as Partial<T>;
      }),
    setStudioPublishHistory: (studio, items) =>
      set((s) => ({
        studioPublishHistory: {
          ...s.studioPublishHistory,
          [studio]: items,
        },
      }) as Partial<T>),
    setStudioPresenceList: (studioPresenceList) =>
      set({ studioPresenceList } as Partial<T>),
    setActiveModelDiff: (activeModelDiff) =>
      set({ activeModelDiff } as Partial<T>),
    setRevalidationRuns: (revalidationRuns) =>
      set({ revalidationRuns } as Partial<T>),
    upsertRevalidationRun: (run) =>
      set((s) => {
        const idx = s.revalidationRuns.findIndex(
          (r) =>
            (run.id !== undefined && r.id === run.id) ||
            (r.target_studio === run.target_studio &&
              r.trigger_studio === run.trigger_studio),
        );
        if (idx < 0) {
          return {
            revalidationRuns: [run, ...s.revalidationRuns].slice(0, 20),
          } as Partial<T>;
        }
        const next = [...s.revalidationRuns];
        next[idx] = { ...next[idx], ...run };
        return { revalidationRuns: next } as Partial<T>;
      }),
    pushStudioActivity: (entry) =>
      set((s) => {
        const item: StudioActivityEntry = {
          id: entry.id ?? `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          eventType: entry.eventType,
          summary: entry.summary,
          studioId: entry.studioId ?? null,
          at: entry.at ?? new Date().toISOString(),
        };
        return {
          studioActivityLog: [item, ...s.studioActivityLog].slice(0, 50),
        } as Partial<T>;
      }),
    setCollabLoading: (collabLoading) => set({ collabLoading } as Partial<T>),
    setCollabBusyAction: (collabBusyAction) =>
      set({ collabBusyAction } as Partial<T>),
    setCollabError: (collabError) => set({ collabError } as Partial<T>),
    resetStudioCollaboration: () =>
      set({ ...INITIAL_STUDIO_COLLAB_STATE } as Partial<T>),
  };
}
