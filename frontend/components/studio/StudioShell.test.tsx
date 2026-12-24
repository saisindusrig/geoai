import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import StudioShell from "./StudioShell";
import { api } from "@/lib/api";
import { subscribeProjectEvents } from "@/lib/project-events";
import { resetProjectSseManagerForTests } from "@/lib/projectSseManager";
import { studioCollabApi, type StudioOverviewResponse, type StudioWorkingStateResponse } from "@/lib/studio-collab-api";
import { runStudioEngine, type StudioId } from "@/lib/site-assistant";
import { STUDIO_IDS } from "@/lib/studio-registry";
import { useProjectStore } from "@/stores/projectStore";

const pushMock = vi.fn();
const replaceMock = vi.fn();
const mockEditorDocOverride = vi.hoisted(() => ({
  current: null as Record<string, unknown> | null,
}));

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
    editableModel,
    onTransformSyncTo2D,
  }: {
    activeStudio?: string;
    activeWorkflowStage?: string;
    editableModel?: {
      type_definitions?: Record<string, unknown>;
      occurrence_patterns?: unknown[];
      overrides?: Record<string, unknown>;
    } | null;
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
      data-type-def-count={Object.keys(editableModel?.type_definitions ?? {}).length}
      data-pattern-count={(editableModel?.occurrence_patterns ?? []).length}
      data-override-count={Object.keys(editableModel?.overrides ?? {}).length}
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
    document: mockEditorDocOverride.current ?? {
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
    subscribeProjectEvents: vi.fn(() => () => {}),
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
  resetProjectSseManagerForTests();
  useProjectStore.getState().resetStudioState();
  useProjectStore.getState().resetStudioCollaboration();
  useProjectStore.getState().resetDraftWorkspace();
  useProjectStore.getState().resetConflictAndStatus();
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

  it("maintains a single multiplexed SSE stream across studio switches, single <main> landmark, roving studio tabs, and <1600px assistant collapse", async () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((q: string) => ({
      matches: q.includes("max-width"),
      media: q,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    try {
      vi.mocked(subscribeProjectEvents).mockClear();
      render(
        <StudioShell projectId={101} initialStudio="architecture" navigateOnStudioSwitch={false} />,
      );

      // Single <main> landmark invariant
      expect(document.querySelectorAll("main")).toHaveLength(1);

      // Exactly 1 SSE connection opened for projectId=101
      await waitFor(() => expect(subscribeProjectEvents).toHaveBeenCalledTimes(1));

      // Roving tabIndex manual activation on studio tabs
      const archTab = screen.getByTestId("studio-switch-architecture");
      const structTab = screen.getByTestId("studio-switch-structural");
      expect(archTab).toHaveAttribute("tabindex", "0");
      expect(structTab).toHaveAttribute("tabindex", "-1");

      archTab.focus();
      fireEvent.keyDown(archTab, { key: "ArrowRight" });
      expect(structTab).toHaveFocus();
      // ArrowRight alone moves focus without switching studio
      expect(screen.getByTestId("studio-shell")).toHaveAttribute("data-active-studio", "architecture");
      // Enter activates the focused tab
      fireEvent.keyDown(structTab, { key: "Enter" });
      await waitFor(() =>
        expect(screen.getByTestId("studio-shell")).toHaveAttribute("data-active-studio", "structural"),
      );

      // Switch across all studios -> SSE subscription stays at 1 (no reconnect!)
      fireEvent.click(screen.getByTestId("studio-switch-mepf"));
      fireEvent.click(screen.getByTestId("studio-switch-civil"));
      expect(subscribeProjectEvents).toHaveBeenCalledTimes(1);

      // Studio updating pill + Pending Review badge in TopBar
      useProjectStore.getState().setStudioUpdating("civil", true);
      expect(await screen.findByTestId("studio-updating-civil")).toHaveTextContent("Updating…");

      useProjectStore.getState().setActiveDraft({
        draftId: "draft-topbar-1",
        versionNumber: 1,
        projectId: 101,
        targetScope: "project_head",
        status: "ACTIVE",
        sourceSnapshot: { projectId: 101, capturedAt: "2026-12-23T00:00:00Z" },
        packageHash: "pkg-topbar-1",
        summary: "Pending draft",
        createdAt: "2026-12-23T00:00:00Z",
      });
      const pendingBadge = await screen.findByTestId("topbar-pending-review-badge");
      expect(pendingBadge).toHaveTextContent("Pending Review");
      fireEvent.click(pendingBadge);
      expect(await screen.findByRole("region", { name: "Review Draft Changes" })).toBeInTheDocument();

      // Below 1600px, opening assistant collapses StudioStagePanel to slim Inspector handle
      expect(screen.getByTestId("studio-stage-panel")).toBeInTheDocument();
      fireEvent(window, new CustomEvent("geoai:assistant-open-state", { detail: true }));
      expect(await screen.findByTestId("studio-inspector-handle")).toBeInTheDocument();
      expect(screen.queryByTestId("studio-stage-panel")).toBeNull();
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it("routes Wave 5 SSE events (standards.update_detected, revalidation.*, engineering_clarification) and tradeoff matrix into StudioShell", async () => {
    vi.mocked(subscribeProjectEvents).mockClear();
    const postSpy = vi.spyOn(api, "post").mockResolvedValue({
      projectId: 101,
      revisionId: 5,
      jurisdiction: "IN",
      currentSolverVersion: "struvocivil-solver/2.0.0",
      savedSolverVersion: "struvocivil-solver/1.0.0",
      items: [
        {
          sourceKey: "IS_800",
          standardName: "IS 800 Steel Code",
          pinnedEdition: "2007",
          latestEdition: "2024",
          amendment: "Amd 2",
          jurisdiction: "IN",
          impactStatus: "APPLICABLE_SUPPORTED",
          localAdoptionStatus: "ADOPTED",
          accessRights: "PUBLIC_OPEN",
          offlineFallback: false,
          signoffTransferred: false,
          affectedElementIds: ["beam-1"],
          unresolvedQuestion: null,
          sourceSha256: "abc123",
        },
      ],
      signoffTransferred: false,
      signoffWarning: "Existing PE/SE sign-off does not transfer",
      priorSignoffPresent: false,
      priorSignoffInvalidated: false,
      complianceClaimBlocked: false,
      blockedClauses: [],
      advisoryNotices: [],
      unresolvedQuestions: [],
      stagedDraftId: "draft-std-1",
      stagedDraft: {
        draftId: "draft-std-1",
        versionNumber: 1,
        projectId: 101,
        targetScope: "working_branch",
        studioId: "architecture",
        status: "ACTIVE",
        sourceSnapshot: { projectId: 101, capturedAt: "2026-12-24T00:00:00Z" },
        packageHash: "pkg-std-1",
        summary: "Standards update draft",
        createdAt: "2026-12-24T00:00:00Z",
      },
      evidenceIds: [],
    } as never);

    render(
      <StudioShell projectId={101} initialStudio="architecture" navigateOnStudioSwitch={false} />,
    );

    await waitFor(() => expect(subscribeProjectEvents).toHaveBeenCalledTimes(1));
    const sseOpts = vi.mocked(subscribeProjectEvents).mock.calls[0][0];

    // 1. standards.update_detected -> StandardsUpdateBanner + non-transfer warning + Stage Update Draft
    act(() => {
      sseOpts.onEvent({
        id: 1,
        project_id: 101,
        sequence: 1,
        event_type: "standards.update_detected",
        revision_id: 5,
        etag: "rev-5",
        actor_id: 1,
        payload: {
          items: [
            {
              sourceKey: "IS_800",
              standardName: "IS 800 Steel Code",
              pinnedEdition: "2007",
              latestEdition: "2024",
              amendment: "Amd 2",
              jurisdiction: "IN",
              impactStatus: "APPLICABLE_SUPPORTED",
              localAdoptionStatus: "ADOPTED",
              accessRights: "PUBLIC_OPEN",
              offlineFallback: false,
              signoffTransferred: false,
              affectedElementIds: ["beam-1"],
              unresolvedQuestion: null,
              sourceSha256: "abc123",
            },
          ],
        },
      });
    });

    expect(
      await screen.findByRole("region", { name: "Standards and code updates" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Existing PE/SE sign-off does not transfer")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Stage Update Draft" }));
    await waitFor(() =>
      expect(postSpy).toHaveBeenCalledWith(
        "/api/projects/101/standards/assess-impact",
        expect.objectContaining({
          code_ids: ["IS_800"],
          stage_draft: true,
        }),
      ),
    );

    // 2. revalidation.started -> Updating… pill for connected studio (mepf) even while on architecture
    act(() => {
      sseOpts.onEvent({
        id: 2,
        project_id: 101,
        sequence: 2,
        event_type: "revalidation.started",
        revision_id: 5,
        etag: "rev-5",
        actor_id: 1,
        studio_id: "mepf",
        payload: {
          updatingByStudio: { mepf: true, structural: false },
        },
      });
    });
    const updatingPill = await screen.findByTestId("shell-revalidation-updating-pill");
    expect(updatingPill).toHaveTextContent("Updating…");
    expect(updatingPill).toHaveTextContent("MEPF");

    // 3. engineering_clarification -> clear-height pause indicator
    act(() => {
      sseOpts.onEvent({
        id: 3,
        project_id: 101,
        sequence: 3,
        event_type: "engineering_clarification",
        revision_id: 5,
        etag: "rev-5",
        actor_id: 1,
        studio_id: "mepf",
        payload: {
          clarificationId: "clar-h-1",
          pending_clarification_id: "clar-h-1",
          title: "Clear-height check paused",
          contextSummary: "Deeper structural beam reduces ceiling headroom below 3.20 m.",
          clear_headroom_m: 2.95,
          required_clear_height_m: 3.2,
          updatingByStudio: { mepf: false },
        },
      });
    });
    expect(screen.queryByTestId("shell-revalidation-updating-pill")).toBeNull();
    const clarBanner = await screen.findByTestId("clarification-pause-indicator");
    expect(clarBanner).toHaveTextContent("Clear-height check paused");
    expect(clarBanner).toHaveTextContent("2.95 m vs required 3.20 m");

    // 4. Trade-off matrix broadcast -> AlternativesComparisonMatrix rendered with nullable cost & rejected options
    act(() => {
      window.dispatchEvent(
        new CustomEvent("struvo:tradeoff-studio", {
          detail: {
            kind: "tradeoff_studio",
            noOptionImprovesBaseline: true,
            options: [
              {
                id: "opt-low",
                title: "Steel Portal Frame",
                archetype: "steel_portal",
                foundationType: "pad",
                siteFitScore: 88,
                keySpec: "Clear span 24m",
                tradeoffNote: "Unpriced truss item",
                recommended: false,
                costCrInr: null,
                costMUsd: null,
                costStatus: "UNKNOWN",
                unpricedItemCodes: ["STEEL-TRUSS-99"],
                concreteM3: 120,
                steelTonnes: 45,
                embodiedCarbonTco2e: 110,
                durationMonths: 6,
                generatePrompt: "Generate portal frame",
              },
            ],
            rejectedOptions: [
              {
                id: "opt-bad",
                title: "Tight Braced Bay",
                violatedConstraints: ["min_aisle_width_m"],
                rejectedReason: "Blocks required 4.5 m loading aisle.",
              },
            ],
          },
        }),
      );
    });
    const matrix = await screen.findByTestId("studio-tradeoff-matrix-overlay");
    expect(matrix).toHaveTextContent("No option improves on current baseline");
    expect(matrix).toHaveTextContent("Cost unknown (unpriced rates)");
    expect(matrix).toHaveTextContent("STEEL-TRUSS-99");
    expect(matrix).toHaveTextContent("Blocks required 4.5 m loading aisle.");
  });

  it("forwards occurrence_patterns, type_definitions, and overrides into UnifiedStudioViewport", async () => {
    mockEditorDocOverride.current = {
      schema_version: 1,
      project_id: 101,
      scenario_id: 12,
      project_type: "building",
      units: "metric",
      origin: { lng: 77.59, lat: 12.97, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      components: [],
      type_definitions: {
        bolt_m20: {
          type_id: "bolt_m20",
          name: "Bolt M20",
          category: "fastener",
          geometry: { kind: "cylinder", radius: 0.01, height: 0.08 },
          material: { name: "Steel", color: "#94A3B8" },
        },
      },
      occurrence_patterns: [
        {
          pattern_id: "bolts_grid_1",
          type_id: "bolt_m20",
          kind: "grid",
          count: 50000,
          origin: [0, 0, 0],
        },
      ],
      overrides: {
        "bolts_grid_1#0": { visible: true },
      },
      metadata: { source: "studio_working_model", frame: "local_enu_meters" },
    };
    try {
      render(<StudioShell projectId={101} />);
      const viewport = await screen.findByTestId("mock-unified-viewport");
      expect(viewport).toHaveAttribute("data-type-def-count", "1");
      expect(viewport).toHaveAttribute("data-pattern-count", "1");
      expect(viewport).toHaveAttribute("data-override-count", "1");
    } finally {
      mockEditorDocOverride.current = null;
    }
  });
});
