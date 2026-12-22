// @vitest-environment jsdom
import { describe, expect, it, vi, afterEach } from "vitest";
import { regenerateBoltedPlateAssembliesInDoc } from "./hardware-assemblies";
import { designElevationAt, sectionGeometry } from "./editor-analysis";
import { downloadReleaseArtifact } from "./project-events";
import type { EditableModelComponent, EditableModelDocument } from "./types";

function makePartialDoc(): EditableModelDocument {
  const partialComp = {
    id: "comp-partial-1",
    name: "Partial Universal Column",
    category: "columns",
    visible: true,
    geometry: { kind: "box", size: [0.4, 0.4, 3.0] },
    transform: { position: [0, 0, 1.5], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
    material: { name: "M30", color: "#94a3b8" },
    universal: {
      identity: { component_id: "comp-partial-1", catalog_id: "str_rcc_column", variant: "RCC-COL-400X400" },
      geometry: { profile: "rcc_column" },
      // Intentionally omit material, placement, connections, construction, quantities, bim, cad
    },
  } as unknown as EditableModelComponent;

  const minimalComp = {
    id: "comp-minimal-2",
    name: "No Universal Slab",
    category: "slabs",
    visible: true,
    geometry: { kind: "box", size: [6, 6, 0.2] },
    transform: { position: [0, 0, 3.0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
    material: { name: "M30", color: "#cbd5e1" },
  } as unknown as EditableModelComponent;

  return {
    schema_version: 1,
    project_id: 1,
    scenario_id: 1,
    project_type: "building",
    units: "metric",
    origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
    generator_parameters: {},
    components: [partialComp, minimalComp],
    metadata: {},
  } as EditableModelDocument;
}

describe("null-safety on partial/missing universal component payloads", () => {
  it("regenerateBoltedPlateAssembliesInDoc does not throw on partial universal", () => {
    const doc = makePartialDoc();
    expect(() => regenerateBoltedPlateAssembliesInDoc(doc)).not.toThrow();
    expect(regenerateBoltedPlateAssembliesInDoc(doc).components).toHaveLength(2);
  });

  it("sectionGeometry and designElevationAt handle partial universal without throwing", () => {
    const doc = makePartialDoc();
    expect(() => sectionGeometry(doc, 0, 0, 0)).not.toThrow();
    expect(() => designElevationAt(doc, 0, 0)).not.toThrow();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("downloadReleaseArtifact honors Content-Disposition filename for multi-part DSTV zip bundles", async () => {
    const clicked: string[] = [];
    const origCreate = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const el = origCreate(tag);
      if (tag.toLowerCase() === "a") {
        vi.spyOn(el as HTMLAnchorElement, "click").mockImplementation(() => {
          clicked.push((el as HTMLAnchorElement).download);
        });
      }
      return el;
    });
    const origCreateUrl = URL.createObjectURL;
    const origRevokeUrl = URL.revokeObjectURL;
    Object.defineProperty(URL, "createObjectURL", { configurable: true, writable: true, value: vi.fn(() => "blob:mock-1") });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, writable: true, value: vi.fn() });
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(new Uint8Array([0x50, 0x4b, 0x03, 0x04]), {
        status: 200,
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition": 'attachment; filename="hangar_r4_dstv_bundle.zip"',
        },
      }),
    );

    try {
      await downloadReleaseArtifact("/api/projects/1/exports/model.nc1?revision_id=4", "project_1_r4.nc1");
      expect(clicked).toEqual(["hangar_r4_dstv_bundle.zip"]);
    } finally {
      Object.defineProperty(URL, "createObjectURL", { configurable: true, writable: true, value: origCreateUrl });
      Object.defineProperty(URL, "revokeObjectURL", { configurable: true, writable: true, value: origRevokeUrl });
    }
  });

  it("downloadReleaseArtifact switches .nc1 fallback to .zip when Content-Type is application/zip without Content-Disposition", async () => {
    const clicked: string[] = [];
    const origCreate = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const el = origCreate(tag);
      if (tag.toLowerCase() === "a") {
        vi.spyOn(el as HTMLAnchorElement, "click").mockImplementation(() => {
          clicked.push((el as HTMLAnchorElement).download);
        });
      }
      return el;
    });
    const origCreateUrl = URL.createObjectURL;
    const origRevokeUrl = URL.revokeObjectURL;
    Object.defineProperty(URL, "createObjectURL", { configurable: true, writable: true, value: vi.fn(() => "blob:mock-2") });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, writable: true, value: vi.fn() });
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(new Uint8Array([0x50, 0x4b, 0x03, 0x04]), {
        status: 200,
        headers: { "Content-Type": "application/zip" },
      }),
    );

    try {
      await downloadReleaseArtifact("/api/projects/1/exports/model.nc1?revision_id=4", "project_1_r4.nc1");
      expect(clicked).toEqual(["project_1_r4.zip"]);
    } finally {
      Object.defineProperty(URL, "createObjectURL", { configurable: true, writable: true, value: origCreateUrl });
      Object.defineProperty(URL, "revokeObjectURL", { configurable: true, writable: true, value: origRevokeUrl });
    }
  });
});
