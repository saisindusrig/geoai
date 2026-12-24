import * as THREE from "three";
import { api } from "@/lib/api";
import { validateCadMesh } from "@/lib/cad-mesh";
import type { EditableModelComponent } from "./types";
import type { UniversalComponentData } from "./universal-component";

type Detail = "detailed" | "simplified" | "metrics";
type Evaluation = NonNullable<UniversalComponentData["cad"]>;
type Result = Evaluation & { mesh?: unknown };
type Entry = {
  geometry?: THREE.BufferGeometry;
  metrics: Evaluation;
  positions?: Float32Array;
  indices?: Uint32Array;
  refCount: number;
  lastAccessed: number;
  byteLength: number;
};

type MaterialEntry = {
  material: THREE.Material;
  refCount: number;
  lastAccessed: number;
};

type TextureEntry = {
  texture: THREE.Texture;
  refCount: number;
  lastAccessed: number;
};

const MAX_CACHE_ENTRIES = 512;
const MAX_CACHE_BYTES = 128 * 1024 * 1024;
const MAX_MATERIAL_ENTRIES = 256;
const MAX_TEXTURE_ENTRIES = 128;

const cache = new Map<string, Entry>();
const materialCache = new Map<string, MaterialEntry>();
const textureCache = new Map<string, TextureEntry>();
const pending = new Map<string, Promise<void>>();
let bytes = 0;
let accessTick = 0;

export function nativeKey(c: EditableModelComponent, detail: Detail) {
  const u = c.universal;
  if (!u?.geometry || !u.identity) return "";
  const { centerline_m, shell_grid, elevation_grid } = u.geometry;
  const origin = (centerline_m && !u.identity.catalog_id?.startsWith("det.")) || shell_grid || elevation_grid
    ? (u.placement?.position_m ?? null)
    : null;
  const dimensions = { ...u.geometry, ports: undefined, bar_mark: undefined,
    analytical_node_i: undefined, analytical_node_j: undefined, floor_index: undefined, room_name: undefined };
  return JSON.stringify([detail, u.identity.catalog_id, u.identity.variant, u.bim?.ifc_entity, dimensions,
    origin, c.geometry, c.transform?.scale]);
}

function pack(result: Result): Entry {
  const { mesh, ...metrics } = result;
  if (!mesh) return { metrics, refCount: 0, lastAccessed: ++accessTick, byteLength: 0 };
  const { positions, triangles } = validateCadMesh(mesh);
  const posArr = new Float32Array(positions.flat());
  const idxArr = new Uint32Array(triangles.flat());
  return {
    metrics,
    positions: posArr,
    indices: idxArr,
    refCount: 0,
    lastAccessed: ++accessTick,
    byteLength: posArr.byteLength + idxArr.byteLength,
  };
}

function disposeEntry(key: string, entry: Entry) {
  bytes = Math.max(0, bytes - entry.byteLength);
  const geom = entry.geometry as (THREE.BufferGeometry & { disposeBoundsTree?: () => void }) | undefined;
  if (geom) {
    geom.disposeBoundsTree?.();
    geom.dispose();
  }
  cache.delete(key);
}

function evictLruEntries() {
  if (cache.size <= MAX_CACHE_ENTRIES && bytes <= MAX_CACHE_BYTES) return;
  // Pass 1: Evict oldest unreferenced entries (refCount <= 0)
  for (const [k, entry] of cache.entries()) {
    if (cache.size <= MAX_CACHE_ENTRIES && bytes <= MAX_CACHE_BYTES) return;
    if (entry.refCount <= 0) {
      disposeEntry(k, entry);
    }
  }
  // Pass 2: Hard-cap fallback if still above byte limit
  while (bytes > MAX_CACHE_BYTES && cache.size > 0) {
    const oldest = cache.keys().next().value;
    if (!oldest) break;
    disposeEntry(oldest, cache.get(oldest)!);
  }
}

function store(key: string, entry: Entry) {
  const existing = cache.get(key);
  if (existing) {
    entry.refCount = existing.refCount;
    bytes = Math.max(0, bytes - existing.byteLength);
    existing.geometry?.dispose();
    cache.delete(key);
  }
  entry.lastAccessed = ++accessTick;
  cache.set(key, entry);
  bytes += entry.byteLength;
  evictLruEntries();
}

export function retainNativeGeometry(c: EditableModelComponent, detail: Detail): THREE.BufferGeometry | null {
  const key = nativeKey(c, detail);
  if (!key) return null;
  const geom = nativeGeometry(c, detail);
  const entry = cache.get(key);
  if (entry) {
    entry.refCount += 1;
    entry.lastAccessed = ++accessTick;
    // Refresh Map insertion order for O(1) LRU
    cache.delete(key);
    cache.set(key, entry);
  }
  return geom;
}

