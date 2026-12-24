import type { EditScopeRequestContract } from "@/lib/generated/stage1";
import type { EditableModelComponent } from "@/lib/types";

export type EditScopeMode = EditScopeRequestContract["editScope"];

export interface ActiveInstanceSelection {
  id: string;
  occurrenceId?: string | null;
  patternId?: string | null;
  typeId?: string | null;
  zoneId?: string | null;
  assemblyId?: string | null;
  hostComponentId?: string | null;
  locked?: boolean;
}

export interface PartEditPreviewSummary {
  edit_scope: EditScopeMode;
  target_ids: string[];
  affected_occurrence_ids: string[];
  locked_occurrence_ids: string[];
  affected_zone_ids: string[];
  before_count: number;
  after_count: number;
  base_revision_id?: number | null;
  host_snapshot_hash?: string;
  summary: string;
}

export function buildSelectionHierarchyPath(
  component: Partial<EditableModelComponent> | null | undefined,
  projectName = "Site",
): string[] {
  if (!component) return [projectName];
  const meta = (component.metadata ?? {}) as Record<string, unknown>;
  const zone = String(component.zone_id ?? meta.zone_id ?? "Zone");
  const structure = String(meta.structure_id ?? component.layer_group ?? component.category ?? "Structure");
  const assembly = String(
    component.assembly_id ?? meta.assembly_id ?? component.host_component_id ?? meta.host_component_id ?? "Assembly",
  );
  const part = String(component.name ?? component.occurrence_id ?? component.id ?? "Part");
  return [projectName, zone, structure, assembly, part];
}

export interface SelectionSlice {
  selectedIds: string[];
  activeInstance: ActiveInstanceSelection | null;
  hierarchyPath: string[];
  editScope: EditScopeMode;
  directTargetIds: string[];
  lockedExceptionIds: string[];
  previewScopeSummary: PartEditPreviewSummary | null;
  setSelection: (payload: {
    selectedIds: string[];
    activeInstance?: ActiveInstanceSelection | null;
    hierarchyPath?: string[];
    directTargetIds?: string[];
  }) => void;
  setEditScope: (editScope: EditScopeMode) => void;
  toggleLockException: (occurrenceId: string) => void;
  setLockException: (occurrenceId: string, locked: boolean) => void;
  setPreviewScopeSummary: (summary: PartEditPreviewSummary | null) => void;
  clearSelection: () => void;
}

export const INITIAL_SELECTION_STATE = {
  selectedIds: [] as string[],
  activeInstance: null as ActiveInstanceSelection | null,
  hierarchyPath: [] as string[],
  editScope: "single_occurrence" as EditScopeMode,
  directTargetIds: [] as string[],
  lockedExceptionIds: [] as string[],
  previewScopeSummary: null as PartEditPreviewSummary | null,
};

type SetState<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function createSelectionSlice<T extends SelectionSlice>(
  set: SetState<T>,
): SelectionSlice {
  return {
    ...INITIAL_SELECTION_STATE,
    setSelection: ({ selectedIds, activeInstance = null, hierarchyPath, directTargetIds }) =>
      set({
        selectedIds: [...selectedIds],
        activeInstance,
        hierarchyPath: hierarchyPath ? [...hierarchyPath] : activeInstance ? [activeInstance.id] : [],
        directTargetIds: directTargetIds ? [...directTargetIds] : [...selectedIds],
        previewScopeSummary: null,
      } as Partial<T>),
    setEditScope: (editScope) => set({ editScope, previewScopeSummary: null } as Partial<T>),
    toggleLockException: (occurrenceId) =>
      set((s) => {
        const exists = s.lockedExceptionIds.includes(occurrenceId);
        const nextLocked = !exists;
        return {
          lockedExceptionIds: exists
            ? s.lockedExceptionIds.filter((id) => id !== occurrenceId)
            : [...s.lockedExceptionIds, occurrenceId],
          activeInstance:
            s.activeInstance && (s.activeInstance.occurrenceId === occurrenceId || s.activeInstance.id === occurrenceId)
              ? { ...s.activeInstance, locked: nextLocked }
              : s.activeInstance,
          previewScopeSummary: null,
        } as Partial<T>;
      }),
    setLockException: (occurrenceId, locked) =>
      set((s) => {
        const exists = s.lockedExceptionIds.includes(occurrenceId);
        const lockedExceptionIds = locked
          ? exists
            ? s.lockedExceptionIds
            : [...s.lockedExceptionIds, occurrenceId]
          : s.lockedExceptionIds.filter((id) => id !== occurrenceId);
        return {
          lockedExceptionIds,
          activeInstance:
            s.activeInstance && (s.activeInstance.occurrenceId === occurrenceId || s.activeInstance.id === occurrenceId)
              ? { ...s.activeInstance, locked }
              : s.activeInstance,
          previewScopeSummary: null,
        } as Partial<T>;
      }),
    setPreviewScopeSummary: (previewScopeSummary) => set({ previewScopeSummary } as Partial<T>),
    clearSelection: () => set({ ...INITIAL_SELECTION_STATE } as Partial<T>),
  };
}
