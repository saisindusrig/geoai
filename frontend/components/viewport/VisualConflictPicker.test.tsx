import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import VisualConflictPicker from "./VisualConflictPicker";
import { cad2dApi } from "@/lib/cad2d-api";
import type {
  DraftConflictContract,
  DraftVersionContract,
  ReviewPackageContract,
} from "@/lib/generated/stage1";
import { normalizeDraftDetailResponse, resolveDraftConflict } from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";

vi.mock("@/lib/site-assistant", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/site-assistant")>();
  return {
    ...actual,
    resolveDraftConflict: vi.fn(),
  };
});

const baseDraft: DraftVersionContract = {
  draftId: "draft-2d-1",
  versionNumber: 1,
  projectId: 77,
  targetScope: "project_head",
  studioId: "architecture",
  status: "CONFLICT",
  sourceSnapshot: {
    projectId: 77,
    federatedRevisionId: 2,
    federatedEtag: "fed-2",
    cadJournalSeqs: { architecture: 3 },
    cadBlobSha256S: {},
    studioWorkingEtags: {},
    capturedAt: "2026-12-23T00:00:00Z",
  },
  packageHash: "pkg-2d-1",
  summary: "3-way DXF merge detected 1 conflict on north wall.",
  createdAt: "2026-12-23T00:00:00Z",
};

const basePackage: ReviewPackageContract = {
  packageId: "pkg-2d-1",
  draftId: "draft-2d-1",
  versionNumber: 1,
  packageHash: "pkg-2d-1",
  readinessState: "PRELIMINARY",
  ownerSummary: "North wall moved in both manual workspace and uploaded DXF.",
  changed2DCount: 3,
  changed3DCount: 0,
  assumedInputs: [],
  checks: [],
  conflicts: [],
};

const conflictItem: DraftConflictContract = {
  conflictId: "conf_wall_n1",
  draftId: "draft-2d-1",
  studioId: "architecture",
  entityOrComponentId: "wall_n1",
  conflictKind: "concurrent_manual_edit",
  description: "North wall edited to 4.50 m locally vs 4.20 m in uploaded DXF.",
  resolutionOptions: ["keep_mine", "use_ai", "keep_both", "manual_merge"],
  resolved: false,
  chosenResolution: null,
};

beforeEach(() => {
  useProjectStore.getState().resetDraftWorkspace();
  useProjectStore.getState().resetConflictAndStatus();
  useProjectStore.getState().setActiveDraft(baseDraft);
  useProjectStore.getState().setActiveReviewPackage({
    ...basePackage,
    conflicts: [conflictItem],
  });
  useProjectStore.getState().setConflicts([conflictItem]);
  useProjectStore.getState().setStaged2dDiff({
    proposalId: "merge-1",
    label: "DXF 3-Way Merge",
    added: 1,
    modified: 2,
    removed: 0,
    preserved_omitted_ids: ["stair_1"],
    conflict_details_by_id: {
      conf_wall_n1: {
        entity_id: "wall_n1",
        element_kind: "wall",
        conflict_subtype: "competing_geometry_edit",
        current_value: { start: [0.0, 4.5], end: [6.0, 4.5], label: "4.50 m" },
        incoming_value: { start: [0.0, 4.2], end: [6.0, 4.2], label: "4.20 m" },
        base_value: { start: [0.0, 4.0], end: [6.0, 4.0], label: "4.00 m" },
        bbox_world: [-0.2, 3.9, 6.2, 4.7],
      },
    },
    recalculation_summary: {
      recalculated_nodes: [
        "arch_2d_walls_openings",
        "arch_room_topology",
        "mepf_clearance_check",
        "boq_quantities",
        "cost_estimate",
      ],
      unpriced_item_count: 1,
    },
  } as never);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useProjectStore.getState().resetDraftWorkspace();
  useProjectStore.getState().resetConflictAndStatus();
});

