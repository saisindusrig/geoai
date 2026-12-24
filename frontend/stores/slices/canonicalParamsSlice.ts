import type { StudioId, StudioJurisdiction } from "@/lib/site-assistant";

export interface CanonicalParamsSlice {
  paramsByStudio: Record<StudioId, Record<string, unknown>>;
  briefText: string;
  jurisdiction: StudioJurisdiction;
  setStudioParam: (studio: StudioId, key: string, value: unknown) => void;
  setStudioParamsBulk: (studio: StudioId, params: Record<string, unknown>) => void;
  setBriefText: (briefText: string) => void;
  setCanonicalJurisdiction: (jurisdiction: StudioJurisdiction) => void;
  resetCanonicalParams: () => void;
}

export const INITIAL_PARAMS_BY_STUDIO: Record<StudioId, Record<string, unknown>> = {
  architecture: {},
  structural: {},
  mepf: {},
  civil: {},
};

export const INITIAL_CANONICAL_PARAMS_STATE = {
  paramsByStudio: {
    architecture: {},
    structural: {},
    mepf: {},
    civil: {},
  } as Record<StudioId, Record<string, unknown>>,
  briefText: "",
  jurisdiction: "IN" as StudioJurisdiction,
};

type SetState<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function createCanonicalParamsSlice<T extends CanonicalParamsSlice>(
  set: SetState<T>,
): CanonicalParamsSlice {
  return {
    ...INITIAL_CANONICAL_PARAMS_STATE,
    setStudioParam: (studio, key, value) =>
      set((s) => ({
        paramsByStudio: {
          ...s.paramsByStudio,
          [studio]: {
            ...(s.paramsByStudio[studio] ?? {}),
            [key]: value,
          },
        },
      }) as Partial<T>),
    setStudioParamsBulk: (studio, params) =>
      set((s) => ({
        paramsByStudio: {
          ...s.paramsByStudio,
          [studio]: {
            ...(s.paramsByStudio[studio] ?? {}),
            ...params,
          },
        },
      }) as Partial<T>),
    setBriefText: (briefText) => set({ briefText } as Partial<T>),
    setCanonicalJurisdiction: (jurisdiction) => set({ jurisdiction } as Partial<T>),
    resetCanonicalParams: () =>
      set({
        paramsByStudio: {
          architecture: {},
          structural: {},
          mepf: {},
          civil: {},
        },
        briefText: "",
        jurisdiction: "IN",
      } as Partial<T>),
  };
}
