import { expect, test } from "@playwright/test";

for (const viewport of [{ width: 1547, height: 893 }, { width: 1280, height: 768 }]) {
  test(`workspace chrome fits a ${viewport.width} × ${viewport.height} desktop`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.route("**/api/geocode/map-runtime-config", route => route.fulfill({ json: { cesium_ion_token: null, google_maps_api_key: null } }));
    await page.goto("/projects/5/workspace");
    await expect(page.getByRole("button", { name: "Scene / Sun study", exact: true })).toBeVisible({ timeout: 60000 });

    await page.getByRole("tab", { name: "Layers", exact: true }).click();
    await expect(page.getByLabel("Search scene components")).toBeVisible();
    const dock = page.getByRole("button", { name: "Engineering dock", exact: true });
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
