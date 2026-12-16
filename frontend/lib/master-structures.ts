import masterJson from "./master-structures.generated.json";

export interface MasterStructureCategory {
  category_number: number;
  title: string;
  count: number;
}

export interface MasterStructureItem {
  registry_id: string;
  category_number: number;
  category_title: string;
  label: string;
  canonical_name: string;
  sub_heading?: string | null;
  discipline: string;
  implementation_status: string;
  duplicate_of?: string | null;
}

const raw = masterJson as unknown as {
  total_entries: number;
  categories: MasterStructureCategory[];
  items: MasterStructureItem[];
};

export const MASTER_STRUCTURE_TOTAL = raw.total_entries;
export const MASTER_STRUCTURE_CATEGORIES = raw.categories;
export const MASTER_STRUCTURE_ITEMS = raw.items;

export function searchMasterStructures(opts?: {
  categoryNumber?: number | null;
  query?: string;
  limit?: number;
}): MasterStructureItem[] {
  const tokens = (opts?.query ?? "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  const cat = opts?.categoryNumber ?? null;
  const limit = opts?.limit ?? 60;
  return MASTER_STRUCTURE_ITEMS.filter((it) => {
    if (cat != null && it.category_number !== cat) return false;
    if (!tokens.length) return true;
    const hay = `${it.registry_id} ${it.label} ${it.category_title} ${it.sub_heading ?? ""}`.toLowerCase();
    return tokens.every((t) => hay.includes(t));
  }).slice(0, limit);
}
