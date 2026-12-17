import * as THREE from "three";
import { describe, expect, it } from "vitest";
import {
  buildChamferedHexGeometry,
  buildFilletedSteelShape,
  buildIsoThreadedShankGeometry,
  mergeWithCreaseNormals,
} from "./cad-math-utils";
import { HARDWARE_CATALOG_ITEMS, buildHardwareComponent } from "./hardware-catalog";
import { STRUCTURAL_CATALOG_ITEMS, buildStructuralComponent } from "./structural-catalog";
import { componentObject, releaseComponentObject } from "./sandbox-geometry";
import type { EditableModelComponent } from "./types";

function inspectGeometry(geom: THREE.BufferGeometry) {
  const pos = geom.getAttribute("position");
  expect(pos).toBeDefined();
  expect(pos.count).toBeGreaterThanOrEqual(24);
  for (let i = 0; i < pos.count; i++) {
    expect(Number.isFinite(pos.getX(i))).toBe(true);
    expect(Number.isFinite(pos.getY(i))).toBe(true);
    expect(Number.isFinite(pos.getZ(i))).toBe(true);
  }
  geom.computeBoundingBox();
  const bb = geom.boundingBox;
  expect(bb).not.toBeNull();
  const size = new THREE.Vector3();
  bb!.getSize(size);
  return { count: pos.count, size, box: bb! };
}

function buildCatalogVariantComponent(variantQuery: string, componentId: string): EditableModelComponent {
  const norm = variantQuery.trim().toUpperCase().replace(/[\s_]+/g, "-");
  for (const item of STRUCTURAL_CATALOG_ITEMS) {
    const match = item.variants.find(
      (v) => v.variant_id === variantQuery || v.variant_id.toUpperCase().replace(/[\s_]+/g, "-") === norm,
    );
    if (match) {
      return buildStructuralComponent({
        catalogId: item.catalog_id,
        componentId,
        variantId: match.variant_id,
      });
    }
  }
  for (const item of HARDWARE_CATALOG_ITEMS) {
    const match = item.variants.find(
      (v) => v.variant_id === variantQuery || v.variant_id.toUpperCase().replace(/[\s_]+/g, "-") === norm,
    );
    if (match) {
      return buildHardwareComponent({
        catalogId: item.catalog_id,
        componentId,
        variantId: match.variant_id,
      });
    }
  }
  throw new Error(`Required M3 catalog variant ${variantQuery} not found in structural or hardware catalogs`);
}

