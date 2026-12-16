import { expect, test, type Page } from "@playwright/test";

async function expectCompactViewportCard(page: Page) {
  const panel = page.locator(".workspace-viewport-panels > .workspace-viewport-panel");
  await expect(panel).toBeFocused();
  const placement = await panel.evaluate(node => {
    const card = node.getBoundingClientRect();
    const trigger = document.querySelector(`[aria-controls="${node.id}"]`)!.getBoundingClientRect();
    const viewport = node.closest(".workspace-map-viewport")!.getBoundingClientRect();
    const pointer = Number.parseFloat(getComputedStyle(node.parentElement!, "::before").left) + card.left + 4;
    return {
      width: card.width,
      height: card.height,
      gap: card.top - trigger.bottom,
      alignment: Math.abs(pointer - trigger.left - trigger.width / 2),
      insideCanvas: card.right <= viewport.right && card.left >= viewport.left && card.bottom <= viewport.bottom,
      horizontalOverflow: node.scrollWidth - node.clientWidth,
    };
  });
  expect(placement.width).toBeLessThanOrEqual(272);
  expect(placement.height).toBeLessThanOrEqual(270);
  expect(placement.gap).toBeGreaterThanOrEqual(7);
  expect(placement.gap).toBeLessThanOrEqual(13);
  expect(placement.alignment).toBeLessThan(2);
  expect(placement.insideCanvas).toBe(true);
  expect(placement.horizontalOverflow).toBeLessThanOrEqual(1);
}

