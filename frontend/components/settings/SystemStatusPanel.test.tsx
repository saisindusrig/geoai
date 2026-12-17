import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SystemStatusPanel from "./SystemStatusPanel";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({ api: { get: vi.fn() } }));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("SystemStatusPanel", () => {
  it("displays Google AI Studio (Gemini) status and models without any Nebius references", async () => {
    vi.mocked(api.get).mockResolvedValue({
      database_type: "sqlite",
      postgis_available: false,
      database_mode_label: "Limited GIS mode (SQLite)",
      redis_available: false,
      job_store: "in_memory",
      storage_mode: "local",
      survey_mode_available: false,
      ai: {
        configured_provider: "gemini",
        active_provider: "gemini",
        mock_mode: false,
        openai_configured: false,
        anthropic_configured: false,
        gemini_configured: true,
        gemini_implemented: true,
        gemini_models: {
          chat: "gemini-2.5-flash",
          fast: "gemini-2.5-flash",
          primary: "gemini-2.5-pro",
        },
        ollama: {
          primary: false,
          base_url: "http://localhost:11434",
          model: "llama3",
          available: false,
          model_ready: false,
          installed_models: [],
        },
      },
      maps: {
        google_maps_configured: false,
        mapbox_configured: false,
        cesium_ion_configured: false,
        osm_fallback: true,
      },
      disclaimer: "Preliminary engineering verification.",
    });

    const { container } = render(<SystemStatusPanel />);
    expect(await screen.findByText("Google AI Studio (Gemini)")).toBeVisible();
    expect(screen.getByText(/Configured: Google AI Studio \(gemini-2\.5-flash, gemini-2\.5-pro\)/)).toBeVisible();
    expect(container.textContent?.toLowerCase()).not.toContain("nebius");
  });
});
