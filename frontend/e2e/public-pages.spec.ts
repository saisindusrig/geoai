import { expect, test } from "@playwright/test";

const PUBLIC_ROUTES = [
  "/",
  "/walkthrough",
  "/about",
  "/help-center",
  "/privacy",
  "/terms",
  "/security",
  "/contact",
  "/formats",
  "/changelog",
] as const;

const MARKETING_PUBLIC_ROUTES = new Set([
  "/",
  "/walkthrough",
  "/about",
  "/help-center",
  "/terms",
  "/security",
  "/contact",
  "/formats",
  "/changelog",
]);

const FOOTER_ONLY_ROUTES = new Set(["/terms", "/security", "/contact", "/formats", "/changelog"]);

test.use({
  launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
});

test.describe("public pre-login website regression", () => {

  for (const colorScheme of ["light", "dark"] as const) {
    for (const route of PUBLIC_ROUTES) {
      const expectsDark = colorScheme === "dark" && !MARKETING_PUBLIC_ROUTES.has(route);
      test(`${route} loads on ${expectsDark ? "dark" : "light"} theme when device is ${colorScheme} without login, em dashes, or overflow`, async ({ page }) => {
        const consoleErrors: string[] = [];
        page.on("console", (msg) => {
          if (msg.type() === "error") consoleErrors.push(msg.text());
        });

        await page.setViewportSize({ width: 1440, height: 900 });
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.goto(route, { waitUntil: "domcontentloaded" });

        await expect(page).not.toHaveURL(/\/login/);
        if (expectsDark) {
          await expect(page.locator("html")).toHaveClass(/\bdark\b/);
          await expect(page.locator("html")).not.toHaveClass(/\blight\b/);
          await expect(page.locator("body")).toHaveCSS("background-color", "rgb(24, 25, 28)");
        } else {
          await expect(page.locator("html")).toHaveClass(/\blight\b/);
          await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
        }

        const bodyText = await page.evaluate(() => document.body.innerText);
        expect(bodyText, `${route} should not contain em dashes`).not.toContain("—");
        expect(bodyText, `${route} should not contain AI meta-commentary`).not.toMatch(
          /zero invented dates|placeholder version numbers|calm workspace/i,
        );

        if (FOOTER_ONLY_ROUTES.has(route)) {
          const activeNavLinks = await page.locator('header a[aria-current="page"]').count();
          expect(activeNavLinks, `${route} should not highlight an unrelated header link`).toBe(0);
        }

        const desktopOverflow = await page.evaluate(
          () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
        );
        expect(desktopOverflow, `${route} desktop overflow`).toBe(false);

        // Footer structure check (Brand + Product, Resources, Company + Legal links; no Systems column)
        const footer = page.locator("footer.sc-footer");
        await expect(footer.getByRole("navigation", { name: "Footer navigation" })).toBeVisible();
        await expect(footer.getByRole("navigation", { name: "Resources links" })).toBeVisible();
        await expect(footer.getByRole("navigation", { name: "Company links" })).toBeVisible();
        await expect(footer.getByRole("navigation", { name: "Legal links" })).toBeVisible();
        await expect(footer.getByRole("navigation", { name: "Infrastructure systems" })).toHaveCount(0);

        for (const width of [390, 360]) {
          await page.setViewportSize({ width, height: 844 });
          const mobileOverflow = await page.evaluate(
            () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
          );
          expect(mobileOverflow, `${route} ${width}px overflow`).toBe(false);
        }

        expect(consoleErrors, `${route} console errors`).toEqual([]);
      });
    }
  }

  test("/privacy follows live OS theme switches without reload while / stays light", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
    await page.goto("/privacy", { waitUntil: "domcontentloaded" });
    await expect(page.locator("html")).toHaveClass(/\bdark\b/);
    await expect(page.locator("body")).toHaveCSS("background-color", "rgb(24, 25, 28)");

    await page.emulateMedia({ colorScheme: "light" });
    await expect(page.locator("html")).toHaveClass(/\blight\b/);
    await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);

    await page.emulateMedia({ colorScheme: "dark" });
    await expect(page.locator("html")).toHaveClass(/\bdark\b/);

    await page.goto("/", { waitUntil: "domcontentloaded" });
    await expect(page.locator("html")).toHaveClass(/\blight\b/);
  });

  test("homepage header logo scrolls back to top and mobile Download link stays single-line", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/", { waitUntil: "networkidle" });

    const scrollContainer = page.locator(".geo-home");
    await expect(scrollContainer.locator("footer.sc-footer")).toBeVisible();
    await scrollContainer.evaluate((el) => {
      el.scrollTo({ top: el.scrollHeight, behavior: "instant" });
      el.dispatchEvent(new Event("scroll"));
    });
    await expect.poll(async () => scrollContainer.evaluate((el) => el.scrollTop)).toBeGreaterThan(500);

    await page.locator('header a[aria-label="StruvoCivil home"]').click();
    await expect.poll(async () => scrollContainer.evaluate((el) => el.scrollTop)).toBeLessThan(10);

    await page.setViewportSize({ width: 390, height: 844 });
    const downloadLink = page.locator("footer.sc-footer a.sc-footer-download-link");
    if ((await downloadLink.count()) > 0) {
      const box = await downloadLink.boundingBox();
      expect(box?.height ?? 0).toBeLessThanOrEqual(42);
    }
  });
});
