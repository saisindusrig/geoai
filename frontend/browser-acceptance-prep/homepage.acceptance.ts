// UNEXECUTED real-browser test source, not runtime acceptance evidence.
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import auth from "./synthetic-auth.json";
import { ORIGIN, loadAdmission } from "./admission";
import { installObservation } from "./observe-webgl";

const admission = loadAdmission();
const selector = ".geo-persistent-scene canvas";
async function snapshot(page: Page, info: TestInfo, name: string) {
  await page.screenshot({ path: info.outputPath(`${name}-viewport.png`), fullPage: false, timeout: 10000 });
  const scene = page.locator(".geo-persistent-scene");
  if (await scene.count()) await scene.screenshot({ path: info.outputPath(`${name}-scene.png`), timeout: 10000 });
}
async function read(page: Page) {
  return page.locator(selector).evaluate(c => window.__struvoAcceptance.read(c as HTMLCanvasElement));
}
async function requireDraws(page: Page, after = 0) {
  await expect(page.locator(selector)).toHaveCount(1);
  await expect.poll(async () => (await read(page))?.positiveDraws ?? 0).toBeGreaterThan(after);
  const record = await read(page);
  expect(record?.kind).toBe("WEBGL2");
  expect(record?.lost).toBe(false);
  expect(record?.width).toBeGreaterThan(0);
  expect(record?.height).toBeGreaterThan(0);
  return record!;
}
async function prepare(page: Page, info: TestInfo, mode: "normal" | "deny-context" = "normal") {
  const violations: string[] = [];
  const staticTargets = new Set(admission.staticTargets);
  const checkExpiry = () => { if (Date.now() >= Date.parse(admission.expiresUtc)) throw Error("Execution approval expired"); };
  checkExpiry();
  await page.context().route("**/*", async route => {
    checkExpiry();
    const request = route.request(), url = new URL(request.url());
    const authConfig = ["/api/auth/config", "/local-api/api/auth/config"].includes(url.pathname);
    if (url.origin === ORIGIN && request.method() === "GET" && !url.search && authConfig) {
      await route.fulfill({ status: 200, contentType: "application/json", headers: { "Cache-Control": "no-store" }, body: JSON.stringify(auth) });
      return;
    }
    if (url.origin === ORIGIN && request.method() === "GET" && staticTargets.has(url.pathname + url.search)
      && (request.resourceType() !== "document" || url.pathname === "/")) {
      await route.continue(); return;
    }
    // Never forward denied requests; omit paths/bodies/tokens from logs.
    if (violations.length < 100) violations.push("UNAPPROVED_REQUEST");
    await route.abort("blockedbyclient");
  });
  await page.context().routeWebSocket("**/*", socket => { violations.push("WEBSOCKET"); socket.close(); });
  page.on("download", download => { violations.push("DOWNLOAD"); void download.cancel(); });
  page.on("popup", popup => { violations.push("POPUP"); void popup.close(); });
  page.on("pageerror", () => { if (violations.length < 100) violations.push("PAGE_ERROR"); });
  await page.context().addInitScript(installObservation, mode);
  return async (label: string) => {
    checkExpiry();
    await info.attach(`${label}-policy.json`, { contentType: "application/json", body: Buffer.from(JSON.stringify({
      runId: admission.runId, case: label, viewport: page.viewportSize(), violations,
      rendererClassification: "NOT_QUALIFIED", visualAcceptance: "INDEPENDENT_REVIEW_PENDING",
      osIsolationProvenByThisTest: false, scope: "Synthetic homepage only; no saved engineering model",
    })) });
    expect(violations).toEqual([]);
    expect(new URL(page.url()).origin).toBe(ORIGIN);
    expect(new URL(page.url()).pathname).toBe("/");
  };
}

test("initial context, draw submissions and desktop layout", async ({ page }, info) => {
  const finish = await prepare(page, info);
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.locator(".geo-home")).toHaveAttribute("data-active-scene", "0");
  await expect(page.locator("#earth h1")).toHaveText(/Model\.\s*Analyze\.\s*Design\./);
  const evidence = await requireDraws(page);
  await info.attach("context-observation.json", { body: JSON.stringify(evidence), contentType: "application/json" });
  expect(await page.locator(".geo-home").evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  await expect(page.locator(".geo-scene-fallback")).toHaveCount(0);
  await snapshot(page, info, "hero");
  await finish("initial");
});