export function releaseNativeGeometry(keyOrComponent: string | EditableModelComponent, detail: Detail = "detailed"): void {
  const key = typeof keyOrComponent === "string" ? keyOrComponent : nativeKey(keyOrComponent, detail);
  if (!key) return;
  const entry = cache.get(key);
  if (!entry) return;
  entry.refCount = Math.max(0, entry.refCount - 1);
  entry.lastAccessed = ++accessTick;
  evictLruEntries();
}

export function retainSharedMaterial<T extends THREE.Material>(key: string, factory: () => T): T {
  const existing = materialCache.get(key);
  if (existing) {
    existing.refCount += 1;
    existing.lastAccessed = ++accessTick;
    materialCache.delete(key);
    materialCache.set(key, existing);
    return existing.material as T;
  }
  const mat = factory();
  materialCache.set(key, { material: mat, refCount: 1, lastAccessed: ++accessTick });
  if (materialCache.size > MAX_MATERIAL_ENTRIES) {
    for (const [k, v] of materialCache.entries()) {
      if (materialCache.size <= MAX_MATERIAL_ENTRIES) break;
      if (v.refCount <= 0) {
        v.material.dispose();
        materialCache.delete(k);
      }
    }
  }
  return mat;
}

export function releaseSharedMaterial(key: string): void {
  const entry = materialCache.get(key);
  if (!entry) return;
  entry.refCount = Math.max(0, entry.refCount - 1);
  entry.lastAccessed = ++accessTick;
  if (materialCache.size > MAX_MATERIAL_ENTRIES && entry.refCount <= 0) {
    entry.material.dispose();
    materialCache.delete(key);
  }
}

export function retainSharedTexture<T extends THREE.Texture>(key: string, factory: () => T): T {
  const existing = textureCache.get(key);
  if (existing) {
    existing.refCount += 1;
    existing.lastAccessed = ++accessTick;
    textureCache.delete(key);
    textureCache.set(key, existing);
    return existing.texture as T;
  }
  const texture = factory();
  textureCache.set(key, { texture, refCount: 1, lastAccessed: ++accessTick });
  if (textureCache.size > MAX_TEXTURE_ENTRIES) {
    for (const [k, v] of textureCache.entries()) {
      if (textureCache.size <= MAX_TEXTURE_ENTRIES) break;
      if (v.refCount <= 0) {
        v.texture.dispose();
        textureCache.delete(k);
      }
    }
  }
  return texture;
}

export function releaseSharedTexture(key: string): void {
  const entry = textureCache.get(key);
  if (!entry) return;
  entry.refCount = Math.max(0, entry.refCount - 1);
  entry.lastAccessed = ++accessTick;
  if (textureCache.size > MAX_TEXTURE_ENTRIES && entry.refCount <= 0) {
    entry.texture.dispose();
    textureCache.delete(key);
  }
}

export function disposeUnusedNativeCache(): void {
  for (const [k, entry] of [...cache.entries()]) {
    if (entry.refCount <= 0) disposeEntry(k, entry);
  }
  for (const [k, entry] of [...materialCache.entries()]) {
    if (entry.refCount <= 0) {
      entry.material.dispose();
      materialCache.delete(k);
    }
  }
  for (const [k, entry] of [...textureCache.entries()]) {
    if (entry.refCount <= 0) {
      entry.texture.dispose();
      textureCache.delete(k);
    }
  }
}

export function getNativeCacheStats() {
  return {
    geometryEntries: cache.size,
    geometryBytes: bytes,
    materialEntries: materialCache.size,
    textureEntries: textureCache.size,
  };
}

export async function loadNativeGeometry(components: EditableModelComponent[], detail: Detail = "detailed") {
  const wanted = new Map<string, EditableModelComponent>();
  for (const c of components) {
    const key = c.universal ? nativeKey(c, detail) : "";
    if (key) wanted.set(key, c);
  }
  const keys = Array.from(wanted.keys());
  for (let i = 0; i < keys.length; i += 16) {
    const batch = keys.slice(i, i + 16);
    const missing = batch.filter(key => !cache.has(key) && !pending.has(key));
    if (missing.length) {
      const request = api.post<Result[]>("/api/catalog/native-geometry", {
        detail,
        components: missing.map(key => {
          const { id, geometry, transform, universal } = wanted.get(key)!;
          const u = universal!;
          return { id, geometry, transform, universal: {
            identity: u.identity, geometry: u.geometry, bim: { ifc_entity: u.bim?.ifc_entity }, placement: { position_m: u.placement?.position_m ?? transform.position },
          }};
        }),
      }).then(results => {
        if (results.length !== missing.length) throw new Error("Incomplete geometry response");
        const entries = results.map(pack);
        entries.forEach((entry, index) => store(missing[index], entry));
      }).finally(() => missing.forEach(key => pending.delete(key)));
      missing.forEach(key => pending.set(key, request));
    }
    await Promise.all(batch.map(key => pending.get(key)));
  }
}

