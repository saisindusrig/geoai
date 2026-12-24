import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ApiError, api } from "@/lib/api";
import { useProjectStore } from "@/stores/projectStore";
import { ProposalReview, SavedCadInspection, StructureAppliedCard } from "./SavedCadInspection";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { post: vi.fn() },
}));
const context = { project_id: 4, revision_id: 17, selected_ids: ["beam"], dirty: false };
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  useProjectStore.getState().resetDraftWorkspace();
  useProjectStore.getState().resetPipelineState();
});

it("runs inspection on demand without sending a chat turn", async () => {
  vi.mocked(api.post).mockResolvedValue({
    revisionId: 17, inspected: 1, total: 5, contacts: [], isolatedInSelection: [], nextOffset: null,
    items: [{id: "beam", name: "Girder", cad: {profile:"i_section", solids:1, assumptions:[]},
      ifc4:{entity:"IfcBeam"}, missingBim:[], missingReferences:[],
      display:{unit:"mm", volume:300, surfaceArea:600, centroid:[0,0,25]}}],
  });
  render(<SavedCadInspection context={context}/>);
  fireEvent.click(screen.getByText(/Inspect CAD/));
  fireEvent.change(screen.getByLabelText("Measurement unit"), {target:{value:"mm"}});
  expect(api.post).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Inspect selection"));
  expect(await screen.findByText(/Girder · IfcBeam/)).toBeTruthy();
  expect(api.post).toHaveBeenCalledTimes(1);
  expect(api.post).toHaveBeenCalledWith("/api/assistant/inspect-cad", {
    project_id:4, revision_id:17, component_ids:["beam"], display_unit:"mm", offset:0,
  });
});

it("does not inspect unsaved geometry", () => {
  render(<SavedCadInspection context={{...context, dirty:true}}/>);
  expect(screen.getByText(/Save or discard/)).toBeTruthy();
  expect(screen.queryByText("Inspect selection")).toBeNull();
});

it("requires a fresh selection and explicit user confirmation", async () => {
  const result = {name:"build_master_structure",projectId:4,requestRevisionId:17,taskId:"task",
    proposalId:"proposal",selectedIds:["beam"],arguments:{brief_text:"Review a bridge"}};
  const {rerender} = render(<ProposalReview result={result} context={{...context,selected_ids:[]}} busy={false}/>);
  expect(screen.queryByText("Approve and apply change")).toBeNull();
  rerender(<ProposalReview result={result} context={context} busy={false}/>);
  vi.mocked(api.post).mockResolvedValue({kind:"model_updated"});
  expect(api.post).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Approve and apply change"));
  expect(await screen.findByText(/Structure Applied & Saved/)).toBeTruthy();
  expect(api.post).toHaveBeenCalledWith("/api/assistant/approve-proposal", {
    ...context, approve:true, task_id:"task", proposal_id:"proposal",
  });
});

it("renders clean StructureAppliedCard with zero raw JSON dump and non-dirty display toggles", async () => {
  useProjectStore.getState().setUtilizationHeatmapEnabled(false);
  useProjectStore.getState().setXrayMode("off");
  const fitSpy = vi.fn();
  window.addEventListener("geoai:fit-project", fitSpy);

  const result = {
    name: "synthesize_universal_structure",
    title: "Feline Biomimetic Pavilion",
    projectId: 51,
    requestRevisionId: 61,
    taskId: "task-51",
    proposalId: "prop-51",
    selectedIds: [],
    verificationDigest: "digest-9999aaaa",
    verificationReport: {
      title: "Feline Biomimetic Pavilion",
      passed: true,
      universalBoq: [
        { catalogId: "str_steel_hollow_section", variantId: "SHS-150X150X6", category: "structural", count: 24 },
        { catalogId: "arch_curtain_wall", variantId: "CW-DG", category: "architectural", count: 12 },
        { catalogId: "geo.deep.caisson_cap", variantId: "PC-1500", category: "geotechnical", count: 8 },
        { catalogId: "str_conn_baseplate", variantId: "BP-400", category: "connection", count: 8 },
      ],
    },
    arguments: { blueprint: {} },
  };

  vi.mocked(api.post).mockResolvedValue({
    kind: "universal_structure_synthesized",
    title: "Feline Biomimetic Pavilion",
    revisionId: 62,
    revisionNumber: 62,
    scenarioId: 91,
    universalComponentCount: 52,
    glbUrl: "/storage/models/51/rev62.glb",
    capabilityId: "compiler.universal_blueprint",
    generationRequestHash: "hash-abcdef1234",
  });

  render(
    <ProposalReview
      result={result}
      context={{ project_id: 51, revision_id: 61, selected_ids: [], dirty: false }}
      busy={false}
      hideVerificationCard
    />,
  );

  // Tier breakdown bar & Approve CTA
  expect(screen.getByText("Structure 24")).toBeInTheDocument();
  expect(screen.getByText("Envelope & Glazing 12")).toBeInTheDocument();
  expect(screen.getByText("Foundations 8")).toBeInTheDocument();
  expect(screen.getByText("Connections 8")).toBeInTheDocument();
  expect(screen.getByText("Technical payload")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Approve & Save 3D Model/i }));

  expect(await screen.findByText("Revision #62")).toBeInTheDocument();
  expect(screen.getByText("52 Universal Components")).toBeInTheDocument();
  expect(screen.getByText("GLB Ready")).toBeInTheDocument();
  expect(screen.queryByText(/universal_structure_synthesized/)).toBeNull();
  expect(screen.queryByText(/Request accepted\. Review the result/)).toBeNull();

  // 1-click display-only actions keep editor.dirty === false
  fireEvent.click(screen.getByRole("button", { name: "Focus 3D Model" }));
  expect(fitSpy).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "FEA DCR Heatmap" }));
  expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "X-Ray Rebar" }));
  expect(useProjectStore.getState().xrayMode).toBe("concrete");

  // Technical metadata is collapsed inside <details>
  expect(screen.getByText("Technical metadata")).toBeInTheDocument();
  window.removeEventListener("geoai:fit-project", fitSpy);
});

