import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { EditableModelDocument } from "@/lib/types";
import type { WorkspaceCommand } from "@/lib/workspace-assistant";
import { useProjectStore } from "@/stores/projectStore";

const cesiumMocks = vi.hoisted(() => {
  const postRenderListeners = new Set<() => void>();
  const flyCalls: Array<{ duration?: number }> = [];
  let fakeCanvas: HTMLCanvasElement | null = null;

  class FakeMatrix4 {
    0 = 1; 1 = 0; 2 = 0; 3 = 0;
    4 = 0; 5 = 1; 6 = 0; 7 = 0;
    8 = 0; 9 = 0; 10 = 1; 11 = 0;
    12 = 0; 13 = 0; 14 = 0; 15 = 1;
    static IDENTITY = new FakeMatrix4();
    static clone = (m: FakeMatrix4) => Object.assign(new FakeMatrix4(), m);
    static multiply = (_a: FakeMatrix4, _b: FakeMatrix4, out: FakeMatrix4) => out;
    static multiplyByPoint = (_m: FakeMatrix4, p: FakeCartesian3, out: FakeCartesian3) => Object.assign(out, p);
    static multiplyByPointAsVector = (_m: FakeMatrix4, p: FakeCartesian3, out: FakeCartesian3) => Object.assign(out, p);
    static getTranslation = (_m: FakeMatrix4, out: FakeCartesian3) => Object.assign(out, { x: 0, y: 0, z: 0 });
    static inverseTransformation = (_m: FakeMatrix4, out: FakeMatrix4) => out;
  }
  class FakeCartesian3 {
    constructor(public x = 0, public y = 0, public z = 0) {}
    static UNIT_Z = new FakeCartesian3(0, 0, 1);
    static UNIT_X = new FakeCartesian3(1, 0, 0);
    static fromDegrees = (lng: number, lat: number, h = 0) => new FakeCartesian3(lng, lat, h);
    static fromRadians = (lng: number, lat: number, h = 0) => new FakeCartesian3(lng, lat, h);
    static fromCartesian = () => ({ longitude: 1.34, latitude: 0.21, height: 10 });
    static distance = () => 10;
    static subtract = (a: FakeCartesian3, b: FakeCartesian3, out: FakeCartesian3) => Object.assign(out, { x: a.x - b.x, y: a.y - b.y, z: a.z - b.z });
    static normalize = (a: FakeCartesian3, out: FakeCartesian3) => Object.assign(out, a);
    static cross = (_a: FakeCartesian3, _b: FakeCartesian3, out: FakeCartesian3) => Object.assign(out, { x: 0, y: 0, z: 1 });
    static magnitude = () => 1;
  }
  class FakeBoundingSphere {
    constructor(public center = new FakeCartesian3(5, 0, 1.5), public radius = 3) {}
    static fromVertices = () => new FakeBoundingSphere();
    static fromBoundingSpheres = (arr: FakeBoundingSphere[]) => arr[0] ?? new FakeBoundingSphere();
    static fromPoints = () => new FakeBoundingSphere();
  }
  class FakeColor {
    constructor(public red = 0.5, public green = 0.5, public blue = 0.5, public alpha = 1) {}
    withAlpha = (a: number) => new FakeColor(this.red, this.green, this.blue, a);
    static WHITE = new FakeColor(1, 1, 1, 1);
    static BLACK = new FakeColor(0, 0, 0, 1);
    static RED = new FakeColor(1, 0, 0, 1);
    static LIME = new FakeColor(0, 1, 0, 1);
    static DODGERBLUE = new FakeColor(0, 0.5, 1, 1);
    static fromCssColorString = () => new FakeColor();
    static lerp = (a: FakeColor, _b: FakeColor, _t: number, out: FakeColor) => Object.assign(out, a);
  }
  class FakePropertyBag {
    private data: Record<string, unknown>;
    constructor(data: Record<string, unknown> = {}) {
      this.data = data;
      Object.assign(this, data);
    }
    getValue = () => this.data;
  }
  class FakeEntityCollection {
    private map = new Map<string, { id: string; show: boolean; position?: { getValue: () => FakeCartesian3 }; properties?: FakePropertyBag; label?: unknown }>();
    values: Array<{ id: string; show: boolean; position?: { getValue: () => FakeCartesian3 }; properties?: FakePropertyBag; label?: unknown }> = [];
    collectionChanged = { addEventListener: () => () => {} };
    add = (spec: { id?: string; show?: boolean; position?: FakeCartesian3; properties?: Record<string, unknown>; label?: unknown }) => {
      const id = spec.id ?? `ent-${this.values.length}`;
      const entity = {
        id,
        show: spec.show ?? true,
        position: spec.position ? { getValue: () => spec.position! } : undefined,
        properties: spec.properties ? new FakePropertyBag(spec.properties) : undefined,
        label: spec.label,
      };
      this.map.set(id, entity);
      this.values.push(entity);
      return entity;
    };
    getById = (id: string) => this.map.get(id);
    remove = (entity: { id: string }) => {
      this.map.delete(entity.id);
      this.values = this.values.filter((e) => e !== entity);
      return true;
    };
    removeById = (id: string) => {
      const entity = this.map.get(id);
      if (!entity) return false;
      return this.remove(entity);
    };
    removeAll = () => {
      this.map.clear();
      this.values.length = 0;
    };
  }
  class FakeCustomDataSource {
    entities = new FakeEntityCollection();
    constructor(public name: string) {}
  }
  class FakePrimitiveCollection {
    items: Array<{ ready?: boolean; isDestroyed?: () => boolean }> = [];
    get length() { return this.items.length; }
    add = (p: { ready?: boolean; isDestroyed?: () => boolean }) => {
      if (p && p.ready === undefined) p.ready = true;
      this.items.push(p);
      return p;
    };
    get = (i: number) => this.items[i];
    remove = (p: unknown) => {
      this.items = this.items.filter((x) => x !== p);
    };
    contains = (p: unknown) => this.items.includes(p as never);
    raiseToTop = () => {};
    isDestroyed = () => false;
  }

  return {
    postRenderListeners,
    flyCalls,
    setCanvas: (c: HTMLCanvasElement | null) => { fakeCanvas = c; },
    flushPostRender: () => {
      for (const fn of Array.from(postRenderListeners)) fn();
    },
    FakeCesium: {
      Matrix4: FakeMatrix4,
      Cartesian3: FakeCartesian3,
      Cartesian4: class { constructor(public x = 0, public y = 0, public z = 0, public w = 0) {} },
      Cartesian2: class { constructor(public x = 0, public y = 0) {} },
      BoundingSphere: FakeBoundingSphere,
      Color: FakeColor,
      ColorGeometryInstanceAttribute: { fromColor: () => ({}) },
      Geometry: class { constructor(public opts: unknown) {} },
      GeometryAttributes: class {},
      GeometryAttribute: class {},
      ComponentDatatype: { DOUBLE: "DOUBLE", FLOAT: "FLOAT" },
      PrimitiveType: { TRIANGLES: "TRIANGLES" },
      GeometryInstance: class { constructor(public opts: unknown) { Object.assign(this, opts); } },
      PerInstanceColorAppearance: class {
        private _fragmentShaderSource: string;
        constructor(opts?: { fragmentShaderSource?: string }) {
          this._fragmentShaderSource = opts?.fragmentShaderSource ?? "void main() {}";
        }
        get fragmentShaderSource() {
          return this._fragmentShaderSource;
        }
      },
      ShadowMode: { ENABLED: 1, DISABLED: 0 },
      Primitive: class {
        ready = true;
        isDestroyed = () => false;
        constructor(opts?: Record<string, unknown>) {
          if (opts) Object.assign(this, opts);
        }
      },
      PrimitiveCollection: FakePrimitiveCollection,
      CustomDataSource: FakeCustomDataSource,
      ConstantProperty: class { constructor(public v: unknown) {} },
      HeadingPitchRange: class { constructor(public h = 0, public p = 0, public r = 0) {} },
      HeadingPitchRoll: class {},
      EllipsoidTerrainProvider: class {},
      Terrain: class { constructor(public opts: unknown) {} },
      Ellipsoid: { WGS84: {} },
      Math: { toRadians: (d: number) => (d * Math.PI) / 180, toDegrees: (r: number) => (r * 180) / Math.PI },
      JulianDate: { now: () => 0 },
      Transforms: {
        eastNorthUpToFixedFrame: () => new FakeMatrix4(),
        headingPitchRollQuaternion: () => ({}),
      },
      SceneTransforms: {
        worldToWindowCoordinates: () => ({ x: 240, y: 200 }),
      },
      Cartographic: {
        fromCartesian: () => ({ longitude: 1.34, latitude: 0.21, height: 10 }),
        clone: (c: unknown) => c,
      },
      sampleTerrainMostDetailed: async () => [],
      ClippingPlaneCollection: class { enabled = false; removeAll = () => {}; add = () => {}; },
      ClippingPlane: class {},
      ScreenSpaceEventHandler: class {
        setInputAction = () => {};
        removeInputAction = () => {};
        destroy = () => {};
        isDestroyed = () => false;
      },
      ScreenSpaceEventType: { LEFT_CLICK: 0, MOUSE_MOVE: 1 },
      CameraEventType: { PINCH: 0, LEFT_DRAG: 1, RIGHT_DRAG: 2, MIDDLE_DRAG: 3, WHEEL: 4 },
      KeyboardEventModifier: { SHIFT: 0, CTRL: 1 },
      DistanceDisplayCondition: class {},
      VerticalOrigin: { BOTTOM: 0 },
      ArcType: { NONE: 0 },
      Viewer: class {
        canvas: HTMLCanvasElement;
        bottomContainer = document.createElement("div");
        clock = { currentTime: 0 };
        entities = new FakeEntityCollection();
        dataSources = {
          list: [] as FakeCustomDataSource[],
          add: async (ds: FakeCustomDataSource) => { this.dataSources.list.push(ds); return ds; },
          getByName: (name: string) => this.dataSources.list.filter((d) => d.name === name),
          remove: () => true,
        };
        imageryLayers = { removeAll: () => {}, addImageryProvider: () => {} };
        terrainProvider = {};
        screenSpaceEventHandler = { removeInputAction: () => {} };
        camera = {
          positionWC: new FakeCartesian3(),
          positionCartographic: { height: 1250 },
          heading: 0,
          frustum: { fovy: Math.PI / 3 },
          changed: { addEventListener: () => () => {} },
          moveRight: () => {},
          cancelFlight: () => {},
          setView: () => {},
          flyTo: (opts: { complete?: () => void }) => { opts.complete?.(); },
          flyToBoundingSphere: (_s: unknown, opts: { duration?: number; complete?: () => void }) => {
            flyCalls.push({ duration: opts.duration });
            opts.complete?.();
          },
          getPickRay: () => ({ origin: new FakeCartesian3(0, 0, 20), direction: new FakeCartesian3(0, 0, -1) }),
          pickEllipsoid: () => new FakeCartesian3(),
        };
        scene: Record<string, unknown>;
        constructor(container: HTMLElement) {
          const canvas = document.createElement("canvas");
          Object.defineProperty(canvas, "clientWidth", { value: 800, configurable: true });
          Object.defineProperty(canvas, "clientHeight", { value: 600, configurable: true });
          canvas.getBoundingClientRect = () => ({ left: 0, top: 0, right: 800, bottom: 600, width: 800, height: 600, x: 0, y: 0, toJSON: () => ({}) });
          container.appendChild(canvas);
          fakeCanvas = canvas;
          this.canvas = canvas;
          this.scene = {
            canvas,
            requestRenderMode: true,
            maximumRenderTimeChange: Infinity,
            backgroundColor: new FakeColor(),
            globe: {
              depthTestAgainstTerrain: true,
              showGroundAtmosphere: true,
              atmosphereBrightnessShift: 0,
              atmosphereSaturationShift: 0,
              baseColor: new FakeColor(),
              show: true,
              getHeight: () => 0,
              pick: () => new FakeCartesian3(),
              tileLoadProgressEvent: { addEventListener: () => () => {} },
            },
            fog: { enabled: false, density: 0 },
            screenSpaceCameraController: { maximumZoomDistance: 1e7, enableRotate: true, enableTranslate: true, enableZoom: true, enableTilt: true },
            primitives: new FakePrimitiveCollection(),
            renderError: { addEventListener: () => () => {} },
            postRender: {
              addEventListener: (fn: () => void) => {
                postRenderListeners.add(fn);
                return () => postRenderListeners.delete(fn);
              },
            },
            requestRender: () => {
              queueMicrotask(() => {
                for (const fn of Array.from(postRenderListeners)) fn();
              });
            },
          };
        }
        render = () => {};
        resize = () => {};
        destroy = () => {};
        isDestroyed = () => false;
      },
    },
    getCanvas: () => fakeCanvas,
  };
});

