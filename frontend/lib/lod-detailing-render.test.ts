// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import React, { useState } from "react";
import * as THREE from "three";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SceneLayersPanel from "@/components/model-editor/SceneLayersPanel";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { buildArchComponent } from "@/lib/arch-catalog";
import {
  classifyComponentTier,
  ENGINEERING_TIER_LABELS,
  ENGINEERING_TIER_ORDER,
  type EngineeringTier,
} from "@/lib/component-presentation";
import { estimateDocument } from "@/lib/editable-model";
import { buildGeotechComponent } from "@/lib/geotech-catalog";
import { buildHardwareComponent } from "@/lib/hardware-catalog";
import { buildMepComponent } from "@/lib/mep-catalog";
import {
  buildInstancedComponentsGroup,
  componentObject,
  releaseComponentObject,
} from "@/lib/sandbox-geometry";
import { buildStructuralComponent } from "@/lib/structural-catalog";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

interface R3Fixture {
  key: string;
  tier: EngineeringTier;
  category: string;
  component: EditableModelComponent;
}

function withTierAndCategory(
  comp: EditableModelComponent,
  tier: EngineeringTier,
  category: string,
  opts?: { quantityIncluded?: boolean; materialFamily?: string },
): EditableModelComponent {
  const next: EditableModelComponent = {
    ...comp,
    category,
    structural_tier: tier,
    layer_group: ENGINEERING_TIER_LABELS[tier],
    material_family: opts?.materialFamily ?? comp.material_family,
    universal: comp.universal
      ? {
          ...comp.universal,
          visualization: {
            ...comp.universal.visualization,
            xray_layer: {
              structural_tier: tier,
              layer_group: ENGINEERING_TIER_LABELS[tier],
            },
          },
        }
      : comp.universal,
  };
  if (opts?.quantityIncluded !== undefined) {
    next.quantity = { included: opts.quantityIncluded };
    if (next.universal) {
      next.universal = {
        ...next.universal,
        quantities: {
          ...next.universal.quantities,
          included: opts.quantityIncluded,
        },
      };
    }
  }
  return next;
}