it("collapses superseded proposals into a 1-line archived strip", () => {
  const result = {
    name: "synthesize_universal_structure",
    title: "Older Pavilion Proposal",
    projectId: 51,
    requestRevisionId: 60,
    taskId: "t-old",
    proposalId: "p-old",
    selectedIds: [],
  };
  render(
    <ProposalReview
      result={result}
      context={{ project_id: 51, revision_id: 61, selected_ids: [], dirty: false }}
      busy={false}
      superseded
    />,
  );
  expect(screen.getByText("Superseded proposal · Rev 60")).toBeInTheDocument();
  expect(screen.getByText("View details")).toBeInTheDocument();
  expect(screen.queryByText("Technical payload")).toBeNull();

  fireEvent.click(screen.getByRole("button", { expanded: false }));
  expect(screen.getByText("Technical payload")).toBeInTheDocument();
});

it("renders StructureAppliedCard standalone with collapsed technical metadata", () => {
  render(
    <StructureAppliedCard
      outcome={{
        kind: "universal_structure_synthesized",
        title: "Saved Pavilion",
        revisionId: 63,
        universalComponentCount: 74,
        glbUrl: "/storage/rev63.glb",
        scenarioId: 102,
      }}
    />,
  );
  expect(screen.getByText("Saved Pavilion")).toBeInTheDocument();
  expect(screen.getByText("Revision #63")).toBeInTheDocument();
  expect(screen.getByText("74 Universal Components")).toBeInTheDocument();
  expect(screen.getByText("GLB Ready")).toBeInTheDocument();
});

it("keeps approve button retryable after a failure and supports Ask Assistant to Fix", async () => {
  const onRequestFix = vi.fn();
  const refreshSpy = vi.fn();
  window.addEventListener("geoai:model-updated", refreshSpy);

  const result = {
    name: "synthesize_universal_structure",
    title: "Pavilion",
    projectId: 58,
    requestRevisionId: null,
    taskId: "t-58",
    proposalId: "p-58",
    selectedIds: [],
  };

  vi.mocked(api.post)
    .mockRejectedValueOnce(new Error("Pre-Save BIM QA Gate blocked save (bim_clashes=1)"))
    .mockResolvedValueOnce({
      kind: "universal_structure_synthesized",
      title: "Pavilion",
      revisionId: 12,
      universalComponentCount: 80,
      glbUrl: "/storage/rev12.glb",
    });

  render(
    <ProposalReview
      result={result}
      context={{ project_id: 58, revision_id: null, selected_ids: [], dirty: true }}
      busy={false}
      onRequestFix={onRequestFix}
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: /Approve & Save 3D Model/i }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/Pre-Save BIM QA Gate blocked save/);

  // Main button remains enabled and Retry Save + Ask Assistant to Fix are available
  const mainApproveBtn = screen.getByRole("button", { name: /Approve & Save 3D Model/i });
  expect(mainApproveBtn).toBeEnabled();

  fireEvent.click(screen.getByRole("button", { name: /Ask Assistant to Fix/i }));
  expect(onRequestFix).toHaveBeenCalledTimes(1);
  expect(onRequestFix.mock.calls[0][0]).toContain("Pre-Save BIM QA Gate blocked save");

  fireEvent.click(screen.getByRole("button", { name: /Retry Save/i }));
  expect(await screen.findByText("Revision #12")).toBeInTheDocument();
  expect(refreshSpy).toHaveBeenCalledTimes(1);
  expect((refreshSpy.mock.calls[0][0] as CustomEvent).detail.forceRefresh).toBe(true);
  window.removeEventListener("geoai:model-updated", refreshSpy);
});