vi.mock("maplibre-gl", () => ({ default: {} }));
vi.mock("@/lib/cesium-runtime", () => ({
  loadCesiumRuntime: () => Promise.resolve(cesiumMocks.FakeCesium),
}));

vi.mock("@/lib/map-imagery", () => ({
  basemapFor3d: () => "satellite",
  buildCesiumSectionPlanes: () => null,
  createPhotorealisticTileState: () => ({}),
  createVectorTileImageryProvider: () => ({}),
  destroyPhotorealisticTiles: (_v: unknown, state: unknown) => state,
  fetchMapRuntimeConfig: () => Promise.resolve({ cesium_ion_token: null, google_maps_api_key: null }),
  loadCesiumBasemapProvider: () => Promise.resolve({}),
  resetImageryAlpha: () => {},
  syncPhotorealisticTiles: () => Promise.resolve({}),
}));

vi.mock("@/lib/cesium-scene", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/cesium-scene")>();
  return {
    ...actual,
    applyGlobeTranslucency: () => {},
    cesiumDevLog: () => {},
    normalizeGroundElevationM: (v: number) => v,
    safeDestroyCesium: () => {},
  };
});

vi.mock("@/lib/graphics-runtime", () => ({
  bindWorkspaceGraphics: () => ({ dispose: () => {} }),
  detectGraphicsHardware: () => ({ tier: "high" }),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      get: vi.fn().mockResolvedValue({ placement: null }),
      post: vi.fn().mockResolvedValue({}),
      getOptional: vi.fn().mockResolvedValue(null),
    },
    getSurveyDem: vi.fn().mockResolvedValue(null),
    authRequired: () => false,
    getAuthToken: () => null,
  };
});

