import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import * as THREE from "three";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import Studio2DWorkbench, { computeThreePointArc } from "@/components/viewport/Studio2DWorkbench";
import PrecisionCadViewport, {
  isComponentReadOnlyForStudio,
  snapTransformValue,
  type ModelDiffResponse,
} from "@/components/viewport/PrecisionCadViewport";
import UnifiedStudioViewport from "@/components/viewport/UnifiedStudioViewport";
import { createDefaultCadDocument } from "@/lib/arch-cad-kernel";
import { cad2dApi, publishBatchUrl, type Federated2DUnderlayPrimitive } from "@/lib/cad2d-api";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { EditableModelDocument } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

const transformControlsSpy = vi.fn();
let latestTransformProps: Record<string, unknown> | null = null;
const mockOrbitInstance = {
  enabled: true,
  target: new THREE.Vector3(),
  update: vi.fn(),
};

vi.mock("@react-three/fiber", () => ({
  Canvas: ({ children }: { children?: ReactNode }) => (
    <div data-testid="mock-r3f-canvas">{children}</div>
  ),
  useFrame: () => {},
}));

const transformListeners = new Map<string, Set<(ev: { value?: unknown }) => void>>();
const mockTransformInstance = {
  addEventListener: (type: string, fn: (ev: { value?: unknown }) => void) => {
    let set = transformListeners.get(type);
    if (!set) {
      set = new Set();
      transformListeners.set(type, set);
    }
    set.add(fn);
  },
  removeEventListener: (type: string, fn: (ev: { value?: unknown }) => void) => {
    transformListeners.get(type)?.delete(fn);
  },
  dispatchEvent: (type: string, ev: { value?: unknown }) => {
    transformListeners.get(type)?.forEach((fn) => fn(ev));
  },
};

vi.mock("@react-three/drei", () => ({
  OrbitControls: ({ ref }: { ref?: unknown }) => {
    if (ref && typeof ref === "object" && "current" in ref) {
      (ref as { current: typeof mockOrbitInstance }).current = mockOrbitInstance;
    }
    return <div data-testid="mock-orbit-controls" />;
  },
  TransformControls: ({ ref, ...props }: Record<string, unknown>) => {
    if (ref && typeof ref === "object" && "current" in ref) {
      (ref as { current: typeof mockTransformInstance }).current = mockTransformInstance;
    }
    latestTransformProps = props;
    transformControlsSpy(props);
    return <div data-testid="mock-transform-controls" data-mode={String(props.mode ?? "")} />;
  },
  PerspectiveCamera: () => null,
  OrthographicCamera: () => null,
  Grid: () => null,
  Edges: () => null,
  GizmoHelper: ({ children }: { children?: ReactNode }) => <>{children}</>,
  GizmoViewcube: () => null,
}));

vi.mock("@/components/map/MapViewerArea", () => ({
  default: () => <div data-testid="mock-map-viewer" />,
}));

vi.mock("@/components/workspace/LiveGenerationPreview", () => ({
  default: () => null,
}));