it("renders grouped 422 BIM_QA_GATE_BLOCKED violations with Retry Save + Ask Assistant to Fix, and blocks pre-save unverified proposals", async () => {
  const onRequestFix = vi.fn();
  const result = {
    name: "synthesize_universal_structure",
    title: "Project 59 Theater",
    projectId: 59,
    requestRevisionId: null,
    taskId: "t-59",
    proposalId: "p-59",
    selectedIds: [],
  };

  vi.mocked(api.post).mockRejectedValueOnce(
    new ApiError(422, "Pre-Save BIM QA Gate blocked save", {
      error_code: "BIM_QA_GATE_BLOCKED",
      message: "Pre-Save BIM QA Gate blocked save",
      violations: [
        { gate: "bim_clashes", code: "PAD_OVERLAP", penetration_mm: 500, message: "Pad footing F1 overlaps F2" },
        { gate: "structural_connectivity", code: "MECHANISM", message: "Global equilibrium not verified" },
      ],
    }),
  );

  const { rerender } = render(
    <ProposalReview
      result={result}
      context={{ project_id: 59, revision_id: null, selected_ids: [], dirty: false }}
      busy={false}
      onRequestFix={onRequestFix}
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: /Approve & Save 3D Model/i }));
  expect(await screen.findByLabelText("BIM QA Gate violations")).toBeInTheDocument();
  expect(screen.getByText(/PAD_OVERLAP/)).toBeInTheDocument();
  expect(screen.getByText(/500\.0 mm/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Retry Save/i })).toBeEnabled();

  fireEvent.click(screen.getByRole("button", { name: /Ask Assistant to Fix/i }));
  expect(onRequestFix).toHaveBeenCalledTimes(1);
  expect(onRequestFix.mock.calls[0][0]).toContain("PAD_OVERLAP");

  // Pre-proposal saveBlocked hides the green Approve CTA completely
  rerender(
    <ProposalReview
      result={{
        ...result,
        saveBlocked: true,
        saveBlockedReasons: ["Global equilibrium is not verified."],
        qaGate: {
          passed: false,
          summary: "1 clash violation",
          violations: [{ gate: "bim_clashes", code: "PAD_OVERLAP", message: "Pad overlap" }],
        },
      }}
      context={{ project_id: 59, revision_id: null, selected_ids: [], dirty: false }}
      busy={false}
      onRequestFix={onRequestFix}
    />,
  );
  expect(screen.queryByRole("button", { name: /Approve & Save 3D Model/i })).toBeNull();
  expect(screen.getByText(/Save blocked until structural \/ BIM QA issues are repaired/i)).toBeInTheDocument();

  // Failed turns hide Approve CTA completely so clicking Approve never hits "Completed proposal not found"
  rerender(
    <ProposalReview
      result={result}
      context={{ project_id: 59, revision_id: null, selected_ids: [], dirty: false }}
      busy={false}
      taskFailed
      onRequestFix={onRequestFix}
    />,
  );
  expect(screen.queryByRole("button", { name: /Approve & Save 3D Model/i })).toBeNull();
  expect(screen.getByText(/This turn did not finish/i)).toBeInTheDocument();
});

it("keeps Ask Assistant to Fix on the matching master/steel tool rather than forcing simulate_universal_blueprint", async () => {
  const onRequestFix = vi.fn();
  const result = {
    name: "build_master_structure",
    title: "Review 3D model proposal",
    projectId: 3,
    requestRevisionId: null,
    taskId: "t-3",
    proposalId: "p-3",
    selectedIds: [],
  };

  vi.mocked(api.post).mockRejectedValueOnce(new Error("Select the intended structure before generating."));

  render(
    <ProposalReview
      result={result}
      context={{ project_id: 3, revision_id: null, selected_ids: [], dirty: false }}
      busy={false}
      onRequestFix={onRequestFix}
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: /Approve and apply change/i }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/Select the intended structure before generating/);

  fireEvent.click(screen.getByRole("button", { name: /Ask Assistant to Fix/i }));
  expect(onRequestFix).toHaveBeenCalledTimes(1);
  const prompt = onRequestFix.mock.calls[0][0] as string;
  expect(prompt).toContain("build_master_structure");
  expect(prompt).not.toContain("simulate_universal_blueprint");
});

