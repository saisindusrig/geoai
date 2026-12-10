import { expect, test, type Page } from "@playwright/test";

const projectId = 950016;
const projectPath = `/api/projects/${projectId}`;
const project = {
  id: projectId,
  name: "Workspace tools fixture",
  project_type: "building",
  center_lng: 77,
  center_lat: 12,
  boundary_geojson: null,
  alignment_geojson: null,
};

async function openFixture(page: Page, width: number, survey = false) {
  await page.setViewportSize({ width, height: 893 });
  await page.addInitScript(() => localStorage.setItem("geoai_access_token", "synthetic-workspace-fixture"));
  let saved = { ...project };
  const writes: Record<string, unknown>[] = [];
  await page.route(/\/api\//, async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^\/local-api/, "");
    if (path === projectPath) {
      if (request.method() === "PUT") {
        const body = request.postDataJSON();
        writes.push(body);
        if (writes.length === 1) return route.fulfill({ status: 503, json: { detail: "Fixture save failure" } });
        saved = { ...saved, ...body };
      }
      return route.fulfill({ json: saved });
    }
    if (path === "/api/auth/config") return route.fulfill({
      json: { mode: "local_development", password_login_allowed: true, firebase_project_id: null,
        firebase: { enabled: false, ready: false, code: "", message: "" } },
    });
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 1, email: "fixture@example.test" } });
    if (path === "/api/geocode/map-runtime-config") return route.fulfill({ json: { cesium_ion_token: null, google_maps_api_key: null } });
    if (survey && path === `${projectPath}/engineering/terrain-datasets`) return route.fulfill({
      json: { active_version_id: 4, versions: [{ id: 4, state: "READY", ion_asset_id: null }] },
    });
    if (path === `${projectPath}/scenarios` || path === `${projectPath}/exports/files`) return route.fulfill({ json: [] });
    return route.fulfill({ status: 404, json: { detail: "Fixture endpoint not configured" } });
  });
  await page.goto(`/projects/${projectId}/workspace`);
  const rail = page.getByLabel("Workspace tools", { exact: true });
  if (width >= 1280) await expect(rail.getByRole("button", { name: "Orbit view" })).toBeVisible();
  return { rail, writes };
}

test("preserves separate site drafts, retries a failed save, and reloads saved geometry", async ({ page }) => {
  const viewportErrors: string[] = [];
  page.on("pageerror", error => viewportErrors.push(error.message));
  const { rail, writes } = await openFixture(page, 1547);
  const canvas = page.getByLabel("3D workspace viewport");
  await expect(canvas).toBeVisible({ timeout: 25_000 });
  await expect(canvas).toHaveCSS("cursor", "grab");
  const drawing = page.getByLabel("Drawing tool options");
  const input = drawing.getByRole("textbox", { name: "Exact latitude and longitude" });
  const addPoints = async (points: string[]) => {
    for (const point of points) {
      await input.fill(point);
      await drawing.getByRole("button", { name: "Add", exact: true }).click();
    }
    await drawing.getByRole("button", { name: "Finish drawing" }).click();
  };

  await rail.getByRole("button", { name: "Draw rectangular boundary" }).click();
  await expect(canvas).toHaveCSS("cursor", /crosshair$/);
  await addPoints(["12, 77", "12.001, 77.001"]);
  const saveBoundary = page.getByRole("button", { name: "Save boundary", exact: true });
  await expect(saveBoundary).toBeVisible();
  await expect(page.getByRole("region", { name: "Boundary draft review" })).toContainText("perimeter");
  await expect(canvas).toHaveCSS("cursor", "grab");
  await rail.getByRole("button", { name: "Draw alignment", exact: true }).click();
  await addPoints(["12.0001, 77.0001", "12.0009, 77.0009"]);
  const saveAlignment = page.getByRole("button", { name: "Save alignment", exact: true });
  await saveAlignment.click();
  await expect(page.getByRole("alert").filter({ hasText: "Your draft is retained" })).toBeVisible();
  await saveAlignment.click();
  await expect(saveBoundary).toBeVisible();
  expect(writes).toEqual([
    { alignment_geojson: { type: "LineString", coordinates: [[77.0001, 12.0001], [77.0009, 12.0009]] } },
    { alignment_geojson: { type: "LineString", coordinates: [[77.0001, 12.0001], [77.0009, 12.0009]] } },
  ]);
  await saveBoundary.click();
  await expect(saveBoundary).toBeHidden();
  expect(writes[2]).toEqual({ boundary_geojson: { type: "Polygon", coordinates: [[[77, 12], [77.001, 12], [77.001, 12.001], [77, 12.001], [77, 12]]] } });
  await page.reload();
  await expect(rail.getByRole("button", { name: "Edit site boundary" })).toBeEnabled();
  await rail.getByRole("button", { name: "Edit alignment" }).click();
  await expect(canvas).toHaveAttribute("data-viewport-tool", "site-edit");
  await drawing.getByRole("button", { name: "Next vertex" }).click();
  await expect(input).toHaveAttribute("placeholder", "12.000900, 77.000900");
  await input.fill("12.0008, 77.0007");
  await drawing.getByRole("button", { name: "Set vertex" }).click();
  await drawing.getByRole("button", { name: "Finish drawing" }).click();
  await saveAlignment.click();
  await expect(saveAlignment).toBeHidden();
  expect(writes[3]).toEqual({ alignment_geojson: { type: "LineString", coordinates: [[77.0001, 12.0001], [77.0007, 12.0008]] } });
  expect(viewportErrors).toEqual([]);
});