function buildAll21R3Fixtures(): R3Fixture[] {
  const blinding = withTierAndCategory(
    buildGeotechComponent({
      catalogId: "geo.earthwork.excavation_fill",
      variantId: "BLINDING-PCC",
      componentId: "r3-blinding-1",
    }),
    "subsurface_foundation",
    "blinding",
    { quantityIncluded: true, materialFamily: "concrete" },
  );
  if (blinding.universal) {
    blinding.universal.material.family = "concrete";
  }

  const excavation = withTierAndCategory(
    buildGeotechComponent({
      catalogId: "geo.earthwork.excavation_fill",
      variantId: "EXCAV-PIT-3x3",
      componentId: "r3-excavation-1",
      cutVolumeM3: 4.5,
    }),
    "subsurface_foundation",
    "excavation",
    { quantityIncluded: true },
  );

  const groutPad = withTierAndCategory(
    buildStructuralComponent({
      catalogId: "str_conn_baseplate",
      variantId: "BP-450X450X25-4M24",
      componentId: "r3-grout-1",
    }),
    "subsurface_foundation",
    "grout_pad",
    { quantityIncluded: false, materialFamily: "concrete" },
  );
  if (groutPad.universal) {
    groutPad.universal.material.family = "concrete";
  }

  const catchBasin = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch.site.catch_basin_manhole",
      variantId: "CATCH-BASIN-900",
      componentId: "r3-catch-basin-1",
    }),
    "subsurface_foundation",
    "manhole",
    { quantityIncluded: false },
  );

  const anchorBolt = withTierAndCategory(
    buildHardwareComponent({
      catalogId: "hw.bolt.anchor_cast_in",
      variantId: "M24x450-J",
      componentId: "r3-anchor-1",
    }),
    "internal_structural_detail",
    "anchor_bolts",
    { quantityIncluded: false },
  );

  const gusset = withTierAndCategory(
    buildStructuralComponent({
      catalogId: "str_conn_gusset_splice",
      variantId: "GUSSET-380X320X12",
      componentId: "r3-gusset-1",
    }),
    "internal_structural_detail",
    "gussets",
    { quantityIncluded: true },
  );

  const splicePlate = withTierAndCategory(
    buildHardwareComponent({
      catalogId: "hw.plate.structural",
      variantId: "300x300x16-2x2",
      componentId: "r3-splice-plate-1",
    }),
    "internal_structural_detail",
    "gusset_plates",
    { quantityIncluded: true },
  );

  const hsfgBolt = withTierAndCategory(
    buildHardwareComponent({
      catalogId: "hw.bolt.hsfg_hex",
      variantId: "M20x70-10.9",
      componentId: "r3-hsfg-1",
    }),
    "internal_structural_detail",
    "bolts",
    { quantityIncluded: false },
  );

  const shearStud = withTierAndCategory(
    buildHardwareComponent({
      catalogId: "hw.stud.shear_nelson",
      variantId: "19x125",
      componentId: "r3-stud-1",
    }),
    "internal_structural_detail",
    "shear_studs",
    { quantityIncluded: false },
  );

  const stair = withTierAndCategory(
    buildStructuralComponent({
      catalogId: "str_rcc_core_stair",
      variantId: "RCC-STAIR-1200",
      componentId: "r3-stair-1",
    }),
    "decks_slabs",
    "stairs",
    { quantityIncluded: true },
  );

  const railing = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch_railing_ada_ramp",
      variantId: "RAIL-GLASS-1100",
      componentId: "r3-railing-1",
    }),
    "decks_slabs",
    "railings",
    { quantityIncluded: false },
  );

  const adaRamp = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch_railing_ada_ramp",
      variantId: "RAMP-ADA-1TO12",
      componentId: "r3-ramp-1",
    }),
    "decks_slabs",
    "railings",
    { quantityIncluded: true },
  );

  const floorFinish = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch_floor_ceiling_finish",
      variantId: "FLR-VITRIFIED-600",
      componentId: "r3-floor-1",
    }),
    "decks_slabs",
    "floor_finish",
    { quantityIncluded: false, materialFamily: "envelope" },
  );
  if (floorFinish.universal) {
    floorFinish.universal.material.family = "envelope";
  }

  const ceilingFinish = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch_floor_ceiling_finish",
      variantId: "CLG-TGRID-ACOUSTIC",
      componentId: "r3-ceiling-1",
    }),
    "decks_slabs",
    "ceiling_finish",
    { quantityIncluded: false, materialFamily: "envelope" },
  );
  if (ceilingFinish.universal) {
    ceilingFinish.universal.material.family = "envelope";
  }

  const curtainWall = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch_curtain_wall",
      variantId: "CW-UNIT-1.5X3.6",
      componentId: "r3-cw-1",
    }),
    "outer_envelope_finishes",
    "glazing",
    { quantityIncluded: true },
  );

  const door = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch_door_assembly",
      variantId: "DOOR-RES-1000X2100",
      componentId: "r3-door-1",
    }),
    "outer_envelope_finishes",
    "doors",
    { quantityIncluded: false },
  );

  const roofing = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch_roofing_waterproof",
      variantId: "ROOF-SEAM-PPGL",
      componentId: "r3-roof-1",
    }),
    "outer_envelope_finishes",
    "roofing",
    { quantityIncluded: true },
  );

  const louvers = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch_cladding_louvers",
      variantId: "LOUVER-BRISE-SOLEIL",
      componentId: "r3-louver-1",
    }),
    "outer_envelope_finishes",
    "cladding",
    { quantityIncluded: false },
  );

  const plumbing = withTierAndCategory(
    buildMepComponent({
      catalogId: "mep_plumb_supply_drain_pipe",
      variantId: "SAN-UPVC-DN160-1PCT",
      componentId: "r3-plumb-1",
      centerlineM: [
        [0, 0, 0],
        [0, 0, 3],
      ],
    }),
    "outer_envelope_finishes",
    "mep_plumbing",
    { quantityIncluded: false },
  );

  const cableTray = withTierAndCategory(
    buildMepComponent({
      catalogId: "mep_elec_cable_tray",
      variantId: "TRAY-300X75-PERF",
      componentId: "r3-tray-1",
    }),
    "outer_envelope_finishes",
    "mep_electrical",
    { quantityIncluded: false },
  );

  const diffuser = withTierAndCategory(
    buildMepComponent({
      catalogId: "mep.hvac.vav_diffuser",
      variantId: "DIFFUSER-VAV-600X600",
      componentId: "r3-vav-1",
    }),
    "outer_envelope_finishes",
    "mep_hvac",
    { quantityIncluded: false },
  );

  const sprinkler = withTierAndCategory(
    buildMepComponent({
      catalogId: "mep.fire.sprinkler_hydrant",
      variantId: "SPRINKLER-PENDANT-K80",
      componentId: "r3-sprinkler-1",
    }),
    "outer_envelope_finishes",
    "mep_fire",
    { quantityIncluded: false },
  );

  const luminaire = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch.site.street_luminaire",
      variantId: "LUMINAIRE-SOLAR-8M",
      componentId: "r3-luminaire-1",
    }),
    "outer_envelope_finishes",
    "lighting",
    { quantityIncluded: false },
  );

  const bollard = withTierAndCategory(
    buildArchComponent({
      catalogId: "arch.site.hydraulic_bollard",
      variantId: "BOLLARD-HYD-K12-275",
      componentId: "r3-bollard-1",
    }),
    "outer_envelope_finishes",
    "street_furniture",
    { quantityIncluded: false },
  );

  return [
    { key: "blinding", tier: "subsurface_foundation", category: "blinding", component: blinding },
    { key: "excavation_fill", tier: "subsurface_foundation", category: "excavation", component: excavation },
    { key: "grout_pad", tier: "subsurface_foundation", category: "grout_pad", component: groutPad },
    { key: "catch_basin_manhole", tier: "subsurface_foundation", category: "manhole", component: catchBasin },
    { key: "anchor_cast_in", tier: "internal_structural_detail", category: "anchor_bolts", component: anchorBolt },
    { key: "gusset_splice", tier: "internal_structural_detail", category: "gussets", component: gusset },
    { key: "plate_structural", tier: "internal_structural_detail", category: "gusset_plates", component: splicePlate },
    { key: "hsfg_hex", tier: "internal_structural_detail", category: "bolts", component: hsfgBolt },
    { key: "shear_nelson", tier: "internal_structural_detail", category: "shear_studs", component: shearStud },
    { key: "rcc_core_stair", tier: "decks_slabs", category: "stairs", component: stair },
    { key: "railing_guard", tier: "decks_slabs", category: "railings", component: railing },
    { key: "ada_ramp", tier: "decks_slabs", category: "railings", component: adaRamp },
    { key: "floor_finish", tier: "decks_slabs", category: "floor_finish", component: floorFinish },
    { key: "ceiling_finish", tier: "decks_slabs", category: "ceiling_finish", component: ceilingFinish },
    { key: "curtain_wall", tier: "outer_envelope_finishes", category: "glazing", component: curtainWall },
    { key: "door_assembly", tier: "outer_envelope_finishes", category: "doors", component: door },
    { key: "roofing_waterproof", tier: "outer_envelope_finishes", category: "roofing", component: roofing },
    { key: "cladding_louvers", tier: "outer_envelope_finishes", category: "cladding", component: louvers },
    { key: "plumb_pipe", tier: "outer_envelope_finishes", category: "mep_plumbing", component: plumbing },
    { key: "elec_cable_tray", tier: "outer_envelope_finishes", category: "mep_electrical", component: cableTray },
    { key: "vav_diffuser", tier: "outer_envelope_finishes", category: "mep_hvac", component: diffuser },
    { key: "sprinkler_hydrant", tier: "outer_envelope_finishes", category: "mep_fire", component: sprinkler },
    { key: "street_luminaire", tier: "outer_envelope_finishes", category: "lighting", component: luminaire },
    { key: "hydraulic_bollard", tier: "outer_envelope_finishes", category: "street_furniture", component: bollard },
  ];
}

