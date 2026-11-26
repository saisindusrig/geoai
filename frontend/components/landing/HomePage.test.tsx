import { cleanup, render, screen, fireEvent, act, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HomePage from "./HomePage";
import type { TerrainState } from "./EngineeringTerrain";

const scene = vi.hoisted(() => ({ chapter: "5" }));
vi.mock("next/dynamic", () => ({ default: () => ({ state }: { state: TerrainState }) => <output data-testid="scene-state">{JSON.stringify(state)}</output> }));
vi.mock("next/link", () => ({ default: ({ children, href, ...props }: React.ComponentProps<"a">) => <a href={href} {...props}>{children}</a> }));
vi.mock("@/lib/auth-routes", () => ({ appEntryPath: () => "/login?next=%2Fprojects%2Fnew" }));
vi.mock("./TechnicalOverview", () => ({ default: () => null }));

const state = () => JSON.parse(screen.getByTestId("scene-state").textContent!) as TerrainState;
const media = new Map<string, EventTarget & { matches: boolean }>();
let frames: FrameRequestCallback[];
beforeEach(() => {
  scene.chapter = "5"; frames = []; media.clear();
  vi.stubGlobal("matchMedia", (query: string) => {
    const value = Object.assign(new EventTarget(), { matches: false });
    media.set(query, value); return value;
  });
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => { frames.push(cb); return frames.length; });
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(1000);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(900);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    const top = !this.dataset.chapter || this.dataset.chapter === scene.chapter ? 0 : 10000;
    return { top, bottom: top + 1000, left: 0, right: 1280, height: 1000, width: 1280, x: 0, y: top, toJSON: () => ({}) };
  });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("homepage controls with a mocked scene (not WebGL acceptance)", () => {
  it("selects the actual system and keeps keyboard focus with arrow keys", () => {
    render(<HomePage/>);
    const road = screen.getByRole("tab", { name: /Road/ });
    fireEvent.click(road); expect(state().system).toBe(0);
    fireEvent.keyDown(road, { key: "ArrowRight" });
    expect(state().system).toBe(1);
    expect(screen.getByRole("tab", { name: /Bridge/ })).toHaveFocus();
    expect(screen.getByRole("tabpanel", { name: /Bridge/ })).toBeInTheDocument();
  });
  it("supports Home and End selection without activating navigation", () => {
    render(<HomePage/>);
    fireEvent.keyDown(screen.getByRole("tab", { name: /Dam/ }), { key: "Home" });
    expect(state().system).toBe(0);
    fireEvent.keyDown(screen.getByRole("tab", { name: /Road/ }), { key: "End" });
    expect(state().system).toBe(3);
    expect(screen.getByRole("tab", { name: /Dam/ })).toHaveFocus();
  });
  it("edits terrain color and 3D structure finish independently", () => {
    render(<HomePage/>);
    expect(screen.queryByRole("group", { name: "Terrain color" })).toBeNull();
    fireEvent.click(screen.getByText("Terrain & material"));
    fireEvent.click(within(screen.getByRole("group", { name: "Explorer terrain color" })).getByRole("button", { name: "Verdant" }));
    expect(state().palette).toBe("verdant");
    fireEvent.click(within(screen.getByRole("group", { name: "3D structure finish" })).getByRole("button", { name: "Copper" }));
    expect(state().finish).toBe("copper");
    fireEvent.click(screen.getByRole("tab", { name: /Bridge/ }));
    expect(state().palette).toBe("verdant");
    expect(state().finish).toBe("copper");
  });
  it("edits the terrain display inside the explorer", () => {
    render(<HomePage/>);
    fireEvent.click(screen.getByText("Terrain & material"));
    fireEvent.click(within(screen.getByRole("group", { name: "Explorer terrain color" })).getByRole("button", { name: "Terracotta" }));
    expect(state().palette).toBe("terracotta");
    fireEvent.click(within(screen.getByRole("group", { name: "Terrain contours" })).getByRole("button", { name: "Off" }));
    expect(state().contours).toBe(false);
    fireEvent.click(within(screen.getByRole("group", { name: "Terrain contours" })).getByRole("button", { name: "On" }));
    expect(state().contours).toBe(true);
  });
  it("uses the existing top-down camera and returns to perspective", () => {
    render(<HomePage/>);
    fireEvent.click(screen.getByRole("button", { name: "Top-down" }));
    expect(state().topDown).toBe(true);
    expect(screen.getByRole("button", { name: "Top-down" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Perspective" }));
    expect(state().topDown).toBe(false);
  });
  it("preserves independent site/structural view and camera choices", () => {
    render(<HomePage/>);
    fireEvent.click(screen.getByRole("button", { name: "Top-down" }));
    fireEvent.click(screen.getByRole("button", { name: "Site view" }));
    expect(state().structuralView).toBe(false); expect(state().topDown).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /Structural view/ }));
    expect(state().structuralView).toBe(true);
  });
  it.each([["Terrain", "terrain"], ["Infrastructure", "structure"], ["Alignment", "alignment"], ["Water", "hydrology"]] as const)("toggles %s independently", (label, key) => {
    render(<HomePage/>);
    const button = within(screen.getByRole("group", { name: "Scene layers" })).getByRole("button", { name: label });
    fireEvent.click(button); expect(state()[key]).toBe(false);
    expect(button).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(button); expect(state()[key]).toBe(true);
    expect(state().system).toBe(3);
  });
  it("keeps explorer preferences from hiding the hero or workflow", () => {
    const view = render(<HomePage/>);
    fireEvent.click(screen.getByRole("button", { name: "Terrain" }));
    fireEvent.click(screen.getByRole("button", { name: "Top-down" }));
    scene.chapter = "0";
    fireEvent.scroll(view.container.firstElementChild!);
    act(() => { frames.splice(0).forEach(cb => cb(0)); });
    expect(state().stage).toBe(0); expect(state().terrain).toBe(true); expect(state().topDown).toBe(false);
    scene.chapter = "5";
    fireEvent.scroll(view.container.firstElementChild!);
    act(() => { frames.splice(0).forEach(cb => cb(0)); });
    expect(state().terrain).toBe(false); expect(state().topDown).toBe(true);
  });
  it("honors reduced motion and does not offer a misleading resume action", () => {
    render(<HomePage/>);
    const preference = media.get("(prefers-reduced-motion: reduce)")!;
    act(() => { preference.matches = true; preference.dispatchEvent(new Event("change")); });
    expect(state().reduced).toBe(true);
    expect(screen.getByRole("button", { name: "Reduced motion enabled by system preference" })).toBeDisabled();
    expect(screen.getByText("REDUCED MOTION")).toBeInTheDocument();
    act(() => { preference.matches = false; preference.dispatchEvent(new Event("change")); });
    fireEvent.click(screen.getByRole("button", { name: "Pause ambient motion" }));
    expect(state().paused).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Resume ambient motion" }));
    expect(state().paused).toBe(false);
  });
  it("removes media and visibility listeners on unmount", () => {
    const visibility = vi.spyOn(document, "removeEventListener");
    const view = render(<HomePage/>);
    const preference = media.get("(prefers-reduced-motion: reduce)")!;
    const remove = vi.spyOn(preference, "removeEventListener");
    view.unmount();
    expect(remove).toHaveBeenCalledWith("change", expect.any(Function));
    expect(visibility).toHaveBeenCalledWith("visibilitychange", expect.any(Function));
  });
  it("pauses in a hidden tab without losing the user's pause preference", () => {
    render(<HomePage/>);
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    fireEvent(document, new Event("visibilitychange"));
    expect(state().paused).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Pause ambient motion" }));
    hidden.mockReturnValue(false);
    fireEvent(document, new Event("visibilitychange"));
    expect(state().paused).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Resume ambient motion" }));
    expect(state().paused).toBe(false);
  });
  it("retains hidden layers when selecting another infrastructure system", () => {
    render(<HomePage/>);
    fireEvent.click(screen.getByRole("button", { name: "Water" }));
    fireEvent.click(screen.getByRole("tab", { name: /Bridge/ }));
    expect(state().system).toBe(1); expect(state().hydrology).toBe(false);
    expect(state().terrain).toBe(true); expect(state().structure).toBe(true);
  });
  it("keeps project entry behind the existing login-routing boundary", () => {
    render(<HomePage/>);
    for (const link of screen.getAllByRole("link", { name: /Launch StruvoCivil|Start a project/ })) {
      expect(link).toHaveAttribute("href", "/login?next=%2Fprojects%2Fnew");
    }
  });
  it("displays the preliminary planning and non-certified engineering disclaimer", () => {
    render(<HomePage/>);
    expect(screen.getByText("NON-CERTIFIED ENGINEERING DISCLAIMER")).toBeInTheDocument();
    expect(screen.getAllByText(/Preliminary Planning & BOQ Estimation Only/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/not certified engineering designs/i)).toBeInTheDocument();
  });
});
