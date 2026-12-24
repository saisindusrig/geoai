import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import CombinedReviewDrawer from "./CombinedReviewDrawer";
import {
  acceptAssistantDraft,
  dismissAssistantDraft,
  reconcileReceiptArtifacts,
  refreshStaleDraft,
  resolveDraftConflict,
} from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";
import type {
  AcceptanceReceiptContract,
  DraftConflictContract,
  DraftVersionContract,
  ReviewPackageContract,
} from "@/lib/generated/stage1";

vi.mock("@/lib/site-assistant", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/site-assistant")>();
  return {
    ...actual,
    acceptAssistantDraft: vi.fn(),
    dismissAssistantDraft: vi.fn(),
    refreshStaleDraft: vi.fn(),
    resolveDraftConflict: vi.fn(),
    reconcileReceiptArtifacts: vi.fn(),
  };
});

const baseDraft: DraftVersionContract = {
  draftId: "draft-101",
  versionNumber: 1,
  projectId: 101,
  targetScope: "project_head",
  studioId: "structural",
  status: "ACTIVE",
  sourceSnapshot: {
    projectId: 101,
    federatedRevisionId: 5,
    federatedEtag: "fed-5",
    cadJournalSeqs: { structural: 2 },
    cadBlobSha256S: {},
    studioWorkingEtags: {},
    capturedAt: "2026-12-23T00:00:00Z",
  },
  packageHash: "pkg-hash-1",
  summary: "Added steel portal frame bays and footing pedestals.",
  createdAt: "2026-12-23T00:00:00Z",
};

const basePackage: ReviewPackageContract = {
  packageId: "pkg-101",
  draftId: "draft-101",
  versionNumber: 1,
  packageHash: "pkg-hash-1",
  readinessState: "PRELIMINARY",
  ownerSummary: "Added 4 portal frames and 8 pad footings for clear-span warehouse.",
  changed2DCount: 6,
  changed3DCount: 12,
  assumedInputs: ["Soil bearing capacity 150 kPa ASSUMED pending site geotech report"],
  checks: [
    {
      checkId: "chk-1",
      discipline: "Structural Steel",
      codeClause: "IS 800:2007 Cl. 8.2.2",
      status: "PASSED",
      source: "CODE_TABLE",
      tolerance: "<= 1.0",
      verifierVersion: "1.0.0",
      amendment: "2007",
      utilization: 0.78,
    },
    {
      checkId: "chk-2",
      discipline: "Geotech Bearing",
      codeClause: "IS 6403",
      status: "UNSUPPORTED",
      source: "ASSUMED",
      tolerance: "150 kPa",
      verifierVersion: "1.0.0",
      amendment: "1981",
    },
  ],
  conflicts: [],
};

const sampleConflict: DraftConflictContract = {
  conflictId: "conf-1",
  draftId: "draft-101",
  studioId: "structural",
  entityOrComponentId: "beam-b1",
  conflictKind: "concurrent_manual_edit",
  description: "Beam B1 depth edited manually while draft was staged.",
  resolutionOptions: ["keep_mine", "use_ai", "keep_both"],
  resolved: false,
  chosenResolution: null,
};

beforeEach(() => {
  useProjectStore.getState().resetDraftWorkspace();
  useProjectStore.getState().resetConflictAndStatus();
  useProjectStore.getState().setActiveDraft(baseDraft);
  useProjectStore.getState().setActiveReviewPackage(basePackage);
  useProjectStore.getState().setIsDraftPreviewActive(true);
  useProjectStore.getState().setReviewDrawerOpen(true);
});

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  useProjectStore.getState().resetDraftWorkspace();
  useProjectStore.getState().resetConflictAndStatus();
});