function makeTestDoc(components: EditableModelComponent[]): EditableModelDocument {
  return {
    schema_version: 1,
    project_id: 42,
    scenario_id: 1,
    project_type: "universal_blueprint",
    units: "metric",
    origin: { lng: 77.59, lat: 12.97, elevation_m: 0, heading_deg: 0 },
    generator_parameters: {},
    metadata: { source: "lod_detailing_test", frame: "local_enu_meters" },
    components,
  };
}

describe("LOD 350-400 detailing presentation, BOQ parity, 3D geometry & 5-tier toggles", () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    useProjectStore.getState().resetViewportInspection();
  });

  it("classifies all 21 R3 component categories, structural_tier, and xray_layer.structural_tier into the 5 canonical tiers", () => {
    const fixtures = buildAll21R3Fixtures();
    for (const fx of fixtures) {
      expect(classifyComponentTier(fx.component)).toBe(fx.tier);
      expect(classifyComponentTier(fx.category)).toBe(
        fx.category === "railings" ? "outer_envelope_finishes" : fx.tier,
      );

      const withoutTopTier: EditableModelComponent = {
        ...fx.component,
        structural_tier: undefined,
      };
      expect(classifyComponentTier(withoutTopTier)).toBe(fx.tier);
    }

    // Core structural members remain in primary_structural_core
    const column = buildStructuralComponent({
      catalogId: "str_rcc_column",
      componentId: "core-col-1",
    });
    expect(classifyComponentTier(column)).toBe("primary_structural_core");

    // Verify all 5 canonical tiers are represented across the R3 fixtures + core
    const observedTiers = new Set([
      classifyComponentTier(column),
      ...fixtures.map((f) => classifyComponentTier(f.component)),
    ]);
    for (const tier of ENGINEERING_TIER_ORDER) {
      expect(observedTiers.has(tier)).toBe(true);
    }
  });

  it("does not double-count blinding, grout_pad, or universal.quantities.included=false components into concrete_m3", () => {
    const col = buildStructuralComponent({
      catalogId: "str_rcc_column",
      componentId: "base-col-1",
    });
    const baseColVol = col.universal!.quantities.volume_m3;
    expect(baseColVol).toBeGreaterThan(0);

    const stair = withTierAndCategory(
      buildStructuralComponent({
        catalogId: "str_rcc_core_stair",
        variantId: "RCC-STAIR-1200",
        componentId: "det-stair-1",
      }),
      "decks_slabs",
      "stairs",
      { quantityIncluded: true },
    );
    const stairVol = stair.universal!.quantities.volume_m3;
    expect(stairVol).toBeGreaterThan(0);

    const blinding = withTierAndCategory(
      buildGeotechComponent({
        catalogId: "geo.earthwork.excavation_fill",
        variantId: "BLINDING-PCC",
        componentId: "det-blinding-1",
      }),
      "subsurface_foundation",
      "blinding",
      { quantityIncluded: true, materialFamily: "concrete" },
    );
    if (blinding.universal) {
      blinding.universal.material.family = "concrete";
      blinding.universal.quantities.volume_m3 = 0.75;
    }

    const groutPad = withTierAndCategory(
      buildStructuralComponent({
        catalogId: "str_conn_baseplate",
        variantId: "BP-450X450X25-4M24",
        componentId: "det-grout-1",
      }),
      "subsurface_foundation",
      "grout_pad",
      { quantityIncluded: true, materialFamily: "concrete" },
    );
    // Even if quantity flags were left true, category === "grout_pad" must still be excluded from concrete
    if (groutPad.universal) {
      groutPad.universal.material.family = "concrete";
      groutPad.universal.quantities.volume_m3 = 0.25;
    }

    // Rebar/bolts/catch_basin with universal.quantities.included === false (even if volume_m3 > 0)
    const excludedManhole = withTierAndCategory(
      buildArchComponent({
        catalogId: "arch.site.catch_basin_manhole",
        variantId: "CATCH-BASIN-900",
        componentId: "det-cb-1",
      }),
      "subsurface_foundation",
      "manhole",
      { quantityIncluded: false, materialFamily: "concrete" },
    );
    if (excludedManhole.universal) {
      excludedManhole.universal.material.family = "concrete";
      excludedManhole.universal.quantities.volume_m3 = 1.5;
      excludedManhole.universal.quantities.included = false;
    }
    excludedManhole.quantity = { included: true }; // test universal.quantities.included === false guard specifically

    const excludedRebar: EditableModelComponent = {
      id: "det-rebar-1",
      parent_id: col.id,
      name: "Rebar Cage",
      category: "rebar_cages",
      visible: true,
      locked: false,
      geometry: { kind: "box", size: [0.3, 0.3, 3.0] },
      transform: { position: [0, 0, 1.5], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
      material: { name: "Fe500D", color: "#a85432", roughness: 0.44, metalness: 0.72 },
      material_family: "rebar",
      quantity: { included: false },
      universal: {
        ...col.universal!,
        identity: { ...col.universal!.identity, component_id: "det-rebar-1", catalog_id: "det.rebar.column_cage" },
        material: { ...col.universal!.material, family: "rebar" },
        connections: { ...col.universal!.connections, host_component_id: col.id },
        quantities: { ...col.universal!.quantities, volume_m3: 0.08, mass_kg: 628, included: false },
      },
    };

    const baselineImpact = estimateDocument(makeTestDoc([col]));
    const detailedImpact = estimateDocument(
      makeTestDoc([col, stair, blinding, groutPad, excludedManhole, excludedRebar]),
    );

    expect(baselineImpact).not.toBeNull();
    expect(detailedImpact).not.toBeNull();
    expect(detailedImpact!.quantities.concrete_m3).toBeCloseTo(baseColVol + stairVol, 3);
    expect(detailedImpact!.quantities.concrete_m3).toBeCloseTo(
      baselineImpact!.quantities.concrete_m3 + stairVol,
      3,
    );
  });

  it("produces non-empty THREE.BufferGeometry & THREE.InstancedMesh across all 21 R3 native profiles", () => {
    const fixtures = buildAll21R3Fixtures();
    for (const fx of fixtures) {
      const obj = componentObject(fx.component, { detail: "detailed" });
      let meshCount = 0;
      let totalVerts = 0;
      obj.traverse((child) => {
        if (child instanceof THREE.Mesh) {
          meshCount += 1;
          const pos = child.geometry.getAttribute("position");
          if (pos) totalVerts += pos.count;
        }
      });
      expect(meshCount, `expected mesh for ${fx.key}`).toBeGreaterThan(0);
      expect(totalVerts, `expected vertices for ${fx.key}`).toBeGreaterThan(0);
      releaseComponentObject(obj);
    }

    // Verify instanced batching creates THREE.InstancedMesh for repeated R3 items (e.g. HSFG bolts + bollards)
    const boltA = buildAll21R3Fixtures().find((f) => f.key === "hsfg_hex")!.component;
    const boltB: EditableModelComponent = {
      ...boltA,
      id: "r3-hsfg-2",
      transform: { ...boltA.transform, position: [1.5, 0.5, 2.0] },
    };
    const bollardA = buildAll21R3Fixtures().find((f) => f.key === "hydraulic_bollard")!.component;
    const bollardB: EditableModelComponent = {
      ...bollardA,
      id: "r3-bollard-2",
      transform: { ...bollardA.transform, position: [-2.0, 2.0, 0.45] },
    };

    const instGroup = buildInstancedComponentsGroup([boltA, boltB, bollardA, bollardB], {
      detail: "detailed",
    });
    const instancedMeshes: THREE.InstancedMesh[] = [];
    instGroup.traverse((child) => {
      if (child instanceof THREE.InstancedMesh) {
        instancedMeshes.push(child);
      }
    });
    expect(instancedMeshes.length).toBeGreaterThanOrEqual(2);
    for (const im of instancedMeshes) {
      expect(im.count).toBe(2);
      expect(im.geometry.getAttribute("position").count).toBeGreaterThan(0);
    }
    releaseComponentObject(instGroup);
  });

  it(
    "SceneLayersPanel 5-tier visibility toggles (isolateTier, hideEnvelope, isolateCore, showAll) keep editor.dirty === false",
    async () => {
    const fixtures = buildAll21R3Fixtures();
    const coreColumn = buildStructuralComponent({
      catalogId: "str_rcc_column",
      componentId: "core-col-1",
    });
    const components = [coreColumn, ...fixtures.map((f) => f.component)];
    const doc = makeTestDoc(components);
    const commit = vi.fn();

    function PanelHarness() {
      const [selectedIds, setSelectedIds] = useState<string[]>([]);
      const editor = {
        document: doc,
        inspectorPending: false,
        loading: false,
        saving: false,
        platformPreview: null,
        aiPreview: null,
        comparison: null,
        selectedIds,
        dirty: false,
        commit,
        selectMany: setSelectedIds,
        select: (id: string) => setSelectedIds([id]),
        updateComponent: vi.fn(),
      } as unknown as EditableModelEditor;
      return React.createElement(SceneLayersPanel, { editor });
    }

    render(React.createElement(PanelHarness));

    // All 5 canonical engineering tier folders render cleanly
    for (const tier of ENGINEERING_TIER_ORDER) {
      expect(
        screen.getByLabelText(`${ENGINEERING_TIER_LABELS[tier]} folder`),
      ).toBeInTheDocument();
    }

    const total = components.length;
    const envelopeCount = components.filter(
      (c) => classifyComponentTier(c) === "outer_envelope_finishes",
    ).length;
    const coreAndDecksCount = components.filter((c) => {
      const t = classifyComponentTier(c);
      return t === "primary_structural_core" || t === "decks_slabs";
    }).length;

    // 1. Hide Envelope
    fireEvent.click(screen.getByText("Options", { exact: true }));
    fireEvent.click(screen.getByRole("button", { name: "Hide Envelope" }));
    expect(screen.getByText(`${total - envelopeCount}/${total}`)).toBeVisible();
    expect(commit).not.toHaveBeenCalled();

    // 2. Show all
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(screen.getByText(`${total}/${total}`)).toBeVisible();
    expect(commit).not.toHaveBeenCalled();

    // 3. Isolate Structural Core (primary_structural_core + decks_slabs)
    fireEvent.click(screen.getByText("Options", { exact: true }));
    fireEvent.click(screen.getByRole("button", { name: "Isolate Structural Core" }));
    expect(screen.getByText(`${coreAndDecksCount}/${total}`)).toBeVisible();
    expect(commit).not.toHaveBeenCalled();

    // 4. Isolate each individual tier via 5-Layer BIM quick isolate buttons
    for (const tier of ENGINEERING_TIER_ORDER) {
      const tierCount = components.filter((c) => classifyComponentTier(c) === tier).length;
      fireEvent.click(screen.getByText("Options", { exact: true }));
      fireEvent.click(screen.getByRole("button", { name: ENGINEERING_TIER_LABELS[tier] }));
      expect(screen.getByText(`${tierCount}/${total}`)).toBeVisible();
      expect(commit).not.toHaveBeenCalled();

      // Clicking the active isolated tier button again restores Show all
      fireEvent.click(screen.getByText("Options", { exact: true }));
      fireEvent.click(screen.getByRole("button", { name: ENGINEERING_TIER_LABELS[tier] }));
      expect(screen.getByText(`${total}/${total}`)).toBeVisible();
      expect(commit).not.toHaveBeenCalled();
    }

    // Display-only overrides reside strictly in projectStore, never mutating the editable document
    expect(Object.keys(useProjectStore.getState().componentVisibilityOverrides).length).toBeGreaterThan(0);
    expect(commit).not.toHaveBeenCalled();
  },
  15_000,
  );

  it("renders Hybrid Plan B curved shell_grid mullions, standing-seam ribs, and skylight louver blades with higher detail than bare shells", () => {
    const curvedGrid: [number, number, number][][] = [
      [[-4, -3, 0], [-4, 0, 4.2], [-4, 3, 0]],
      [[0, -3.5, 0], [0, 0, 5.0], [0, 3.5, 0]],
      [[4, -3, 0], [4, 0, 4.2], [4, 3, 0]],
    ];
    const makeCurved = (catalogId: string, variantId: string, id: string) => {
      const c = buildArchComponent({ catalogId, variantId, componentId: id });
      c.transform.position = [0, 0, 2];
      c.universal!.geometry.shell_grid = curvedGrid;
      return c;
    };

    const cw = makeCurved("arch_curtain_wall", "CW-SPIDER-POINT", "curved-cw-1");
    const roof = makeCurved("arch_roofing_waterproof", "ROOF-SEAM-PPGL", "curved-roof-1");
    const louv = makeCurved("arch_cladding_louvers", "LOUVER-BRISE-SOLEIL", "curved-louv-1");

    for (const comp of [cw, roof, louv]) {
      const detailedObj = componentObject(comp, { detail: "detailed" });
      const coarseObj = componentObject(comp, { detail: "simplified" });
      const countVerts = (obj: THREE.Object3D) => {
        let n = 0;
        obj.traverse((ch) => {
          if (ch instanceof THREE.Mesh && ch.geometry?.attributes?.position) {
            n += ch.geometry.attributes.position.count;
          }
        });
        return n;
      };
      const vDet = countVerts(detailedObj);
      const vCoarse = countVerts(coarseObj);
      expect(vCoarse).toBeGreaterThan(10);
      expect(vDet).toBeGreaterThan(vCoarse + 24);
      releaseComponentObject(detailedObj);
      releaseComponentObject(coarseObj);
    }
  });
});
