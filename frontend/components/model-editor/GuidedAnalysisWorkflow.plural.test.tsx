import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import GuidedAnalysisWorkflow from "./GuidedAnalysisWorkflow";
import fixture from "../../../docs/analysis-workflow/frame-input-fixture.json";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: { get, post },
  formatApiErrorMessage: (e: Error) => e.message,
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  localStorage.clear();
});

it("recognizes plural 'columns' and 'beams' categories in frame member selection", async () => {
  get.mockImplementation((url: string) =>
    Promise.resolve(
      url.includes("/capabilities")
        ? {
            project_id: 793,
            model_revision_id: fixture.model_revision_id,
            model_document_sha256: "hash",
            methods: Object.fromEntries(
              ["frame", "slab", "spatial", "coupled", "foundation"].map((k) => [
                k,
                {
                  status: k === "frame" ? "SUPPORTED" : "UNSUPPORTED",
                  reason: "Backend validator status",
                  can_review: k === "frame",
                  current_results: [],
                  history: [],
                },
              ]),
            ),
          }
        : { records: [] },
    ),
  );

  const editor = {
    baseRevision: { id: fixture.model_revision_id },
    selectedIds: [],
    selectMany: vi.fn(),
    document: {
      components: fixture.result.physical_to_analytical_graph.members.map((m, i) => ({
        id: m.component_id,
        name: m.name,
        category: i === 1 ? "beams" : "columns",
        transform: { position: [0, 0, 0] },
      })),
      metadata: {},
    },
    dirty: false,
  } as unknown as EditableModelEditor;

  render(
    <GuidedAnalysisWorkflow editor={editor} projectId={793}>
      {null}
    </GuidedAnalysisWorkflow>,
  );

  const start = screen.getByRole("button", { name: "Continue to inputs" });
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);

  const col1Select = screen.getByLabelText("Analysis Column 1", { exact: true }) as HTMLSelectElement;
  const beamSelect = screen.getByLabelText("Analysis Beam", { exact: true }) as HTMLSelectElement;
  const col2Select = screen.getByLabelText("Analysis Column 2", { exact: true }) as HTMLSelectElement;

  expect(col1Select.options.length).toBeGreaterThanOrEqual(3); // default + 2 columns
  expect(beamSelect.options.length).toBeGreaterThanOrEqual(2); // default + 1 beam
  expect(col2Select.options.length).toBeGreaterThanOrEqual(3);
});