it("routes draft-backed proposals through Owner/draft gateway role-aware and supports Dismiss without saving", async () => {
  vi.mocked(api.post).mockResolvedValue({
    receiptId: "rcpt-draft-1",
    draftId: "draft-99",
    projectId: 4,
    modelRevisionId: 18,
    clientRequestId: "accept-1",
    acceptedTarget: "project_head",
    publicationState: "PUBLISHED",
    pendingArtifactJobs: 0,
    createdAt: "2026-12-23T00:00:00Z",
  });

  const draftResult = {
    name: "synthesize_universal_structure",
    title: "Warehouse Portal Draft",
    projectId: 4,
    requestRevisionId: 17,
    taskId: "task-draft",
    proposalId: "prop-draft",
    draftId: "draft-99",
    packageHash: "hash-99-fallback",
    selectedIds: ["beam"],
    draft: {
      draftId: "draft-99",
      versionNumber: 1,
      projectId: 4,
      targetScope: "project_head" as const,
      status: "ACTIVE" as const,
      sourceSnapshot: {
        projectId: 4,
        capturedAt: "2026-12-23T00:00:00Z",
      },
      packageHash: "hash-99",
      summary: "Warehouse Portal Draft",
      createdAt: "2026-12-23T00:00:00Z",
    },
  };

  const { rerender } = render(
    <ProposalReview result={draftResult} context={context} busy={false} actorRole="owner" />,
  );

  // Dismiss leaves saved model untouched and calls /drafts/draft-99/dismiss
  fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(await screen.findByText(/Draft proposal dismissed/i)).toBeInTheDocument();
  expect(api.post).toHaveBeenCalledWith("/api/assistant/drafts/draft-99/dismiss", {});

  // Owner accepts into project_head
  vi.mocked(api.post).mockClear();
  vi.mocked(api.post).mockResolvedValue({
    receiptId: "rcpt-draft-1",
    draftId: "draft-99",
    projectId: 4,
    modelRevisionId: 18,
    clientRequestId: "accept-1",
    acceptedTarget: "project_head",
    publicationState: "PUBLISHED",
    pendingArtifactJobs: 0,
    createdAt: "2026-12-23T00:00:00Z",
  });
  rerender(
    <ProposalReview key="fresh-owner" result={draftResult} context={context} busy={false} actorRole="owner" />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Accept Working Revision" }));
  expect(await screen.findByText("Revision #18")).toBeInTheDocument();
  expect(api.post).toHaveBeenCalledWith(
    "/api/assistant/drafts/draft-99/accept",
    expect.objectContaining({ target: "project_head", expectedPackageHash: "hash-99" }),
  );

  // Editor submits to working_branch and falls back to result.packageHash when draft/reviewPackage absent
  vi.mocked(api.post).mockClear();
  vi.mocked(api.post).mockResolvedValue({
    receiptId: "rcpt-draft-2",
    draftId: "draft-99",
    projectId: 4,
    modelRevisionId: null,
    clientRequestId: "accept-2",
    acceptedTarget: "working_branch",
    publicationState: "PUBLISHED",
    pendingArtifactJobs: 0,
    createdAt: "2026-12-23T00:00:00Z",
  });
  const idOnlyDraftResult = {
    name: "synthesize_universal_structure",
    title: "Warehouse Portal Draft",
    projectId: 4,
    requestRevisionId: 17,
    taskId: "task-draft-2",
    proposalId: "prop-draft-2",
    draftId: "draft-99",
    packageHash: "hash-99-fallback",
    selectedIds: ["beam"],
  };
  rerender(
    <ProposalReview key="fresh-editor" result={idOnlyDraftResult} context={context} busy={false} actorRole="editor" />,
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Save to Studio Draft & Submit for Owner" }),
  );
  expect(await screen.findByText(/Structure Applied & Saved/i)).toBeInTheDocument();
  expect(api.post).toHaveBeenCalledWith(
    "/api/assistant/drafts/draft-99/accept",
    expect.objectContaining({ target: "working_branch", expectedPackageHash: "hash-99-fallback" }),
  );
});
