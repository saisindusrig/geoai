import { expect, test } from "@playwright/test";

// Read-only visual coverage for the shared theme and its independently styled surfaces.
for (const width of [390, 1440, 1280]) {
  test(`ivory UI renders at ${width}px`, async ({ page }) => {
    const shaderErrors: string[] = [];
    page.on("console", message => {
      if (message.type() === "error" && /WebGLProgram|Shader Error|VALIDATE_STATUS/.test(message.text())) {
        shaderErrors.push(message.text());
      }
    });
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    for (const [name, route] of Object.entries({
      home: "/", login: "/login", registration: "/login?mode=register", dashboard: "/dashboard", settings: "/settings",
      workspace: "/projects/999999/workspace?local=1", analysis: "/projects/808/analysis",
    })) {
      if (width === 1280 && name !== "home" && name !== "dashboard") continue;
      await page.goto(route);
      await expect(page.locator("body")).toHaveCSS("color",
        "rgb(24, 45, 53)");
      await expect(page.getByText("Checking authentication configuration…")).toHaveCount(0);
      await expect(page.getByRole("heading").first()).toBeVisible();
      // Entry motion and the lazily loaded WebGL scene settle after DOM visibility.
      await page.waitForTimeout(1500);
      if (name === "analysis" && width === 1440) {
        await expect(page.locator(".maplibre-canvas-host")).toHaveAttribute("data-map-ready", "true", { timeout: 45000 });
      }
      await page.screenshot({ animations: "disabled", path: `../docs/ivory-refinement/live/${name}-${width}.png` });
    }
    expect(shaderErrors).toEqual([]);
  });
}

test("ivory form states and focus remain accessible", async ({ page }) => {
  await page.goto("/login");
  const email = page.getByLabel("Email", { exact: true });
  await expect(email).toBeVisible();
  await email.focus();
  await expect(email).toHaveCSS("color", "rgb(24, 45, 53)");
  await expect(email).not.toHaveCSS("box-shadow", "none");
  const submit = page.locator('button[type="submit"]');
  await expect(submit).toHaveCSS("background-color", "rgb(38, 104, 122)");
  await expect(submit).toHaveCSS("color", "rgb(255, 255, 255)");
  await submit.hover();
  await expect(submit).toHaveCSS("background-color", "rgb(30, 86, 102)");
});