for (const viewport of [{ width: 1280, height: 768 }, { width: 1440, height: 893 }, { width: 1920, height: 917 }]) {
  test(`workspace chrome fits a ${viewport.width} × ${viewport.height} desktop`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.route("**/api/geocode/map-runtime-config", route => route.fulfill({ json: { cesium_ion_token: null, google_maps_api_key: null } }));
    await page.goto("/projects/5/workspace");
    await expect(page.getByRole("button", { name: "Map environment", exact: true })).toBeVisible({ timeout: 60000 });
    await expect(page.locator("#workspace-header-save-slot").getByRole("button", {name:"Generate", exact:true})).toBeVisible();

    const layers = page.getByRole("tab", { name: "Layers", exact: true });
    await layers.click();
    await expect(page.getByLabel("Search scene components")).toBeVisible();
    const scene = page.getByRole("button", { name: "Map environment", exact: true });
    await scene.click();
    await expectCompactViewportCard(page);
    await page.keyboard.press("Escape");
    const dock = page.getByRole("button", { name: "Engineering dock", exact: true });
    const dockBottom = () => page.locator(".workspace-dock").evaluate(node => node.getBoundingClientRect().bottom);
    const inspectorBottom = await page.locator(".workspace-layer-explorer .workspace-panel-heading").evaluate(node => node.getBoundingClientRect().bottom);
    expect(Math.abs(inspectorBottom - await dockBottom())).toBeLessThan(2);
    await dock.click();
    await expect(dock).toHaveAttribute("aria-expanded", "true");
    await expect(page.getByRole("tablist", { name: "Engineering analyses" })).toBeVisible();

    const layout = await page.evaluate(() => {
      const box = (selector: string) => document.querySelector(selector)!.getBoundingClientRect();
      const canvas = box(".workspace-map-viewport");
      const rail = box(".workspace-toolrail");
      const coordinates = box(".workspace-coordinate-readout");
      const header = box(".app-header");
      return {
        headerFits: header.left >= 0 && header.right <= document.documentElement.clientWidth + 1,
        railInCanvas: rail.top >= canvas.top && rail.bottom <= canvas.bottom,
        clearFooter: coordinates.top - rail.bottom >= 7,
        dockDoesNotOverflow: document.querySelector(".workspace-dock")!.scrollWidth <= box(".workspace-dock").width + 1,
      };
    });
    expect(layout).toEqual({ headerFits: true, railInCanvas: true, clearFooter: true, dockDoesNotOverflow: true });

    await dock.click();
    const ask = page.locator(".workspace-right-rail").getByRole("button", { name: "StruvoCivil Assistant", exact: true });
    if (await ask.getAttribute("aria-expanded") !== "true") await ask.click();
    const assistant = page.getByRole("complementary", { name: "StruvoCivil Assistant", exact: true });
    await expect(assistant).toBeVisible();
    const composer = assistant.getByRole("textbox", { name: "Message StruvoCivil Assistant" });
    await expect(composer).toBeInViewport();
    const layerPanel = page.getByRole("tabpanel", { name: "Layers", exact: true });
    if (viewport.width < 1600) await expect(layerPanel).toBeHidden();
    else await expect(layerPanel).toBeVisible();
    const compactWidth = (await assistant.boundingBox())!.width;
    await assistant.getByRole("button", { name: "Expand assistant" }).click();
    expect((await assistant.boundingBox())!.width - compactWidth).toBeGreaterThan(40);
    await expect(composer).toBeInViewport();
    const [assistantBox, mapBox] = await Promise.all([assistant.boundingBox(), page.locator(".workspace-map-viewport").boundingBox()]);
    expect(assistantBox!.x).toBeGreaterThanOrEqual(mapBox!.x + mapBox!.width - 2);
    const assistantBottom = await assistant.locator(".assistant-header").evaluate(node => node.getBoundingClientRect().bottom);
    expect(Math.abs(assistantBottom - await dockBottom())).toBeLessThan(2);
    await scene.click();
    const sunStudy = page.getByRole("region", { name: "Sun study" });
    await expect(sunStudy).toBeFocused();
    await expectCompactViewportCard(page);
    const viewportPanels = page.locator(".workspace-viewport-panels");
    const [sceneBox, canvasBox, railBox] = await Promise.all([
      sunStudy.boundingBox(),
      page.locator(".workspace-map-viewport").boundingBox(),
      page.getByLabel("Workspace tools", { exact: true }).boundingBox(),
    ]);
    expect(sceneBox!.x).toBeGreaterThan(railBox!.x + railBox!.width);
    expect(sceneBox!.x + sceneBox!.width).toBeLessThan(canvasBox!.x + canvasBox!.width);
    expect(sceneBox!.y).toBeGreaterThanOrEqual(canvasBox!.y);
    const simulation = page.getByRole("button", { name: "Simulators", exact: true });
    for (const name of ["Section & X-Ray", "Reality Capture & DEM", "Graphics quality"]) {
      await page.getByRole("button", { name, exact: true }).click();
      await expectCompactViewportCard(page);
    }
    await simulation.click();
    await expectCompactViewportCard(page);
    await expect(viewportPanels.locator(".workspace-viewport-panel")).toHaveCount(1);
    await expect(sunStudy).toBeHidden();
    await expect(simulation).toHaveAttribute("aria-expanded", "true");
    await page.keyboard.press("Escape");
    await expect(simulation).toBeFocused();
    await expect(viewportPanels.locator(".workspace-viewport-panel")).toHaveCount(0);
    await page.getByRole("button", { name: "Close site assistant" }).click();
    await expect(layerPanel).toBeVisible();
    await expect(ask).toBeFocused();
    await layers.press("ArrowDown");
    await expect(page.getByRole("tab", { name: "Inspect", exact: true })).toBeFocused();
    await expect(page.getByRole("tabpanel", { name: "Inspect", exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Component properties" })).toBeVisible();
    if (viewport.width === 1440) {
      await page.getByRole("button", { name: "Browse layers" }).click();
      await expect(layerPanel).toBeVisible();
      for (const [label, heading] of [
        ["History", "Revision history"],
        ["Analysis", "Engineering analysis"],
        ["Review", "Geometry review"],
        ["Proposals", "Design proposals"],
      ]) {
        const tab = page.getByRole("tab", { name: label, exact: true });
        await expect(tab).toHaveText(label);
        await tab.click();
        await expect(tab).toHaveAttribute("aria-selected", "true");
        await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
      }
      await expect(page.getByRole("textbox", { name: "Proposal title" })).toBeHidden();
      await page.getByText("Create a box proposal", { exact: true }).click();
      await expect(page.getByRole("textbox", { name: "Proposal title" })).toBeVisible();
    }
    await page.getByRole("button", { name: "Close inspector" }).click();
    await page.getByRole("button", { name: "Draw alignment", exact: true }).click();
    await expect(page.getByLabel("Drawing tool options")).toBeVisible();
    const [rail, options] = await Promise.all([
      page.getByLabel("Workspace tools", { exact: true }).boundingBox(),
      page.getByLabel("Drawing tool options", { exact: true }).boundingBox(),
    ]);
    expect(options!.y).toBeCloseTo(rail!.y);
    expect(options!.x - (rail!.x + rail!.width)).toBeCloseTo(8);
    await expect(page.locator(".workspace-drawing-instruction")).toBeHidden();
  });
}
