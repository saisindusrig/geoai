import { describe, expect, it } from "vitest";
import {
  documentFromGeometrySpec,
  estimateDocument,
  expandOccurrencePatterns,
  findExpandedComponentById,
} from "@/lib/editable-model";
import type { Project } from "@/lib/types";

const project: Project = {
  id: 7,
  name: "Bridge",
  project_type: "bridge",
  status: "designed",
  units: "metric",
  location_name: "Bengaluru",
  center_lat: 12.97,
  center_lng: 77.59,
  boundary_geojson: null,
  alignment_geojson: null,
  folder_id: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  disclaimer: "Concept only",
};

describe("editable model documents", () => {
  it("keeps excluded visual concept quantities unknown", () => {
    const document = documentFromGeometrySpec(project, 12, {
      objects: [{ kind: "box", name: "Slab", layer: "slab", size: [5, 3, .2], center: [0, 0, 3] }],
    });
    document.components[0].quantity = { included: false };
    expect(estimateDocument(document)).toBeNull();
  });
  it("creates stable semantic components from generated geometry", () => {
    const document = documentFromGeometrySpec(project, 12, {
      frame: "local_meters",
      objects: [
        { kind: "box", name: "Deck", layer: "deck", size: [20, 8, 1], center: [0, 0, 5] },
        { kind: "box", name: "Deck", layer: "deck", size: [20, 1, 1], center: [0, 4, 6] },
      ],
    });
    expect(document.components.map((item) => item.id)).toEqual(["deck-deck", "deck-deck-2"]);
    expect(document.origin).toMatchObject({ lng: 77.59, lat: 12.97 });
  });

  it("previews estimate impacts from component transforms", () => {
    const document = documentFromGeometrySpec(project, 12, {
      objects: [{ kind: "box", name: "Deck", layer: "deck", size: [10, 5, 1], center: [0, 0, 0] }],
    });
    document.components[0].transform.scale = [2, 1, 1];
    const impact = estimateDocument(document);
    expect(impact?.quantities.concrete_m3).toBe(100);
    expect(impact?.total_cost_estimate).toBeGreaterThan(0);
  });
});

it('retains XYZ box rotations in a geometry spec instead of silently reducing tilt to yaw',()=>{
 const doc=documentFromGeometrySpec(project,12,{objects:[{kind:'box',name:'Tilted beam',layer:'beam',size:[5,.3,.45],center:[0,0,3],rotation_z_deg:30,rotation_deg:[10,20,30]}]});
 expect(doc.components[0].transform.rotation_deg).toEqual([10,20,30]);
});

it("handles missing universal.geometry and reports unknown_quantity_component_ids instead of summing to 0", () => {
  const doc = documentFromGeometrySpec(project, 12, {
    objects: [
      { kind: "box", name: "Pavement", layer: "road", size: [14, 25, 0.62], center: [0, 0, 0.31] },
      { kind: "box", name: "Unmeasured Beam", layer: "beams", size: [1, 1, 1], center: [0, 0, 3] },
      { kind: "box", name: "No Qty", layer: "columns", size: [0.5, 0.5, 3], center: [2, 0, 1.5] },
    ],
  });
  // Universal without geometry (previously crashed on component.universal.geometry.profile)
  (doc.components[0] as unknown as Record<string, unknown>).universal = {
    material: { family: "asphalt" },
    quantities: { volume_m3: 217, included: true },
  };
  // Universal with missing mass_kg for steel
  (doc.components[1] as unknown as Record<string, unknown>).universal = {
    material: { family: "steel" },
    quantities: { included: true },
  };
  // Universal with missing quantities block entirely
  (doc.components[2] as unknown as Record<string, unknown>).universal = {
    material: { family: "concrete" },
  };

  const impact = estimateDocument(doc);
  expect(impact).not.toBeNull();
  expect(impact?.quantities.asphalt_m3).toBe(217);
  expect(impact?.unknown_quantity_component_ids).toEqual([
    doc.components[1].id,
    doc.components[2].id,
  ]);
});

it("resolves a single 50k-pattern occurrence via findExpandedComponentById in < 5 ms matching expandOccurrencePatterns", () => {
  const doc = documentFromGeometrySpec(project, 12, {
    objects: [{ kind: "box", name: "Deck", layer: "deck", size: [10, 5, 1], center: [0, 0, 0] }],
  });
  doc.type_definitions = {
    bolt_m20: {
      type_id: "bolt_m20",
      name: "M20 Bolt",
      category: "bolts_fasteners",
      geometry: { kind: "cylinder", start: [0, 0, 0], end: [0, 0, 0.08], radius_m: 0.02 },
      material: { name: "Steel", color: "#64748B", roughness: 0.4, metalness: 0.8 },
    },
  };
  doc.occurrence_patterns = [
    {
      pattern_id: "pat_50k",
      type_id: "bolt_m20",
      kind: "grid",
      count: 50000,
      grid: { rows: 250, cols: 200, pitch_x_m: 0.2, pitch_y_m: 0.2 },
      base_transform: { position: [0, 0, 1], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
    },
  ];
  doc.overrides = {
    "occ::pat_50k::34567": { locked: true, name: "Anchor Bolt 34567" },
  };

  const t0 = performance.now();
  const single = findExpandedComponentById(doc, "occ::pat_50k::34567");
  const dt = performance.now() - t0;

  expect(single).not.toBeNull();
  expect(single?.id).toBe("occ::pat_50k::34567");
  expect(single?.name).toBe("Anchor Bolt 34567");
  expect(single?.locked).toBe(true);
  expect(dt).toBeLessThan(5);

  const missing = findExpandedComponentById(doc, "occ::pat_50k::99999");
  expect(missing).toBeNull();

  // Parity with expandOccurrencePatterns on small count
  doc.occurrence_patterns[0].count = 20;
  const full = expandOccurrencePatterns(doc);
  expect(findExpandedComponentById(doc, "occ::pat_50k::12")).toEqual(
    full.find((c) => c.id === "occ::pat_50k::12"),
  );
});
