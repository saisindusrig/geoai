import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { ARCH_CATALOG_ITEMS, buildArchComponent } from "./arch-catalog";
import { DETAILING_CATALOG_ITEMS, buildDetailingComponent } from "./detailing-catalog";
import { GEOTECH_CATALOG_ITEMS, buildGeotechComponent } from "./geotech-catalog";
import { HARDWARE_CATALOG_ITEMS, buildHardwareComponent } from "./hardware-catalog";
import { MEP_CATALOG_ITEMS, buildMepComponent } from "./mep-catalog";
import { SPECIAL_INFRA_CATALOG_ITEMS, buildSpecialInfraComponent } from "./special-infra-catalog";
import { STRUCTURAL_CATALOG_ITEMS, buildStructuralComponent } from "./structural-catalog";
import { TEMP_WORKS_CATALOG_ITEMS, buildTempWorkComponent } from "./temp-works-catalog";
import { TRANSPORT_CATALOG_ITEMS, buildTransportComponent } from "./transport-catalog";
import { archGeometrySignature } from "./arch-geometry";
import { catalogPartGeometry } from "./catalog-part-geometry";
import { mepGeometrySignature } from "./mep-geometry";
import { componentObject, releaseComponentObject } from "./sandbox-geometry";
import { specialInfraGeometrySignature } from "./special-infra-geometry";
import { tempWorksGeometrySignature } from "./temp-works-geometry";
import { transportGeometrySignature } from "./transport-geometry";
import {
  computeBarCutLengthM,
  computeFastenerStressMetrics,
  computeHardwareVolumeAndMass,
  computeStructuralSectionProperties,
  resolveEffectiveProfile,
} from "./universal-math";
import type { EditableModelComponent } from "./types";