test("shows a survey datum, converts units, and ignores a pending sample after reset", async ({ page }) => {
  const { rail } = await openFixture(page, 1547, true);
  const samplePath = `${projectPath}/engineering/ground-samples`;
  let allowSample: () => void = () => {};
  let samples = 0;
  await page.route(`**${samplePath}`, async route => {
    samples++;
    if (samples > 1) await new Promise<void>(resolve => { allowSample = resolve; });
    await route.fulfill({ json: { status: "VALID", elevation: 50, terrain_dataset_id: 2, terrain_version_id: 4, source: "Fixture survey",
      vertical_reference: { type: "ORTHOMETRIC", datumName: "Fixture datum" } } });
  });
  const canvas = page.getByLabel("3D workspace viewport");
  await expect(canvas).toHaveAttribute("data-scene-camera", /.+/, { timeout: 25_000 });
  await rail.getByRole("button", { name: "Measure", exact: true }).click();
  await page.getByRole("button", { name: "Elevation Pick one surface point" }).click();
  await expect(canvas).toHaveCSS("cursor", /crosshair$/);
  const point = (await canvas.boundingBox())!;
  await page.mouse.click(point.x + point.width * 0.55, point.y + point.height * 0.58);
  const result = page.getByRole("region", { name: "Measurement result" });
  await expect(result).toContainText("50 m");
  await expect(result).toContainText("ORTHOMETRIC · Fixture datum");
  await page.getByRole("button", { name: "Toggle measurement units" }).click();
  await expect(result).toContainText("164.04 ft");
  await page.mouse.click(point.x + point.width * 0.62, point.y + point.height * 0.63);
  await expect(result).toContainText("Sampling survey terrain");
  await result.getByRole("button", { name: "Clear measurement" }).click();
  const response = page.waitForResponse(res => res.url().endsWith(samplePath) && res.ok());
  allowSample();
  await response;
  await expect(result).toBeHidden();
});

test("preserves the workspace desktop requirement at 1024px", async ({ page }) => {
  await openFixture(page, 1024);
  await expect(page.getByRole("heading", { name: "Desktop Required" })).toBeVisible();
});

test("keeps an unfinished sketch on a declined view switch and closes tools before exiting full screen", async ({ page }) => {
  const { rail } = await openFixture(page, 1547);
  await page.getByRole("button", { name: "Full screen", exact: true }).click();
  const exit = page.getByRole("button", { name: "Exit full screen", exact: true });
  await expect(exit).toBeVisible();
  await page.getByRole("button", { name: "Graphics quality", exact: true }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("region", { name: "Graphics quality options" })).toBeHidden();
  await expect(exit).toBeVisible();
  const draw = rail.getByRole("button", { name: "Draw alignment", exact: true });
  await draw.click();
  await page.keyboard.press("Escape");
  const options = page.getByLabel("Drawing tool options");
  await expect(options).toBeHidden();
  await expect(exit).toBeVisible();
  await exit.click();

  await draw.click();
  await options.getByRole("textbox", { name: "Exact latitude and longitude" }).fill("12, 77");
  await options.getByRole("button", { name: "Add", exact: true }).click();
  page.once("dialog", dialog => dialog.dismiss());
  const workflow = page.getByLabel("Design workflow");
  await workflow.getByRole("button", { name: "3D Model", exact: true }).click();
  await expect(options).toContainText("1 vertex");
  await expect(workflow.getByRole("button", { name: "Site", exact: true })).toHaveAttribute("aria-current", "step");
});

test("Save site submits both reviewed drafts together and retains both on a failed attempt", async ({ page }) => {
  const { rail, writes } = await openFixture(page, 1547);
  const options = page.getByLabel("Drawing tool options");
  for (const tool of ["Draw rectangular boundary", "Draw alignment"]) {
    await rail.getByRole("button", { name: tool, exact: true }).click();
    for (const point of ["12, 77", "12.001, 77.001"]) {
      await options.getByRole("textbox", { name: "Exact latitude and longitude" }).fill(point);
      await options.getByRole("button", { name: "Add", exact: true }).click();
    }
    await options.getByRole("button", { name: "Finish drawing" }).click();
    await expect(page.getByRole("region", { name: tool === "Draw alignment" ? "Alignment draft review" : "Boundary draft review" })).toBeVisible();
  }
  const saveSite = page.getByRole("button", { name: "Save site", exact: true });
  await saveSite.click();
  await expect(page.getByRole("alert").filter({ hasText: "Your draft is retained" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Alignment draft review" })).toBeVisible();
  await saveSite.click();
  await expect(page.getByRole("region", { name: "Alignment draft review" })).toBeHidden();
  expect(writes).toHaveLength(2);
  expect(writes[0]).toMatchObject({ boundary_geojson: { type: "Polygon" }, alignment_geojson: { type: "LineString" } });
  expect(writes[1]).toEqual(writes[0]);
});

for (const width of [1280, 1547]) {
  test(`workspace rail and drawing panel fit at ${width}px`, async ({ page }) => {
    const { rail } = await openFixture(page, width);
    await page.getByRole("tab", { name: "Layers", exact: true }).click();
    await rail.getByRole("button", { name: "Draw alignment", exact: true }).click();
    const panel = page.getByLabel("Drawing tool options");
    await expect(panel).toBeVisible();
    const railBox = await rail.boundingBox();
    const panelBox = await panel.boundingBox();
    expect(panelBox!.x).toBeGreaterThanOrEqual(railBox!.x + railBox!.width);
    expect(panelBox!.x + panelBox!.width).toBeLessThan(width);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await panel.getByRole("textbox", { name: "Exact latitude and longitude" }).focus();
    await expect(panel.getByRole("textbox")).toBeFocused();
  });
}
