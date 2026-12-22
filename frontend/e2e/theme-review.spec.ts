import { expect, test } from "@playwright/test";

// Visual & behavioral coverage for StruvoCivil's device-following graphite & teal theme.
// Marketing routes (/ and /about) must remain unchanged in light mode regardless of device setting.
const MARKETING_ROUTES: Record<string, string> = {
  home: "/",
  about: "/about",
};

const APP_ROUTES: Record<string, string> = {
  login: "/login",
  registration: "/login?mode=register",
  help: "/help",
  privacy: "/privacy",
  dashboard: "/dashboard",
  new_project: "/projects/new",
  settings: "/settings",
  diagnostics: "/diagnostics",
  workspace: "/projects/999999/workspace?local=1",
  analysis: "/projects/808/analysis",
};

for (const colorScheme of ["light", "dark"] as const) {
  test(`marketing routes stay light when device is ${colorScheme}`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });

    for (const [name, route] of Object.entries(MARKETING_ROUTES)) {
      await page.goto(route);
      await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
      await expect(page.locator("body")).toHaveCSS("background-color", "rgb(255, 255, 255)");
      await expect(page.getByRole("heading").first()).toBeVisible();
      await page.screenshot({
        animations: "disabled",
        path: `../docs/struvocivil-dark-theme/live/${name}-${colorScheme}-1440.png`,
      });
    }
  });

  test(`app routes follow ${colorScheme} device appearance at 1440px`, async ({ page }) => {
    const shaderErrors: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error" && /WebGLProgram|Shader Error|VALIDATE_STATUS/.test(message.text())) {
        shaderErrors.push(message.text());
      }
    });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });

    // Seed a legacy saved preference opposite to the active device setting; device must win.
    await page.addInitScript((opposite) => {
      window.localStorage.setItem("planning-portal-theme", opposite);
    }, colorScheme === "dark" ? "light" : "dark");

    for (const [name, route] of Object.entries(APP_ROUTES)) {
      await page.goto(route);
      if (colorScheme === "dark") {
        await expect(page.locator("html")).toHaveClass(/\bdark\b/);
      } else {
        await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
      }
      await expect(page.getByText("Checking authentication configuration…")).toHaveCount(0);
      await expect(page.getByRole("heading").first()).toBeVisible();
      await page.waitForTimeout(800);
      await page.screenshot({
        animations: "disabled",
        path: `../docs/struvocivil-dark-theme/live/${name}-${colorScheme}-1440.png`,
      });
    }
    expect(shaderErrors).toEqual([]);
  });
}

test("live OS theme switch updates open app controls without reload and leaves home unchanged", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });

  // Home stays light in dark mode
  await page.goto("/");
  await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);

  // Login follows dark device
  await page.goto("/login");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  const email = page.getByLabel("Email", { exact: true });
  await expect(email).toBeVisible();
  await email.focus();
  await expect(email).toHaveCSS("color", "rgb(241, 242, 244)");
  await expect(email).not.toHaveCSS("box-shadow", "none");

  const submit = page.locator('button[type="submit"]');
  await expect(submit).toHaveCSS("background-color", "rgb(15, 118, 110)");
  await expect(submit).toHaveCSS("color", "rgb(255, 255, 255)");

  // Switch device to light without reload
  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
  await expect(email).toHaveCSS("color", "rgb(15, 23, 42)");

  // Switch back to dark without reload
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);

  // Returning home restores light marketing design
  await page.goto("/");
  await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
});

test("narrow viewport Desktop Required gate follows dark mode", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.goto("/projects/999999/workspace?local=1");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expect(page.getByRole("heading", { name: "Desktop Required" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Back to Dashboard" })).toBeVisible();
  await page.screenshot({
    animations: "disabled",
    path: "../docs/struvocivil-dark-theme/live/desktop-required-dark-390.png",
  });
});
