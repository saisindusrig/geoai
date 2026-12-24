// @vitest-environment jsdom
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ProjectMemoryDrawer from "./ProjectMemoryDrawer";
import PlanStagePanel from "./PlanStagePanel";
import StudioInspectorDeck from "../workspace/StudioInspectorDeck";
import { api } from "@/lib/api";
import type { MemoryView } from "@/lib/generated/stage1";
import type { Project } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      get: vi.fn(),
      post: vi.fn(),
    },
  };
});

vi.mock("@/lib/toast", () => ({
  toast: vi.fn(),
}));

const ASSUMP_ITEM: MemoryView = {
  id: "mem-assump-1",
  versionId: "ver-assump-1",
  version: 1,
  projectId: "1",
  assetId: null,
  status: "PROPOSED",
  contentHash: "a".repeat(64),
  supersedesVersionId: null,
  actorId: "1",
  content: {
    kind: "ASSUMPTION",
    statement: "Soil SBC assumed at 150 kPa",
    impact: "Controls footing size",
    scope: "PROJECT",
    rationale: "Defaulted pending geotechnical report",
    confirmationRequirement: "Provide site SBC from soil report",
  },
  sourceMessageIds: [],
  evidenceIds: [],
  proposedBy: "1",
  createdAt: "2026-12-23T00:00:00Z",
  acceptedBy: null,
  acceptedAt: null,
};

const CONFIRMED_ITEM: MemoryView = {
  id: "mem-req-1",
  versionId: "ver-req-1",
  version: 1,
  projectId: "1",
  assetId: null,
  status: "ACCEPTED",
  contentHash: "b".repeat(64),
  supersedesVersionId: null,
  actorId: "1",
  content: {
    kind: "REQUIREMENT",
    key: "clear.height",
    constraint: { operator: "MIN", value: 8, unit: "m" },
    hardness: "HARD",
    source: "USER",
  },
  sourceMessageIds: [],
  evidenceIds: [],
  proposedBy: "1",
  createdAt: "2026-12-23T00:00:00Z",
  acceptedBy: "1",
  acceptedAt: "2026-12-23T00:00:00Z",
};

const RETRACTED_ITEM: MemoryView = {
  id: "mem-ret-1",
  versionId: "ver-ret-1",
  version: 1,
  projectId: "1",
  assetId: null,
  status: "RETRACTED",
  contentHash: "c".repeat(64),
  supersedesVersionId: null,
  actorId: "1",
  content: {
    kind: "REQUIREMENT",
    key: "old.span",
    constraint: { operator: "EQ", value: 12, unit: "m" },
    hardness: "SOFT",
    source: "USER",
  },
  sourceMessageIds: [],
  evidenceIds: [],
  proposedBy: "1",
  createdAt: "2026-12-23T00:00:00Z",
  acceptedBy: "1",
  acceptedAt: "2026-12-23T00:00:00Z",
};

const SAMPLE_PROJECT: Project = {
  id: 1,
  name: "Test Project 1",
  project_type: "building",
  status: "draft",
  location_name: "Pune",
  center_lat: 18.52,
  center_lng: 73.85,
  units: "metric",
  boundary_geojson: null,
  alignment_geojson: null,
  folder_id: null,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
  disclaimer: "",
};

