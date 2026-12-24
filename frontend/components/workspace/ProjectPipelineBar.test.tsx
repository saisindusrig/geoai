import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ProjectPipelineBar from "./ProjectPipelineBar";
import { useProjectStore } from "@/stores/projectStore";
import * as projectEvents from "@/lib/project-events";
import type { PipelineSnapshotResponse } from "@/lib/project-events";

const sampleSnapshot: PipelineSnapshotResponse = {
  project_id: 5,
  collaborative_mode: true,
  canonical_scenario_id: 1,
  head_revision_id: 11,
  head_revision_number: 11,
  etag: '"rev-11-deadbeef"',
  event_sequence: 11,
  actor_role: "editor",
  actor_allowed_studios: ["structural"],
  quantities: { steel_kg: 4200, concrete_m3: 18 },
  pipeline: {
    version: 1,
    stage: "outer_structure",
    navigation_mode: "zone_by_zone",
    auto_run_stage_parts: false,
    final_release_approved: false,
    concept: {
      baseline_id: "concept-5-1",
      title: "Hangar & Office Campus",
      summary: "Two-zone layout",
      status: "approved",
      datum_elevation_m: 100,
      soil_sbc_kpa: 200,
      soil_source: "ASSUMED",
      jurisdiction: "IN",
      zones: [
        {
          zone_id: "z1_hangar",
          title: "Z1 Hangar",
          typology: "hangar",
          origin_m: [0, 0, 0],
          width_m: 24,
          depth_m: 18,
          height_m: 9,
          floors: 1,
          datum_elevation_m: 100,
          primary_studio: "structural",
        },
        {
          zone_id: "z2_office",
          title: "Z2 Office",
          typology: "office",
          origin_m: [40, 0, 0],
          width_m: 16,
          depth_m: 12,
          height_m: 7,
          floors: 2,
          datum_elevation_m: 100,
          primary_studio: "architecture",
        },
      ],
    },
    parts: {
      "z1_hangar:1b_primary_frame": {
        zone_id: "z1_hangar",
        part_id: "1b_primary_frame",
        title: "1B · Primary Structural Frame",
        stage_id: "outer_structure",
        owner_studio: "structural",
        state: "awaiting_review",
        prerequisites: ["z1_hangar:1a_foundations"],
        current_revision_id: 11,
        component_ids: ["z1_hangar.str.1b.col.A1"],
      },
      "z2_office:1b_primary_frame": {
        zone_id: "z2_office",
        part_id: "1b_primary_frame",
        title: "1B · Primary Structural Frame",
        stage_id: "outer_structure",
        owner_studio: "architecture",
        state: "pending",
        prerequisites: [],
        component_ids: [],
      },
    },
  },
};