describe("CombinedReviewDrawer", () => {
  it("renders as non-modal role=region HUD with ASSUMED/UNSUPPORTED disclosures and Owner Accept CTA", async () => {
    const receipt: AcceptanceReceiptContract = {
      receiptId: "rcpt-1",
      draftId: "draft-101",
      projectId: 101,
      modelRevisionId: 6,
      clientRequestId: "req-1",
      acceptedTarget: "project_head",
      publicationState: "PENDING_ARTIFACTS",
      pendingArtifactJobs: 2,
      createdAt: "2026-12-23T00:05:00Z",
    };
    vi.mocked(acceptAssistantDraft).mockResolvedValue(receipt);

    render(<CombinedReviewDrawer projectId={101} actorRole="owner" />);

    const region = screen.getByRole("region", { name: "Review Draft Changes" });
    expect(region).toBeInTheDocument();
    expect(region).not.toHaveAttribute("aria-modal");
    expect(screen.getByText(/6 2D changes · 12 3D changes/)).toBeInTheDocument();
    expect(screen.getByText("ASSUMED")).toBeInTheDocument();
    expect(screen.getByText("UNSUPPORTED")).toBeInTheDocument();

    const acceptBtn = screen.getByRole("button", { name: "Accept Working Revision" });
    fireEvent.click(acceptBtn);

    await waitFor(() => expect(acceptAssistantDraft).toHaveBeenCalledTimes(1));
    expect(acceptAssistantDraft).toHaveBeenCalledWith(
      "draft-101",
      expect.objectContaining({
        target: "project_head",
        expectedPackageHash: "pkg-hash-1",
      }),
    );

    expect(await screen.findByText("Preparing downloads…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reconcile Downloads" })).toBeInTheDocument();
  });

  it("uses role-aware Studio Editor CTA and Viewer/Reviewer read-only notice", async () => {
    vi.mocked(acceptAssistantDraft).mockResolvedValue({
      receiptId: "rcpt-2",
      draftId: "draft-101",
      projectId: 101,
      modelRevisionId: null,
      clientRequestId: "req-2",
      acceptedTarget: "working_branch",
      publicationState: "PUBLISHED",
      pendingArtifactJobs: 0,
      createdAt: "2026-12-23T00:05:00Z",
    });

    const { rerender } = render(<CombinedReviewDrawer projectId={101} actorRole="editor" />);
    const editorBtn = screen.getByRole("button", {
      name: "Save to Studio Draft & Submit for Owner",
    });
    fireEvent.click(editorBtn);

    await waitFor(() =>
      expect(acceptAssistantDraft).toHaveBeenCalledWith(
        "draft-101",
        expect.objectContaining({ target: "working_branch" }),
      ),
    );
    expect(await screen.findByText("Downloads ready")).toBeInTheDocument();

    rerender(<CombinedReviewDrawer projectId={101} actorRole="viewer" />);
    expect(screen.getByText("Pending Owner Acceptance")).toBeInTheDocument();
    expect(screen.queryByTestId("combined-review-accept-btn")).toBeNull();
  });

  it("blocks Accept until conflicts are resolved and supports Keep Mine / Use AI / Keep Both", async () => {
    useProjectStore.getState().setConflicts([sampleConflict]);
    vi.mocked(resolveDraftConflict).mockResolvedValue({
      draft: baseDraft,
      reviewPackage: {
        ...basePackage,
        conflicts: [{ ...sampleConflict, resolved: true, chosenResolution: "keep_mine" }],
      },
      conflicts: [{ ...sampleConflict, resolved: true, chosenResolution: "keep_mine" }],
    });

    render(<CombinedReviewDrawer projectId={101} actorRole="owner" />);

    const acceptBtn = screen.getByTestId("combined-review-accept-btn");
    expect(acceptBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Keep Mine" }));
    await waitFor(() =>
      expect(resolveDraftConflict).toHaveBeenCalledWith("draft-101", "conf-1", "keep_mine"),
    );
    await waitFor(() => expect(acceptBtn).toBeEnabled());
  });

  it("handles Refresh Stale, Dismiss preserving manualDirty buffers, and Reconcile Downloads", async () => {
    useProjectStore.getState().setManualDirty2d(true);
    useProjectStore.getState().setManualDirty3d(true);
    useProjectStore.getState().setIsDraftStale(true);

    vi.mocked(refreshStaleDraft).mockResolvedValue({
      draft: { ...baseDraft, versionNumber: 2, status: "ACTIVE" },
      reviewPackage: { ...basePackage, versionNumber: 2, packageHash: "pkg-hash-2" },
      conflicts: [],
      staged2dSummary: { added: 3, modified: 1, removed: 0 },
      staged3dSummary: { added: 4, modified: 2, removed: 0 },
    });
    vi.mocked(dismissAssistantDraft).mockResolvedValue({
      draftId: "draft-101",
      status: "DISMISSED",
    });

    render(<CombinedReviewDrawer projectId={101} actorRole="owner" />);

    expect(screen.getByTestId("draft-stale-banner")).toBeInTheDocument();
    expect(screen.getByTestId("combined-review-accept-btn")).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Refresh Stale" }));
    await waitFor(() => expect(refreshStaleDraft).toHaveBeenCalledWith("draft-101"));
    await waitFor(() => expect(screen.getByTestId("combined-review-accept-btn")).toBeEnabled());

    // Clicking Accept with manualDirty opens explicit merge/discard choice rather than silently discarding
    fireEvent.click(screen.getByTestId("combined-review-accept-btn"));
    expect(screen.getByTestId("manual-dirty-accept-confirm")).toBeInTheDocument();

    // Dismiss preserves manualDirty2d and manualDirty3d
    fireEvent.click(screen.getByTestId("combined-review-dismiss-btn"));
    await waitFor(() => expect(dismissAssistantDraft).toHaveBeenCalledWith("draft-101"));
    expect(useProjectStore.getState().manualDirty2d).toBe(true);
    expect(useProjectStore.getState().manualDirty3d).toBe(true);
    expect(useProjectStore.getState().activeDraft).toBeNull();

    // Reconcile Downloads updates receipt state
    useProjectStore.getState().setLatestReceipt({
      receiptId: "rcpt-9",
      draftId: "draft-101",
      projectId: 101,
      modelRevisionId: 8,
      clientRequestId: "req-9",
      acceptedTarget: "project_head",
      publicationState: "FAILED_RETRYABLE",
      pendingArtifactJobs: 1,
      createdAt: "2026-12-23T00:05:00Z",
    });
    useProjectStore.getState().setReviewDrawerOpen(true);
    vi.mocked(reconcileReceiptArtifacts).mockResolvedValue({
      receiptId: "rcpt-9",
      draftId: "draft-101",
      projectId: 101,
      modelRevisionId: 8,
      clientRequestId: "req-9",
      acceptedTarget: "project_head",
      publicationState: "PUBLISHED",
      pendingArtifactJobs: 0,
      createdAt: "2026-12-23T00:05:00Z",
    });

    fireEvent.click(await screen.findByRole("button", { name: "Reconcile Downloads" }));
    await waitFor(() => expect(reconcileReceiptArtifacts).toHaveBeenCalledWith("rcpt-9"));
    expect(await screen.findByText("Downloads ready")).toBeInTheDocument();
  });
});