describe("ProjectMemoryDrawer & canonicalParamsSlice integration", () => {
  beforeEach(() => {
    useProjectStore.getState().setProject(null);
    useProjectStore.getState().resetProjectMemory();
    useProjectStore.getState().resetCanonicalParams();
    useProjectStore.getState().resetStudioState();
  });

  afterEach(() => {
    cleanup();
    vi.resetAllMocks();
  });

  it("renders confirmed requirements, retracted history, and inline confirm-assumption workflow", async () => {
    vi.mocked(api.get).mockResolvedValue({
      items: [ASSUMP_ITEM, CONFIRMED_ITEM, RETRACTED_ITEM],
    });
    const newReq: MemoryView = {
      id: "mem-req-confirmed",
      versionId: "ver-req-confirmed",
      version: 1,
      projectId: "1",
      assetId: null,
      status: "ACCEPTED",
      contentHash: "d".repeat(64),
      supersedesVersionId: null,
      actorId: "1",
      content: {
        kind: "REQUIREMENT",
        key: "confirmed.mem-assump-1",
        constraint: { operator: "EQ", value: 220, unit: "kPa" },
        hardness: "HARD",
        source: "USER_CONFIRMED",
        confirmedFromAssumptionId: "mem-assump-1",
      },
      sourceMessageIds: [],
      evidenceIds: [],
      proposedBy: "1",
      createdAt: "2026-12-23T00:01:00Z",
      acceptedBy: "1",
      acceptedAt: "2026-12-23T00:01:00Z",
    };
    vi.mocked(api.post).mockImplementation(async (url) => {
      if (url.includes("/confirm-assumption")) return newReq;
      if (url.includes("/retract")) return { ...CONFIRMED_ITEM, status: "RETRACTED" };
      throw new Error(`Unexpected POST ${url}`);
    });

    render(<ProjectMemoryDrawer projectId={1} />);

    await screen.findByText("Soil SBC assumed at 150 kPa");
    expect(screen.getByText(/Rationale: Defaulted pending geotechnical report/)).toBeVisible();
    expect(screen.getByText(/Needs: Provide site SBC from soil report/)).toBeVisible();
    expect(screen.getByText(/clear\.height MIN 8 m/)).toBeVisible();
    expect(screen.getByText(/Retracted & Superseded History \(1\)/)).toBeVisible();

    // Confirm assumption inline
    fireEvent.click(screen.getByRole("button", { name: "Confirm actual value" }));
    fireEvent.change(screen.getByLabelText(/Confirmed value for Soil SBC/), {
      target: { value: "220" },
    });
    fireEvent.change(screen.getByLabelText(/Unit for Soil SBC/), {
      target: { value: "kPa" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith(
        "/api/projects/1/memory/confirm-assumption",
        expect.objectContaining({
          assumptionItemId: "mem-assump-1",
          assumptionVersion: 1,
          confirmedValue: 220,
          unit: "kPa",
        }),
      );
    });
    expect(await screen.findByText(/confirmed\.mem-assump-1 EQ 220 kPa/)).toBeVisible();
    expect(screen.getByText("Source: USER_CONFIRMED")).toBeVisible();

    // Retract confirmed requirement
    fireEvent.click(screen.getByRole("button", { name: /Retract clear\.height/ }));
    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith(
        "/api/projects/1/memory/mem-req-1/versions/1/retract",
        { expectedStatus: "ACCEPTED" },
      );
    });
    expect(await screen.findByText(/Retracted & Superseded History \(3\)/)).toBeVisible();
  });

  it("resets projectMemorySlice and canonicalParamsSlice atomically on project switch and syncs studio panels", () => {
    useProjectStore.getState().setProject(SAMPLE_PROJECT);
    useProjectStore.getState().setActiveStudio("architecture");
    useProjectStore.getState().setMemoryItems([CONFIRMED_ITEM]);
    useProjectStore.getState().setStudioParam("architecture", "floors", 5);

    render(
      <div>
        <PlanStagePanel
          project={SAMPLE_PROJECT}
          workingState={null}
          brief=""
          onChangeBrief={vi.fn()}
          plainValues={{}}
          solverParams={{}}
          onChangePlainParam={vi.fn()}
          attachments={[]}
          onAttachmentAdded={vi.fn()}
          confirmedInputs={[]}
          onToggleConfirmedInput={vi.fn()}
          busyAction={null}
          onPullUpdates={vi.fn()}
          onApplyPlanAndContinue={vi.fn()}
        />
        <StudioInspectorDeck projectId={1} />
      </div>,
    );

    // StudioInspectorDeck reads 5 floors from canonicalParamsSlice
    expect(screen.getByLabelText("Floors")).toHaveValue(5);

    // Editing Floors in StudioInspectorDeck updates canonicalParamsSlice immediately
    fireEvent.change(screen.getByLabelText("Floors"), { target: { value: "7" } });
    expect(useProjectStore.getState().paramsByStudio.architecture.floors).toBe(7);

    // Switching projects clears memory and canonical params atomically
    useProjectStore.getState().setProject({ ...SAMPLE_PROJECT, id: 2, name: "Test Project 2" });
    expect(useProjectStore.getState().items).toEqual([]);
    expect(useProjectStore.getState().paramsByStudio.architecture).toEqual({});
    expect(useProjectStore.getState().briefText).toBe("");
  });
});
