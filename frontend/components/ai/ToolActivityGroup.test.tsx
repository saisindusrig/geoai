import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import ToolActivityGroup from "./ToolActivityGroup";
import type { AssistantEvent } from "@/lib/site-assistant";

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
});