describe("cad-math-utils Three.js Steel & Hardware Builders (M3 Parity)", () => {
  it("builds existing filleted I, H, C, Z, RHS, CASTELLATED, hex bolt, and threaded shank geometries cleanly", () => {
    const shapes: Array<{
      kind: Parameters<typeof buildFilletedSteelShape>[0];
      dM: number;
      bfM: number;
      lengthM: number;
    }> = [
      { kind: "I", dM: 0.35, bfM: 0.14, lengthM: 6.0 },
      { kind: "H", dM: 0.35, bfM: 0.25, lengthM: 4.5 },
      { kind: "C", dM: 0.25, bfM: 0.08, lengthM: 6.0 },
      { kind: "Z", dM: 0.15, bfM: 0.05, lengthM: 6.0 },
      { kind: "RHS", dM: 0.2, bfM: 0.1, lengthM: 4.0 },
      { kind: "CASTELLATED", dM: 0.52, bfM: 0.18, lengthM: 8.0 },
    ];

    for (const cfg of shapes) {
      const g = buildFilletedSteelShape(cfg.kind, {
        dM: cfg.dM,
        bfM: cfg.bfM,
        twM: 0.008,
        tfM: 0.014,
        lengthM: cfg.lengthM,
        rootRadiusM: 0.012,
        lipM: 0.025,
      });
      const stats = inspectGeometry(g);
      expect(stats.size.x).toBeCloseTo(cfg.bfM, 2);
      expect(stats.size.y).toBeCloseTo(cfg.dM, 2);
      expect(stats.size.z).toBeCloseTo(cfg.lengthM, 2);
      g.dispose();
    }

    const hex = buildChamferedHexGeometry(0.036, 0.015, 0, true);
    expect(inspectGeometry(hex).size.z).toBeCloseTo(0.015, 2);
    hex.dispose();

    const shank = buildIsoThreadedShankGeometry(24, 0.1, 3.0, 0.06, false);
    expect(inspectGeometry(shank).size.z).toBeCloseTo(0.1, 2);
    shank.dispose();

    const merged = mergeWithCreaseNormals([
      new THREE.BoxGeometry(0.2, 0.2, 0.02),
      new THREE.BoxGeometry(0.05, 0.05, 0.1),
    ]);
    expect(inspectGeometry(merged).count).toBeGreaterThanOrEqual(48);
    merged.dispose();
  });

  it("supports true R1 root fillet, R2 toe radius, and flange_taper_deg on ISMB and ISMC profiles", () => {
    const ismbSharp = buildFilletedSteelShape("I", {
      dM: 0.35,
      bfM: 0.14,
      twM: 0.0081,
      tfM: 0.0142,
      lengthM: 6.0,
      rootRadiusM: 0,
    });
    const ismbFilletedTapered = buildFilletedSteelShape("I", {
      dM: 0.35,
      bfM: 0.14,
      twM: 0.0081,
      tfM: 0.0142,
      lengthM: 6.0,
      rootRadiusM: 0.014,
      toeRadiusM: 0.007,
      flangeTaperDeg: 8.0,
    });

    const sharpStats = inspectGeometry(ismbSharp);
    const filletedStats = inspectGeometry(ismbFilletedTapered);
    expect(filletedStats.count).toBeGreaterThan(sharpStats.count);
    expect(filletedStats.size.x).toBeCloseTo(0.14, 2);
    expect(filletedStats.size.y).toBeCloseTo(0.35, 2);
    expect(filletedStats.size.z).toBeCloseTo(6.0, 2);
    ismbSharp.dispose();
    ismbFilletedTapered.dispose();

    const ismcSharp = buildFilletedSteelShape("C", {
      dM: 0.25,
      bfM: 0.08,
      twM: 0.0071,
      tfM: 0.0141,
      lengthM: 6.0,
      rootRadiusM: 0,
    });
    const ismcTapered = buildFilletedSteelShape("C", {
      dM: 0.25,
      bfM: 0.08,
      twM: 0.0071,
      tfM: 0.0141,
      lengthM: 6.0,
      rootRadiusM: 0.012,
      toeRadiusM: 0.006,
      flangeTaperDeg: 6.0,
    });

    expect(inspectGeometry(ismcTapered).count).toBeGreaterThan(inspectGeometry(ismcSharp).count);
    ismcSharp.dispose();
    ismcTapered.dispose();
  });

  it("renders M3 catalog variants (ISMB-350, ISMC-250, Z-PURLIN-150X2.0, BP-650X450X40-4M24, SHEAR-LUG-PL32X250) via componentObject", () => {
    const requiredVariants = [
      "ISMB-350",
      "ISMC-250",
      "Z-PURLIN-150X2.0",
      "BP-650X450X40-4M24",
      "SHEAR-LUG-PL32X250",
    ];

    for (const vid of requiredVariants) {
      const comp = buildCatalogVariantComponent(vid, `t_${vid.toLowerCase()}`);
      const obj = componentObject(comp, { detail: "detailed" });
      let meshCount = 0;
      let totalVerts = 0;
      obj.traverse((child) => {
        if (child instanceof THREE.Mesh) {
          meshCount++;
          const stats = inspectGeometry(child.geometry);
          totalVerts += stats.count;
        }
      });
      expect(meshCount, `${vid} should produce at least one Three.js mesh`).toBeGreaterThan(0);
      expect(totalVerts, `${vid} should produce >= 24 vertices`).toBeGreaterThanOrEqual(24);
      releaseComponentObject(obj);
    }
  });

  it("supports baseplate vent hole, sniped gusset/plate chamfers, and RBS dogbone cutbacks in Three.js builders", () => {
    const countMeshedVerts = (comp: EditableModelComponent): number => {
      const obj = componentObject(comp, { detail: "detailed" });
      let verts = 0;
      obj.traverse((child) => {
        if (child instanceof THREE.Mesh) {
          verts += inspectGeometry(child.geometry).count;
        }
      });
      releaseComponentObject(obj);
      return verts;
    };

    // 1. hardware-geometry.ts steel_plate with vent_hole_dia_mm & snipe_mm renders central grout vent hole & chamfers
    const bpNoVent = buildCatalogVariantComponent("BP-650X450X40-4M24", "t_bp_no_vent");
    const basePlateGeom = bpNoVent.universal!.geometry as unknown as Record<string, unknown>;
    delete basePlateGeom.vent_hole_dia_mm;
    basePlateGeom.hole_rows = 2;
    basePlateGeom.hole_cols = 2;
    basePlateGeom.pitch_x_mm = 420;
    basePlateGeom.pitch_y_mm = 260;

    const bpWithVent = structuredClone(bpNoVent);
    bpWithVent.id = "t_bp_with_vent";
    const ventGeom = bpWithVent.universal!.geometry as unknown as Record<string, unknown>;
    ventGeom.vent_hole_dia_mm = 50;
    ventGeom.snipe_mm = 25;

    const vertsNoVent = countMeshedVerts(bpNoVent);
    const vertsWithVent = countMeshedVerts(bpWithVent);
    expect(vertsWithVent).toBeGreaterThan(vertsNoVent);

    // Gusset plate snipe_mm adds corner chamfer vertices compared to plain gusset
    const plainGusset = buildHardwareComponent({
      catalogId: "hw.plate.structural",
      componentId: "t_gusset_plain",
      variantId: "400x400x20-3x2",
    });
    plainGusset.universal!.geometry.profile = "gusset_plate";
    const snipedGusset = structuredClone(plainGusset);
    snipedGusset.id = "t_gusset_sniped";
    (snipedGusset.universal!.geometry as unknown as Record<string, unknown>).snipe_mm = 30;
    expect(countMeshedVerts(snipedGusset)).toBeGreaterThan(countMeshedVerts(plainGusset));

    // 2. buildFilletedSteelShape snipeM & RBS dogbone cutbacks produce distinct geometry from un-cut beam
    const plainBeam = buildFilletedSteelShape("I", {
      dM: 0.4,
      bfM: 0.14,
      twM: 0.0089,
      tfM: 0.016,
      lengthM: 6.0,
      rootRadiusM: 0.014,
    });
    const snipedBeam = buildFilletedSteelShape("I", {
      dM: 0.4,
      bfM: 0.14,
      twM: 0.0089,
      tfM: 0.016,
      lengthM: 6.0,
      rootRadiusM: 0.014,
      snipeM: 0.01,
    });
    const rbsBeam = buildFilletedSteelShape("I", {
      dM: 0.4,
      bfM: 0.14,
      twM: 0.0089,
      tfM: 0.016,
      lengthM: 6.0,
      rootRadiusM: 0.014,
      rbsDogbone: { aM: 0.1, bM: 0.3, cM: 0.032 },
    });

    const plainStats = inspectGeometry(plainBeam);
    const snipedStats = inspectGeometry(snipedBeam);
    const rbsStats = inspectGeometry(rbsBeam);

    expect(snipedStats.count).toBeGreaterThan(plainStats.count);
    expect(rbsStats.size.z).toBeCloseTo(6.0, 2);
    expect(rbsStats.count).toBeGreaterThan(plainStats.count);

    // Verify RBS flange width is measurably reduced inside the dogbone region (0.10..0.40 m from beam end)
    const rbsPos = rbsBeam.getAttribute("position");
    let minFlangeXInDogbone = Infinity;
    for (let i = 0; i < rbsPos.count; i++) {
      const vx = Math.abs(rbsPos.getX(i));
      const vy = Math.abs(rbsPos.getY(i));
      const vz = rbsPos.getZ(i);
      const distFromEnd = 3.0 - Math.abs(vz);
      if (vy > 0.185 && vx > 0.02 && distFromEnd > 0.2 && distFromEnd < 0.3) {
        minFlangeXInDogbone = Math.min(minFlangeXInDogbone, vx);
      }
    }
    expect(minFlangeXInDogbone).toBeLessThan(0.068);

    plainBeam.dispose();
    snipedBeam.dispose();
    rbsBeam.dispose();
  });
});
