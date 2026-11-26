import { Children, type ReactNode } from "react";
import { cleanup, render, screen, act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import EngineeringTerrain, { type TerrainState } from "./EngineeringTerrain";
import { observeSceneContext } from "./sceneContext";

const runtime = vi.hoisted(() => ({ gl: {
  domElement: null as unknown as HTMLCanvasElement,
  getContext: () => ({ isContextLost: (): boolean => false }),
}, fail: false }));
vi.mock("@react-three/fiber", () => ({
  Canvas: ({ children }: { children: ReactNode }) => {
    if (runtime.fail) throw new Error("Synthetic renderer initialization failure");
    // Exercise the real context observer without constructing a GPU or Landscape.
    return <div data-testid="mock-canvas">{Children.toArray(children)[0]}</div>;
  },
  useThree: () => ({ gl: runtime.gl }),
  useFrame: vi.fn(),
}));

const state: TerrainState = { stage: 5, progress: 1, system: 1, topDown: false,
  terrain: true, structure: true, alignment: true, hydrology: true,
  paused: true, reduced: true, storytelling: false, structuralView: false };
const props = { state, pointer: { current: { x: 0, y: 0 } } };
beforeEach(() => { runtime.gl = { domElement: document.createElement("canvas"),
  getContext: () => ({ isContextLost: (): boolean => false }),
}; runtime.fail = false; });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("synthetic scene failure lifecycle (mocked renderer)", () => {
  it("keeps the canvas mounted before context loss", () => {
    render(<EngineeringTerrain {...props}/>);
    expect(screen.getByTestId("mock-canvas")).toBeTruthy();
    expect(screen.queryByText(/3D view unavailable/)).toBeNull();
  });
  it("replaces a lost context with the illustrative fallback", () => {
    render(<EngineeringTerrain {...props}/>);
    const event = new Event("webglcontextlost", { cancelable: true });
    act(() => { runtime.gl.domElement.dispatchEvent(event); });
    expect(event.defaultPrevented).toBe(true);
    expect(screen.getByText(/Illustrative terrain · 3D view unavailable/)).toBeTruthy();
    expect(screen.queryByTestId("mock-canvas")).toBeNull();
  });
  it("removes the context listener on unmount", () => {
    const remove = vi.spyOn(runtime.gl.domElement, "removeEventListener");
    const view = render(<EngineeringTerrain {...props}/>);
    view.unmount();
    expect(remove).toHaveBeenCalledWith("webglcontextlost", expect.any(Function));
  });
  it("ignores loss after observer cleanup", () => {
    const lost = vi.fn();
    const dispose = observeSceneContext(runtime.gl.domElement, lost, () => false);
    dispose();
    runtime.gl.domElement.dispatchEvent(new Event("webglcontextlost"));
    expect(lost).not.toHaveBeenCalled();
  });
  it("shows the fallback when renderer initialization throws", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    runtime.fail = true;
    render(<EngineeringTerrain {...props}/>);
    expect(screen.getByText(/3D view unavailable/)).toBeTruthy();
  });
  it("shows fallback when the existing context was lost before the observer mounted", () => {
    runtime.gl.getContext = () => ({ isContextLost: () => true });
    render(<EngineeringTerrain {...props}/>);
    expect(screen.getByText(/3D view unavailable/)).toBeTruthy();
    expect(screen.queryByTestId("mock-canvas")).toBeNull();
  });
  it("subscribes before sampling the context and reports a racing loss only once", () => {
    const lost = vi.fn();
    const sample = vi.fn(() => {
      runtime.gl.domElement.dispatchEvent(new Event("webglcontextlost", { cancelable: true }));
      return true;
    });
    const dispose = observeSceneContext(runtime.gl.domElement, lost, sample);
    expect(sample).toHaveBeenCalledTimes(1);
    expect(lost).toHaveBeenCalledTimes(1);
    dispose();
  });
  it("does not report repeated loss events as separate failures", () => {
    const lost = vi.fn();
    const dispose = observeSceneContext(runtime.gl.domElement, lost, () => false);
    const events = [new Event("webglcontextlost", { cancelable: true }), new Event("webglcontextlost", { cancelable: true })];
    for (const event of events) runtime.gl.domElement.dispatchEvent(event);
    expect(lost).toHaveBeenCalledTimes(1);
    expect(events.every(event => event.defaultPrevented)).toBe(true);
    dispose();
  });
  it("ignores a captured callback after disposal, not only DOM listener removal", () => {
    const add = vi.spyOn(runtime.gl.domElement, "addEventListener");
    const lost = vi.fn();
    const dispose = observeSceneContext(runtime.gl.domElement, lost, () => false);
    const callback = add.mock.calls[0][1] as EventListener;
    dispose();
    callback(new Event("webglcontextlost", { cancelable: true }));
    expect(lost).not.toHaveBeenCalled();
  });
  it("removes its listener if sampling the context throws", () => {
    const remove = vi.spyOn(runtime.gl.domElement, "removeEventListener");
    const lost = vi.fn();
    expect(() => observeSceneContext(runtime.gl.domElement, lost, () => { throw new Error("Synthetic context query failure"); })).toThrow("Synthetic context query failure");
    expect(remove).toHaveBeenCalledWith("webglcontextlost", expect.any(Function));
    runtime.gl.domElement.dispatchEvent(new Event("webglcontextlost"));
    expect(lost).not.toHaveBeenCalled();
  });
  it("keeps a healthy sampled context mounted without a GPU readiness claim", () => {
    const sample = vi.fn(() => false);
    runtime.gl.getContext = () => ({ isContextLost: sample });
    render(<EngineeringTerrain {...props}/>);
    expect(sample).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("mock-canvas")).toBeTruthy();
    expect(screen.queryByText(/GPU ready|hardware accelerated/i)).toBeNull();
  });
});
