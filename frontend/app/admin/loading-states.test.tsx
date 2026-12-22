import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/useAuthUser", () => ({ useAuthUser: () => ({ isAdmin: true, loading: false }) }));
vi.mock("@/lib/api", () => ({ api: { get: vi.fn() }, authRequired: () => false, getAuthToken: () => null }));
import { api } from "@/lib/api";
import RatesPage from "./rates/page";

afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("rates: exits loading on failure, retries, then reports a known empty list", async () => {
  let ratesCalls = 0;
  vi.mocked(api.get).mockImplementation((path: string) => {
    if (path.startsWith("/api/auth/preferences")) {
      return Promise.resolve({ source: "default" });
    }
    ratesCalls += 1;
    if (ratesCalls === 1) return Promise.reject(new Error("Offline"));
    return Promise.resolve([]);
  });
  render(<RatesPage />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading rates");
  expect(await screen.findByRole("alert")).toHaveTextContent("Offline");
  expect(screen.queryByText(/No rates found for region/i)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText(/No rates found for region/i)).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
