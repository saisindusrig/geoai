import type { StandardsImpactItemContract } from "@/lib/generated/stage1";

export interface StandardsUpdateSlice {
  standardsImpacts: StandardsImpactItemContract[];
  standardsBannerDismissed: boolean;
  standardsChecking: boolean;
  standardsOfflineFallback: boolean;
  standardsLastCheckedAt: string | null;
  standardsError: string | null;
  setStandardsImpacts: (
    impacts: StandardsImpactItemContract[],
    meta?: { checkedAt?: string | null },
  ) => void;
  upsertStandardsImpact: (impact: StandardsImpactItemContract) => void;
  dismissStandardsBanner: () => void;
  reopenStandardsBanner: () => void;
  setStandardsChecking: (checking: boolean) => void;
  setStandardsError: (error: string | null) => void;
  resetStandardsUpdate: () => void;
}

export const INITIAL_STANDARDS_UPDATE_STATE = {
  standardsImpacts: [] as StandardsImpactItemContract[],
  standardsBannerDismissed: false,
  standardsChecking: false,
  standardsOfflineFallback: false,
  standardsLastCheckedAt: null as string | null,
  standardsError: null as string | null,
};

type SetState<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function createStandardsUpdateSlice<T extends StandardsUpdateSlice>(
  set: SetState<T>,
): StandardsUpdateSlice {
  return {
    ...INITIAL_STANDARDS_UPDATE_STATE,
    setStandardsImpacts: (impacts, meta) =>
      set({
        standardsImpacts: [...impacts],
        standardsOfflineFallback: impacts.some((i) => Boolean(i.offlineFallback)),
        standardsBannerDismissed: false,
        standardsError: null,
        ...(meta?.checkedAt !== undefined
          ? { standardsLastCheckedAt: meta.checkedAt }
          : { standardsLastCheckedAt: new Date().toISOString() }),
      } as Partial<T>),
    upsertStandardsImpact: (impact) =>
      set((s) => {
        const idx = s.standardsImpacts.findIndex(
          (item) =>
            item.sourceKey === impact.sourceKey &&
            item.jurisdiction === impact.jurisdiction,
        );
        const next =
          idx >= 0
            ? s.standardsImpacts.map((item, i) => (i === idx ? impact : item))
            : [...s.standardsImpacts, impact];
        return {
          standardsImpacts: next,
          standardsOfflineFallback: next.some((i) => Boolean(i.offlineFallback)),
          standardsBannerDismissed: false,
          standardsError: null,
          standardsLastCheckedAt: new Date().toISOString(),
        } as Partial<T>;
      }),
    dismissStandardsBanner: () =>
      set({ standardsBannerDismissed: true } as Partial<T>),
    reopenStandardsBanner: () =>
      set({ standardsBannerDismissed: false } as Partial<T>),
    setStandardsChecking: (standardsChecking) =>
      set({ standardsChecking } as Partial<T>),
    setStandardsError: (standardsError) =>
      set({ standardsError, standardsChecking: false } as Partial<T>),
    resetStandardsUpdate: () =>
      set({ ...INITIAL_STANDARDS_UPDATE_STATE } as Partial<T>),
  };
}