describe("ProjectPipelineBar", () => {
  beforeEach(() => {
    useProjectStore.getState().resetPipelineState();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders minimal read-only launcher strip when pipelineState is null for viewer or reviewer", () => {
    render(<ProjectPipelineBar projectId={5} />);
    // While pipelineLoaded is false, show loading state instead of flashing "read-only view"
    expect(screen.getByTestId("project-pipeline-loading")).toBeInTheDocument();
    expect(screen.queryByText(/read-only view/i)).toBeNull();

    act(() => {
      useProjectStore.getState().setPipelineSnapshot({
        project_id: 5,
        collaborative_mode: false,
        canonical_scenario_id: null,
        head_revision_id: null,
        head_revision_number: null,
        etag: '"rev-0-empty"',
        event_sequence: 0,
        actor_role: "viewer",
        actor_allowed_studios: [],
        pipeline: null,
        quantities: {},
      });
    });
    expect(screen.getByTestId("project-pipeline-launcher")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Start Staged Pipeline/i })).toBeNull();
    expect(screen.getByText(/read-only view/i)).toBeInTheDocument();

    act(() => {
      useProjectStore.getState().setPipelineSnapshot({
        project_id: 5,
        collaborative_mode: false,
        canonical_scenario_id: null,
        head_revision_id: null,
        head_revision_number: null,
        etag: '"rev-0-empty"',
        event_sequence: 0,
        actor_role: "reviewer",
        actor_allowed_studios: ["structural"],
        pipeline: null,
        quantities: {},
      });
    });
    expect(screen.queryByRole("button", { name: /Start Staged Pipeline/i })).toBeNull();
    expect(screen.getByText("reviewer")).toBeInTheDocument();
  });

  it("renders interactive launcher for owner/editor when pipelineState is null and drafts concept", async () => {
    const draftSpy = vi.spyOn(projectEvents, "draftProjectConcept").mockResolvedValue({ ok: true });
    const fetchSpy = vi.spyOn(projectEvents, "fetchPipelineState").mockResolvedValue(sampleSnapshot);
    const onCommitted = vi.fn();

    useProjectStore.getState().setPipelineSnapshot({
      project_id: 5,
      collaborative_mode: false,
      canonical_scenario_id: null,
      head_revision_id: null,
      head_revision_number: null,
      etag: '"rev-0-empty"',
      event_sequence: 0,
      actor_role: "owner",
      actor_allowed_studios: ["architecture", "structural", "mepf", "civil"],
      pipeline: null,
      quantities: {},
    });

    render(<ProjectPipelineBar projectId={5} onRevisionCommitted={onCommitted} />);
    fireEvent.click(screen.getByRole("button", { name: /Start Staged Pipeline/i }));

    const titleInput = screen.getByLabelText("Concept title");
    fireEvent.change(titleInput, { target: { value: "   " } });
    expect(screen.getByRole("button", { name: /Create Draft/i })).toBeDisabled();

    fireEvent.change(titleInput, { target: { value: "Main Hangar" } });
    fireEvent.change(screen.getByLabelText("Zone typology"), { target: { value: "hangar" } });
    fireEvent.click(screen.getByRole("button", { name: /Create Draft/i }));

    await waitFor(() => {
      expect(draftSpy).toHaveBeenCalledWith(
        5,
        expect.objectContaining({
          title: "Main Hangar",
          zones: [expect.objectContaining({ zone_id: "z1_main", typology: "hangar", primary_studio: "structural" })],
        }),
        '"rev-0-empty"',
      );
    });
    expect(fetchSpy).toHaveBeenCalledWith(5);
    expect(onCommitted).toHaveBeenCalledTimes(1);
    expect(await screen.findByTestId("project-pipeline-bar")).toBeInTheDocument();
  });

  it("allows editor role to open launcher, cancel, and surfaces draft errors", async () => {
    vi.spyOn(projectEvents, "draftProjectConcept").mockRejectedValueOnce(new Error("Precondition failed"));
    useProjectStore.getState().setPipelineSnapshot({
      project_id: 5,
      collaborative_mode: false,
      canonical_scenario_id: null,
      head_revision_id: null,
      head_revision_number: null,
      etag: '"rev-0-empty"',
      event_sequence: 0,
      actor_role: "editor",
      actor_allowed_studios: ["civil"],
      pipeline: null,
      quantities: {},
    });

    render(<ProjectPipelineBar projectId={5} />);
    fireEvent.click(screen.getByRole("button", { name: /Start Staged Pipeline/i }));
    fireEvent.click(screen.getByRole("button", { name: /Create Draft/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Precondition failed");
    expect(screen.getByTestId("project-pipeline-launcher")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Cancel/i }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: /Start Staged Pipeline/i })).toBeInTheDocument();
  });

  it("renders zones, stage chips, and respects per-studio RBAC permissions", () => {
    useProjectStore.getState().setPipelineSnapshot(sampleSnapshot);
    useProjectStore.getState().setActivePipelineStageId("outer_structure");
    render(<ProjectPipelineBar projectId={5} />);

    expect(screen.getByTestId("project-pipeline-bar")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Z1 Hangar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Z2 Office" })).toBeInTheDocument();

    // Z1 Hangar is structural -> structural editor can execute, while approve/reject require reviewer/owner
    expect(screen.getByRole("button", { name: /Execute/i })).not.toBeDisabled();
    expect(screen.getByRole("button", { name: /Approve/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Reject/i })).toBeDisabled();

    // Switch client-local zone filter to Z2 Office (architecture-owned) -> disabled for structural-only editor
    fireEvent.click(screen.getByRole("button", { name: "Z2 Office" }));
    expect(useProjectStore.getState().activePipelineZoneId).toBe("z2_office");
    expect(screen.getByRole("button", { name: /Execute/i })).toBeDisabled();

    // Switch to structural reviewer -> Z1 Hangar approve/reject enabled, Z2 Office stays disabled
    act(() => {
      useProjectStore.getState().setPipelineSnapshot({ ...sampleSnapshot, actor_role: "reviewer" });
    });
    fireEvent.click(screen.getByRole("button", { name: "Z1 Hangar" }));
    expect(screen.getByRole("button", { name: /Approve/i })).not.toBeDisabled();
    expect(screen.getByRole("button", { name: /Reject/i })).not.toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Z2 Office" }));
    expect(screen.getByRole("button", { name: /Approve/i })).toBeDisabled();
  });

  it("shows Pending Verified Exports until all required export files are verified", () => {
    useProjectStore.getState().setPipelineSnapshot({
      ...sampleSnapshot,
      pipeline: {
        ...sampleSnapshot.pipeline!,
        final_release_approved: true,
        final_release_complete: false,
        final_release_status: "pending_exports",
        final_release_revision_id: 12,
        missing_required_exports: ["glb", "ifc"],
        final_release_artifacts: [
          { format: "glb", label: "3D Model (GLB)", url: "/api/projects/5/exports/model.glb?revision_id=12", revision_id: 12, status: "not_yet_generated" },
          { format: "ifc", label: "BIM Model (IFC4)", url: "/api/projects/5/exports/model.ifc?revision_id=12", revision_id: 12, status: "available" },
        ],
      },
    });
    useProjectStore.getState().setActivePipelineStageId("final_release");
    render(<ProjectPipelineBar projectId={5} />);

    expect(screen.getByText(/Pending Verified Exports/i)).toBeInTheDocument();
    expect(screen.queryByText(/Release Complete/i)).toBeNull();
    expect(screen.getByRole("button", { name: /3D Model \(GLB\)/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /BIM Model \(IFC4\)/i })).toBeInTheDocument();

    act(() => {
      useProjectStore.getState().setPipelineSnapshot({
        ...sampleSnapshot,
        pipeline: {
          ...sampleSnapshot.pipeline!,
          final_release_approved: true,
          final_release_complete: true,
          final_release_status: "complete",
          final_release_revision_id: 12,
          missing_required_exports: [],
          final_release_artifacts: [
            { format: "glb", label: "3D Model (GLB)", url: "/api/projects/5/exports/model.glb?revision_id=12", revision_id: 12, status: "available" },
            { format: "ifc", label: "BIM Model (IFC4)", url: "/api/projects/5/exports/model.ifc?revision_id=12", revision_id: 12, status: "available" },
          ],
        },
      });
    });
    expect(screen.getByText(/Release Complete \(Exports Verified\)/i)).toBeInTheDocument();
  });
});
