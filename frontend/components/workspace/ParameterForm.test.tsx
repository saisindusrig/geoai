import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StructureGenerationForm } from "./ParameterForm";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async importOriginal => ({ ...await importOriginal<typeof import("@/lib/api")>(), api: { get, post } }));

beforeEach(() => {
  vi.resetAllMocks();
  get.mockResolvedValue({ entries: [{ registry_id: "ASSET-railway", label: "Railway", requires_alignment: true, dimension_bounds: {} }] });
});
afterEach(cleanup);

it("submits the selected registry identity as an asynchronous generation intent", async () => {
  const onSubmitted = vi.fn();
  post.mockResolvedValue({ job_id: "job", scenario_id: 4, status: "queued" });
  render(<StructureGenerationForm projectId={12} projectType="railway" hasAlignment onSubmitted={onSubmitted} />);
  await waitFor(() => expect(screen.getByRole("button", { name: "Generate model" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Generate model" }));
  await waitFor(() => expect(onSubmitted).toHaveBeenCalledTimes(1));
  expect(post).toHaveBeenCalledWith("/api/projects/12/design/generate", { intent: {
    asset_catalog_id: "railway", brief: "", execution_mode: "async_job", generation_mode: "balanced",
    dimensions: { values: {} }, design_basis: { jurisdiction: "IN" },
  } });
});

it("shows the backend alignment requirement before allowing generation", async () => {
  render(<StructureGenerationForm projectId={12} projectType="railway" hasAlignment={false} onSubmitted={vi.fn()} />);
  expect(await screen.findByText("Save a site alignment for this structure.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Generate model" })).toBeDisabled();
  expect(post).not.toHaveBeenCalled();
});
