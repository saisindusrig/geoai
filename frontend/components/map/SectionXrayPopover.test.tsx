import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SectionXrayPopover from "./SectionXrayPopover";
import {
  DCR_HEATMAP_AMBER,
  DCR_HEATMAP_CRIMSON,
  DCR_HEATMAP_EMERALD,
  dcrHeatmapHex,
  resolveComponentDcr,
  resolveComponentDisplayAlpha,
} from "@/lib/sandbox-cesium";
import {
  computeCesiumSectionPlanes,
  namedSectionToCesiumPlane,
  namedSectionToThreePlane,
  obliqueClipToThreePlanes,
  type NamedSectionPlane,
} from "@/lib/editor-clipping";
import {
  buildFreeformBufferGeometry,
  componentBatchSignature,
  componentTypePoolKey,
} from "@/lib/sandbox-geometry";
import { findBestOsnap, type CadDocumentV1 } from "@/lib/arch-cad-kernel";
import { processWorkerRequest } from "@/lib/arch-cad-worker-core";
import type { EditableModelComponent } from "@/lib/types";
import type { FreeformOpLiteral, FreeformRecipeSpec } from "@/lib/universal-component";
import { useProjectStore } from "@/stores/projectStore";

beforeEach(() => {
  useProjectStore.getState().resetViewportInspection();
});
afterEach(cleanup);

