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
  it("switches all 5 infrastructure systems in the hero 3D stage", () => {
    render(<HomePage />);
    expect(state().system).toBe(1);
    fireEvent.click(screen.getByRole("tab", { name: "Road" }));
    expect(state().system).toBe(0);
    fireEvent.click(screen.getByRole("tab", { name: "Pipeline" }));
    expect(state().system).toBe(2);
    fireEvent.click(screen.getByRole("tab", { name: "Dam" }));
    expect(state().system).toBe(3);
    fireEvent.click(screen.getByRole("tab", { name: "Building" }));
    expect(state().system).toBe(4);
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

  it("switches cardless platform 3D modes and opens/closes the walkthrough video modal", () => {
    const { container } = render(<HomePage />);
    expect(container.querySelector("#platform .geo-bim-inspector")).toBeNull();
    expect(container.querySelector("#platform .geo-showcase-media")).toBeNull();
    expect(container.querySelector("#use-cases")).toBeNull();
    expect(screen.queryByText("Built for civil infrastructure teams.")).toBeNull();

    const workspaceTab = screen.getByRole("tab", { name: "5-Layer 3D Workspace" });
    fireEvent.click(workspaceTab);
    expect(workspaceTab).toHaveAttribute("aria-selected", "true");
    expect(state().platformMode).toBe("workspace");
    expect(state().layerSpread).toBe(1);

    const boqTab = screen.getByRole("tab", { name: "Live Preliminary BOQ" });
    fireEvent.click(boqTab);
    expect(boqTab).toHaveAttribute("aria-selected", "true");
    expect(state().platformMode).toBe("boq");
    expect(state().layerSpread).toBe(0);
    expect(screen.getByRole("tabpanel")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /^Walkthrough$/i })[0]);
    const dialog = screen.getByRole("dialog", { name: /StruvoCivil product walkthrough/i });
    expect(dialog).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Close walkthrough video/i }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("renders cardless 5-tier spotlight and platform above FAQ, resets to full view on scroll to top, and blurs only past platform", () => {
    const { container } = render(<HomePage />);
    const intelligenceHeading = screen.getByText("Think-First Site Intelligence & 5-Layer X-Ray");
    const platformHeading = screen.getByText("From terrain context to preliminary BOQ.");
    expect(
      intelligenceHeading.compareDocumentPosition(platformHeading) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    // No card / inspector frame or spec badge cards rendered inside #top, #intelligence, or #platform
    expect(container.querySelector("#intelligence .geo-bim-inspector")).toBeNull();
    expect(container.querySelector("#platform .geo-bim-inspector")).toBeNull();
    expect(container.querySelector(".geo-hero-spec-badge")).toBeNull();
    expect(state().activeTier).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /Subsurface & Foundations/i }));
    expect(state().activeTier).toBe(0);
    expect(state().layerSpread).toBe(1);
    expect(screen.queryByRole("button", { name: "All 5 Layers" })).toBeNull();

    const assetGroup = screen.getByRole("group", { name: "Switch 5-layer 3D asset" });
    const damBtn = Array.from(assetGroup.querySelectorAll("button")).find((b) => b.textContent === "Dam")!;
    fireEvent.click(damBtn);
    expect(state().system).toBe(3);

    // Scroll through #intelligence (vh = 900 -> intelTop = 828, intelBottom = 2538, platTop = 2538, platBottom = 3393):
    // background 3D model stays unblurred (0.0px) and automatically selects layers 01 -> 05 as user scrolls
    const rootDiv = container.querySelector(".geo-home") as HTMLDivElement;
    Object.defineProperty(rootDiv, "clientHeight", { value: 900, configurable: true });
    Object.defineProperty(rootDiv, "scrollTop", { value: 700, configurable: true, writable: true });
    fireEvent.scroll(rootDiv);
    expect(rootDiv.style.getPropertyValue("--canvas-blur")).toBe("0.0px");
    expect(state().layerSpread).toBe(1);
    expect(state().activeTier).toBe(0);

    rootDiv.scrollTop = 1200;
    fireEvent.scroll(rootDiv);
    expect(state().activeTier).toBe(2);

    rootDiv.scrollTop = 1650;
    fireEvent.scroll(rootDiv);
    expect(state().activeTier).toBe(4);

    // Roll back up to first page (#top): automatically resets activeTier to null, platformMode to null, and layerSpread to 0
    rootDiv.scrollTop = 0;
    fireEvent.scroll(rootDiv);
    expect(state().activeTier).toBeNull();
    expect(state().platformMode).toBeNull();
    expect(state().layerSpread).toBe(0);
    expect(rootDiv.style.getPropertyValue("--canvas-blur")).toBe("0.0px");

    // Scroll down into #platform: still 0.0px blur and drives live background 3D platformMode
    rootDiv.scrollTop = 2750;
    fireEvent.scroll(rootDiv);
    expect(rootDiv.style.getPropertyValue("--canvas-blur")).toBe("0.0px");
    expect(state().platformMode).toBe("profile");

    // Scroll past #platform into #faq: frosted blur veil engages
    rootDiv.scrollTop = 3500;
    fireEvent.scroll(rootDiv);
    expect(rootDiv.style.getPropertyValue("--canvas-blur")).toBe("10.0px");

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