test("camera and layer interactions preserve the same synthetic scene", async ({ page }, info) => {
  const finish = await prepare(page, info);
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await requireDraws(page);
  const originalCanvas = await page.locator(selector).elementHandle();
  await page.locator("#projects").scrollIntoViewIfNeeded();
  await expect(page.locator(".geo-home")).toHaveAttribute("data-active-scene", "5");
  await page.getByRole("tab", { name: /Bridge/ }).click();
  const before = await requireDraws(page);
  await page.getByRole("button", { name: "Top-down", exact: true }).click();
  await expect(page.getByRole("button", { name: "Top-down", exact: true })).toHaveAttribute("aria-pressed", "true");
  await requireDraws(page, before.positiveDraws);
  await snapshot(page, info, "bridge-top-down");
  const topDown = await requireDraws(page);
  await page.getByRole("button", { name: "Perspective", exact: true }).click();
  await expect(page.getByRole("button", { name: "Perspective", exact: true })).toHaveAttribute("aria-pressed", "true");
  const perspective = await requireDraws(page, topDown.positiveDraws);
  const terrain = page.getByRole("group", { name: "Scene layers" }).getByRole("button", { name: "Terrain", exact: true });
  await terrain.click(); await expect(terrain).toHaveAttribute("aria-pressed", "false");
  await requireDraws(page, perspective.positiveDraws);
  await snapshot(page, info, "terrain-hidden");
  const hidden = await requireDraws(page);
  await terrain.click(); await expect(terrain).toHaveAttribute("aria-pressed", "true");
  await requireDraws(page, hidden.positiveDraws);
  await snapshot(page, info, "terrain-restored");
  await expect(page.locator(selector)).toHaveCount(1);
  expect(await page.locator(selector).evaluate((canvas, original) => canvas === original, originalCanvas)).toBe(true);
  await originalCanvas?.dispose();
  await finish("camera-layers");
});

test("runtime loss replaces the canvas with the illustrative fallback", async ({ page }, info) => {
  const finish = await prepare(page, info);
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await requireDraws(page);
  const canvas = await page.locator(selector).elementHandle();
  const result = await canvas!.evaluate(c => window.__struvoAcceptance.lose(c as HTMLCanvasElement));
  await info.attach("loss-extension.json", { body: JSON.stringify({ result, missingExtensionMeans: "UNQUALIFIED" }), contentType: "application/json" });
  test.skip(result === "EXTENSION_UNAVAILABLE", "UNQUALIFIED: genuine WEBGL_lose_context extension unavailable");
  await expect(page.locator(".geo-scene-fallback")).toContainText("Illustrative terrain · 3D view unavailable");
  await expect(page.locator(selector)).toHaveCount(0);
  const loss = await canvas!.evaluate(c => window.__struvoAcceptance.read(c as HTMLCanvasElement));
  expect(loss?.lost).toBe(true);
  expect(loss?.losses).toBeGreaterThan(0);
  await info.attach("loss-observation.json", { body: JSON.stringify(loss), contentType: "application/json" });
  await canvas?.dispose();
  await snapshot(page, info, "runtime-loss-fallback");
  await finish("runtime-loss");
});

test("controlled initialization denial presents fallback, not 3D readiness", async ({ page }, info) => {
  const finish = await prepare(page, info, "deny-context");
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expect(page.locator(".geo-scene-fallback")).toContainText("Illustrative terrain · 3D view unavailable");
  await expect(page.locator(selector)).toHaveCount(0);
  await snapshot(page, info, "initialization-denied-fallback");
  await finish("initialization-denial");
});

test.fixme("pre-attachment context loss needs independently reviewed timing instrumentation", () => {
  // Do not substitute dispatchEvent() or a forged isContextLost() value for a
  // genuinely already-lost context. No production timing seam is approved.
});
