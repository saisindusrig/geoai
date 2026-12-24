import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AmbientRepairPopover from "./AmbientRepairPopover";
import type { AmbientFindingContract } from "@/lib/generated/stage1";
import type { RepairPreview } from "@/lib/generated/cad2d-commands";

afterEach(cleanup);

const FINDINGS: AmbientFindingContract[] = [
  {
    findingId: "amb_gap_1",
    code: "WALL_GAP_ROOM_CLOSURE",
    severity: "WARNING",
    title: "5 mm wall gap prevents room closure",
    plainEnglishReason: "Wall w4 stops 5 mm short of wall w1.",
    affectedEntityIds: ["w1", "w4"],
    repairable: true,
    dismissed: false,
    repairPreviewId: "prev_1",
  },
];

const PREVIEWS: Record<string, RepairPreview> = {
  prev_1: {
    preview_id: "prev_1",
    finding_id: "amb_gap_1",
    code: "WALL_GAP_ROOM_CLOSURE",
    title: "Snap 5 mm wall gap",
    reason: "Extend wall w4 endpoint by 5 mm to meet wall w1 cleanly.",
    effects: [
      "Snaps wall w4 end by (0.0000, -0.0050) m.",
      "Closes room boundary.",
    ],
    affected_ids: ["w1", "w4"],
    before_ops: [
      { op: "stretch_entities", entity_ids: ["w4"], dx: 0, dy: 0 },
    ],
    after_ops: [
      { op: "stretch_entities", entity_ids: ["w4"], dx: 0, dy: -0.005 },
    ],
    before_doc: null,
    after_doc: null,
    applied: false,
  },
};

describe("AmbientRepairPopover", () => {
  it("renders a non-modal HUD with Compare, Apply, and Dismiss controls and before/after diffs", () => {
    const onCompare = vi.fn();
    const onApply = vi.fn();
    const onDismiss = vi.fn();

    render(
      <AmbientRepairPopover
        findings={FINDINGS}
        previewsById={PREVIEWS}
        onCompare={onCompare}
        onApply={onApply}
        onDismiss={onDismiss}
      />,
    );

    const hud = screen.getByRole("region", {
      name: "Ambient CAD check suggestions",
    });
    expect(hud).not.toHaveAttribute("aria-modal", "true");
    expect(
      screen.getByText("5 mm wall gap prevents room closure"),
    ).toBeInTheDocument();

    // Expand Compare preview
    fireEvent.click(screen.getByRole("button", { name: "Compare" }));
    expect(onCompare).toHaveBeenCalledWith(FINDINGS[0], PREVIEWS.prev_1);
    expect(
      screen.getByText("Extend wall w4 endpoint by 5 mm to meet wall w1 cleanly."),
    ).toBeInTheDocument();
    expect(screen.getByText("Before")).toBeInTheDocument();
    expect(screen.getByText("After")).toBeInTheDocument();
    expect(screen.getByText(/"dy":-0.005/)).toBeInTheDocument();

    // Apply
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(onApply).toHaveBeenCalledWith(FINDINGS[0], PREVIEWS.prev_1);

    // Dismiss preserves entity without calling Apply again
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(onDismiss).toHaveBeenCalledWith(FINDINGS[0]);
    expect(onApply).toHaveBeenCalledTimes(1);
  });

  it("hides dismissed findings and displays paused budget notice", () => {
    render(
      <AmbientRepairPopover
        findings={[{ ...FINDINGS[0], dismissed: true }]}
        previewsById={PREVIEWS}
        paused
        pauseReason="5001 segments exceeds budget (5000)."
      />,
    );

    expect(screen.getByText("Proactive checks paused")).toBeInTheDocument();
    expect(
      screen.getByText("5001 segments exceeds budget (5000)."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("5 mm wall gap prevents room closure"),
    ).not.toBeInTheDocument();
  });
});