describe("VisualConflictPicker", () => {
  it("renders as non-modal HUD with side-by-side Current vs Incoming values and preserved elements", () => {
    const onFocusBbox = vi.fn();
    render(<VisualConflictPicker projectId={77} onFocusBbox={onFocusBbox} />);

    const region = screen.getByRole("region", { name: "2D Merge Conflicts" });
    expect(region).toBeInTheDocument();
    expect(region).not.toHaveAttribute("aria-modal");

    expect(screen.getByText("wall_n1")).toBeInTheDocument();
    expect(screen.getByText("4.50 m")).toBeInTheDocument();
    expect(screen.getByText("4.20 m")).toBeInTheDocument();
    expect(screen.getByText(/stair_1/)).toBeInTheDocument();
    expect(screen.getByText(/5 nodes updated/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Focus wall_n1 on canvas/i }));
    expect(onFocusBbox).toHaveBeenCalledWith([-0.2, 3.9, 6.2, 4.7]);
  });

  it("invokes resolveDraftConflict with exact DraftConflictContract literals without auto-saving", async () => {
    const checkpointSpy = vi.spyOn(cad2dApi, "checkpoint");
    const onResolved = vi.fn();

    for (const literal of ["keep_mine", "use_ai", "keep_both", "manual_merge"] as const) {
      vi.mocked(resolveDraftConflict).mockResolvedValueOnce({
        draft: { ...baseDraft, status: "ACTIVE" },
        reviewPackage: {
          ...basePackage,
          conflicts: [{ ...conflictItem, resolved: true, chosenResolution: literal }],
        },
        conflicts: [{ ...conflictItem, resolved: true, chosenResolution: literal }],
        staged2dSummary: {
          proposalId: "merge-1",
          label: "DXF 3-Way Merge",
          added: 1,
          modified: 1,
          removed: 0,
          ops: [{ op: "add_wall", start: [0, 4.2], end: [6, 4.2], thickness_m: 0.23 }],
        },
      });
    }

    render(<VisualConflictPicker projectId={77} onResolved={onResolved} />);

    const labels = {
      keep_mine: "Keep Mine",
      use_ai: "Use AI",
      keep_both: "Keep Both",
      manual_merge: "Manual Merge",
    } as const;

    for (const literal of ["keep_mine", "use_ai", "keep_both", "manual_merge"] as const) {
      fireEvent.click(screen.getByRole("button", { name: labels[literal] }));
      await waitFor(() =>
        expect(resolveDraftConflict).toHaveBeenCalledWith("draft-2d-1", "conf_wall_n1", literal),
      );
    }

    expect(onResolved).toHaveBeenCalledTimes(4);
    expect(checkpointSpy).not.toHaveBeenCalled();
    expect(useProjectStore.getState().conflicts[0].resolved).toBe(true);
    expect(useProjectStore.getState().conflicts[0].chosenResolution).toBe("manual_merge");
  });

  it("normalizeDraftDetailResponse preserves rich staged2dDiff metadata and computes missing counts from *_ids", () => {
    const normalized = normalizeDraftDetailResponse({
      draft: baseDraft,
      reviewPackage: basePackage,
      conflicts: [conflictItem],
      staged2dSummary: {
        proposalId: "merge-rich",
        label: "3-Way DXF Merge",
        added_ids: ["w_new_1", "w_new_2"],
        modified_ids: ["w1"],
        removed_ids: [],
        preserved_omitted_ids: ["stair_1"],
        uncertain_dual_kept_ids: ["col_u1"],
        reference_only_ids: ["mesh_ref_1"],
        conflict_details_by_id: {
          conf_wall_n1: {
            entity_id: "wall_n1",
            element_kind: "wall",
            conflict_subtype: "competing_geometry_edit",
            current_value: { start: [0, 4.5], end: [6, 4.5], label: "4.50 m" },
            incoming_value: { start: [0, 4.2], end: [6, 4.2], label: "4.20 m" },
          },
        },
        recalculation_summary: {
          recalculated_nodes: ["arch_2d_walls_openings", "cost_estimate"],
          unpriced_item_count: 1,
        },
      },
    });

    expect(normalized.staged2dDiff).toMatchObject({
      proposalId: "merge-rich",
      added: 2,
      modified: 1,
      removed: 0,
      added_ids: ["w_new_1", "w_new_2"],
      modified_ids: ["w1"],
      removed_ids: [],
      preserved_omitted_ids: ["stair_1"],
      uncertain_dual_kept_ids: ["col_u1"],
      reference_only_ids: ["mesh_ref_1"],
      recalculation_summary: {
        recalculated_nodes: ["arch_2d_walls_openings", "cost_estimate"],
        unpriced_item_count: 1,
      },
    });
    expect(normalized.staged2dDiff?.conflict_details_by_id?.conf_wall_n1).toMatchObject({
      entity_id: "wall_n1",
      conflict_subtype: "competing_geometry_edit",
    });
  });
});
