import { expect, test } from "@playwright/test";

test.use({ launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] } });

test("browser history restores the homepage section after opening sign-in", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");

  await page.getByRole("navigation", { name: "Homepage" }).getByRole("link", { name: "Platform" }).click();
  await expect(page).toHaveURL(/\/#platform$/);
  const platformHeading = page.getByRole("heading", { name: "From terrain context to preliminary BOQ." });
  await expect(platformHeading).toBeInViewport();

  const signInHeading = page.getByRole("heading", { name: "Welcome back" });
  await page.locator(".geo-nav-signin").click();
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard$/);
  await expect(signInHeading).toBeVisible();

  await page.goBack();
  await expect(page).toHaveURL(/\/#platform$/);
  await expect(platformHeading).toBeInViewport();
  await expect.poll(async () => (await platformHeading.boundingBox())?.y ?? Infinity).toBeLessThan(200);

  await page.goForward();
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard$/);
  await expect(signInHeading).toBeVisible();
});

test("white SaaS homepage studio controls and FAQ work cleanly", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Design civil infrastructure");
  await expect(page.getByRole("link", { name: /Launch StruvoCivil/ }).first()).toHaveAttribute("href", /projects|login/);
  await expect(page.locator("canvas")).toHaveCount(1);
  await expect(page.locator("canvas")).toBeVisible();

  await page.getByRole("tab", { name: "Road" }).click();
  await expect(page.locator("#studio-telemetry")).toContainText("340 m");
  await page.getByRole("tab", { name: "Dam" }).click();
  await expect(page.locator("#studio-telemetry")).toContainText("RL 619.5 m");

  await page.getByRole("button", { name: "Plan" }).click();
  await expect(page.getByRole("button", { name: "Plan" })).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("button", { name: /Are StruvoCivil outputs engineering-grade/ }).click();
  await expect(page.locator("#faq-a-1")).toBeVisible();
});

for (const width of [390, 768]) {
  test(`homepage fits ${width}px viewport without horizontal overflow`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/");
    for (const id of ["top", "platform", "faq"]) {
      const section = page.locator(`#${id}`);
      await section.scrollIntoViewIfNeeded();
      const bounds = await section.boundingBox();
      expect(bounds!.x).toBeGreaterThanOrEqual(0);
      expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(width + 1);
      const overflow = await section.evaluate((el) => el.scrollWidth > el.clientWidth + 1);
      expect(overflow, `${id} should not overflow`).toBe(false);
    }
  });
}