export function nativeGeometry(c: EditableModelComponent, detail: Detail) {
  if (!c.universal?.geometry) return null;
  const key = nativeKey(c, detail);
  if (!key) return null;
  const entry = cache.get(key);
  if (!entry?.positions || !entry.indices) return null;
  if (entry.geometry) return entry.geometry;
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(entry.positions, 3));
  geometry.setIndex(new THREE.BufferAttribute(entry.indices, 1));
  geometry.computeVertexNormals();
  geometry.userData.sharedHardware = true;
  entry.geometry = geometry;
  return geometry;
}

export function evaluatedComponent(c: EditableModelComponent, detail: Detail): EditableModelComponent {
  const u = c.universal;
  if (!u?.geometry || !u.quantities || !u.material) return c;
  const key = nativeKey(c, detail);
  const cad = key ? cache.get(key)?.metrics : undefined;
  if (!cad) return c;
  const volume = cad.volume_m3 * u.quantities.count;
  const placement = u.placement
    ? {
        ...u.placement,
        snap_points: (u.placement.snap_points ?? []).map(snap =>
          cad.anchors[snap.id] ? { ...snap, local_m: cad.anchors[snap.id] } : snap),
      }
    : u.placement;
  return { ...c, universal: { ...u, cad, placement, quantities: {
    ...u.quantities, length_m: cad.length_m ?? u.quantities.length_m, volume_m3: volume,
    mass_kg: volume * u.material.density_kg_m3, surface_area_m2: cad.surface_area_m2 * u.quantities.count,
  }}};
}

/** Refresh the local cuts on an editable copy. The server repeats this on exchange. */
export function syncHostedOpenings(components: EditableModelComponent[], removed: string[] = []) {
  const walls = new Map(components.filter(c =>
    ["masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel"].includes(c.universal?.geometry?.profile ?? "")
  ).map(c => [c.id, c]));
  if (!walls.size) return;
  const openings = new Map<string, Array<Record<string, unknown>>>();
  for (const c of components) {
    const u = c.universal;
    if (!u?.geometry || !["window_assembly", "door_assembly"].includes(u.geometry.profile)) continue;
    const wall = walls.get(u.connections?.host_component_id ?? "");
    if (!wall?.universal?.geometry) continue;
    const g = u.geometry;
    const host = wall.universal.geometry;
    const length = (host.length_mm ?? host.width_mm ?? 4000) / 1000;
    const height = (host.height_mm ?? 3000) / 1000;
    const w = Math.min(.9 * length, g.opening_width_m ?? (g.width_mm ?? 1000) / 1000);
    const h = Math.min(.92 * height, g.opening_height_m ?? (g.height_mm ?? 2100) / 1000);
    const sill = Math.max(0, Math.min(height - h, g.sill_height_m ?? 0));
    const [x, y, z] = wall.transform.position;
    const angle = wall.transform.rotation_deg[2] * Math.PI / 180;
    const pos = c.transform.position;
    const offset = (pos[0] - x) * Math.cos(angle) + (pos[1] - y) * Math.sin(angle);
    pos[2] = Number((z + (h - height) / 2 + sill).toFixed(4));
    if (u.placement) u.placement.position_m = [...pos];
    const list = openings.get(wall.id) ?? [];
    list.push({
      offset_m: Number(offset.toFixed(6)), component_id: c.id,
      kind: g.profile === "door_assembly" ? "door" : "window",
      width_m: Number(w.toFixed(3)), height_m: Number(h.toFixed(3)),
      sill_height_m: Number(sill.toFixed(3)), area_m2: Number((w * h).toFixed(4)),
    });
    openings.set(wall.id, list);
  }
  for (const [id, wall] of walls) {
    const u = wall.universal!;
    const g = u.geometry;
    const list = openings.get(id) ?? g.hosted_openings?.filter(op => !removed.includes(String(op.component_id)));
    if (!list || JSON.stringify(g.hosted_openings) === JSON.stringify(list)) continue;
    g.hosted_openings = list;
    const gross = (g.length_mm ?? g.width_mm ?? 4000) * (g.height_mm ?? 3000) / 1e6;
    g.net_area_m2 = Math.max(.05, Number((gross - list.reduce((area, op) => area + Number(op.area_m2 ?? 0), 0)).toFixed(4)));
    u.quantities.area_m2 = g.net_area_m2;
    delete u.cad;
    delete u.quantities.surface_area_m2;
    Object.assign(u.bim.properties, { GrossAreaM2: gross, NetAreaM2: g.net_area_m2, HostedOpeningsCount: list.length });
  }
}

export async function resolveNativeQuantities(components: EditableModelComponent[]) {
  syncHostedOpenings(components);
  const inputs = components.filter(c => Boolean(c.universal?.geometry && c.universal?.identity));
  const completed: EditableModelComponent[] = [];
  for (let i = 0; i < inputs.length; i += 128) {
    const batch = inputs.slice(i, i + 128);
    await loadNativeGeometry(batch, "metrics");
    for (const component of batch) {
      const resolved = evaluatedComponent(component, "metrics");
      if (resolved === component) throw new Error("Missing CAD result for " + component.id);
      completed.push(resolved);
    }
  }
  inputs.forEach((c, i) => { c.universal = completed[i].universal; });
}
