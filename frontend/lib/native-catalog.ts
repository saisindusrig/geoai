import * as THREE from "three";
import { api } from "@/lib/api";
import { validateCadMesh } from "@/lib/cad-mesh";
import type { EditableModelComponent } from "./types";
import type { UniversalComponentData } from "./universal-component";

type Detail = "detailed" | "simplified" | "metrics";
type Evaluation = NonNullable<UniversalComponentData["cad"]>;
type Result = Evaluation & { mesh?: unknown };
type Entry = { geometry?: THREE.BufferGeometry; metrics: Evaluation; positions?: Float32Array; indices?: Uint32Array };

const cache = new Map<string, Entry>();
const pending = new Map<string, Promise<void>>();
let bytes = 0;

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
  if (!mesh) return { metrics };
  const { positions, triangles } = validateCadMesh(mesh);
  return { metrics, positions: new Float32Array(positions.flat()), indices: new Uint32Array(triangles.flat()) };
}

function store(key: string, entry: Entry) {
  cache.set(key, entry);
  bytes += (entry.positions?.byteLength ?? 0) + (entry.indices?.byteLength ?? 0);
  while (cache.size > 512 || bytes > 128 * 1024 * 1024) {
    const first = cache.keys().next().value;
    if (!first) break;
    const old = cache.get(first)!;
    bytes -= (old.positions?.byteLength ?? 0) + (old.indices?.byteLength ?? 0);
    old.geometry?.dispose();
    cache.delete(first);
  }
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
