// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import * as THREE from "three";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Scene3DLayerPanel, {
  isComponentVisibleInUnifiedLayers,
  toggleUnifiedLayerVisibility,
} from "@/components/map/Scene3DLayerPanel";
import {
  createLodGroupForResolution,
  resolvePooledInstancePick,
} from "@/components/viewport/PrecisionCadViewport";
import UnifiedStudioViewport, { clampSplitRatio } from "@/components/viewport/UnifiedStudioViewport";
import ViewportLodHud from "@/components/viewport/ViewportLodHud";
import ViewportSelectionHud from "@/components/viewport/ViewportSelectionHud";
import { useEditableModelEditor } from "@/hooks/useEditableModelEditor";
import { stageThreeScopeTransform } from "@/lib/cesium-transform";
import {
  documentFromGeometrySpec,
  estimateDocument,
  expandOccurrencePatterns,
} from "@/lib/editable-model";
import {
  disposeGeometryBvh,
  ensureGeometryBvh,
  partitionComponentsForPooledInstancing,
} from "@/lib/sandbox-geometry";
import {
  buildSandboxMapPrimitives,
  extractCesiumPickPayload,
} from "@/lib/sandbox-cesium";
import type { DesignScenario, EditableModelDocument, Project } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";
import { buildSelectionHierarchyPath } from "@/stores/slices/selectionSlice";

const apiMocks = vi.hoisted(() => ({
  get: vi.fn(),
  getOptional: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: apiMocks,
  formatApiErrorMessage: (e: Error) => e.message,
}));

vi.mock("next/dynamic", () => ({
  default: () => {
    const Stub = (props: Record<string, unknown>) => (
      <div data-testid="dynamic-viewport-stub">{String(props.studioId ?? "viewport")}</div>
    );
    return Stub;
  },
}));

vi.mock("@/components/viewport/Studio2DCanvasPane", () => ({
  default: () => <div data-testid="studio-2d-canvas-stub" />,
}));

