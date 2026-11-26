// UNEXECUTED browser instrumentation; never imported by the application.
export type ContextObservation = {
  kind: "WEBGL1" | "WEBGL2"; lost: boolean; losses: number; restorations: number;
  positiveDraws: number; width: number; height: number;
  rendererClassification: "NOT_QUALIFIED";
};
declare global {
  interface Window {
    __struvoAcceptance: {
      read: (canvas: HTMLCanvasElement) => ContextObservation | null;
      lose: (canvas: HTMLCanvasElement) => "REQUESTED" | "EXTENSION_UNAVAILABLE";
    };
  }
}
// Serialized by Playwright; keep all implementation inside this function.
export function installObservation(mode: "normal" | "deny-context") {
  const contexts = new WeakMap<HTMLCanvasElement, {
    gl: WebGLRenderingContext | WebGL2RenderingContext;
    kind: "WEBGL1" | "WEBGL2"; losses: number; restorations: number;
  }>();
  const draws = new WeakMap<object, number>();
  const original = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function(this: HTMLCanvasElement, kind: string, options?: unknown) {
    const webgl = ["webgl", "webgl2", "experimental-webgl"].includes(kind);
    if (webgl && mode === "deny-context") return null;
    const result: unknown = Reflect.apply(original, this, [kind, options]);
    if (webgl && result && !contexts.has(this)) {
      const gl = result as WebGLRenderingContext | WebGL2RenderingContext;
      const record = { gl, kind: kind === "webgl2" ? "WEBGL2" as const : "WEBGL1" as const, losses: 0, restorations: 0 };
      contexts.set(this, record);
      // Observe only; do not prevent default or manufacture application events.
      this.addEventListener("webglcontextlost", () => { record.losses++; });
      this.addEventListener("webglcontextrestored", () => { record.restorations++; });
    }
    return result;
  } as typeof original;
  for (const constructor of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
    if (!constructor) continue;
    const proto = constructor.prototype as unknown as Record<string, unknown>;
    for (const method of ["drawArrays", "drawElements", "drawArraysInstanced", "drawElementsInstanced"]) {
      if (!Object.hasOwn(proto, method) || typeof proto[method] !== "function") continue;
      const native = proto[method] as (...args: unknown[]) => unknown;
      proto[method] = function(this: WebGLRenderingContext, ...args: number[]) {
        const result: unknown = Reflect.apply(native, this, args);
        const count = args[method.startsWith("drawArrays") ? 2 : 1];
        const instances = method.endsWith("Instanced") ? args[method.startsWith("drawArrays") ? 3 : 4] : 1;
        if (count > 0 && instances > 0 && !this.isContextLost()) draws.set(this, (draws.get(this) ?? 0) + 1);
        return result;
      };
    }
  }
  Object.defineProperty(window, "__struvoAcceptance", { value: {
    read(canvas: HTMLCanvasElement): ContextObservation | null {
      const record = contexts.get(canvas);
      if (!record) return null;
      return { kind: record.kind, lost: record.gl.isContextLost(), losses: record.losses, restorations: record.restorations,
        positiveDraws: draws.get(record.gl) ?? 0, width: canvas.width, height: canvas.height,
        rendererClassification: "NOT_QUALIFIED" };
    },
    lose(canvas: HTMLCanvasElement) {
      const extension = contexts.get(canvas)?.gl.getExtension("WEBGL_lose_context");
      if (!extension) return "EXTENSION_UNAVAILABLE";
      extension.loseContext(); return "REQUESTED";
    },
  }, writable: false, configurable: false });
}
