import { cleanup, render, screen, fireEvent, act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HomePage from "./HomePage";
import type { TerrainState } from "./EngineeringTerrain";

vi.mock("next/dynamic", () => ({
  default: () =>
    function MockTerrain({ state }: { state: TerrainState }) {
      return <output data-testid="scene-state">{JSON.stringify(state)}</output>;
    },
}));
vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: React.ComponentProps<"a">) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));
vi.mock("@/lib/auth-routes", () => ({
  appEntryPath: (path: string) => `/login?next=${encodeURIComponent(path)}`,
  loginPath: (path: string) => `/login?next=${encodeURIComponent(path)}`,
}));

const state = () => JSON.parse(screen.getByTestId("scene-state").textContent!) as TerrainState;
const media = new Map<string, EventTarget & { matches: boolean }>();

beforeEach(() => {
  media.clear();
  vi.stubGlobal("matchMedia", (query: string) => {
    const value = Object.assign(new EventTarget(), { matches: false });
    media.set(query, value);
    return value;
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("white SaaS homepage", () => {
  it("switches infrastructure systems in the hero 3D stage", () => {
    render(<HomePage />);
    expect(state().system).toBe(1);
    fireEvent.click(screen.getByRole("tab", { name: "Road" }));
    expect(state().system).toBe(0);
    fireEvent.click(screen.getByRole("tab", { name: "Dam" }));
    expect(state().system).toBe(3);
  });

  it("honors reduced motion preference", () => {
    render(<HomePage />);
    const preference = media.get("(prefers-reduced-motion: reduce)")!;
    act(() => {
      preference.matches = true;
      preference.dispatchEvent(new Event("change"));
    });
    expect(state().reduced).toBe(true);
  });

  it("pauses in a hidden tab", () => {
    render(<HomePage />);
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    fireEvent(document, new Event("visibilitychange"));
    expect(state().paused).toBe(true);
    hidden.mockReturnValue(false);
    fireEvent(document, new Event("visibilitychange"));
    expect(state().paused).toBe(false);
  });

  it("removes media and visibility listeners on unmount", () => {
    const visibility = vi.spyOn(document, "removeEventListener");
    const view = render(<HomePage />);
    const preference = media.get("(prefers-reduced-motion: reduce)")!;
    const remove = vi.spyOn(preference, "removeEventListener");
    view.unmount();
    expect(remove).toHaveBeenCalledWith("change", expect.any(Function));
    expect(visibility).toHaveBeenCalledWith("visibilitychange", expect.any(Function));
  });

  it("keeps project entry behind the login-routing boundary", () => {
    render(<HomePage />);
    for (const link of screen.getAllByRole("link", { name: /Launch StruvoCivil|Start a project|Open in StruvoCivil/ })) {
      expect(link).toHaveAttribute("href", "/login?next=%2Fprojects%2Fnew");
    }
    for (const link of screen.getAllByRole("link", { name: "Sign in" })) {
      expect(link).toHaveAttribute("href", "/login?next=%2Fdashboard");
    }
  });

  it("switches showcase views and opens/closes the walkthrough video modal", () => {
    render(<HomePage />);
    const boqTab = screen.getByRole("tab", { name: "Live Preliminary BOQ" });
    fireEvent.click(boqTab);
    expect(boqTab).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /^Walkthrough$/i })[0]);
    const dialog = screen.getByRole("dialog", { name: /StruvoCivil product walkthrough/i });
    expect(dialog).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Close walkthrough video/i }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("renders B2B sections, 5-tier spotlight, and responsible pre-design disclaimers", () => {
    render(<HomePage />);
    expect(screen.getByText("From terrain context to preliminary BOQ.")).toBeInTheDocument();
    expect(screen.getByText("Think-First Site Intelligence & 5-Layer X-Ray")).toBeInTheDocument();
    expect(screen.getByText(/not certified engineering designs/i)).toBeInTheDocument();
  });

  it("toggles FAQ items cleanly", () => {
    render(<HomePage />);
    const q2 = screen.getByRole("button", { name: /Are StruvoCivil outputs engineering-grade/ });
    fireEvent.click(q2);
    expect(q2).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/conceptual estimates for early-stage planning and BOQ budgeting/i)).toBeVisible();
  });
});