function buildTwoHallsDocument(projectId = 42, scenarioId = 7): EditableModelDocument {
  return {
    schema_version: 1,
    project_id: projectId,
    scenario_id: scenarioId,
    project_type: "building",
    units: "metric",
    origin: { lng: 77.59, lat: 12.97, elevation_m: 0, heading_deg: 0 },
    generator_parameters: {},
    components: [
      {
        id: "hall_a:plate_1",
        parent_id: null,
        name: "Hall A End Plate",
        category: "gusset_plates",
        structural_tier: "secondary_connections",
        layer_group: "buildings",
        material_family: "steel",
        visible: true,
        locked: false,
        geometry: { kind: "box", size: [0.3, 0.5, 0.022] },
        transform: { position: [0, 0, 6], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
        material: { name: "steel", color: "#d97706", roughness: 0.45, metalness: 0.7 },
        zone_id: "hall_a",
        metadata: { zone_id: "hall_a", hole_dia_mm: 22 },
      },
      {
        id: "hall_b:plate_1",
        parent_id: null,
        name: "Hall B End Plate",
        category: "gusset_plates",
        structural_tier: "secondary_connections",
        layer_group: "buildings",
        material_family: "steel",
        visible: true,
        locked: false,
        geometry: { kind: "box", size: [0.35, 0.55, 0.025] },
        transform: { position: [40, 10, 6], rotation_deg: [0, 0, 35], scale: [1, 1, 1] },
        material: { name: "steel", color: "#d97706", roughness: 0.45, metalness: 0.7 },
        zone_id: "hall_b",
        metadata: { zone_id: "hall_b", hole_dia_mm: 22 },
      },
    ],
    type_definitions: {
      "hw.bolt.hsfg_hex:M20x80-10.9": {
        type_id: "hw.bolt.hsfg_hex:M20x80-10.9",
        catalog_id: "hw.bolt.hsfg_hex",
        variant_id: "M20x80-10.9",
        name: "HSFG Bolt M20x80",
        category: "bolts_fasteners",
        layer_group: "buildings",
        geometry: { kind: "box", size: [0.03, 0.03, 0.08] },
        material: { name: "steel", family: "steel", color: "#475569", roughness: 0.4, metalness: 0.8 },
        unit_quantities: { length_m: 0.08, volume_m3: 2.5e-5, mass_kg: 0.2 },
      },
      "mep.valve.gate:DN100": {
        type_id: "mep.valve.gate:DN100",
        catalog_id: "mep.valve.gate",
        variant_id: "DN100",
        name: "Gate Valve DN100",
        category: "valves",
        layer_group: "pipeline",
        geometry: { kind: "box", size: [0.25, 0.25, 0.3] },
        material: { name: "steel", family: "steel", color: "#0284c7", roughness: 0.5, metalness: 0.6 },
        unit_quantities: { length_m: 0.25, volume_m3: 0.01, mass_kg: 18 },
      },
    },
    occurrence_patterns: [
      {
        pattern_id: "pat-hall_a-bolts-1",
        zone_id: "hall_a",
        assembly_id: "hall_a:ep_1",
        host_component_id: "hall_a:plate_1",
        type_id: "hw.bolt.hsfg_hex:M20x80-10.9",
        kind: "grid",
        base_transform: { position: [0, 0, 6], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
        grid: { rows: 4, cols: 2, pitch_x_m: 0.12, pitch_y_m: 0.09 },
        count: 8,
      },
      {
        pattern_id: "pat-hall_b-bolts-1",
        zone_id: "hall_b",
        assembly_id: "hall_b:ep_1",
        host_component_id: "hall_b:plate_1",
        type_id: "hw.bolt.hsfg_hex:M20x80-10.9",
        kind: "grid",
        base_transform: { position: [40, 10, 6], rotation_deg: [0, 0, 35], scale: [1, 1, 1] },
        grid: { rows: 4, cols: 2, pitch_x_m: 0.12, pitch_y_m: 0.09 },
        count: 8,
      },
      {
        pattern_id: "pat-valves-1",
        zone_id: "hall_a",
        assembly_id: "hall_a:mep_line_1",
        type_id: "mep.valve.gate:DN100",
        kind: "linear",
        base_transform: { position: [2, 2, 3], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
        grid: { pitch_x_m: 4 },
        count: 3,
      },
    ],
    overrides: {},
    metadata: { source: "test", frame: "local_enu_meters" },
  };
}

describe("Wave 4 W4-M2 Viewport Selection, Visibility Invariance, LOD, Patch Undo & Cesium/Three Parity", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useProjectStore.getState().clearSelection();
    useProjectStore.getState().resetViewportLod();
    useProjectStore.getState().clearComponentVisibilityOverrides();
    useProjectStore.getState().setScene3dLayers({
      buildings: true,
      pipeline: true,
      roads: true,
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("expands Two-Hall occurrence_patterns deterministically and routes 3-scope preview + override lock", async () => {
    const doc = buildTwoHallsDocument();
    const expanded = expandOccurrencePatterns(doc);
    // 2 primary plates + 8 Hall A bolts + 8 Hall B bolts + 3 valves = 21
    expect(expanded).toHaveLength(21);
    const firstBolt = expanded.find((c) => c.id === "occ::pat-hall_a-bolts-1::0");
    expect(firstBolt).toBeDefined();
    expect(firstBolt?.zone_id).toBe("hall_a");
    expect(firstBolt?.assembly_id).toBe("hall_a:ep_1");

    const impact = estimateDocument(doc);
    expect(impact).not.toBeNull();
    // 16 bolts * 0.2 kg + 3 valves * 18 kg + plates steel mass > 57.2 kg
    expect(impact!.quantities.steel_kg).toBeGreaterThan(57);

    useProjectStore.getState().setSelection({
      selectedIds: [firstBolt!.id],
      activeInstance: {
        id: firstBolt!.id,
        occurrenceId: firstBolt!.id,
        patternId: "pat-hall_a-bolts-1",
        typeId: "hw.bolt.hsfg_hex:M20x80-10.9",
        zoneId: "hall_a",
        assemblyId: "hall_a:ep_1",
        hostComponentId: "hall_a:plate_1",
        locked: false,
      },
      hierarchyPath: buildSelectionHierarchyPath(firstBolt, "Two-Hall Complex"),
      directTargetIds: [firstBolt!.id],
    });

    apiMocks.patch.mockResolvedValueOnce({ occurrence_id: firstBolt!.id, locked: true });
    apiMocks.post.mockResolvedValueOnce({
      edit_scope: "matching_copies",
      target_ids: [firstBolt!.id],
      affected_occurrence_ids: expanded
        .filter((c) => c.type_id === "hw.bolt.hsfg_hex:M20x80-10.9" && c.id !== firstBolt!.id)
        .map((c) => c.id),
      locked_occurrence_ids: [firstBolt!.id],
      affected_zone_ids: ["hall_a", "hall_b"],
      before_count: 16,
      after_count: 16,
      summary: "15 occurrence(s) will be updated across 2 zone(s); 1 locked exception(s) preserved.",
    });

    render(<ViewportSelectionHud projectId={42} revisionId={1} />);

    const region = screen.getByRole("region", { name: "Selection and edit scope" });
    expect(region).toBeInTheDocument();
    expect(screen.getByText("Two-Hall Complex")).toBeInTheDocument();
    expect(screen.getByText("hall_a")).toBeInTheDocument();
    expect(screen.getByText("hall_a:ep_1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "All Matching Copies" }));
    expect(useProjectStore.getState().editScope).toBe("matching_copies");

    fireEvent.click(screen.getByRole("button", { name: "Lock exception" }));
    await waitFor(() =>
      expect(apiMocks.patch).toHaveBeenCalledWith(
        `/api/projects/42/occurrences/${encodeURIComponent(firstBolt!.id)}/override-lock`,
        { locked: true, draft_id: null, base_revision_id: 1 },
      ),
    );
    expect(useProjectStore.getState().lockedExceptionIds).toContain(firstBolt!.id);

    fireEvent.click(screen.getByRole("button", { name: "Preview scope" }));
    await waitFor(() =>
      expect(apiMocks.post).toHaveBeenCalledWith(
        "/api/projects/42/part-edits/preview-scope",
        expect.objectContaining({
          edit_scope: "matching_copies",
          target_ids: [firstBolt!.id],
          locked_exception_ids: [firstBolt!.id],
        }),
      ),
    );
    expect(await screen.findByTestId("viewport-selection-preview-summary")).toHaveTextContent(
      "15 affected · 1 locked · 2 zone(s)",
    );
  });

  it("enforces strict visibility invariance when toggling unified 3D layers", () => {
    const doc = buildTwoHallsDocument();
    const expanded = expandOccurrencePatterns(doc);
    const beforeImpact = estimateDocument(doc);

    render(<Scene3DLayerPanel components={expanded} />);

    const buildingsBtn = screen.getByRole("button", { name: "Buildings" });
    fireEvent.click(buildingsBtn);

    // Unified display-only state updated
    expect(useProjectStore.getState().scene3dLayers.buildings).toBe(false);
    const hallABolt = expanded.find((c) => c.id === "occ::pat-hall_a-bolts-1::0")!;
    expect(
      isComponentVisibleInUnifiedLayers(hallABolt, useProjectStore.getState().scene3dLayers),
    ).toBe(false);

    // Engineering document visible flags remain strictly untouched (invariance)
    expect(doc.components.every((c) => c.visible === true)).toBe(true);
    expect(Object.values(doc.overrides ?? {}).every((ov) => ov.visible !== false)).toBe(true);
    expect(estimateDocument(doc)).toEqual(beforeImpact);

    // Toggling pipeline hides valves without mutating document
    toggleUnifiedLayerVisibility("pipeline", expanded);
    const valve = expanded.find((c) => c.id === "occ::pat-valves-1::0")!;
    expect(
      isComponentVisibleInUnifiedLayers(valve, useProjectStore.getState().scene3dLayers),
    ).toBe(false);
    expect(estimateDocument(doc)).toEqual(beforeImpact);
  });

  it("stores 60 undo steps as compact inverse JSON patches <= 50 MB and preserves siteEditOrder interleaving", async () => {
    const project = { id: 42, project_type: "building", center_lat: 0, center_lng: 0 } as Project;
    const scenario = { id: 7 } as DesignScenario;
    const initialDoc = documentFromGeometrySpec(project, scenario.id, {
      objects: [
        { kind: "box", name: "Column C1", layer: "column", size: [0.4, 0.4, 4], center: [0, 0, 2] },
      ],
    });
    const rev = {
      id: 1,
      project_id: project.id,
      scenario_id: scenario.id,
      revision_number: 1,
      source: "manual_edit",
      document: initialDoc,
      created_at: "2026-10-26T00:00:00Z",
    };
    apiMocks.getOptional.mockResolvedValue(rev);
    apiMocks.get.mockResolvedValue({ revisions: [rev] });

    const { result } = renderHook(() =>
      useEditableModelEditor({ project, scenario, localSandbox: false, onSaved: vi.fn() }),
    );
    await waitFor(() => expect(result.current.baseRevision?.id).toBe(1));

    const compId = result.current.document!.components[0].id;
    for (let step = 1; step <= 62; step += 1) {
      act(() => {
        result.current.updateComponent(compId, { name: `Column Step ${step}` });
      });
    }

    expect(result.current.document!.components[0].name).toBe("Column Step 62");
    expect(result.current.canUndo).toBe(true);
    expect(result.current.undoBufferBytes).toBeGreaterThan(0);
    expect(result.current.undoBufferBytes).toBeLessThanOrEqual(50 * 1024 * 1024);

    act(() => {
      result.current.undo();
    });
    expect(result.current.document!.components[0].name).toBe("Column Step 61");
    expect(result.current.canRedo).toBe(true);

    // Interleaved site geometry edit invalidates redo of model edit across siteEditOrder boundary
    act(() => {
      useProjectStore.setState({ siteEditOrder: useProjectStore.getState().siteEditOrder + 1 });
    });
    expect(result.current.canRedo).toBe(false);
  });

  it("achieves Three.js + CesiumJS instanced picking parity, BVH raycasting & THREE.LOD tiering", async () => {
    const doc = buildTwoHallsDocument();
    const expanded = expandOccurrencePatterns(doc);

    // 1. Three.js scene-wide pooled InstancedMesh keyed by (type_id, material_key)
    const { pools, singles } = partitionComponentsForPooledInstancing(expanded, 2);
    expect(singles).toHaveLength(2); // 2 distinct host plates
    expect(pools).toHaveLength(2); // 16 bolts pool + 3 valves pool
    const boltPool = pools.find((p) => p.typeId === "hw.bolt.hsfg_hex:M20x80-10.9")!;
    expect(boltPool.occurrenceIds).toHaveLength(16);
    expect(resolvePooledInstancePick(boltPool.occurrenceIds, 9)).toBe("occ::pat-hall_b-bolts-1::1");
    expect(resolvePooledInstancePick(boltPool.occurrenceIds, 99)).toBeNull();

    // 2. three-mesh-bvh MeshBVH construction
    const boxGeom = new THREE.BoxGeometry(0.1, 0.1, 0.1);
    const bvh = ensureGeometryBvh(boxGeom);
    expect(bvh).not.toBeNull();
    disposeGeometryBvh(boxGeom);
    boxGeom.dispose();

    // 3. THREE.LOD driven by renderResolution
    const lodDetailed = createLodGroupForResolution(new THREE.Object3D(), new THREE.Object3D(), "detailed");
    const lodSimplified = createLodGroupForResolution(new THREE.Object3D(), new THREE.Object3D(), "simplified");
    expect(lodDetailed.levels).toHaveLength(2);
    expect(lodDetailed.levels[1].distance).toBe(140);
    expect(lodSimplified.levels).toHaveLength(1);

    // 4. CesiumJS per-occurrence pick payload (never overwritten by single parent entity)
    const addedEntities: Array<{ id: string; properties?: Record<string, unknown> }> = [];
    const addedPrimitives: Array<{ geometryInstances?: Array<{ id: unknown }> | { id: unknown } }> = [];

    class FakeMatrix4 {
      elements = new Array(16).fill(0);
      static multiply = (_a: unknown, _b: unknown, out: FakeMatrix4) => out;
      static getTranslation = () => ({ x: 0, y: 0, z: 0 });
      static multiplyByPoint = (_m: unknown, p: { x: number; y: number; z: number }) => p;
      static multiplyByPointAsVector = (_m: unknown, p: { x: number; y: number; z: number }) => p;
    }
    class FakeCartesian3 {
      x: number;
      y: number;
      z: number;
      constructor(x = 0, y = 0, z = 0) {
        this.x = x;
        this.y = y;
        this.z = z;
      }
      static fromDegrees = (lng: number, lat: number, h = 0) => new FakeCartesian3(lng, lat, h);
    }
    class FakeColor {
      static lerp = (a: unknown) => a;
      static fromCssColorString = () => new FakeColor();
      withAlpha = () => this;
    }
    class FakeCesiumPrimitive {
      geometryInstances: Array<{ id: unknown }> | { id: unknown };
      componentId?: string;
      constructor(opts: { geometryInstances: Array<{ id: unknown }> | { id: unknown } }) {
        this.geometryInstances = opts.geometryInstances;
      }
    }

    const fakeCesium = {
      Transforms: { eastNorthUpToFixedFrame: () => new FakeMatrix4() },
      Cartesian3: FakeCartesian3,
      Cartesian2: class {
        constructor(public x = 0, public y = 0) {}
      },
      Matrix4: FakeMatrix4,
      BoundingSphere: class {
        constructor(public center = new FakeCartesian3(), public radius = 1) {}
        static fromVertices = () => new fakeCesium.BoundingSphere();
        static fromBoundingSpheres = () => new fakeCesium.BoundingSphere();
      },
      Color: FakeColor,
      ColorGeometryInstanceAttribute: { fromColor: () => ({}) },
      GeometryAttribute: class {},
      GeometryAttributes: class {},
      ComponentDatatype: { DOUBLE: "DOUBLE", FLOAT: "FLOAT" },
      PrimitiveType: { TRIANGLES: "TRIANGLES" },
      Geometry: class {},
      GeometryInstance: class {
        id: unknown;
        constructor(opts: { id: unknown }) {
          this.id = opts.id;
        }
      },
      PerInstanceColorAppearance: class {},
      ShadowMode: { ENABLED: 1, DISABLED: 0 },
      Primitive: FakeCesiumPrimitive,
      PrimitiveCollection: class {
        add(p: FakeCesiumPrimitive) {
          addedPrimitives.push(p);
          return p;
        }
      },
      DistanceDisplayCondition: class {},
      VerticalOrigin: { BOTTOM: 0 },
      ArcType: { NONE: 0 },
    };

    const fakeEntities = {
      add(spec: { id: string; properties?: Record<string, unknown> }) {
        addedEntities.push(spec);
        return spec;
      },
    };

    const cesiumResult = buildSandboxMapPrimitives(
      fakeCesium as unknown as typeof import("cesium"),
      fakeEntities as unknown as import("cesium").EntityCollection,
      doc,
      [],
      0,
    );
    expect(cesiumResult.instancedElementCount).toBe(19); // 16 bolts + 3 valves
    expect(cesiumResult.instancedDrawCalls).toBe(2);

    const instancedGis = addedPrimitives.flatMap((p) =>
      Array.isArray(p.geometryInstances) ? p.geometryInstances : [],
    );
    expect(instancedGis).toHaveLength(19);
    const extractedOccIds = instancedGis.map((gi) => extractCesiumPickPayload(gi.id)?.occurrenceId);
    expect(new Set(extractedOccIds).size).toBe(19);
    expect(extractedOccIds).toContain("occ::pat-hall_a-bolts-1::0");
    expect(extractedOccIds).toContain("occ::pat-hall_b-bolts-1::7");

    // 5. 3-scope transform staging routes through /part-edits/stage
    apiMocks.post.mockResolvedValueOnce({ draft_id: "draft-1", status: "ACTIVE" });
    await stageThreeScopeTransform({
      projectId: 42,
      editScope: "whole_assembly",
      lockedExceptionIds: ["occ::pat-hall_a-bolts-1::0"],
      patches: [
        {
          id: "occ::pat-hall_a-bolts-1::1",
          transform: { position: [0.2, 0, 6], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
        },
      ],
    });
    expect(apiMocks.post).toHaveBeenCalledWith(
      "/api/projects/42/part-edits/stage",
      expect.objectContaining({
        edit_scope: "whole_assembly",
        target_ids: ["occ::pat-hall_a-bolts-1::1"],
        locked_exception_ids: ["occ::pat-hall_a-bolts-1::0"],
      }),
    );
  });

  it("renders ViewportLodHud & clamps UnifiedStudioViewport split_2d_3d separator to 0.25..0.75", () => {
    expect(clampSplitRatio(0.1)).toBe(0.25);
    expect(clampSplitRatio(0.9)).toBe(0.75);
    expect(clampSplitRatio(0.6)).toBe(0.6);

    useProjectStore.getState().setViewportMode("split_2d_3d");
    useProjectStore.getState().setLodMetrics({
      activeEngine: "three",
      instancedElementCount: 50000,
      instancedDrawCalls: 4,
      activeCameraDistanceM: 28.5,
    });

    const project = { id: 42, name: "Two-Hall", project_type: "building", status: "active" } as Project;
    render(<UnifiedStudioViewport project={project} />);

    const lodHud = screen.getByTestId("viewport-lod-hud");
    expect(lodHud).toHaveTextContent("LOD-350 Detailed");
    expect(lodHud).toHaveTextContent("50000 inst · 4 draws");

    fireEvent.change(screen.getByLabelText("Render resolution"), { target: { value: "simplified" } });
    expect(useProjectStore.getState().renderResolution).toBe("simplified");
    expect(screen.getByTestId("lod-tier-label")).toHaveTextContent("LOD-200 Simplified");

    const separator = screen.getByRole("separator", { name: "Resize 3D and 2D panes" });
    expect(separator).toHaveAttribute("aria-valuenow", "50");

    for (let i = 0; i < 8; i += 1) {
      fireEvent.keyDown(separator, { key: "ArrowLeft" });
    }
    expect(separator).toHaveAttribute("aria-valuenow", "25");

    fireEvent.keyDown(separator, { key: "End" });
    expect(separator).toHaveAttribute("aria-valuenow", "75");

    act(() => {
      useProjectStore.getState().setViewportMode("canvas_2d");
    });
    expect(screen.queryByTestId("viewport-lod-hud")).toBeNull();

    render(<ViewportLodHud />);
    expect(screen.getAllByTestId("viewport-lod-hud")).toHaveLength(1);
  });
});
