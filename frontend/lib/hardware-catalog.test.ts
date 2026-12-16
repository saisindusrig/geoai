import { describe, expect, it } from "vitest";
import {
  buildHardwareComponent,
  HARDWARE_CATALOG_ITEMS,
  HARDWARE_FAMILIES,
  syncUniversalComponentEdits,
} from "./hardware-catalog";
import {
  generateBoltedPlateAssembly,
  generateHardwareArray,
  regenerateBoltedPlateAssembliesInDoc,
  replaceHardwareVariant,
} from "./hardware-assemblies";
import { estimateDocument } from "./editable-model";
import { LOCAL_SANDBOX_PROJECT_ID, parseSandboxPayload, sandboxPayload } from "./local-sandbox";
import type { EditableModelDocument } from "./types";

describe("hardware-catalog & assemblies", () => {
  it("exposes all 7 hardware families and 23 catalog SKUs", () => {
    expect(HARDWARE_FAMILIES).toHaveLength(7);
    expect(HARDWARE_CATALOG_ITEMS).toHaveLength(23);
  });

  it("builds a complete 2x2 bolted plate assembly and regenerates with stable IDs after manual edits", () => {
    const gen = generateBoltedPlateAssembly({
      assemblyId: "asm-unit-1",
      plateVariantId: "300x300x16-2x2",
      boltVariantId: "M20x70-10.9",
      originM: [1, 2, 0.5],
    });
    expect(gen.summary.counts).toEqual({ plate: 1, bolt: 4, washer: 8, nut: 4 });
    expect(gen.components).toHaveLength(17);

    const doc: EditableModelDocument = {
      schema_version: 1,
      project_id: LOCAL_SANDBOX_PROJECT_ID,
      scenario_id: 0,
      project_type: "building",
      units: "metric",
      origin: { lng: 77.59, lat: 12.97, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: gen.components,
    };

    // Move plate & edit width -> marks custom and bumps revision on regeneration
    const movedPlate = structuredClone(doc.components[0]);
    movedPlate.transform.position = [4, 5, 1];
    movedPlate.universal!.geometry.width_mm = 360;
    doc.components[0] = syncUniversalComponentEdits(movedPlate);
    expect(doc.components[0].universal!.geometry.dimension_source).toBe("custom");
    expect(doc.components[0].universal!.engineering.source_type).toBe("custom");

    // Save & reopen through local-sandbox serialization
    const raw = JSON.stringify(sandboxPayload(doc, "grid"));
    const reopened = parseSandboxPayload(JSON.parse(raw));
    expect(reopened.document.components[0].universal?.geometry.width_mm).toBe(360);

    const regen = regenerateBoltedPlateAssembliesInDoc(reopened.document);
    expect(regen.components.map((c) => c.id)).toEqual(gen.components.map((c) => c.id));
    expect(regen.components[0].universal?.identity.revision).toBe(2);

    const impact = estimateDocument(regen);
    expect(impact?.quantities.steel_kg).toBeGreaterThan(10);
  });

  it("supports array placement and variant replacement", () => {
    const arr = generateHardwareArray({
      arrayId: "arr-1",
      catalogId: "hw.anchor.chemical_stud",
      variantId: "M16x190-CHEM",
      rows: 2,
      cols: 2,
      spacingXM: 0.2,
      spacingYM: 0.2,
    });
    expect(arr).toHaveLength(4);
    const updated = replaceHardwareVariant(arr[0], { newVariantId: "M20x260-CHEM" });
    expect(updated.id).toBe(arr[0].id);
    expect(updated.universal?.identity.variant).toBe("M20x260-CHEM");
    expect(updated.universal?.identity.revision).toBe(2);

    const single = buildHardwareComponent({
      catalogId: "hw.screw.wood_csk",
      componentId: "screw-1",
      customDimensions: { length_mm: 85 },
    });
    expect(single.universal?.geometry.dimension_source).toBe("custom");
  });
});
