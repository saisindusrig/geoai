import { beforeEach, describe, expect, it } from "vitest";
import type {
  AmbientFindingContract,
  StandardsImpactItemContract,
} from "@/lib/generated/stage1";
import type {
  AmbientBackgroundCheckResult,
  RepairPreview,
} from "@/lib/generated/cad2d-commands";
import type { Project } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

function makeProject(id: number, name = `Project ${id}`): Project {
  return {
    id,
    name,
    project_type: "building",
    status: "active",
    units: "metric",
    location_name: "Bengaluru",
    center_lat: 12.97,
    center_lng: 77.59,
    boundary_geojson: null,
    alignment_geojson: null,
    folder_id: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    disclaimer: "Engineering checks required.",
  };
}

const SAMPLE_IMPACT: StandardsImpactItemContract = {
  sourceKey: "is_800",
  standardName: "IS 800 Steel Code",
  pinnedEdition: "2007",
  latestEdition: "2024",
  amendment: "Amd 2",
  jurisdiction: "IN",
  impactStatus: "APPLICABLE_SUPPORTED",
  localAdoptionStatus: "ADOPTED",
  accessRights: "PUBLIC_OPEN",
  offlineFallback: true,
  signoffTransferred: false,
  affectedElementIds: ["col-1", "beam-2"],
  unresolvedQuestion: null,
  sourceSha256: "abc123",
};

const SAMPLE_FINDING: AmbientFindingContract = {
  findingId: "amb_wall_gap_1",
  code: "WALL_GAP_ROOM_CLOSURE",
  severity: "WARNING",
  title: "5 mm wall gap prevents room closure",
  plainEnglishReason: "Wall w4 stops 5 mm short of wall w1.",
  affectedEntityIds: ["w1", "w4"],
  repairable: true,
  dismissed: false,
  repairPreviewId: "prev_amb_wall_gap_1",
};

const SAMPLE_PREVIEW: RepairPreview = {
  preview_id: "prev_amb_wall_gap_1",
  finding_id: "amb_wall_gap_1",
  code: "WALL_GAP_ROOM_CLOSURE",
  title: "Snap 5 mm wall gap",
  reason: "Extend wall w4 to close room boundary.",
  effects: ["Snaps w4 end by (0, -0.005) m"],
  affected_ids: ["w1", "w4"],
  before_ops: [{ op: "stretch_entities", entity_ids: ["w4"], dx: 0, dy: 0 }],
  after_ops: [{ op: "stretch_entities", entity_ids: ["w4"], dx: 0, dy: -0.005 }],
  before_doc: null,
  after_doc: null,
  applied: false,
};

