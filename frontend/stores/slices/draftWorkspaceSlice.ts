import type {
  AcceptanceReceiptContract,
  DraftVersionContract,
  ReviewPackageContract,
} from "@/lib/generated/stage1";
import type { VisualConflictDetail } from "@/lib/cad2d-api";
import type { EditableModelComponent } from "@/lib/types";

export interface DraftGhostBox {
  id?: string;
  label: string;
  center_m: [number, number, number];
  size_m: [number, number, number];
  color?: string;
}

export interface Staged2DDiffSummary {
  proposalId?: string;
  label?: string;
  changed_count?: number;
  added: number;
  modified: number;
  removed: number;
  added_ids?: string[];
  modified_ids?: string[];
  removed_ids?: string[];
  ops?: Array<Record<string, unknown>>;
  auto_merged_ops?: Array<Record<string, unknown>>;
  preserved_omitted_ids?: string[];
  uncertain_dual_kept_ids?: string[];
  reference_only_ids?: string[];
  conflict_details_by_id?: Record<string, VisualConflictDetail>;
  recalculation_summary?: Record<string, unknown>;
}

export interface Staged3DDiffSummary {
  added: number;
  modified: number;
  removed: number;
  ghostBoxes?: DraftGhostBox[];
  ghostComponents?: EditableModelComponent[];
}

export interface DraftWorkspaceSlice {
  activeDraft: DraftVersionContract | null;
  activeReviewPackage: ReviewPackageContract | null;
  latestReceipt: AcceptanceReceiptContract | null;
  isDraftPreviewActive: boolean;
  isDraftStale: boolean;
  staged2dDiff: Staged2DDiffSummary | null;
  staged3dDiff: Staged3DDiffSummary | null;
  manualDirty2d: boolean;
  manualDirty3d: boolean;
  reviewDrawerOpen: boolean;
  draftBusyAction: string | null;
  draftError: string | null;
  setActiveDraft: (draft: DraftVersionContract | null) => void;
  setActiveReviewPackage: (pkg: ReviewPackageContract | null) => void;
  setLatestReceipt: (receipt: AcceptanceReceiptContract | null) => void;
  setIsDraftPreviewActive: (active: boolean) => void;
  setIsDraftStale: (stale: boolean) => void;
  setStaged2dDiff: (diff: Staged2DDiffSummary | null) => void;
  setStaged3dDiff: (diff: Staged3DDiffSummary | null) => void;
  setManualDirty2d: (dirty: boolean) => void;
  setManualDirty3d: (dirty: boolean) => void;
  setReviewDrawerOpen: (open: boolean) => void;
  setDraftBusyAction: (action: string | null) => void;
  setDraftError: (error: string | null) => void;
  resetDraftWorkspace: () => void;
}

export const INITIAL_DRAFT_WORKSPACE_STATE = {
  activeDraft: null as DraftVersionContract | null,
  activeReviewPackage: null as ReviewPackageContract | null,
  latestReceipt: null as AcceptanceReceiptContract | null,
  isDraftPreviewActive: false,
  isDraftStale: false,
  staged2dDiff: null as Staged2DDiffSummary | null,
  staged3dDiff: null as Staged3DDiffSummary | null,
  manualDirty2d: false,
  manualDirty3d: false,
  reviewDrawerOpen: false,
  draftBusyAction: null as string | null,
  draftError: null as string | null,
};

type SetState<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function createDraftWorkspaceSlice<T extends DraftWorkspaceSlice>(
  set: SetState<T>,
): DraftWorkspaceSlice {
  return {
    ...INITIAL_DRAFT_WORKSPACE_STATE,
    setActiveDraft: (activeDraft) =>
      set({
        activeDraft,
        isDraftStale: activeDraft?.status === "STALE",
        ...(activeDraft === null ? { isDraftPreviewActive: false } : {}),
      } as Partial<T>),
    setActiveReviewPackage: (activeReviewPackage) =>
      set({ activeReviewPackage } as Partial<T>),
    setLatestReceipt: (latestReceipt) => set({ latestReceipt } as Partial<T>),
    setIsDraftPreviewActive: (isDraftPreviewActive) =>
      set({ isDraftPreviewActive } as Partial<T>),
    setIsDraftStale: (isDraftStale) => set({ isDraftStale } as Partial<T>),
    setStaged2dDiff: (staged2dDiff) => set({ staged2dDiff } as Partial<T>),
    setStaged3dDiff: (staged3dDiff) => set({ staged3dDiff } as Partial<T>),
    setManualDirty2d: (manualDirty2d) => set({ manualDirty2d } as Partial<T>),
    setManualDirty3d: (manualDirty3d) => set({ manualDirty3d } as Partial<T>),
    setReviewDrawerOpen: (reviewDrawerOpen) =>
      set({ reviewDrawerOpen } as Partial<T>),
    setDraftBusyAction: (draftBusyAction) =>
      set({ draftBusyAction } as Partial<T>),
    setDraftError: (draftError) => set({ draftError } as Partial<T>),
    resetDraftWorkspace: () =>
      set({ ...INITIAL_DRAFT_WORKSPACE_STATE } as Partial<T>),
  };
}
