import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
vi.mock("@/lib/useAuthUser", () => ({ useAuthUser: () => ({ isAdmin: true, loading: false }) }));
vi.mock("@/lib/api", () => ({
  api: { get: vi.fn(), delete: vi.fn() },
  authRequired: () => true,
  getAuthToken: () => null,
}));
import { api } from "@/lib/api";
import RatesPage from "./page";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.clearAllMocks(); });
it("cancels deletion without sending a mutation", async () => {
  vi.mocked(api.get).mockResolvedValue([{ id: 1, item_code: "CONC_M25", item_name: "Concrete", unit: "m3", rate: 100, currency: "INR", region: "default", is_custom: false }]);
  render(<RatesPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Delete rate for Concrete" }));
  const dialog = await screen.findByRole("dialog");
  expect(dialog).toHaveTextContent("Future cost estimates");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(api.delete).not.toHaveBeenCalled();
});
it("prevents duplicate deletion and restores controls on failure", async () => {
  vi.mocked(api.get).mockResolvedValue([{ id: 1, item_code: "CONC_M25", item_name: "Concrete", unit: "m3", rate: 100, currency: "INR", region: "default", is_custom: false }]);
  let reject!: (error: Error) => void;
  vi.mocked(api.delete).mockImplementation(() => new Promise((_resolve, fail) => { reject = fail; }));
  render(<RatesPage />);
  fireEvent.click(await screen.findByRole("button", { name: "Delete rate for Concrete" }));
  const dialog = await screen.findByRole("dialog");
  const confirmButton = within(dialog).getByRole("button", { name: "Delete rate" });
  fireEvent.click(confirmButton);
  fireEvent.click(confirmButton);
  expect(api.delete).toHaveBeenCalledTimes(1);
  expect(api.delete).toHaveBeenCalledWith("/api/admin/rates/1");
  expect(confirmButton).toBeDisabled();
  reject(new Error("Offline"));
  await waitFor(() => expect(confirmButton).toBeEnabled());
});
