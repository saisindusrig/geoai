import { cleanup, render, screen, fireEvent, act, within } from "@testing-library/react";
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
  it("keeps the Windows download in navigation and prompts for login after clicking", () => {
    const { container } = render(<HomePage />);
    const header = within(container.querySelector("header.geo-nav")!);
    const hero = within(container.querySelector("#top")!);
    const downloadName = "Download for Windows";
    const loginHref = "/login?next=%2Fdownload%2Fwindows";
    expect(header.getByRole("link", { name: downloadName })).toHaveAttribute("href", loginHref);
    expect(header.queryByRole("link", { name: "Launch StruvoCivil" })).toBeNull();
    expect(hero.queryByRole("link", { name: "Start a project" })).toBeNull();
    expect(hero.queryByRole("link", { name: downloadName })).toBeNull();
    expect(hero.getByRole("button", { name: "Walkthrough" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Open navigation menu" }));
    const mobileMenu = within(screen.getByRole("navigation", { name: "Mobile navigation" }));
    expect(mobileMenu.getByRole("link", { name: downloadName })).toHaveAttribute("href", loginHref);
    expect(mobileMenu.queryByRole("link", { name: "Launch StruvoCivil" })).toBeNull();
    expect(screen.queryByText("Sign in required")).toBeNull();
  });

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
      expect(link).toHaveAttribute("href", "/login?next=%2Fdashboard");
    }
    for (const link of screen.getAllByRole("link", { name: "Sign in" })) {
      expect(link).toHaveAttribute("href", "/login?next=%2Fdashboard");
    }
  });

  it("opens the exploded workspace from Intelligence and toggles the walkthrough video", () => {
    const { container } = render(<HomePage />);
    expect(container.querySelector("#platform")).toBeNull();
    expect(screen.queryByRole("link", { name: "Platform" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "Site & Longitudinal Profiles" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "Live Preliminary BOQ" })).toBeNull();

    const workspaceTab = screen.getByRole("tab", { name: "5-Layer 3D Workspace" });
    fireEvent.click(workspaceTab);
    expect(workspaceTab).toHaveAttribute("aria-selected", "true");
    expect(state().workspaceOverview).toBe(true);
    expect(state().layerSpread).toBe(1);
    expect(workspaceTab.closest("section")).toHaveAttribute("id", "intelligence");
    expect(screen.getByRole("tabpanel", { name: "5-Layer 3D Workspace" })).toHaveTextContent("Active 3D BIM workspace");
    fireEvent.keyDown(workspaceTab, { key: "Home" });
    expect(screen.getByRole("tab", { name: "Subsurface & Foundations" })).toHaveFocus();
    expect(state().assembledTiers).toEqual([0]);

    fireEvent.click(screen.getAllByRole("button", { name: /^Walkthrough$/i })[0]);
    const dialog = screen.getByRole("dialog", { name: /StruvoCivil product walkthrough/i });
    expect(dialog).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Close walkthrough video/i }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("paces the X-Ray walkthrough through the workspace and pauses at the FAQ", async () => {
    const { container } = render(<HomePage />);
    const intelligenceHeading = screen.getByRole("heading", { name: "Built layer by layer" });
    const faqHeading = screen.getByRole("heading", { name: "Frequently Asked Questions" });
    expect(
      intelligenceHeading.compareDocumentPosition(faqHeading) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    // No card / inspector frame or spec badge cards rendered inside #top or #intelligence
    expect(container.querySelector("#intelligence .geo-bim-inspector")).toBeNull();
    expect(container.querySelector(".geo-hero-spec-badge")).toBeNull();
    expect(state().activeTier).toBeNull();

    fireEvent.click(screen.getByRole("tab", { name: "Subsurface & Foundations" }));
    expect(state().activeTier).toBe(0);
    expect(state().assembledTiers).toEqual([0]);
    expect(state().layerSpread).toBe(0);
    expect(screen.queryByRole("button", { name: "All 5 Layers" })).toBeNull();

    fireEvent.click(screen.getByRole("tab", { name: "Outer Envelope" }));
    expect(state().activeTier).toBe(4);
    expect(state().assembledTiers).toEqual([0, 2, 1, 4]);
    expect(state().layerSpread).toBe(0);

    fireEvent.click(screen.getByRole("tab", { name: "Dam" }));
    expect(state().system).toBe(3);

    const rootDiv = container.querySelector(".geo-home") as HTMLDivElement;
    Object.defineProperty(rootDiv, "clientHeight", { value: 900, configurable: true });
    Object.defineProperty(rootDiv, "scrollTop", { value: 0, configurable: true, writable: true });
    const intelligence = container.querySelector("#intelligence") as HTMLElement;
    const sticky = intelligence.querySelector(".geo-intelligence-sticky") as HTMLElement;
    const faq = container.querySelector("#faq") as HTMLElement;
    vi.spyOn(intelligence, "getBoundingClientRect")
      .mockImplementation(() => new DOMRect(0, 828 - rootDiv.scrollTop, 1582, 2835));
    vi.spyOn(faq, "getBoundingClientRect")
      .mockImplementation(() => new DOMRect(0, 3663 - rootDiv.scrollTop, 1582, 900));
    Object.defineProperty(sticky, "offsetHeight", { value: 836 });
    const scrollTo = async (position: number) => {
      rootDiv.scrollTop = position;
      fireEvent.scroll(rootDiv);
      await act(async () => {
        await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
      });
    };
    fireEvent(window, new Event("resize"));
    await scrollTo(0);

    await scrollTo(700);
    expect(state().activeTier).toBeNull();

    await scrollTo(900);
    expect(state().activeTier).toBe(0);
    expect(state().assembledTiers).toEqual([0]);

    await scrollTo(730);
    expect(state().assembledTiers).toEqual([0]);
    await scrollTo(680);
    expect(state().assembledTiers).toBeUndefined();
    await scrollTo(760);
    expect(state().assembledTiers).toEqual([0]);

    await scrollTo(1220);
    expect(state().activeTier).toBe(2);
    expect(state().assembledTiers).toEqual([0, 2]);

    await scrollTo(1550);
    expect(state().activeTier).toBe(1);
    expect(state().assembledTiers).toEqual([0, 2, 1]);

    await scrollTo(1900);
    expect(state().activeTier).toBe(4);
    expect(state().assembledTiers).toEqual([0, 2, 1, 4]);

    await scrollTo(2250);
    expect(state().activeTier).toBe(3);
    expect(state().assembledTiers).toEqual([0, 2, 1, 4, 3]);
    expect(state().layerSpread).toBe(0);

    const workspace = screen.getByRole("tab", { name: "5-Layer 3D Workspace" });
    expect(workspace).toHaveAttribute("aria-selected", "false");

    await scrollTo(2500);
    expect(workspace).toHaveAttribute("aria-selected", "true");
    expect(state().workspaceOverview).toBe(true);
    expect(state().layerSpread).toBe(1);
    expect(screen.getByRole("tablist", { name: "Infrastructure system" })).toBeVisible();

    await scrollTo(2900);
    expect(workspace).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("tablist", { name: "Infrastructure system" })).toBeNull();
    expect(state().paused).toBe(false);

    await scrollTo(2700);
    expect(screen.getByRole("tablist", { name: "Infrastructure system" })).toBeVisible();

    await scrollTo(3800);
    expect(state().paused).toBe(true);
    expect(screen.queryByRole("tablist", { name: "Infrastructure system" })).toBeNull();

    await scrollTo(0);
    expect(state().activeTier).toBeNull();
    expect(state().workspaceOverview).toBe(false);
    expect(state().layerSpread).toBe(0);
    expect(state().paused).toBe(false);

    expect(screen.getByText(/StruvoCivil/i, { selector: ".geo-footer-bottom-row span" })).toBeInTheDocument();
    const companyNav = within(screen.getByRole("navigation", { name: "Company links" }));
    expect(companyNav.getByRole("link", { name: "Help" })).toHaveAttribute("href", "/help-center");
    expect(screen.getByRole("link", { name: "Help & guides" })).toHaveAttribute("href", "/help-center");
  });

  it("toggles FAQ items cleanly", () => {
    render(<HomePage />);
    const q2 = screen.getByRole("button", { name: /Can I edit generated alignments and parameters/ });
    fireEvent.click(q2);
    expect(q2).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Every corridor, grade, span, and parameter can be adjusted directly/i)).toBeVisible();
  });
});