describe("Wave 5 Zustand slices & projectStore reset", () => {
  beforeEach(() => {
    useProjectStore.getState().setProject(null);
    useProjectStore.getState().resetStandardsUpdate();
    useProjectStore.getState().resetCompareAndRepair();
  });

  it("manages standardsUpdateSlice state and offline fallback tracking", () => {
    const store = useProjectStore.getState();
    store.setStandardsChecking(true);
    expect(useProjectStore.getState().standardsChecking).toBe(true);

    store.setStandardsImpacts([SAMPLE_IMPACT], { checkedAt: "2026-12-24T00:00:00Z" });
    let state = useProjectStore.getState();
    expect(state.standardsImpacts).toHaveLength(1);
    expect(state.standardsOfflineFallback).toBe(true);
    expect(state.standardsLastCheckedAt).toBe("2026-12-24T00:00:00Z");

    store.upsertStandardsImpact({
      ...SAMPLE_IMPACT,
      offlineFallback: false,
      impactStatus: "UNCHANGED",
    });
    state = useProjectStore.getState();
    expect(state.standardsImpacts).toHaveLength(1);
    expect(state.standardsImpacts[0].impactStatus).toBe("UNCHANGED");
    expect(state.standardsOfflineFallback).toBe(false);

    store.dismissStandardsBanner();
    expect(useProjectStore.getState().standardsBannerDismissed).toBe(true);
    store.reopenStandardsBanner();
    expect(useProjectStore.getState().standardsBannerDismissed).toBe(false);
  });

  it("manages compareAndRepairSlice split wipe, previews, apply & dismissal persistence", () => {
    const store = useProjectStore.getState();
    store.setCompareMode("split_wipe");
    store.setCompareSplitRatio(1.4);
    expect(useProjectStore.getState().compareActive).toBe(true);
    expect(useProjectStore.getState().compareSplitRatio).toBe(1);

    store.setCompareSplitRatio(Number.NaN);
    expect(useProjectStore.getState().compareSplitRatio).toBe(0.5);

    store.setAmbientCheckPayload([SAMPLE_FINDING], [SAMPLE_PREVIEW]);
    expect(useProjectStore.getState().ambientFindings).toHaveLength(1);
    expect(useProjectStore.getState().repairPreviewsById["prev_amb_wall_gap_1"]).toBeDefined();

    store.setActiveRepairPreviewId("prev_amb_wall_gap_1");
    expect(useProjectStore.getState().activeRepairPreviewId).toBe("prev_amb_wall_gap_1");

    // Dismissing removes preview and keeps dismissedFindingIds across subsequent checks
    store.dismissAmbientFinding("amb_wall_gap_1");
    let state = useProjectStore.getState();
    expect(state.dismissedFindingIds).toContain("amb_wall_gap_1");
    expect(state.ambientFindings[0].dismissed).toBe(true);
    expect(state.ambientFindings[0].repairPreviewId).toBeNull();
    expect(state.activeRepairPreviewId).toBeNull();

    // Re-ingesting backend AmbientBackgroundCheckResult respects dismissedFindingIds
    const backendResult: AmbientBackgroundCheckResult = {
      enabled: true,
      findings: [
        {
          finding_id: "amb_wall_gap_1",
          code: "WALL_GAP_ROOM_CLOSURE",
          severity: "WARNING",
          title: "5 mm wall gap prevents room closure",
          plain_english_reason: "Wall w4 stops 5 mm short.",
          affected_entity_ids: ["w1", "w4"],
          repairable: true,
          dismissed: false,
          repair_preview_id: "prev_amb_wall_gap_1",
        },
      ],
      previews: [SAMPLE_PREVIEW],
      paused: false,
      pause_reason: null,
      duration_ms: 12,
      segment_count: 4,
      checked_at: "2026-12-24T00:00:00Z",
    };
    store.setAmbientCheckResult(backendResult);
    state = useProjectStore.getState();
    expect(state.ambientFindings[0].dismissed).toBe(true);
    expect(state.repairPreviewsById["prev_amb_wall_gap_1"]).toBeUndefined();
  });

  it("marks repair preview applied and removes resolved finding", () => {
    const store = useProjectStore.getState();
    store.setAmbientCheckPayload([SAMPLE_FINDING], [SAMPLE_PREVIEW]);
    store.setActiveRepairPreviewId("prev_amb_wall_gap_1");
    store.markRepairPreviewApplied("prev_amb_wall_gap_1");
    const state = useProjectStore.getState();
    expect(state.repairPreviewsById["prev_amb_wall_gap_1"].applied).toBe(true);
    expect(state.ambientFindings).toHaveLength(0);
    expect(state.activeRepairPreviewId).toBeNull();
  });

  it("resets both Wave 5 slices cleanly when switching projects via setProject", () => {
    const store = useProjectStore.getState();
    store.setProject(makeProject(101));
    store.setStandardsImpacts([SAMPLE_IMPACT]);
    store.dismissStandardsBanner();
    store.setCompareMode("overlay");
    store.setCompareSplitRatio(0.75);
    store.setAmbientCheckPayload([SAMPLE_FINDING], [SAMPLE_PREVIEW], {
      paused: true,
      pauseReason: "Segment limit reached",
    });
    store.dismissAmbientFinding("amb_wall_gap_1");

    // Calling setProject with same ID preserves slice state
    store.setProject(makeProject(101, "Renamed Project 101"));
    expect(useProjectStore.getState().standardsImpacts).toHaveLength(1);
    expect(useProjectStore.getState().compareActive).toBe(true);
    expect(useProjectStore.getState().dismissedFindingIds).toEqual(["amb_wall_gap_1"]);

    // Switching to another project resets both slices cleanly
    store.setProject(makeProject(202));
    const resetState = useProjectStore.getState();
    expect(resetState.project?.id).toBe(202);
    expect(resetState.standardsImpacts).toEqual([]);
    expect(resetState.standardsBannerDismissed).toBe(false);
    expect(resetState.standardsOfflineFallback).toBe(false);
    expect(resetState.standardsLastCheckedAt).toBeNull();
    expect(resetState.standardsError).toBeNull();

    expect(resetState.compareActive).toBe(false);
    expect(resetState.compareMode).toBe("split_wipe");
    expect(resetState.compareSplitRatio).toBe(0.5);
    expect(resetState.ambientFindings).toEqual([]);
    expect(resetState.repairPreviewsById).toEqual({});
    expect(resetState.activeRepairPreviewId).toBeNull();
    expect(resetState.dismissedFindingIds).toEqual([]);
    expect(resetState.ambientChecksPaused).toBe(false);
    expect(resetState.ambientPauseReason).toBeNull();
  });
});
