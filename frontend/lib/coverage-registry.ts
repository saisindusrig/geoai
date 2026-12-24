import registryData from "./coverage-registry.generated.json";

export interface CoverageRegistrySummary {
  master_structures_count: number;
  master_categories_count: number;
  component_groups_count: number;
  component_collections_count: number;
  component_sub_items_count: number;
  asset_catalog_count: number;
  asset_catalog_supports_generation_count: number;
  archetypes_count: number;
  total_registry_entries: number;
  status_counts: Record<string, number>;
}

export interface CoverageRegistryEntry {
  registry_id: string;
  source_document:
    | "master_structures"
    | "component_list"
    | "asset_catalog"
    | "universal_compiler_archetypes";
  raw_label: string;
  canonical_name: string;
  discipline: string;
  family: string;
  implementation_status: string;
  duplicate_of: string | null;
  code_refs: string[];
  target_plan: string;
  lod_range: [number, number];
  category_number?: number;
  category_title?: string;
  collection_number?: number;
  collection_title?: string;
  group_label?: string;
  sub_items?: string[];
  sub_item_count?: number;
  asset_id?: string;
  supports_generation?: boolean;
  archetype?: string;
  project_type?: string;
}

export interface CoverageRegistryFilter {
  query?: string;
  sourceDocument?: string;
  discipline?: string;
  status?: string;
  targetPlan?: string;
  limit?: number;
}

export const COVERAGE_REGISTRY_SUMMARY = registryData.summary as CoverageRegistrySummary;
export const COVERAGE_REGISTRY_ENTRIES = registryData.entries as unknown as CoverageRegistryEntry[];

export function searchCoverageRegistry(filter: CoverageRegistryFilter = {}): CoverageRegistryEntry[] {
  const {
    query = "",
    sourceDocument,
    discipline,
    status,
    targetPlan,
    limit = 200,
  } = filter;
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const results: CoverageRegistryEntry[] = [];

  for (const item of COVERAGE_REGISTRY_ENTRIES) {
    if (sourceDocument && item.source_document !== sourceDocument) continue;
    if (discipline && item.discipline !== discipline) continue;
    if (status && item.implementation_status !== status) continue;
    if (targetPlan && item.target_plan !== targetPlan) continue;
    if (tokens.length > 0) {
      const haystack = [
        item.registry_id,
        item.raw_label,
        item.canonical_name,
        item.category_title,
        item.collection_title,
        item.group_label,
        ...(item.sub_items ?? []),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!tokens.every((t) => haystack.includes(t))) continue;
    }
    results.push(item);
    if (results.length >= limit) break;
  }

  return results;
}
