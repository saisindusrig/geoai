import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("@/lib/api", () => ({ api: { get: vi.fn() } }));
import { api } from "@/lib/api";
import WorkspaceSearch from "./WorkspaceSearch";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("passes map_context, displays fallback transparency, accuracy, and OSM attribution", async () => {
  vi.mocked(api.get).mockResolvedValueOnce({
    results: [
      {
        name: "MG Road, Bengaluru",
        lat: 12.9756,
        lng: 77.6066,
        provider: "nominatim",
        source_type: "SITE_DATA",
        readiness: "PRELIMINARY",
        accuracy_label: "highway/primary",
      },
    ],
    status: "OK",
    map_context: "google",
    provider_used: "nominatim",
    fallback_used: true,
    fallback_reason: "quota_service_unavailable",
    cached: false,
    message: null,
  });

  render(<WorkspaceSearch mapContext="google" onClose={vi.fn()} onNavigate={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Search workspace query"), { target: { value: "MG Road" } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));

  expect(api.get).toHaveBeenCalledWith(
    "/api/geocode?q=MG%20Road&map_context=google",
    expect.any(AbortSignal),
  );
  expect(await screen.findByText(/Fallback active: nominatim/)).toBeInTheDocument();
  expect(screen.getByText(/highway\/primary/)).toBeInTheDocument();
  expect(screen.getByText(/preliminary/)).toBeInTheDocument();
  expect(screen.getByText(/© OSM/)).toBeInTheDocument();
});

it("aborts in-flight requests and clears stale results when mapContext switches", async () => {
  let capturedSignal: AbortSignal | undefined;
  let resolveSearch!: (val: unknown) => void;
  vi.mocked(api.get).mockImplementationOnce((_path, signal) => {
    capturedSignal = signal;
    return new Promise((resolve) => {
      resolveSearch = resolve;
    });
  });

  const { rerender } = render(
    <WorkspaceSearch mapContext="google" onClose={vi.fn()} onNavigate={vi.fn()} />,
  );
  fireEvent.change(screen.getByLabelText("Search workspace query"), { target: { value: "Delhi" } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  expect(capturedSignal?.aborted).toBe(false);

  // Switch map layer mid-request: must abort and reset state.
  rerender(<WorkspaceSearch mapContext="osm" onClose={vi.fn()} onNavigate={vi.fn()} />);
  expect(capturedSignal?.aborted).toBe(true);

  resolveSearch({
    results: [{ name: "Late Google Result", lat: 28.61, lng: 77.21, provider: "google" }],
    status: "OK",
    map_context: "google",
    provider_used: "google",
    fallback_used: false,
    fallback_reason: null,
    cached: false,
    message: null,
  });
  await waitFor(() => {
    expect(screen.queryByText("Late Google Result")).not.toBeInTheDocument();
  });
});

it("renders explicit alert banner when geocoding returns UNAVAILABLE", async () => {
  vi.mocked(api.get).mockResolvedValueOnce({
    results: [],
    status: "UNAVAILABLE",
    map_context: "osm",
    provider_used: null,
    fallback_used: false,
    fallback_reason: "nominatim_http_503",
    cached: false,
    message: "Location search is currently unavailable. Enter latitude, longitude directly.",
  });

  render(<WorkspaceSearch mapContext="osm" onClose={vi.fn()} onNavigate={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Search workspace query"), { target: { value: "Unknown" } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(/unavailable/i);
  expect(screen.queryByText(/Bengaluru/i)).not.toBeInTheDocument();
});
