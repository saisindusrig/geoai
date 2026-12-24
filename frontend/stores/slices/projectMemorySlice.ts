import { api } from "@/lib/api";
import type { ConfirmAssumptionInput, MemoryView } from "@/lib/generated/stage1";

export interface ProjectMemorySlice {
  items: MemoryView[];
  loading: boolean;
  error: string | null;
  setMemoryItems: (items: MemoryView[]) => void;
  upsertMemoryItem: (item: MemoryView) => void;
  retractMemoryItem: (itemId: string, version: number) => void;
  confirmAssumption: (assumptionItemId: string, confirmedRequirement: MemoryView) => void;
  setMemoryLoading: (loading: boolean) => void;
  setMemoryError: (error: string | null) => void;
  resetProjectMemory: () => void;
  fetchProjectMemory: (projectId: number) => Promise<void>;
  submitRetractMemory: (
    projectId: number,
    itemId: string,
    version: number,
    expectedStatus?: MemoryView["status"],
  ) => Promise<MemoryView>;
  submitConfirmAssumption: (
    projectId: number,
    input: ConfirmAssumptionInput,
  ) => Promise<MemoryView>;
}

export const INITIAL_PROJECT_MEMORY_STATE = {
  items: [] as MemoryView[],
  loading: false,
  error: null as string | null,
};

type SetState<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function createProjectMemorySlice<T extends ProjectMemorySlice>(
  set: SetState<T>,
): ProjectMemorySlice {
  return {
    ...INITIAL_PROJECT_MEMORY_STATE,
    setMemoryItems: (items) => set({ items: [...items], error: null } as Partial<T>),
    upsertMemoryItem: (item) =>
      set((s) => {
        const idx = s.items.findIndex((existing) => existing.versionId === item.versionId);
        if (idx >= 0) {
          const next = [...s.items];
          next[idx] = item;
          return { items: next } as Partial<T>;
        }
        return { items: [...s.items, item] } as Partial<T>;
      }),
    retractMemoryItem: (itemId, version) =>
      set((s) => ({
        items: s.items.map((item) =>
          item.id === itemId && item.version === version
            ? { ...item, status: "RETRACTED" }
            : item,
        ),
      }) as Partial<T>),
    confirmAssumption: (assumptionItemId, confirmedRequirement) =>
      set((s) => {
        const updated = s.items.map((item) =>
          item.id === assumptionItemId &&
          (item.status === "PROPOSED" || item.status === "ACCEPTED")
            ? { ...item, status: "SUPERSEDED" as const }
            : item,
        );
        const exists = updated.some((i) => i.versionId === confirmedRequirement.versionId);
        return {
          items: exists ? updated : [...updated, confirmedRequirement],
        } as Partial<T>;
      }),
    setMemoryLoading: (loading) => set({ loading } as Partial<T>),
    setMemoryError: (error) => set({ error } as Partial<T>),
    resetProjectMemory: () => set({ ...INITIAL_PROJECT_MEMORY_STATE } as Partial<T>),
    fetchProjectMemory: async (projectId) => {
      set({ loading: true, error: null } as Partial<T>);
      try {
        const res = await api.get<{ items?: MemoryView[] }>(
          `/api/projects/${encodeURIComponent(String(projectId))}/memory`,
        );
        set({ items: Array.isArray(res?.items) ? res.items : [], loading: false, error: null } as Partial<T>);
      } catch (err) {
        set({
          loading: false,
          error: err instanceof Error ? err.message : "Could not load project memory.",
        } as Partial<T>);
      }
    },
    submitRetractMemory: async (projectId, itemId, version, expectedStatus = "ACCEPTED") => {
      const updated = await api.post<MemoryView>(
        `/api/projects/${encodeURIComponent(String(projectId))}/memory/${encodeURIComponent(itemId)}/versions/${version}/retract`,
        { expectedStatus },
      );
      set((s) => ({
        items: s.items.map((item) =>
          item.id === itemId && item.version === version ? updated : item,
        ),
        error: null,
      }) as Partial<T>);
      return updated;
    },
    submitConfirmAssumption: async (projectId, input) => {
      const confirmed = await api.post<MemoryView>(
        `/api/projects/${encodeURIComponent(String(projectId))}/memory/confirm-assumption`,
        input,
      );
      set((s) => {
        const updated = s.items.map((item) =>
          item.id === input.assumptionItemId &&
          item.version === input.assumptionVersion &&
          (item.status === "PROPOSED" || item.status === "ACCEPTED")
            ? { ...item, status: "SUPERSEDED" as const }
            : item,
        );
        const exists = updated.some((i) => i.versionId === confirmed.versionId);
        return {
          items: exists ? updated : [...updated, confirmed],
          error: null,
        } as Partial<T>;
      });
      return confirmed;
    },
  };
}