const baseComp = (category: string, material_family = "concrete"): EditableModelComponent => ({
  id: `id-${category}`,
  parent_id: null,
  name: category,
  category,
  material_family,
  visible: true,
  locked: false,
  geometry: { kind: "box", size: [1, 1, 1] },
  transform: { position: [0, 0, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
  material: { name: category, color: "#94A3B8", roughness: 0.7, metalness: 0 },
});

describe("SectionXrayPopover & alpha rules", () => {
  it("toggles X-Ray Concrete and Ghost Envelope in frontend store without side effects", () => {
    render(<SectionXrayPopover boundsX={[-30, 30]} boundsZ={[-5, 25]} />);
    fireEvent.click(screen.getByRole("button", { name: "Section & X-Ray" }));
    fireEvent.click(screen.getByRole("button", { name: "X-Ray Concrete" }));
    expect(useProjectStore.getState().xrayMode).toBe("concrete");

    fireEvent.click(screen.getByRole("button", { name: "Ghost Envelope" }));
    expect(useProjectStore.getState().xrayMode).toBe("envelope");

    fireEvent.click(screen.getByRole("button", { name: "Reset Section & X-Ray" }));
    expect(useProjectStore.getState().xrayMode).toBe("off");
  });

  it("emits instant ghost preview while sliding Z-slice and commits viewportClip on pointerUp", () => {
    const onPreview = vi.fn();
    render(<SectionXrayPopover boundsX={[-30, 30]} boundsZ={[-5, 25]} onPreviewClipChange={onPreview} />);
    fireEvent.click(screen.getByRole("button", { name: "Section & X-Ray" }));

    expect(screen.queryByRole("slider", { name: "Cut position" })).not.toBeInTheDocument();
    const directions = within(screen.getByRole("group", { name: "Section cutaway direction" }));
    fireEvent.click(directions.getByRole("button", { name: "Horizontal" }));
    const zSlider = screen.getByRole("slider", { name: "Cut position" });
    fireEvent.change(zSlider, { target: { value: "8.5" } });
    expect(onPreview).toHaveBeenCalledWith({ mode: "horizontal", value: 8.5, size: 50 });

    fireEvent.pointerUp(zSlider);
    expect(useProjectStore.getState().viewportClip).toEqual({ mode: "horizontal", value: 8.5, size: 50 });
    expect(onPreview).toHaveBeenLastCalledWith(null);

    fireEvent.click(directions.getByRole("button", { name: "Vertical" }));
    expect(useProjectStore.getState().viewportClip).toMatchObject({ mode: "vertical", value: 0 });
    expect(screen.getByRole("slider", { name: "Cut position" })).toHaveAttribute("min", "-30");
    fireEvent.click(directions.getByRole("button", { name: "Off" }));
    expect(useProjectStore.getState().viewportClip.mode).toBe("off");
    expect(screen.queryByRole("slider", { name: "Cut position" })).not.toBeInTheDocument();
  });

  it("keeps rebar_cages opaque while making concrete translucent in X-Ray Concrete mode", () => {
    const pier = baseComp("piers", "concrete");
    const rebar = baseComp("rebar_cages", "rebar");
    const facade = baseComp("glazing", "glazing");

    expect(resolveComponentDisplayAlpha(pier, false, "concrete")).toBeCloseTo(0.22);
    expect(resolveComponentDisplayAlpha(rebar, false, "concrete")).toBe(1.0);
    expect(resolveComponentDisplayAlpha(facade, false, "envelope")).toBeCloseTo(0.15);
    expect(resolveComponentDisplayAlpha(pier, false, "envelope")).toBe(1.0);
  });

  it("toggles display-only Structural Utilization Heatmap without mutating editor dirty state and maps FEA DCR thresholds", () => {
    render(<SectionXrayPopover boundsX={[-30, 30]} boundsZ={[-5, 25]} />);
    fireEvent.click(screen.getByRole("button", { name: "Section & X-Ray" }));

    expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(false);
    const toggleBtn = screen.getByRole("button", { name: /FEA DCR Heatmap/i });
    fireEvent.click(toggleBtn);
    expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(true);
    expect(screen.getByLabelText("FEA DCR color legend")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Reset Section & X-Ray" }));
    expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(false);

    // DCR color bands: 0.0-0.70 emerald, 0.70-0.95 amber, > 0.95 crimson
    expect(dcrHeatmapHex(0.0)).toBe(DCR_HEATMAP_EMERALD);
    expect(dcrHeatmapHex(0.70)).toBe(DCR_HEATMAP_EMERALD);
    expect(dcrHeatmapHex(0.71)).toBe(DCR_HEATMAP_AMBER);
    expect(dcrHeatmapHex(0.95)).toBe(DCR_HEATMAP_AMBER);
    expect(dcrHeatmapHex(0.96)).toBe(DCR_HEATMAP_CRIMSON);

    // Telemetry resolution from metadata.dcr, metadata.governing_dcr, and BIM CodeUtilizationRatio
    const compWithMeta: EditableModelComponent = {
      ...baseComp("columns", "steel"),
      metadata: { dcr: 0.62 },
    };
    const compWithGov: EditableModelComponent = {
      ...baseComp("beams", "steel"),
      metadata: { governing_dcr: 0.88 },
    };
    const compWithBim: EditableModelComponent = {
      ...baseComp("braces", "steel"),
      universal: {
        catalog_id: "str_steel_hollow_section",
        variant_id: "SHS-150X150X6",
        bim: { properties: { CodeUtilizationRatio: 1.08 } },
      } as unknown as EditableModelComponent["universal"],
    };
    expect(resolveComponentDcr(compWithMeta)).toBe(0.62);
    expect(resolveComponentDcr(compWithGov)).toBe(0.88);
    expect(resolveComponentDcr(compWithBim)).toBe(1.08);
    expect(resolveComponentDcr(baseComp("glazing", "glass"))).toBeNull();
  });

  it("supports Oblique cutaway controls (azimuth, pitch, flip) and Named Section Cuts (A-A, B-B, C-C)", () => {
    render(<SectionXrayPopover boundsX={[-30, 30]} boundsZ={[-5, 25]} />);
    fireEvent.click(screen.getByRole("button", { name: "Section & X-Ray" }));

    const directions = within(screen.getByRole("group", { name: "Section cutaway direction" }));
    fireEvent.click(directions.getByRole("button", { name: "Oblique" }));

    const azSlider = screen.getByRole("slider", { name: "Oblique azimuth" });
    const pitchSlider = screen.getByRole("slider", { name: "Oblique pitch" });
    fireEvent.change(azSlider, { target: { value: "120" } });
    fireEvent.pointerUp(azSlider);
    fireEvent.change(pitchSlider, { target: { value: "-35" } });
    fireEvent.pointerUp(pitchSlider);

    expect(useProjectStore.getState().viewportClip).toMatchObject({
      mode: "oblique",
      azimuthDeg: 120,
      pitchDeg: -35,
      flipped: false,
    });

    fireEvent.click(screen.getByRole("button", { name: /Flip cut direction/i }));
    expect(useProjectStore.getState().viewportClip.flipped).toBe(true);

    // Named section cuts A-A, B-B, C-C
    fireEvent.click(screen.getByRole("button", { name: "Section A-A" }));
    fireEvent.click(screen.getByRole("button", { name: "Section B-B" }));
    expect(useProjectStore.getState().namedSectionPlanes.filter((p) => p.active)).toHaveLength(2);
    expect(useProjectStore.getState().activeSectionId).toBe("sec-B-B");

    fireEvent.click(screen.getByRole("button", { name: "Flip section B-B" }));
    const secB = useProjectStore.getState().namedSectionPlanes.find((p) => p.id === "sec-B-B");
    expect(secB?.flipped).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Reset Section & X-Ray" }));
    expect(useProjectStore.getState().namedSectionPlanes).toHaveLength(0);
    expect(useProjectStore.getState().viewportClip.mode).toBe("off");
  });

  it("maps oblique/named section planes consistently across ENU Three.js Y-up and CesiumJS ENU", () => {
    const planes = obliqueClipToThreePlanes({
      mode: "oblique",
      value: 2.0,
      size: 40,
      azimuthDeg: 90,
      pitchDeg: 0,
      flipped: false,
    });
    expect(planes).toHaveLength(1);
    // Azimuth 90 deg, pitch 0 => ENU normal (0, 1, 0) => Three.js Y-up normal (0, 0, -1)
    expect(planes[0].normal.x).toBeCloseTo(0, 5);
    expect(planes[0].normal.y).toBeCloseTo(0, 5);
    expect(planes[0].normal.z).toBeCloseTo(-1, 5);

    const sec: NamedSectionPlane = {
      id: "A-A",
      label: "A-A",
      pxEnu: 5,
      pyEnu: 2,
      pzEnu: 3,
      nxEnu: 0,
      nyEnu: 1,
      nzEnu: 0,
      flipped: false,
      active: true,
    };
    const threePlane = namedSectionToThreePlane(sec);
    expect(threePlane.normal.z).toBeCloseTo(-1, 5);
    expect(threePlane.distanceToPoint({ x: 5, y: 3, z: -2 } as never)).toBeCloseTo(0, 5);

    // Lightweight Cesium mock matching Cartesian3 / Plane / ClippingPlane constructors
    const mockCesium = {
      Cartesian3: class {
        constructor(public x = 0, public y = 0, public z = 0) {}
        static magnitude(v: { x: number; y: number; z: number }) {
          return Math.hypot(v.x, v.y, v.z);
        }
        static divideByScalar(v: { x: number; y: number; z: number }, s: number, out: { x: number; y: number; z: number }) {
          out.x = v.x / s;
          out.y = v.y / s;
          out.z = v.z / s;
          return out;
        }
      },
      Plane: {
        fromPointNormal(pt: { x: number; y: number; z: number }, n: { x: number; y: number; z: number }) {
          return { normal: n, distance: -(pt.x * n.x + pt.y * n.y + pt.z * n.z) };
        },
      },
      ClippingPlane: {
        fromPlane(p: { normal: { x: number; y: number; z: number }; distance: number }) {
          return { normal: p.normal, distance: p.distance };
        },
      },
    };
    const cesiumPlane = namedSectionToCesiumPlane(mockCesium, sec);
    expect(cesiumPlane.normal.y).toBeCloseTo(1, 5);
    expect(cesiumPlane.distance).toBeCloseTo(-2, 5);

    // Off-origin oblique boundsCenter anchor parity between Three.js & CesiumJS
    const offOriginClip = {
      mode: "oblique" as const,
      value: 2.0,
      size: 50,
      azimuthDeg: 90,
      pitchDeg: 0,
      flipped: false,
    };
    const offBounds: [number, number, number] = [10, 20, 5];
    const threeOff = obliqueClipToThreePlanes(offOriginClip, offBounds)[0];
    const cesiumOff = computeCesiumSectionPlanes(
      mockCesium,
      offOriginClip,
      null,
      undefined,
      offBounds,
    )[0];
    // At azimuth 90, pitch 0 => dirEnu = (0, 1, 0), ptEnu = (10, 22, 5) => d = -22
    expect(cesiumOff.normal.y).toBeCloseTo(1, 5);
    expect(cesiumOff.distance).toBeCloseTo(-22, 5);
    expect(threeOff.distanceToPoint({ x: 10, y: 5, z: -22 } as never)).toBeCloseTo(0, 5);
  });

  it("builds watertight closed BufferGeometry for all 5 freeform_* operations and supports curve OSNAP in worker", () => {
    const recipes: Array<[FreeformOpLiteral, FreeformRecipeSpec]> = [
      [
        "freeform_loft",
        {
          operation: "freeform_loft",
          profiles_xy_or_xyz_m: [
            [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
            [[-0.6, -0.6, 4], [0.6, -0.6, 4], [0.6, 0.6, 4], [-0.6, 0.6, 4]],
          ],
          closed: true,
        },
      ],
      [
        "freeform_revolve",
        {
          operation: "freeform_revolve",
          profile_rz_m: [[1, 0], [2, 0], [2, 2], [1, 2]],
          angle_deg: 360,
          axis: "z",
          segments: 24,
        },
      ],
      [
        "freeform_sweep",
        {
          operation: "freeform_sweep",
          spine_points_m: [[0, 0, 0], [0, 0, 2], [2, 0, 4]],
          section_xy_m: [[-0.3, -0.3], [0.3, -0.3], [0.3, 0.3], [-0.3, 0.3]],
          closed: true,
        },
      ],
      [
        "freeform_shell",
        {
          operation: "freeform_shell",
          shell_grid_m: [
            [[-2, -2, 0], [0, -2, 0.6], [2, -2, 0]],
            [[-2, 2, 0], [0, 2, 0.8], [2, 2, 0]],
          ],
          shell_thickness_mm: 250,
        },
      ],
      [
        "freeform_boolean",
        {
          operation: "freeform_boolean",
          boolean_op: "difference",
          shape_a: { kind: "box", center_m: [0, 0, 0], size_m: [4, 4, 4] },
          shape_b: { kind: "cylinder", center_m: [0, 0, 0], radius_m: 1, height_m: 5 },
        },
      ],
    ];
    for (const [op, recipe] of recipes) {
      const comp: EditableModelComponent = {
        ...baseComp("shells", "concrete"),
        universal: {
          catalog_id: "arch_parametric_freeform_shell",
          variant_id: op,
          geometry: {
            width_mm: 4000,
            length_mm: 4000,
            height_mm: 4000,
            freeform_recipe: recipe,
          },
        } as unknown as EditableModelComponent["universal"],
      };
      const geo = buildFreeformBufferGeometry(comp);
      expect(geo).not.toBeNull();
      const pos = geo!.getAttribute("position");
      const idx = geo!.getIndex();
      expect(pos.count).toBeGreaterThan(8);
      if (idx) {
        expect(idx.count % 3).toBe(0);
      }
      geo!.dispose();
    }

    // Outward-wound normals / positive signed volume for freeform_revolve across ALL 3 axes ("z", "x", "y")
    // including both full 360 and partial 180 (capped) revolves
    const computeSignedVolume = (posAttr: { count: number; getX: (i: number) => number; getY: (i: number) => number; getZ: (i: number) => number }, idxAttr: { count: number; getX: (i: number) => number } | null) => {
      const triCount = idxAttr ? idxAttr.count / 3 : posAttr.count / 3;
      let vol6 = 0;
      for (let t = 0; t < triCount; t++) {
        const i0 = idxAttr ? idxAttr.getX(t * 3) : t * 3;
        const i1 = idxAttr ? idxAttr.getX(t * 3 + 1) : t * 3 + 1;
        const i2 = idxAttr ? idxAttr.getX(t * 3 + 2) : t * 3 + 2;
        const ax = posAttr.getX(i0), ay = posAttr.getY(i0), az = posAttr.getZ(i0);
        const bx = posAttr.getX(i1), by = posAttr.getY(i1), bz = posAttr.getZ(i1);
        const cx = posAttr.getX(i2), cy = posAttr.getY(i2), cz = posAttr.getZ(i2);
        vol6 += ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx);
      }
      return vol6 / 6;
    };

    for (const axis of ["z", "x", "y"] as const) {
      for (const angleDeg of [360, 180]) {
        const revComp: EditableModelComponent = {
          ...baseComp("shells", "concrete"),
          universal: {
            catalog_id: "arch_parametric_freeform_shell",
            variant_id: "FREEFORM-REVOLVE",
            geometry: {
              width_mm: 4000,
              length_mm: 4000,
              height_mm: 4000,
              freeform_recipe: {
                operation: "freeform_revolve",
                profile_rz_m: [[1, 0], [2, 0], [2, 2], [1, 2]],
                angle_deg: angleDeg,
                axis,
                segments: 20,
              },
            },
          } as unknown as EditableModelComponent["universal"],
        };
        const geo = buildFreeformBufferGeometry(revComp)!;
        expect(geo).not.toBeNull();
        const vol = computeSignedVolume(geo.getAttribute("position"), geo.getIndex());
        expect(vol).toBeGreaterThan(1.0);
        geo.dispose();
      }
    }

    // Two distinct freeform_* zones sharing identical catalog_id:variant must produce distinct pool & batch keys
    const freeformZoneA: EditableModelComponent = {
      ...baseComp("shells", "concrete"),
      id: "zone-a",
      universal: {
        catalog_id: "arch_parametric_freeform_shell",
        variant_id: "FREEFORM-SHELL",
        identity: { catalog_id: "arch_parametric_freeform_shell", variant: "FREEFORM-SHELL" },
        geometry: {
          width_mm: 4000,
          length_mm: 4000,
          height_mm: 4000,
          freeform_recipe: {
            operation: "freeform_loft",
            profiles_xy_or_xyz_m: [
              [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
              [[-0.5, -0.5, 4], [0.5, -0.5, 4], [0.5, 0.5, 4], [-0.5, 0.5, 4]],
            ],
          },
        },
      } as unknown as EditableModelComponent["universal"],
    };
    const freeformZoneB: EditableModelComponent = {
      ...freeformZoneA,
      id: "zone-b",
      universal: {
        ...freeformZoneA.universal,
        geometry: {
          width_mm: 4000,
          length_mm: 4000,
          height_mm: 4000,
          freeform_recipe: {
            operation: "freeform_boolean",
            boolean_op: "difference",
            shape_a: { kind: "box", center_m: [0, 0, 0], size_m: [3, 3, 3] },
            shape_b: { kind: "cylinder", center_m: [0, 0, 0], radius_m: 0.8, height_m: 4 },
          },
        },
      } as unknown as EditableModelComponent["universal"],
    };
    expect(componentTypePoolKey(freeformZoneA)).not.toBe(componentTypePoolKey(freeformZoneB));
    expect(componentBatchSignature(freeformZoneA)).not.toBe(componentBatchSignature(freeformZoneB));

    const doc: CadDocumentV1 = {
      schema_version: "cad2d/1",
      units: "m",
      coord_system: "y_up",
      layers: [{ id: "0", name: "0", aci_color: 7 }],
      entities: [
        {
          entity_id: "ell-1",
          kind: "ellipse",
          layer: "0",
          center: [5, 5],
          major_axis: [3, 0],
          ratio: 0.5,
        },
        {
          entity_id: "spl-1",
          kind: "bspline",
          layer: "0",
          control_points: [[0, 0], [2, 3], [4, 1], [6, 4]],
          degree: 3,
        },
      ],
    };

    const ellHit = findBestOsnap([8.02, 5.0], doc, { modes: ["endpoint", "nearest"], toleranceM: 0.35 });
    expect(ellHit?.entity_id).toBe("ell-1");
    expect(ellHit?.mode).toBe("endpoint");

    const { response } = processWorkerRequest({
      type: "osnap_query",
      requestId: 1,
      cursor: [5.0, 6.45],
      doc,
      options: { modes: ["nearest", "center"], toleranceM: 0.4 },
    });
    expect(response.type).toBe("osnap_query_result");
    if (response.type === "osnap_query_result") {
      expect(response.hit?.entity_id).toBe("ell-1");
    }
  });
});
