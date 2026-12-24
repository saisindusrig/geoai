import type { AmbientFindingContract } from "@/lib/generated/stage1";
import type {
  AmbientBackgroundCheckResult,
  RepairPreview,
} from "@/lib/generated/cad2d-commands";

export type CompareWipeMode = "before" | "after" | "overlay" | "split_wipe";

export interface CompareAndRepairSlice {
  compareActive: boolean;
  compareMode: CompareWipeMode;
  compareSplitRatio: number;
  ambientFindings: AmbientFindingContract[];
  repairPreviewsById: Record<string, RepairPreview>;
  activeRepairPreviewId: string | null;
  dismissedFindingIds: string[];
  ambientChecksPaused: boolean;
  ambientPauseReason: string | null;
  ambientBusyFindingId: string | null;
  setCompareActive: (active: boolean) => void;
  setCompareMode: (mode: CompareWipeMode) => void;
  setCompareSplitRatio: (ratio: number) => void;
  setAmbientCheckResult: (result: AmbientBackgroundCheckResult) => void;
  setAmbientCheckPayload: (
    findings: AmbientFindingContract[],
    previews?: RepairPreview[],
    meta?: { paused?: boolean; pauseReason?: string | null },
  ) => void;
  setActiveRepairPreviewId: (previewId: string | null) => void;
  markRepairPreviewApplied: (previewId: string) => void;
  dismissAmbientFinding: (findingId: string) => void;
  setAmbientBusyFindingId: (findingId: string | null) => void;
  resetCompareAndRepair: () => void;
}

export const INITIAL_COMPARE_AND_REPAIR_STATE = {
  compareActive: false,
  compareMode: "split_wipe" as CompareWipeMode,
  compareSplitRatio: 0.5,
  ambientFindings: [] as AmbientFindingContract[],
  repairPreviewsById: {} as Record<string, RepairPreview>,
  activeRepairPreviewId: null as string | null,
  dismissedFindingIds: [] as string[],
  ambientChecksPaused: false,
  ambientPauseReason: null as string | null,
  ambientBusyFindingId: null as string | null,
};

type SetState<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

function clampRatio(ratio: number): number {
  if (!Number.isFinite(ratio)) return 0.5;
  return Math.min(1, Math.max(0, ratio));
}

export function createCompareAndRepairSlice<T extends CompareAndRepairSlice>(
  set: SetState<T>,
): CompareAndRepairSlice {
  return {
    ...INITIAL_COMPARE_AND_REPAIR_STATE,
    setCompareActive: (compareActive) =>
      set({ compareActive } as Partial<T>),
    setCompareMode: (compareMode) =>
      set({ compareMode, compareActive: true } as Partial<T>),
    setCompareSplitRatio: (ratio) =>
      set({ compareSplitRatio: clampRatio(ratio) } as Partial<T>),
    setAmbientCheckResult: (result) =>
      set((s) => {
        const dismissedSet = new Set(s.dismissedFindingIds);
        const mappedFindings: AmbientFindingContract[] = (
          result.findings ?? []
        ).map((f) => ({
          findingId: f.finding_id,
          code: f.code,
          severity: f.severity ?? "WARNING",
          title: f.title,
          plainEnglishReason: f.plain_english_reason,
          affectedEntityIds: f.affected_entity_ids ?? [],
          repairable: Boolean(f.repairable) && !dismissedSet.has(f.finding_id),
          dismissed: Boolean(f.dismissed) || dismissedSet.has(f.finding_id),
          repairPreviewId: dismissedSet.has(f.finding_id)
            ? null
            : (f.repair_preview_id ?? null),
        }));
        const previewMap: Record<string, RepairPreview> = {};
        for (const p of result.previews ?? []) {
          if (!dismissedSet.has(p.finding_id)) {
            previewMap[p.preview_id] = p;
          }
        }
        return {
          ambientFindings: mappedFindings,
          repairPreviewsById: previewMap,
          ambientChecksPaused: Boolean(result.paused),
          ambientPauseReason: result.pause_reason ?? null,
          activeRepairPreviewId:
            s.activeRepairPreviewId && previewMap[s.activeRepairPreviewId]
              ? s.activeRepairPreviewId
              : null,
        } as Partial<T>;
      }),
    setAmbientCheckPayload: (findings, previews = [], meta) =>
      set((s) => {
        const dismissedSet = new Set(s.dismissedFindingIds);
        const normalized = findings.map((f) =>
          dismissedSet.has(f.findingId)
            ? { ...f, dismissed: true, repairable: false, repairPreviewId: null }
            : f,
        );
        const previewMap: Record<string, RepairPreview> = {};
        for (const p of previews) {
          if (!dismissedSet.has(p.finding_id)) {
            previewMap[p.preview_id] = p;
          }
        }
        return {
          ambientFindings: normalized,
          repairPreviewsById: previewMap,
          ambientChecksPaused: Boolean(meta?.paused),
          ambientPauseReason: meta?.pauseReason ?? null,
          activeRepairPreviewId:
            s.activeRepairPreviewId && previewMap[s.activeRepairPreviewId]
              ? s.activeRepairPreviewId
              : null,
        } as Partial<T>;
      }),
    setActiveRepairPreviewId: (activeRepairPreviewId) =>
      set({ activeRepairPreviewId } as Partial<T>),
    markRepairPreviewApplied: (previewId) =>
      set((s) => {
        const existing = s.repairPreviewsById[previewId];
        if (!existing) return {} as Partial<T>;
        const nextPreviews = {
          ...s.repairPreviewsById,
          [previewId]: { ...existing, applied: true },
        };
        const nextFindings = s.ambientFindings.filter(
          (f) => f.findingId !== existing.finding_id,
        );
        return {
          repairPreviewsById: nextPreviews,
          ambientFindings: nextFindings,
          activeRepairPreviewId:
            s.activeRepairPreviewId === previewId
              ? null
              : s.activeRepairPreviewId,
          ambientBusyFindingId: null,
        } as Partial<T>;
      }),
    dismissAmbientFinding: (findingId) =>
      set((s) => {
        const dismissedSet = new Set(s.dismissedFindingIds);
        dismissedSet.add(findingId);
        const target = s.ambientFindings.find((f) => f.findingId === findingId);
        const nextPreviews = { ...s.repairPreviewsById };
        let nextActivePreview = s.activeRepairPreviewId;
        if (target?.repairPreviewId) {
          delete nextPreviews[target.repairPreviewId];
          if (nextActivePreview === target.repairPreviewId) {
            nextActivePreview = null;
          }
        }
        return {
          dismissedFindingIds: Array.from(dismissedSet),
          ambientFindings: s.ambientFindings.map((f) =>
            f.findingId === findingId
              ? { ...f, dismissed: true, repairable: false, repairPreviewId: null }
              : f,
          ),
          repairPreviewsById: nextPreviews,
          activeRepairPreviewId: nextActivePreview,
          ambientBusyFindingId:
            s.ambientBusyFindingId === findingId
              ? null
              : s.ambientBusyFindingId,
        } as Partial<T>;
      }),
    setAmbientBusyFindingId: (ambientBusyFindingId) =>
      set({ ambientBusyFindingId } as Partial<T>),
    resetCompareAndRepair: () =>
      set({ ...INITIAL_COMPARE_AND_REPAIR_STATE } as Partial<T>),
  };
}
