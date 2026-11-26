import { expect, test } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";

const phase = process.env.POLISH_PHASE ?? "after";
for (const width of [390, 1440]) {
  test(`final polish review ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    for (const [name, path] of Object.entries({ home: "/", dashboard: "/dashboard", analysis: "/projects/808/analysis" })) {
      await page.goto(path);
      await expect(page.getByRole("heading").first()).toBeVisible();
      await page.waitForTimeout(1800);
      if (name === "analysis" && phase === "after" && width === 1440) {
        await expect(page.locator(".maplibre-canvas-host")).toHaveAttribute("data-map-ready", "true", { timeout: 45000 });
      }
      await page.screenshot({ animations: "disabled", path: `../docs/theme-review/final-polish/${phase}/${name}-${width}.png` });
      if (name === "analysis" && width === 1440) {
        await page.waitForTimeout(10000);
        await page.screenshot({ path: `../docs/theme-review/final-polish/${phase}/analysis-settled-1440.png` });
      }
    }
  });
}

test("satellite source and compositing evidence", async ({ page }) => {
  test.skip(process.env.POLISH_FORENSICS !== "true", "Opt-in investigation of live provider tiles");
  const folder = "../docs/theme-review/final-polish/map-evidence";
  await mkdir(folder, { recursive: true });
  const responses: Array<{ tile: string; status: number; file?: string }> = [];
  const pending: Promise<void>[] = [];
  page.on("response", response => {
    const url = new URL(response.url());
    if (!url.pathname.includes("World_Imagery/MapServer/tile/")) return;
    const item: { tile: string; status: number; file?: string } = { tile: url.pathname, status: response.status() };
    responses.push(item);
    if (responses.length <= 16 && response.ok()) {
      item.file = `tile-${url.pathname.split("/tile/")[1].replaceAll("/", "-")}.jpg`;
      pending.push(response.body().then(body => writeFile(`${folder}/${item.file}`, body)).catch(() => {}));
    }
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/projects/808/analysis");
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await page.waitForTimeout(15000);
  const composition = await page.locator(".maplibregl-canvas").evaluate(canvas => {
    const result = [];
    for (let node: Element | null = canvas; node; node = node.parentElement) {
      const css = getComputedStyle(node);
      result.push({ tag: node.tagName, class: node.className, opacity: css.opacity, filter: css.filter,
        clip: css.clipPath, mask: css.maskImage, blend: css.mixBlendMode });
    }
    return result;
  });
  await Promise.all(pending);
  await writeFile(`${folder}/evidence.json`, JSON.stringify({ composition, responses }, null, 2));
  await page.screenshot({ path: `${folder}/settled.png` });
});

test("homepage WebGL performance sample", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    const sample = { draws: 0, intervals: [] as number[], previous: 0, sampling: false };
    Object.assign(window, { polishSample: sample });
    for (const proto of [WebGLRenderingContext.prototype, WebGL2RenderingContext.prototype]) {
      for (const key of ["drawArrays", "drawElements"] as const) {
        const original = proto[key];
        Object.defineProperty(proto, key, { value: function (...args: unknown[]) {
          if (sample.sampling) sample.draws++;
          return Reflect.apply(original, this, args);
        } });
      }
    }
  });
  await page.goto("/");
  await expect(page.locator("canvas")).toBeVisible();
  await page.waitForTimeout(3000);
  const sample = await page.evaluate(async () => {
    const state = (window as unknown as { polishSample: { draws: number; intervals: number[]; previous: number; sampling: boolean } }).polishSample;
    state.sampling = true;
    await new Promise<void>(resolve => {
      const frame = (time: number) => {
        if (state.previous) state.intervals.push(time - state.previous);
        state.previous = time;
        if (state.intervals.length < 120) requestAnimationFrame(frame);
        else resolve();
      };
      requestAnimationFrame(frame);
    });
    state.sampling = false;
    const sorted = [...state.intervals].sort((a,b) => a-b);
    return { frames: state.intervals.length, durationMs: state.intervals.reduce((a,b) => a+b,0),
      meanMs: state.intervals.reduce((a,b) => a+b,0)/state.intervals.length,
      p95Ms: sorted[Math.floor(sorted.length*.95)], countedDrawCalls: state.draws,
      contextLost: document.querySelector("canvas")?.getContext("webgl2")?.isContextLost() ?? false };
  });
  await mkdir("../docs/theme-review/final-polish", { recursive: true });
  await writeFile(`../docs/theme-review/final-polish/performance-${phase}.json`, JSON.stringify(sample, null, 2));
  expect(sample.contextLost).toBe(false);
});
