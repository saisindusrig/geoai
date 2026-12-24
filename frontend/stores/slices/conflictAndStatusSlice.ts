import type { DraftConflictContract } from "@/lib/generated/stage1";
import type { StudioId } from "@/lib/site-assistant";

export interface ConflictAndStatusSlice {
  conflicts: DraftConflictContract[];
  preservedItems: string[];
  updatingByStudio: Record<StudioId, boolean>;
  assistantStreaming: boolean;
  errorBanner: string | null;
  gatewayDisabled: boolean;
  gatewayDisabledReason: string | null;
  setConflicts: (conflicts: DraftConflictContract[]) => void;
  resolveConflictInState: (
    conflictId: string,
    resolution: NonNullable<DraftConflictContract["chosenResolution"]>,
  ) => void;
  setPreservedItems: (items: string[]) => void;
  setStudioUpdating: (studio: StudioId, updating: boolean) => void;
  setAllStudiosUpdating: (updating: boolean) => void;
  setAssistantStreaming: (streaming: boolean) => void;
  setErrorBanner: (error: string | null) => void;
  setGatewayDisabled: (disabled: boolean, reason?: string | null) => void;
  resetConflictAndStatus: () => void;
}

export const INITIAL_UPDATING_BY_STUDIO: Record<StudioId, boolean> = {
  architecture: false,
  structural: false,
  mepf: false,
  civil: false,
};

export const INITIAL_CONFLICT_AND_STATUS_STATE = {
  conflicts: [] as DraftConflictContract[],
  preservedItems: [] as string[],
  updatingByStudio: { ...INITIAL_UPDATING_BY_STUDIO } as Record<StudioId, boolean>,
  assistantStreaming: false,
  errorBanner: null as string | null,
  gatewayDisabled: false,
  gatewayDisabledReason: null as string | null,
};

type SetState<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function createConflictAndStatusSlice<T extends ConflictAndStatusSlice>(
  set: SetState<T>,
): ConflictAndStatusSlice {
  return {
    ...INITIAL_CONFLICT_AND_STATUS_STATE,
    setConflicts: (conflicts) => set({ conflicts } as Partial<T>),
    resolveConflictInState: (conflictId, resolution) =>
      set((s) => ({
        conflicts: s.conflicts.map((c) =>
          c.conflictId === conflictId
            ? { ...c, resolved: true, chosenResolution: resolution }
            : c,
        ),
      }) as Partial<T>),
    setPreservedItems: (preservedItems) =>
      set({ preservedItems } as Partial<T>),
    setStudioUpdating: (studio, updating) =>
      set((s) => ({
        updatingByStudio: {
          ...s.updatingByStudio,
          [studio]: updating,
        },
      }) as Partial<T>),
    setAllStudiosUpdating: (updating) =>
      set({
        updatingByStudio: {
          architecture: updating,
          structural: updating,
          mepf: updating,
          civil: updating,
        },
      } as Partial<T>),
    setAssistantStreaming: (assistantStreaming) =>
      set({ assistantStreaming } as Partial<T>),
    setErrorBanner: (errorBanner) => set({ errorBanner } as Partial<T>),
    setGatewayDisabled: (gatewayDisabled, reason = null) =>
      set({
        gatewayDisabled,
        gatewayDisabledReason: gatewayDisabled ? reason : null,
      } as Partial<T>),
    resetConflictAndStatus: () =>
      set({
        ...INITIAL_CONFLICT_AND_STATUS_STATE,
        updatingByStudio: { ...INITIAL_UPDATING_BY_STUDIO },
      } as Partial<T>),
  };
}