describe("Universal Precision Geometry & Analytical Math across ALL 124 Catalog Items", () => {
  it("builds finite Three.js CAD meshes in both detailed and simplified modes for all 124 items and key variants", () => {
    const built: Array<[string, EditableModelComponent]> = [];

    for (const item of HARDWARE_CATALOG_ITEMS) {
      built.push([`hw:${item.catalog_id}`, buildHardwareComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}`, variantId: item.variants[0].variant_id })]);
    }
    for (const item of DETAILING_CATALOG_ITEMS) {
      for (const v of item.variants) {
        built.push([`det:${item.catalog_id}::${v.variant_id}`, buildDetailingComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}_${v.variant_id}`, variantId: v.variant_id })]);
      }
    }
    for (const item of GEOTECH_CATALOG_ITEMS) {
      for (const v of item.variants) {
        built.push([`geo:${item.catalog_id}::${v.variant_id}`, buildGeotechComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}_${v.variant_id}`, variantId: v.variant_id })]);
      }
    }
    for (const item of STRUCTURAL_CATALOG_ITEMS) {
      for (const v of item.variants) {
        built.push([`str:${item.catalog_id}::${v.variant_id}`, buildStructuralComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}_${v.variant_id}`, variantId: v.variant_id })]);
      }
    }
    for (const item of ARCH_CATALOG_ITEMS) {
      built.push([`arch:${item.catalog_id}`, buildArchComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}`, variantId: item.variants[0].variant_id })]);
    }
    for (const item of MEP_CATALOG_ITEMS) {
      built.push([`mep:${item.catalog_id}`, buildMepComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}`, variantId: item.variants[0].variant_id })]);
    }
    for (const item of TRANSPORT_CATALOG_ITEMS) {
      built.push([`trn:${item.catalog_id}`, buildTransportComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}`, variantId: item.variants[0].variant_id })]);
    }
    for (const item of SPECIAL_INFRA_CATALOG_ITEMS) {
      built.push([`spc:${item.catalog_id}`, buildSpecialInfraComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}`, variantId: item.variants[0].variant_id })]);
    }
    for (const item of TEMP_WORKS_CATALOG_ITEMS) {
      for (const v of item.variants) {
        built.push([`tw:${item.catalog_id}::${v.variant_id}`, buildTempWorkComponent({ catalogId: item.catalog_id, componentId: `t_${item.catalog_id}_${v.variant_id}`, variantId: v.variant_id })]);
      }
    }

    const totalCatalogCount =
      HARDWARE_CATALOG_ITEMS.length +
      DETAILING_CATALOG_ITEMS.length +
      GEOTECH_CATALOG_ITEMS.length +
      STRUCTURAL_CATALOG_ITEMS.length +
      ARCH_CATALOG_ITEMS.length +
      MEP_CATALOG_ITEMS.length +
      TRANSPORT_CATALOG_ITEMS.length +
      SPECIAL_INFRA_CATALOG_ITEMS.length +
      TEMP_WORKS_CATALOG_ITEMS.length;
    expect(totalCatalogCount).toBe(124);

    for (const [label, comp] of built) {
      for (const detail of ["detailed", "simplified"] as const) {
        const obj = componentObject(comp, { detail });
        let meshCount = 0;
        let vertCount = 0;
        obj.traverse((child) => {
          if (child instanceof THREE.Mesh) {
            meshCount++;
            const pos = child.geometry.getAttribute("position");
            expect(pos, `${label} (${detail}) missing position attribute`).toBeDefined();
            vertCount += pos.count;
            for (let i = 0; i < Math.min(pos.count, 30); i++) {
              expect(Number.isFinite(pos.getX(i))).toBe(true);
              expect(Number.isFinite(pos.getY(i))).toBe(true);
              expect(Number.isFinite(pos.getZ(i))).toBe(true);
            }
          }
        });
        expect(meshCount, `${label} (${detail}) built zero meshes`).toBeGreaterThan(0);
        expect(vertCount, `${label} (${detail}) built too few vertices`).toBeGreaterThanOrEqual(24);
        releaseComponentObject(obj);
      }
    }
  });

  it("matches ISO 898-1 fastener, rolled-fillet I-section, and temp-works disambiguation math", () => {
    const m20 = computeFastenerStressMetrics({ diameter_mm: 20 });
    expect(m20.pitch_mm).toBeCloseTo(2.5, 4);
    expect(m20.tensile_stress_area_mm2).toBeCloseTo(244.8, 0);

    const filleted = computeStructuralSectionProperties({
      profile: "i_section",
      height_mm: 300,
      flange_width_mm: 150,
      web_thickness_mm: 7.1,
      flange_thickness_mm: 10.7,
      root_radius_mm: 15,
    });
    const unfilleted = computeStructuralSectionProperties({
      profile: "i_section",
      height_mm: 300,
      flange_width_mm: 150,
      web_thickness_mm: 7.1,
      flange_thickness_mm: 10.7,
      root_radius_mm: 0,
    });
    expect(filleted.A_m2).toBeGreaterThan(unfilleted.A_m2);
    expect(filleted.J_m4).toBeGreaterThan(unfilleted.J_m4);

    expect(resolveEffectiveProfile("tapered_peb", "str_steel_peb_tapered", "CELLULAR-520")).toBe("castellated_beam");
    expect(resolveEffectiveProfile("generic_box", "tw.formwork.mivan_wall_panel", "MIVAN-WALL-1200X2400")).toBe("formwork_panel");
    expect(computeBarCutLengthM({ profile: "rebar_bar", diameter_mm: 16, length_mm: 2000 })).toBeGreaterThan(1.99);

    const pipeQty = computeHardwareVolumeAndMass(
      { profile: "mep_pipe", nominal_dia_mm: 150, wall_thickness_mm: 7.1, length_mm: 3000, flange_count: 2 },
      7850,
    );
    expect(pipeQty.mass_kg).toBeGreaterThan(70);

    const formwork = buildTempWorkComponent({
      catalogId: "tw.formwork.mivan_wall_panel",
      componentId: "fw-1",
    });
    expect(tempWorksGeometrySignature(formwork, "detailed")).toContain("formwork_panel");
  });

  it("renders all Section 9.3, disambiguated, and turbine builders through componentObject", () => {
    const base = buildArchComponent({ catalogId: ARCH_CATALOG_ITEMS[0].catalog_id, componentId: "profile-check" });
    const profiles = [
      "batching_plant",
      "bridge_bearing",
      "expansion_joint",
      "fitout_module",
      "mep_terminal",
      "structural_footing",
      "transport_cable_stay",
      "aviation_apron_slab",
      "rail_station_platform",
      "tunnel_cut_cover_box",
      "hyd_stilling_basin",
      "stepped_seating_tier",
      "sports_pitch_slab",
      "blast_shield_wall",
      "eng_wind_tower",
    ] as const;

    for (const profile of profiles) {
      const comp: EditableModelComponent = {
        ...base,
        id: `p_${profile}`,
        universal: {
          ...base.universal!,
          identity: { ...base.universal!.identity, component_id: `p_${profile}`, catalog_id: `custom.${profile}`, variant: "TEST" },
          geometry: {
            ...base.universal!.geometry,
            profile,
            width_mm: 4000,
            height_mm: 3000,
            length_mm: 6000,
            thickness_mm: 350,
            tower_height_m: profile === "eng_wind_tower" ? 80 : undefined,
            base_diameter_m: profile === "eng_wind_tower" ? 4.2 : undefined,
            top_diameter_m: profile === "eng_wind_tower" ? 2.4 : undefined,
          },
        },
      };
      const hasBuilder = Boolean(
        catalogPartGeometry(comp) ||
        tempWorksGeometrySignature(comp, "detailed") ||
        specialInfraGeometrySignature(comp, "detailed") ||
        transportGeometrySignature(comp, "detailed") ||
        mepGeometrySignature(comp, "detailed") ||
        archGeometrySignature(comp, "detailed"),
      );
      expect(hasBuilder, `${profile} missing registered Three.js builder`).toBe(true);
      const obj = componentObject(comp, { detail: "detailed" });
      let vertices = 0;
      obj.traverse((child) => {
        if (child instanceof THREE.Mesh) {
          const pos = child.geometry.getAttribute("position");
          if (pos) vertices += pos.count;
        }
      });
      expect(vertices, `${profile} produced empty mesh`).toBeGreaterThanOrEqual(24);
      if (profile === "eng_wind_tower") {
        expect(vertices).toBeGreaterThan(200);
      }
      releaseComponentObject(obj);
    }
  });
});