describe("Studio2DWorkbench, cad2d-api, PrecisionCadViewport & UnifiedStudioViewport", () => {
  beforeAll(() => {
    class ResizeObserverStub {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;

    HTMLCanvasElement.prototype.getContext = vi.fn(() => {
      const noop = () => {};
      return {
        save: noop,
        restore: noop,
        fillRect: noop,
        strokeRect: noop,
        clearRect: noop,
        beginPath: noop,
        closePath: noop,
        moveTo: noop,
        lineTo: noop,
        arc: noop,
        quadraticCurveTo: noop,
        fill: noop,
        stroke: noop,
        fillText: noop,
        translate: noop,
        rotate: noop,
        setTransform: noop,
        setLineDash: noop,
        fillStyle: "#ffffff",
        strokeStyle: "#000000",
        lineWidth: 1,
        font: "10px sans-serif",
        textAlign: "left",
        textBaseline: "alphabetic",
        globalAlpha: 1,
      } as unknown as CanvasRenderingContext2D;
    }) as unknown as typeof HTMLCanvasElement.prototype.getContext;
  });

  beforeEach(() => {
    useProjectStore.getState().resetStudioState();
    useProjectStore.getState().setActiveClashFocus(null);
    useProjectStore.getState().setSectionClipLine(null);
    transformControlsSpy.mockClear();
    latestTransformProps = null;
    mockOrbitInstance.enabled = true;

    vi.spyOn(cad2dApi, "getDocument").mockResolvedValue({
      project_id: 42,
      scenario_id: 1,
      revision_id: 1,
      journal_seq: 0,
      blob_sha256: "abc123",
      cad_etag: '"cad-42-0-abc123"',
      head_etag: '"rev-1-xyz"',
      drift_detected: false,
      locks: [],
      document: createDefaultCadDocument(),
    });
    vi.spyOn(cad2dApi, "listEngines").mockResolvedValue({
      project_id: 42,
      engines: [
        {
          engine_id: "ezdxf",
          label: "ezdxf Built-in Kernel",
          license: "MIT",
          available: true,
          builtin: true,
          supported_formats: ["dxf"],
          binary_path: null,
        },
      ],
    });
    vi.spyOn(cad2dApi, "fetchFederated2DUnderlay").mockResolvedValue({
      project_id: 42,
      studio_id: "architecture",
      federated_revision_id: 1,
      items: [],
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders discipline-specific 2D toolsets for all 4 studios and hides raw chrome inside Advanced CAD popover", async () => {
    const { rerender } = render(<Studio2DWorkbench studioId="architecture" projectId={42} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42));

    expect(screen.getByRole("button", { name: "Wall (W)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Door (DR)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stair (ST)" })).toBeInTheDocument();

    // No literal lock emoji in sheet bar; raw chrome collapsed under Advanced CAD
    expect(screen.queryByText(/🔒/)).toBeNull();
    expect(screen.queryByTestId("arch-2d-advanced-cad-popover")).toBeNull();
    fireEvent.click(screen.getByTestId("arch-2d-advanced-cad-btn"));
    expect(screen.getByTestId("arch-2d-advanced-cad-popover")).toBeInTheDocument();
    expect(screen.getByText(/seq #0/)).toBeInTheDocument();
    expect(screen.getByText(/CAD ETag:/)).toBeInTheDocument();
    expect(screen.getByTestId("arch-2d-wasm-tab")).toBeInTheDocument();

    // Structural toolset
    rerender(<Studio2DWorkbench studioId="structural" projectId={42} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42, "structural"));
    expect(screen.getByRole("button", { name: "Grid (GR)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Column (CL)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Beam (BM)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Slab (SL)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Footing (FT)" })).toBeInTheDocument();

    // MEPF toolset
    rerender(<Studio2DWorkbench studioId="mepf" projectId={42} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42, "mepf"));
    expect(screen.getByRole("button", { name: "Duct (DU)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pipe (PP)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tray (TR)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Equipment (EQ)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Riser (RS)" })).toBeInTheDocument();

    // Civil toolset
    rerender(<Studio2DWorkbench studioId="civil" projectId={42} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42, "civil"));
    expect(screen.getByRole("button", { name: "Alignment (AL)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Corridor (CR)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Drainage (DN)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "RetainingWall (RW)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Borehole (BH)" })).toBeInTheDocument();
  });

  it("routes studio-scoped cad2dApi endpoints cleanly while preserving default /cad2d/* path", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ project_id: 42, studio_id: "mepf", items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.restoreAllMocks();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      new Response(JSON.stringify({ project_id: 42, studio_id: "mepf", items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await cad2dApi.getDocument(42);
    expect(String(fetchMock.mock.calls[0][0])).toContain("/api/v2/projects/42/cad2d/document");

    await cad2dApi.getDocument(42, "structural");
    expect(String(fetchMock.mock.calls[1][0])).toContain("/api/v2/projects/42/studios/structural/cad2d/document");

    await cad2dApi.fetchFederated2DUnderlay(42, "mepf");
    expect(String(fetchMock.mock.calls[2][0])).toContain("/api/v2/projects/42/studios/mepf/cad2d/underlay/federated");

    expect(publishBatchUrl(42, "civil", { format: "zip", draftPreview: true })).toContain(
      "/api/v2/projects/42/studios/civil/cad2d/exports/publish-batch?format=zip&draft_preview=true",
    );
    fetchSpy.mockRestore();
  });

  it("computes 3-point circumcircle arcs and commits add_arc on the 3rd click", async () => {
    const ccwArc = computeThreePointArc([1, 0], [0, 1], [-1, 0]);
    expect(ccwArc).not.toBeNull();
    expect(ccwArc!.center[0]).toBeCloseTo(0, 6);
    expect(ccwArc!.center[1]).toBeCloseTo(0, 6);
    expect(ccwArc!.radius_m).toBeCloseTo(1, 6);
    expect(ccwArc!.start_deg).toBeCloseTo(0, 6);
    expect(ccwArc!.end_deg).toBeCloseTo(180, 6);

    const cwArc = computeThreePointArc([1, 0], [0, -1], [-1, 0]);
    expect(cwArc).not.toBeNull();
    expect(cwArc!.start_deg).toBeCloseTo(180, 6);
    expect(cwArc!.end_deg).toBeCloseTo(0, 6);

    expect(computeThreePointArc([0, 0], [1, 0], [2, 0])).toBeNull();

    const applySpy = vi.spyOn(cad2dApi, "applyCommands").mockResolvedValue({
      project_id: 42,
      journal_seq: 1,
      cad_etag: '"cad-42-1-arc"',
      blob_sha256: "arc",
      applied_count: 1,
      created_ids: ["arc-1"],
      modified_ids: [],
      deleted_ids: [],
      associative_updated_ids: [],
      document: createDefaultCadDocument(),
    });
    const onDraftSynced = vi.fn();

    render(<Studio2DWorkbench studioId="structural" projectId={42} onDraftSynced={onDraftSynced} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42, "structural"));

    fireEvent.click(screen.getByRole("button", { name: "Arc (A)" }));
    const canvas = screen.getByTestId("arch-2d-canvas");

    // Mock bounding rect so 3 clicks map to distinct non-collinear world coordinates
    vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({
      left: 0,
      top: 0,
      width: 720,
      height: 480,
      right: 720,
      bottom: 480,
      x: 0,
      y: 0,
      toJSON: () => {},
    });

    fireEvent.pointerDown(canvas, { clientX: 200, clientY: 300, button: 0 });
    await waitFor(() => {});
    expect(applySpy).not.toHaveBeenCalled();

    fireEvent.pointerDown(canvas, { clientX: 300, clientY: 180, button: 0 });
    await waitFor(() => {});
    expect(applySpy).not.toHaveBeenCalled();

    fireEvent.pointerDown(canvas, { clientX: 420, clientY: 300, button: 0 });
    await waitFor(() => {
      expect(applySpy).toHaveBeenCalledWith(
        42,
        expect.objectContaining({
          commands: [
            expect.objectContaining({
              op: "add_arc",
              layer: "S-GRID",
              radius_m: expect.any(Number),
              start_deg: expect.any(Number),
              end_deg: expect.any(Number),
            }),
          ],
        }),
        '"cad-42-0-abc123"',
        "structural",
      );
    });
    expect(onDraftSynced).toHaveBeenCalled();
  });

  it("displays read-only lock badge and selects element_uid when clicking federated 2D underlay", async () => {
    const underlayItems: Federated2DUnderlayPrimitive[] = [
      {
        id: "ul-wall-1",
        element_uid: "arch-wall-101",
        owner_studio: "architecture",
        name: "North Facade Wall",
        kind: "line",
        start: [-20, 0],
        end: [40, 0],
        editable: false,
      },
    ];
    const onSelectComponent = vi.fn();

    render(
      <Studio2DWorkbench
        studioId="mepf"
        projectId={42}
        federatedUnderlay={underlayItems}
        onSelectComponent={onSelectComponent}
      />,
    );
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42, "mepf"));

    expect(screen.getByTestId("studio-2d-underlay-toggle")).toBeInTheDocument();
    const canvas = screen.getByTestId("arch-2d-canvas");
    vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({
      left: 0,
      top: 0,
      width: 720,
      height: 480,
      right: 720,
      bottom: 480,
      x: 0,
      y: 0,
      toJSON: () => {},
    });

    // Click near y=0 in world space (center of empty A3 sheet is around (12.6, 8.91))
    // Use camera fit coordinates: clicking anywhere near center hits underlay line at y=0 if mapped,
    // so let's place an underlay right across the A3 sheet centroid (12.6, 8.91)
    cleanup();
    const centeredUnderlay: Federated2DUnderlayPrimitive[] = [
      {
        id: "ul-beam-1",
        element_uid: "str-beam-55",
        owner_studio: "structural",
        kind: "rect",
        x: -100,
        y: -100,
        width: 200,
        height: 200,
        editable: false,
      },
    ];

    render(
      <Studio2DWorkbench
        studioId="mepf"
        projectId={42}
        federatedUnderlay={centeredUnderlay}
        onSelectComponent={onSelectComponent}
      />,
    );
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42, "mepf"));
    const canvas2 = screen.getByTestId("arch-2d-canvas");
    fireEvent.pointerDown(canvas2, { clientX: 100, clientY: 100, button: 0 });

    await waitFor(() => {
      expect(screen.getByTestId("studio-2d-readonly-badge")).toHaveTextContent("Owned by Structural — Read-only");
    });
    expect(onSelectComponent).toHaveBeenCalledWith("str-beam-55");
  });

  it("switches UnifiedStudioViewport cleanly between Studio2DWorkbench (design/review) and Studio2DCanvasPane (analyze) across all 4 studios", async () => {
    const st = useProjectStore.getState();
    st.setViewportMode("canvas_2d");
    const mockProject = {
      id: 42,
      name: "Four Studio Hub",
      project_type: "building",
      created_at: new Date().toISOString(),
    };

    const { rerender } = render(
      <UnifiedStudioViewport
        project={mockProject as never}
        activeStudio="structural"
        activeWorkflowStage="design"
      />,
    );
    await waitFor(() => expect(screen.getByTestId("studio-2d-workbench")).toBeInTheDocument());
    expect(screen.getByTestId("studio-2d-workbench")).toHaveAttribute("data-studio-id", "structural");

    // Analyze stage renders Studio2DCanvasPane instead of drafting workbench
    rerender(
      <UnifiedStudioViewport
        project={mockProject as never}
        activeStudio="structural"
        activeWorkflowStage="analyze"
      />,
    );
    expect(screen.getByTestId("studio-2d-canvas-pane")).toBeInTheDocument();
    expect(screen.queryByTestId("studio-2d-workbench")).toBeNull();

    // Review stage mounts Studio2DWorkbench for civil
    rerender(
      <UnifiedStudioViewport
        project={mockProject as never}
        activeStudio="civil"
        activeWorkflowStage="review"
      />,
    );
    await waitFor(() => expect(screen.getByTestId("studio-2d-workbench")).toBeInTheDocument());
    expect(screen.getByTestId("studio-2d-workbench")).toHaveAttribute("data-studio-id", "civil");
  });

  it("enforces TransformControls drag/snap/sync and blocks attachment on read-only federated slices in PrecisionCadViewport", async () => {
    const model: EditableModelDocument = {
      schema_version: 1,
      project_id: 42,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: [
        {
          id: "str-col-1",
          parent_id: null,
          name: "Steel Column C1",
          category: "column",
          visible: true,
          locked: false,
          geometry: { kind: "box", size: [0.4, 0.4, 3.2] },
          transform: { position: [2, 3, 1.6], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
          material: { name: "steel", color: "#334155", roughness: 0.4, metalness: 0.6 },
          metadata: { owner_studio: "structural", element_uid: "str-col-1" },
        },
        {
          id: "arch-wall-1",
          parent_id: null,
          name: "Facade Wall W1",
          category: "wall",
          visible: true,
          locked: false,
          geometry: { kind: "box", size: [6, 0.25, 3.2] },
          transform: { position: [0, 0, 1.6], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
          material: { name: "concrete", color: "#cbd5e1", roughness: 0.8, metalness: 0 },
          metadata: { owner_studio: "architecture", element_uid: "arch-wall-1" },
        },
      ],
    };

    expect(isComponentReadOnlyForStudio(model.components[1], "structural").readOnly).toBe(true);
    expect(isComponentReadOnlyForStudio(model.components[0], "structural").readOnly).toBe(false);
    expect(snapTransformValue(2.34, 0.5)).toBe(2.5);

    const commitTransforms = vi.fn();
    const onTransformSyncTo2D = vi.fn();
    const mockEditor = {
      tool: "translate",
      snapMeters: 0.5,
      rotationSnap: 15,
      scaleSnap: 0.1,
      commitTransforms,
    } as unknown as EditableModelEditor;

    const activeDiff: ModelDiffResponse = {
      project_id: 42,
      studio_id: "structural",
      from_label: "rev #1",
      to_label: "draft",
      added_count: 1,
      removed_count: 0,
      modified_count: 0,
      items: [{ element_uid: "str-col-1", name: "Steel Column C1", owner_studio: "structural", change_type: "added" }],
    };

    useProjectStore.getState().setActiveClashFocus({
      issueId: 9,
      componentAId: "str-col-1",
      componentBId: "arch-wall-1",
      centroid: [2, 3, 1.6],
      label: "C1 × W1 Clash",
    });

    const { rerender } = render(
      <PrecisionCadViewport
        projectId={42}
        editableModel={model}
        editor={mockEditor}
        activeStudio="structural"
        selectedComponentIds={["arch-wall-1"]}
        activeModelDiff={activeDiff}
        onTransformSyncTo2D={onTransformSyncTo2D}
      />,
    );

    // Foreign studio component -> TransformControls blocked + lock badge shown
    await waitFor(() => {
      expect(screen.getByTestId("precision-cad-readonly-badge")).toHaveTextContent(
        "Owned by Architecture — Read-only",
      );
    });
    expect(screen.queryByTestId("mock-transform-controls")).toBeNull();
    expect(screen.getByTestId("precision-cad-diff-legend")).toBeInTheDocument();
    expect(screen.getByTestId("precision-cad-clash-focus-badge")).toHaveTextContent("C1 × W1 Clash");

    // Owned structural component -> TransformControls attaches, disables OrbitControls on drag, commits & syncs on mouseUp
    rerender(
      <PrecisionCadViewport
        projectId={42}
        editableModel={model}
        editor={mockEditor}
        activeStudio="structural"
        selectedComponentIds={["str-col-1"]}
        activeModelDiff={activeDiff}
        onTransformSyncTo2D={onTransformSyncTo2D}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("mock-transform-controls")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("precision-cad-readonly-badge")).toBeNull();

    const tcProps = latestTransformProps!;
    const attachedObj = tcProps.object as unknown as {
      position: THREE.Vector3;
      rotation: THREE.Euler;
      scale: THREE.Vector3;
    };
    expect(attachedObj).toBeTruthy();

    // Attach Three.js Vector3/Euler in JSDOM environment so mouseUp reads real coordinates
    Object.assign(attachedObj, {
      position: new THREE.Vector3(2.38, 3.12, 1.6),
      rotation: new THREE.Euler(0, 0, 0),
      scale: new THREE.Vector3(1, 1, 1),
    });

    // Simulate drag start -> OrbitControls disabled via TransformControls "dragging-changed" event
    mockTransformInstance.dispatchEvent("dragging-changed", { value: true });
    expect(mockOrbitInstance.enabled).toBe(false);

    // Simulate drag end + mouseUp -> OrbitControls re-enabled, snapped commitTransforms + 2D sync called
    mockTransformInstance.dispatchEvent("dragging-changed", { value: false });
    (tcProps.onMouseUp as () => void)();

    expect(mockOrbitInstance.enabled).toBe(true);
    expect(commitTransforms).toHaveBeenCalledWith([
      {
        id: "str-col-1",
        transform: {
          position: [2.5, 3, 1.5],
          rotation_deg: [0, 0, 0],
          scale: [1, 1, 1],
        },
      },
    ]);
    expect(onTransformSyncTo2D).toHaveBeenCalledWith([
      {
        id: "str-col-1",
        transform: {
          position: [2.5, 3, 1.5],
          rotation_deg: [0, 0, 0],
          scale: [1, 1, 1],
        },
      },
    ]);

    // Plain-English structural overlay labels in PrecisionCadViewport
    const structSelect = screen.getByLabelText("Structural 3D overlay");
    expect(structSelect).toHaveTextContent("Stress Utilization");
    expect(structSelect).toHaveTextContent("3D Bending Moment");
    expect(structSelect).toHaveTextContent("3D Shear Force");
    expect(structSelect.textContent).not.toContain("DCR Utilization");
    expect(structSelect.textContent).not.toContain("(BMD)");
    expect(structSelect.textContent).not.toContain("(SFD)");
  });

  it("handles geoai:cad2d-history undo/redo events, emits geoai:cad2d-history-state, resolves element_uid on 2D select, and hides raw CTB in status bar", async () => {
    const historyEvents: Array<{ studioId: string; undoAvailable: boolean; redoAvailable: boolean; etag: string }> = [];
    const onHistoryState = (ev: Event) => {
      historyEvents.push((ev as CustomEvent<{ studioId: string; undoAvailable: boolean; redoAvailable: boolean; etag: string }>).detail);
    };
    window.addEventListener("geoai:cad2d-history-state", onHistoryState);

    const docWithElementUid = createDefaultCadDocument();
    docWithElementUid.walls = [
      {
        entity_id: "wall-2d-1",
        kind: "wall",
        layer: "A-WALL",
        start: [-20, -20],
        end: [60, 60],
        thickness_m: 10,
        height_m: 3.2,
        xdata: { element_uid: "3d-uid-wall-99" },
      },
    ];

    vi.spyOn(cad2dApi, "getDocument").mockResolvedValue({
      project_id: 42,
      scenario_id: 1,
      revision_id: 1,
      journal_seq: 2,
      blob_sha256: "abc123",
      cad_etag: '"cad-42-2-abc"',
      head_etag: '"rev-1-xyz"',
      drift_detected: false,
      locks: [],
      document: docWithElementUid,
    });
    const undoSpy = vi.spyOn(cad2dApi, "undo").mockResolvedValue({
      project_id: 42,
      journal_seq: 1,
      cad_etag: '"cad-42-1-undo"',
      blob_sha256: "undo1",
      document: docWithElementUid,
    });
    const redoSpy = vi.spyOn(cad2dApi, "redo").mockResolvedValue({
      project_id: 42,
      journal_seq: 2,
      cad_etag: '"cad-42-2-redo"',
      blob_sha256: "redo2",
      document: docWithElementUid,
    });

    const onSelectComponent = vi.fn();
    try {
      render(<Studio2DWorkbench studioId="architecture" projectId={42} onSelectComponent={onSelectComponent} />);
      await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42));

      // Status bar hides raw CTB selector by default and has cursor-pointer on interactive buttons/selects
      expect(screen.queryByLabelText("CTB Plot Style")).toBeNull();
      expect(screen.getByLabelText("Annotative Scale")).toHaveClass("cursor-pointer");
      expect(screen.getByTestId("arch-2d-theme-toggle")).toHaveClass("cursor-pointer");

      // Emitted history state reflects undoAvailable=true, redoAvailable=false
      await waitFor(() => {
        expect(historyEvents.some((e) => e.studioId === "architecture" && e.undoAvailable && !e.redoAvailable && e.etag === '"cad-42-2-abc"')).toBe(true);
      });

      // Dispatch geoai:cad2d-history undo -> calls cad2dApi.undo & updates redoAvailable=true
      window.dispatchEvent(new CustomEvent("geoai:cad2d-history", { detail: { action: "undo", studioId: "architecture" } }));
      await waitFor(() => expect(undoSpy).toHaveBeenCalledWith(42, '"cad-42-2-abc"'));
      await waitFor(() => {
        expect(historyEvents.some((e) => e.studioId === "architecture" && e.redoAvailable && e.etag === '"cad-42-1-undo"')).toBe(true);
      });

      // Dispatch geoai:cad2d-history redo -> calls cad2dApi.redo
      window.dispatchEvent(new CustomEvent("geoai:cad2d-history", { detail: { action: "redo", studioId: "architecture" } }));
      await waitFor(() => expect(redoSpy).toHaveBeenCalledWith(42, '"cad-42-1-undo"'));

      // Clicking own-studio 2D entity resolves element_uid for 2D->3D selection sync
      const canvas = screen.getByTestId("arch-2d-canvas");
      vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({
        left: 0,
        top: 0,
        width: 720,
        height: 480,
        right: 720,
        bottom: 480,
        x: 0,
        y: 0,
        toJSON: () => {},
      });
      await waitFor(() => {});
      fireEvent.pointerDown(canvas, { clientX: 360, clientY: 240, button: 0 });
      await waitFor(() => {
        expect(onSelectComponent).toHaveBeenCalledWith("3d-uid-wall-99");
      });
    } finally {
      window.removeEventListener("geoai:cad2d-history-state", onHistoryState);
    }
  });
});