vi.mock("./SunStudyControls", () => ({ default: () => null }));
vi.mock("./EngineeringEvidencePanel", () => ({ default: () => null }));
vi.mock("./MeasurementResult", () => ({ default: () => null }));
vi.mock("./WorkspaceSearch", () => ({ default: () => null }));

import CesiumView, { bindSplitClippingToCollection } from "./CesiumView";

beforeEach(() => {
  cesiumMocks.postRenderListeners.clear();
  cesiumMocks.flyCalls.length = 0;
  cesiumMocks.setCanvas(null);
  useProjectStore.setState({
    activeTool: "select",
    scene3dMeasureTool: "none",
    xrayMode: "off",
    heatmapMode: false,
    utilizationHeatmapEnabled: false,
    federatedComponents: [],
    componentVisibilityOverrides: {},
    hiddenComponentIds: [],
  });
});

afterEach(() => {
  cleanup();
});

describe("CesiumView primitiveProposal outcome emission", () => {
  it("frames primitiveProposal immediately with duration: 0 and emits geoai:workspace-outcome to enable Apply column", async () => {
    const command: WorkspaceCommand = {
      kind: "workspace_action",
      actionId: "act-col-1",
      projectId: 1,
      revisionId: 1,
      projectName: "Desktop smoke project",
      documentHash: "hash-1",
      operation: "prepare_primitive_preview",
      componentIds: ["preview-col-1"],
      candidate: {
        id: "preview-col-1",
        name: "Preview column",
        category: "column",
        parent_id: null,
        visible: true,
        locked: false,
        geometry: { kind: "box", size: [0.4, 0.5, 3] },
        transform: { position: [5, 0, 1.5], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
        material: { name: "Concrete", color: "#94A3B8", roughness: 0.7, metalness: 0.1 },
      },
      validation: { name: "prepare_primitive_preview", arguments: {} },
    };

    const doc: EditableModelDocument = {
      schema_version: 1,
      project_id: 1,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 77, lat: 12, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      components: [
        {
          id: "local-only-component",
          name: "Local-only column",
          category: "column",
          parent_id: null,
          visible: true,
          locked: false,
          geometry: { kind: "box", size: [0.4, 0.4, 3] },
          transform: { position: [0, 0, 1.5], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
          material: { name: "Appearance", color: "#60A5FA", roughness: 0.5, metalness: 0.2 },
        },
        command.candidate!,
      ],
      metadata: { source: "test", frame: "local_enu_meters" },
    };

    const outcomes: Array<{ actionId: string; ok: boolean }> = [];
    const onOutcome = (ev: Event) => {
      outcomes.push((ev as CustomEvent<{ actionId: string; ok: boolean }>).detail);
    };
    window.addEventListener("geoai:workspace-outcome", onOutcome);

    const mockEditor = {
      document: doc,
      baseRevision: { id: 1, document: doc },
      dirty: false,
      saving: false,
      loading: false,
      loadError: "",
      tool: "select",
      selectedIds: [],
      select: vi.fn(),
      selectMany: vi.fn(),
      setTool: vi.fn(),
      coordinateMode: "local",
      pivotMode: "individual",
      snapMeters: 0.1,
      rotationSnap: 15,
      scaleSnap: 0.1,
      commitTransforms: vi.fn(),
      setPlatformPreview: vi.fn(),
      applyPrimitivePreview: vi.fn(),
      save: vi.fn(),
      platformPreview: {
        source: doc,
        document: doc,
        label: "Proposed column",
        proposal: command,
      },
    } as unknown as EditableModelEditor;

    try {
      render(
        <CesiumView
          projectId={1}
          scenarioId={1}
          editableModel={doc}
          editor={mockEditor}
          modelRevisionId={1}
          center={[77.5946, 12.9716]}
        />,
      );

      await waitFor(() => {
        expect(outcomes.some((o) => o.actionId === "act-col-1" && o.ok)).toBe(true);
      });

      await act(async () => {
        await Promise.resolve();
      });

      expect(cesiumMocks.flyCalls.some((f) => f.duration === 0)).toBe(true);
      const canvas = cesiumMocks.getCanvas();
      expect(canvas?.dataset.sandboxReady).toBe("true");
      expect(canvas?.dataset.primitivePreview).toBe("act-col-1");
      expect(canvas?.dataset.modelProject).toBe("1");

      const applyBtn = screen.getByRole("button", { name: "Apply column" });
      expect(applyBtn).toBeEnabled();
    } finally {
      window.removeEventListener("geoai:workspace-outcome", onOutcome);
    }
  });

  it("bindSplitClippingToCollection updates getter-only Cesium PerInstanceColorAppearance without throwing", () => {
    const app = new cesiumMocks.FakeCesium.PerInstanceColorAppearance({
      fragmentShaderSource: "in vec3 v_positionEC; void main() { out_FragColor = vec4(1.0); }",
    });
    const prim = new cesiumMocks.FakeCesium.Primitive({ appearance: app });
    const collection = new cesiumMocks.FakeCesium.PrimitiveCollection();
    collection.add(prim);

    expect(() =>
      bindSplitClippingToCollection(cesiumMocks.FakeCesium, collection, null, {
        plane: { x: 1, y: 0, z: 0, w: -2 },
        active: 1,
      }),
    ).not.toThrow();
    expect(app.fragmentShaderSource).toContain("u_splitPlaneEC");
    expect((app as unknown as { uniforms?: { u_splitClipActive?: number } }).uniforms?.u_splitClipActive).toBe(1);
  });
});
