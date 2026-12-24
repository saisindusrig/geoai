import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import ToolActivityGroup, { WorkflowTracePanel } from "./ToolActivityGroup";
import type { AssistantEvent, StepPlanItem } from "@/lib/site-assistant";

afterEach(cleanup);

describe("ToolActivityGroup", () => {
  it("renders collapsed summary for repeated passive library searches and expands on click", () => {
    const events: AssistantEvent[] = [
      {
        type: "tool_result",
        name: "search_universal_library",
        ok: true,
        result: { kind: "universal_library_search", queriesRun: ["arch", "truss"], totalUnique: 8 },
      },
      {
        type: "tool_result",
        name: "search_universal_library",
        ok: true,
        result: { kind: "universal_library_search", queriesRun: ["pad_footing"], totalUnique: 4 },
      },
    ];

    render(<ToolActivityGroup events={events} />);

    expect(screen.getByText("Researched Universal Component Library")).toBeInTheDocument();
    expect(screen.getByText("2 steps")).toBeInTheDocument();
    expect(screen.getByText("12 items")).toBeInTheDocument();
    expect(screen.queryByRole("list")).toBeNull();

    fireEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.getByText(/arch, truss · 8 matches/)).toBeInTheDocument();
    expect(screen.getByText(/pad_footing · 4 matches/)).toBeInTheDocument();
  });

  it("shows Auto-corrected pill instead of alarming red failure when schema validation self-corrects", () => {
    const events: AssistantEvent[] = [
      {
        type: "tool_result",
        name: "propose_engineering_plan",
        ok: false,
        error: "Schema validation error in propose_engineering_plan — fix project_brief",
      },
      {
        type: "tool_result",
        name: "read_context",
        ok: true,
        result: { kind: "context" },
      },
    ];

    render(<ToolActivityGroup events={events} selfCorrected />);

    expect(screen.getByText("Auto-corrected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.getByText("Schema normalized on retry")).toBeInTheDocument();
  });

  it("WorkflowTracePanel stays expanded while active and auto-collapses on completion with steps, rounds, and auto-repair counts", () => {
    const steps: StepPlanItem[] = [
      { id: "s1", title: "Inspect drawing brief", status: "done" },
      { id: "s2", title: "Run 3D FEA verification", status: "done" },
    ];
    const toolEvents: AssistantEvent[] = [
      { type: "tool_result", name: "simulate_universal_blueprint", ok: false, error: "DCR exceeded 1.0" },
      { type: "tool_result", name: "simulate_universal_blueprint", ok: true, result: { passed: true } },
    ];
    const roundNotes = [{ round: 2, text: "Auto-resized ribs to SHS-150X150X6." }];

    const { rerender } = render(
      <WorkflowTracePanel
        steps={steps}
        toolEvents={toolEvents}
        roundNotes={roundNotes}
        round={4}
        maxRounds={12}
        active
      />,
    );
    expect(screen.getByText("Inspect drawing brief")).toBeVisible();
    expect(screen.getByText(/Auto-resized ribs/)).toBeVisible();

    rerender(
      <WorkflowTracePanel
        steps={steps}
        toolEvents={toolEvents}
        roundNotes={roundNotes}
        round={4}
        maxRounds={12}
        active={false}
      />,
    );
    expect(screen.getByText("2/2 steps · 4 rounds · 1 auto-repair")).toBeInTheDocument();
    expect(screen.queryByText("Inspect drawing brief")).toBeNull();

    fireEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.getByText("Inspect drawing brief")).toBeVisible();
    expect(screen.getByText(/Auto-resized ribs/)).toBeVisible();
  });

  it("never renders raw internal snake_case tool names in expanded activity badges or errors", () => {
    const events: AssistantEvent[] = [
      {
        type: "tool_result",
        name: "cad2d_apply_commands",
        ok: true,
        result: { kind: "cad2d_ghost_proposal" },
      },
      {
        type: "tool_result",
        name: "simulate_universal_blueprint",
        ok: false,
        error: "simulate_universal_blueprint failed check",
      },
    ];

    const { container } = render(<ToolActivityGroup events={events} />);
    fireEvent.click(screen.getByRole("button", { expanded: false }));

    expect(container.textContent).not.toContain("cad2d_apply_commands");
    expect(container.textContent).not.toContain("simulate_universal_blueprint");
  });
});
