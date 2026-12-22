import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import StudioShell from "./StudioShell";
import { api } from "@/lib/api";
import { studioCollabApi, type StudioOverviewResponse, type StudioWorkingStateResponse } from "@/lib/studio-collab-api";
import { runStudioEngine, type StudioId } from "@/lib/site-assistant";
import { STUDIO_IDS } from "@/lib/studio-registry";
import { useProjectStore } from "@/stores/projectStore";

const pushMock = vi.fn();
const replaceMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: replaceMock }),
  usePathname: () => "/projects/101/studios/architecture",
}));

vi.mock("@/components/ai/SiteAssistant", () => ({
  default: () => <div data-testid="mock-site-assistant" />,
}));

vi.mock("@/components/viewport/UnifiedStudioViewport", () => ({
  default: ({
    activeStudio,
    activeWorkflowStage,
    onTransformSyncTo2D,
  }: {
    activeStudio?: string;
    activeWorkflowStage?: string;
    onTransformSyncTo2D?: (
      changes: Array<{
        id: string;
        transform: {
          position: [number, number, number];
          rotation_deg: [number, number, number];
          scale: [number, number, number];
        };
      }>,
    ) => void;
  }) => (
    <div
      data-testid="mock-unified-viewport"
      data-studio={activeStudio}
      data-stage={activeWorkflowStage}
    >
      <button
        type="button"
        data-testid="mock-commit-3d-transform"
        onClick={() =>
          onTransformSyncTo2D?.([
            {
              id: "comp-1",
              transform: { position: [1, 2, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
            },
          ])
        }
      >
        Commit 3D
      </button>
    </div>
  ),
}));

vi.mock("@/components/workspace/StudioInspectorDeck", () => ({
  default: () => <div data-testid="mock-studio-inspector-deck">Advanced Solver Inputs</div>,
}));

vi.mock("@/components/workspace/EngineeringDossierDrawer", () => ({
  default: () => <div data-testid="mock-engineering-dossier">Calculation Audit Trail</div>,
}));

vi.mock("@/components/workspace/BimCoordinationPanel", () => ({
  default: () => <div data-testid="mock-bim-coordination">BIM Coordination</div>,
}));

vi.mock("@/components/workspace/ProjectPipelineBar", () => ({
  default: () => <div data-testid="mock-pipeline-bar">Staged Pipeline</div>,
}));

vi.mock("@/components/viewport/Studio2DCanvasPane", () => ({
  default: () => <div data-testid="mock-dag-canvas">24-Node DAG Graph</div>,
}));

vi.mock("@/components/model-editor/ComponentBrowserPanel", () => ({
  default: ({
    allowedCategories,
    compactStudioMode,
  }: {
    allowedCategories?: string[];
    compactStudioMode?: boolean;
  }) => (
    <div
      data-testid="mock-component-browser"
      data-allowed={(allowedCategories ?? []).join(",")}
      data-compact={compactStudioMode ? "true" : "false"}
    >
      Catalog Parts
    </div>
  ),
}));

vi.mock("@/components/model-editor/PropertiesPanel", () => ({
  PropertiesPanel: () => <div data-testid="mock-properties-panel">Properties</div>,
}));

vi.mock("@/components/model-editor/FoundationSystemPanel", () => ({
  default: ({ projectId }: { projectId: number }) => (
    <div data-testid="mock-foundation-panel">Foundation System for #{projectId}</div>
  ),
}));

vi.mock("@/components/model-editor/RCFlexurePanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/FootingFlexurePanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/RectangularBearingPanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/BearingCapacityPanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/SoilProfilePanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/SoilContactPanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/FootingTransportPanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/CadSoilPanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/FoundationInterfacePanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/SlabTransferPanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/PhysicalFramePanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/ElasticFramePanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/PhysicalColumnAnalysisPanel", () => ({ default: () => null }));
vi.mock("@/components/model-editor/OpenSeesBenchmarkPanel", () => ({ default: () => null }));

vi.mock("@/hooks/useProjectData", () => ({
  useProjectData: () => ({
    project: {
      id: 101,
      name: "Civic Campus Tower",
      project_type: "building",
      location_name: "Bengaluru",
      center_lat: 12.97,
      center_lng: 77.59,
      boundary_geojson: null,
      alignment_geojson: null,
    },
    scenario: { id: 12, project_id: 101, name: "Main" },
    design: null,
    estimate: null,
    calc: null,
    modelFile: null,
    excavationFile: null,
    resolvedModels: null,
    summaryStats: {},
    loading: false,
    error: "",
    load: vi.fn().mockResolvedValue(undefined),
  }),
}));

vi.mock("@/hooks/useActiveJobPolling", () => ({
  useActiveJobPolling: () => ({
    cancelJob: vi.fn(),
    cancelling: false,
    pollingError: null,
    retryPolling: vi.fn(),
  }),
}));

vi.mock("@/hooks/useEditableModelEditor", () => ({
  useEditableModelEditor: () => ({
    document: {
      schema_version: "1.0",
      project_id: 101,
      scenario_id: 12,
      units: "metric",
      origin: { lng: 77.59, lat: 12.97, elevation_m: 0, heading_deg: 0 },
      components: [],
      metadata: {},
    },
    baseRevision: { id: 5, revision_number: 1, scenario_id: 12 },
    revisions: [],
    selected: null,
    selectedIds: [],
    select: vi.fn(),
    selectMany: vi.fn(),
    tool: "select",
    setTool: vi.fn(),
    dirty: false,
    saving: false,
    canPersist: true,
    canUndo: false,
    canRedo: false,
    undo: vi.fn(),
    redo: vi.fn(),
    save: vi.fn().mockResolvedValue(undefined),
    duplicateSelected: vi.fn(),
    deleteSelected: vi.fn(),
  }),
}));

vi.mock("@/lib/project-events", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/project-events")>();
  return {
    ...actual,
    subscribeProjectEvents: () => () => {},
  };
});

function makeOverview(eligible = false): StudioOverviewResponse {
  const makeCard = (studioId: StudioId) => ({
    studio_id: studioId,
    status: "draft" as const,
    working_revision_number: 1,
    working_etag: `wip-${studioId}-1`,
    has_upstream_updates: false,
    open_clashes_count: eligible ? 0 : 1,
    revalidation_status: "idle",
    readiness_state: "PRELIMINARY" as const,
    pending_proposals_count: 0,
    active_collaborators: [],
  });
  return {
    project_id: 101,
    federated_head_revision_id: 5,
    federated_head_etag: "fed-5",
    export_eligible: eligible,
    export_blockers: eligible
      ? []
      : [
          {
            code: "OPEN_CLASH",
            severity: "critical",
            title: "Beam and duct overlap at Level 2",
            plain_english_reason: "Adjust duct clearance before issuing final drawings.",
            target_studio: "mepf",
            target_stage: "review",
            focus_element_uids: ["duct-1"],
          },
        ],
    studios: {
      architecture: makeCard("architecture"),
      structural: makeCard("structural"),
      mepf: makeCard("mepf"),
      civil: makeCard("civil"),
    },
  };
}

function makeWorkingState(
  studioId: StudioId,
  opts?: { role?: "editor" | "reviewer" | "owner" | "viewer"; exportEligible?: boolean },
): StudioWorkingStateResponse {
  const role = opts?.role ?? "reviewer";
  const exportEligible = opts?.exportEligible ?? false;
  return {
    project_id: 101,
    studio_id: studioId,
    status: "published",
    working_revision_number: 2,
    working_etag: `wip-${studioId}-2`,
    working_doc_sha256: "abc123",
    base_federated_revision_id: 5,
    federated_head_revision_id: 5,
    has_upstream_updates: false,
    upstream_update_summaries: [],
    authoritative_doc: { components: [], studio_parameters: {} },
    federated_underlay_components: [],
    shared_interface_context: {},
    open_clashes_for_studio: [],
    revalidation_status: "passed",
    pending_ai_proposals: [],
    readiness_state: "DETAILED",
    export_eligible: exportEligible,
    export_blockers: exportEligible
      ? []
      : [
          {
            code: "OPEN_CLASH",
            severity: "critical",
            title: "Beam and duct overlap at Level 2",
            plain_english_reason: "Adjust duct clearance before issuing final drawings.",
            target_studio: "mepf",
            target_stage: "review",
            focus_element_uids: ["duct-1"],
          },
        ],
    permissions: {
      role,
      can_view: true,
      can_edit: role === "owner" || role === "editor",
      can_publish: role === "owner" || role === "editor",
      can_approve: role === "owner" || role === "reviewer",
      can_reject: role === "owner" || role === "reviewer",
      can_rollback: role === "owner" || role === "editor",
      allowed_studios: [...STUDIO_IDS],
    },
  };
}

afterEach(() => {
  cleanup();
  useProjectStore.getState().resetStudioState();
  useProjectStore.getState().resetStudioCollaboration();
});

describe("StudioShell 5-Zone Unified Workspace", () => {
  beforeEach(() => {
    useProjectStore.getState().resetStudioState();
    useProjectStore.getState().resetStudioCollaboration();
    vi.spyOn(studioCollabApi, "getOverview").mockResolvedValue(makeOverview(false));
    vi.spyOn(studioCollabApi, "getWorkingModel").mockImplementation(async (_pid, sid) =>
      makeWorkingState(sid),
    );
    vi.spyOn(studioCollabApi, "getHistory").mockResolvedValue([]);
    vi.spyOn(studioCollabApi, "listPresence").mockResolvedValue([]);
    vi.spyOn(studioCollabApi, "heartbeatPresence").mockResolvedValue([]);
    vi.spyOn(studioCollabApi, "reject").mockImplementation(async (_pid, sid) =>
      makeWorkingState(sid),
    );
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.clearAllMocks();
  });

  it.each(["architecture", "structural", "mepf", "civil"] as const)(
    "renders identical 5-step workflow and zero technical jargon in default view for %s studio",
    async (studioId) => {
      const forbiddenJargon = [
        /\bDAG\b/,
        /\bETag\b/,
        /seq\s*#/,
        /SBC\s*kPa/,
        /φ\s*\(°\)/,
        /\bDCR\b/,
        /BMD\s*\/\s*SFD/,
        /Coverage Registry/i,
        /\bWASM\b/,
      ];

      render(
        <StudioShell projectId={101} initialStudio={studioId} navigateOnStudioSwitch={false} />,
      );

      await waitFor(() =>
        expect(screen.getByTestId("studio-shell")).toHaveAttribute("data-active-studio", studioId),
      );

      for (const step of ["plan", "design", "analyze", "review", "deliver"] as const) {
        expect(screen.getByTestId(`workflow-step-${step}`)).toBeInTheDocument();
        fireEvent.click(screen.getByTestId(`workflow-step-${step}`));
        expect(screen.getByTestId(`${step}-stage-panel`)).toBeInTheDocument();

        const shellText = screen.getByTestId("studio-shell").textContent ?? "";
        for (const pattern of forbiddenJargon) {
          expect(shellText).not.toMatch(pattern);
        }
      }

      // Bottom drawer is collapsed by default
      expect(screen.queryByRole("button", { name: "Collapse bottom drawer" })).not.toBeInTheDocument();
      expect(screen.queryByTestId("studio-advanced-drawer")).not.toBeInTheDocument();
    },
  );

  it("opens Advanced Engineering drawer with DAG, Audit Trail, Specialist FEA (no 804 restriction) & Registry", async () => {
    render(
      <StudioShell projectId={101} initialStudio="structural" navigateOnStudioSwitch={false} />,
    );

    fireEvent.click(await screen.findByTestId("studio-advanced-drawer-trigger"));
    const drawer = await screen.findByTestId("studio-advanced-drawer");
    expect(drawer).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "24-Node DAG" }));
    expect(screen.getByTestId("mock-dag-canvas")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Specialist FEA" }));
    expect(screen.getByTestId("mock-foundation-panel")).toHaveTextContent("Foundation System for #101");

    fireEvent.click(screen.getByRole("tab", { name: "CAD, Pipeline & Registry" }));
    expect(screen.getByText("Coverage Registry Inspector")).toBeInTheDocument();
  });

  it("enforces RBAC gating on Review Approve/Reject and uses an accessible React rejection modal without window.prompt", async () => {
    const promptSpy = vi.spyOn(window, "prompt").mockImplementation(() => "should not be called");

    // 1. Editor role -> Approve & Request Changes disabled
    vi.spyOn(studioCollabApi, "getWorkingModel").mockResolvedValueOnce(
      makeWorkingState("architecture", { role: "editor" }),
    );
    const view = render(
      <StudioShell projectId={101} initialStudio="architecture" navigateOnStudioSwitch={false} />,
    );

    fireEvent.click(screen.getByTestId("workflow-step-review"));
    await waitFor(() =>
      expect(screen.getByTestId("review-approve-btn")).toBeDisabled(),
    );
    expect(screen.getByTestId("review-reject-btn")).toBeDisabled();
    view.unmount();

    // 2. Reviewer role -> Approve & Request Changes enabled, accessible modal submits reason
    vi.spyOn(studioCollabApi, "getWorkingModel").mockResolvedValue(
      makeWorkingState("architecture", { role: "reviewer" }),
    );
    render(
      <StudioShell projectId={101} initialStudio="architecture" navigateOnStudioSwitch={false} />,
    );

    fireEvent.click(screen.getByTestId("workflow-step-review"));
    await waitFor(() =>
      expect(screen.getByTestId("review-reject-btn")).toBeEnabled(),
    );
    fireEvent.click(screen.getByTestId("review-reject-btn"));

    const modal = await screen.findByRole("dialog", {
      name: /Request Changes for Architecture/i,
    });
    const input = screen.getByPlaceholderText(/raise the ground-floor duct clearance/i);
    fireEvent.change(input, { target: { value: "Increase corridor clear width to 2.4m" } });
    fireEvent.submit(modal.querySelector("form")!);

    await waitFor(() =>
      expect(studioCollabApi.reject).toHaveBeenCalledWith(101, "architecture", {
        reason: "Increase corridor clear width to 2.4m",
      }),
    );
    expect(promptSpy).not.toHaveBeenCalled();
  });

  it("shows Export Readiness Gate banner in Deliver stage and jumps to Review on blocker fix", async () => {
    render(
      <StudioShell projectId={101} initialStudio="architecture" navigateOnStudioSwitch={false} />,
    );

    fireEvent.click(screen.getByTestId("workflow-step-deliver"));
    const banner = await screen.findByTestId("export-readiness-banner");
    expect(banner).toHaveAttribute("data-ready", "false");
    expect(banner).toHaveTextContent("Blocked — Review Required Before Final Issue");
    expect(screen.getByTestId("deliverables-zip-btn")).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Fix in Review" }));
    await waitFor(() =>
      expect(screen.getByTestId("review-stage-panel")).toBeInTheDocument(),
    );
    expect(useProjectStore.getState().activeWorkflowStage).toBe("review");
  });

  it("scopes Design catalog to active studio and persists 3D transform commits into working draft", async () => {
    const saveDraftSpy = vi
      .spyOn(studioCollabApi, "saveDraft")
      .mockResolvedValue(makeWorkingState("mepf"));

    render(
      <StudioShell projectId={101} initialStudio="mepf" navigateOnStudioSwitch={false} />,
    );

    fireEvent.click(screen.getByTestId("workflow-step-design"));
    fireEvent.click(await screen.findByRole("button", { name: /Add MEPF Parts & Components/i }));
    const browser = await screen.findByTestId("mock-component-browser");
    expect(browser).toHaveAttribute("data-allowed", "mep,temp_works");
    expect(browser).toHaveAttribute("data-compact", "true");

    fireEvent.click(screen.getByTestId("mock-commit-3d-transform"));
    await waitFor(() =>
      expect(saveDraftSpy).toHaveBeenCalledWith(
        101,
        "mepf",
        expect.objectContaining({
          comment: "3D transform sync to working model",
        }),
        "wip-mepf-2",
      ),
    );
  });

  it("routes cad2d publish-batch deliverables via /api/v2/projects/... and forwards attachment_ids & target on runStudioEngine", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response("ok", { status: 200 }));
    const createObjectURL = vi.fn(() => "blob:test");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeObjectURL, configurable: true });

    vi.spyOn(studioCollabApi, "getOverview").mockResolvedValueOnce(makeOverview(true));
    vi.spyOn(studioCollabApi, "getWorkingModel").mockResolvedValueOnce(
      makeWorkingState("architecture", { exportEligible: true }),
    );

    render(
      <StudioShell projectId={101} initialStudio="architecture" navigateOnStudioSwitch={false} />,
    );

    fireEvent.click(screen.getByTestId("workflow-step-deliver"));
    const banner = await screen.findByTestId("export-readiness-banner");
    await waitFor(() => expect(banner).toHaveAttribute("data-ready", "true"));

    const zipButtons = screen.getAllByRole("button", { name: "Download" });
    fireEvent.click(zipButtons[0]);

    await waitFor(() =>
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("/api/v2/projects/101/studios/architecture/cad2d/exports/publish-batch?format=zip"),
        expect.anything(),
      ),
    );

    const postSpy = vi.spyOn(api, "post").mockResolvedValueOnce({} as never);
    await runStudioEngine(101, "architecture", {
      prompt: "Design warehouse",
      attachment_ids: ["att-1"],
      target: "working_model",
    });
    expect(postSpy).toHaveBeenCalledWith(
      "/api/projects/101/studios/architecture/run",
      expect.objectContaining({
        attachment_ids: ["att-1"],
        target: "working_model",
      }),
      undefined,
    );
  });

  it("dispatches geoai:cad2d-history when clicking Undo/Redo in StudioToolRail with non-null cad2d etag", async () => {
    const received: Array<{ action?: string; studioId?: string }> = [];
    const listener = (ev: Event) => {
      received.push(
        (ev as CustomEvent<{ action?: string; studioId?: string }>).detail,
      );
    };
    window.addEventListener("geoai:cad2d-history", listener);

    try {
      render(
        <StudioShell projectId={101} initialStudio="architecture" navigateOnStudioSwitch={false} />,
      );

      window.dispatchEvent(
        new CustomEvent("geoai:cad2d-history-state", {
          detail: {
            studioId: "architecture",
            undoAvailable: true,
            redoAvailable: true,
            etag: "cad2d-etag-42",
          },
        }),
      );

      const undoBtn = await screen.findByTestId("studio-rail-undo");
      const redoBtn = await screen.findByTestId("studio-rail-redo");
      await waitFor(() => expect(undoBtn).toBeEnabled());
      await waitFor(() => expect(redoBtn).toBeEnabled());

      fireEvent.click(undoBtn);
      fireEvent.click(redoBtn);

      await waitFor(() =>
        expect(received).toEqual([
          { action: "undo", studioId: "architecture" },
          { action: "redo", studioId: "architecture" },
        ]),
      );
    } finally {
      window.removeEventListener("geoai:cad2d-history", listener);
    }
  });
});
