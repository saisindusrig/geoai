import { expect, test, type APIRequestContext } from "@playwright/test";

// Visual & behavioral coverage for StruvoCivil's 100% device-following graphite & teal theme.
// Marketing routes (/ and /about) must remain unchanged in light mode regardless of device setting.
const API_URL =
  process.env.PLAYWRIGHT_API_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://127.0.0.1:8001";

const MARKETING_ROUTES: Record<string, string> = {
  home: "/",
  about: "/about",
};

const CORE_APP_ROUTES: Record<string, string> = {
  login: "/login",
  registration: "/login?mode=register",
  help: "/help",
  privacy: "/privacy",
  dashboard: "/dashboard",
  new_project: "/projects/new",
  settings: "/settings",
  diagnostics: "/diagnostics",
  workspace: "/projects/999999/workspace?local=1",
};

function relativeLuminance(rgb: [number, number, number]): number {
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(a: [number, number, number], b: [number, number, number]): number {
  const l1 = relativeLuminance(a);
  const l2 = relativeLuminance(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

function parseRgb(cssColor: string): [number, number, number] {
  const m = cssColor.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
  if (!m) {
    throw new Error(`Unexpected RGB color string: ${cssColor}`);
  }
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}

let cachedThemeProjectPromise: Promise<{
  liveBackend: boolean;
  token: string | null;
  projectId: number | null;
}> | null = null;

async function ensureThemeTestProject(request: APIRequestContext): Promise<{
  liveBackend: boolean;
  token: string | null;
  projectId: number | null;
}> {
  if (cachedThemeProjectPromise) {
    return cachedThemeProjectPromise;
  }

  cachedThemeProjectPromise = (async () => {
    const health = await request.get(`${API_URL}/health`).catch(() => null);
    const liveBackend = Boolean(health && health.ok());
    if (process.env.PLAYWRIGHT_REQUIRE_LIVE_BACKEND === "1") {
      expect(liveBackend, `Expected live backend at ${API_URL}`).toBe(true);
    }
    if (!liveBackend) {
      return { liveBackend: false, token: null, projectId: null };
    }

    const email = `e2e-theme-review-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`;
    const password = "TestPassword!2026";
    let token: string | null = null;
    const regRes = await request.post(`${API_URL}/api/auth/register`, {
      data: { name: "E2E Theme Review", email, password },
    });
    if (regRes.ok()) {
      token = ((await regRes.json()) as { access_token: string }).access_token;
    } else {
      const loginRes = await request.post(`${API_URL}/api/auth/login`, {
        data: { email, password },
      });
      if (loginRes.ok()) {
        token = ((await loginRes.json()) as { access_token: string }).access_token;
      }
    }
    if (!token) {
      throw new Error("Could not authenticate E2E theme review user against live backend");
    }

    const headers = { Authorization: `Bearer ${token}` };
    const projRes = await request.post(`${API_URL}/api/projects`, {
      headers,
      data: {
        name: `Theme Review Project ${Date.now()}`,
        project_type: "building",
        units: "metric",
        location_name: "Bengaluru",
        center_lat: 12.9716,
        center_lng: 77.5946,
      },
    });
    expect(projRes.status(), await projRes.text()).toBe(201);
    const project = (await projRes.json()) as { id: number };
    await request.post(`${API_URL}/api/projects/${project.id}/scenarios`, {
      headers,
      data: { name: "Baseline Scenario", input_parameters_json: {} },
    });

    return { liveBackend: true, token, projectId: project.id };
  })().catch((err) => {
    cachedThemeProjectPromise = null;
    throw err;
  });

  return cachedThemeProjectPromise;
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`marketing routes stay light when device is ${colorScheme}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });

    for (const [name, route] of Object.entries(MARKETING_ROUTES)) {
      await page.goto(route);
      await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
      await expect(page.locator("body")).toHaveCSS("background-color", "rgb(255, 255, 255)");
      await expect(page.getByRole("heading").first()).toBeVisible();
      await page.screenshot({
        animations: "disabled",
        path: testInfo.outputPath(`${name}-${colorScheme}-1440.png`),
      });
    }
  });

  test(`app & result routes follow ${colorScheme} device appearance at 1440px`, async ({ page, request }, testInfo) => {
    const shaderErrors: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error" && /WebGLProgram|Shader Error|VALIDATE_STATUS/.test(message.text())) {
        shaderErrors.push(message.text());
      }
    });

    const seeded = await ensureThemeTestProject(request);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });

    // Seed a legacy saved preference opposite to the active device setting; device must win.
    await page.addInitScript(
      ({ opposite, token }) => {
        window.localStorage.setItem("planning-portal-theme", opposite);
        if (token) {
          window.localStorage.setItem("geoai_access_token", token);
        }
      },
      { opposite: colorScheme === "dark" ? "light" : "dark", token: seeded.token },
    );

    const routesToCheck: Record<string, string> = { ...CORE_APP_ROUTES };
    if (seeded.liveBackend && seeded.projectId) {
      routesToCheck.estimate = `/projects/${seeded.projectId}/estimate`;
      routesToCheck.cost = `/projects/${seeded.projectId}/cost`;
      routesToCheck.timeline = `/projects/${seeded.projectId}/timeline`;
      routesToCheck.scenarios = `/projects/${seeded.projectId}/scenarios`;
      routesToCheck.report = `/projects/${seeded.projectId}/report`;
    }

    for (const [name, route] of Object.entries(routesToCheck)) {
      await page.goto(route);
      if (colorScheme === "dark") {
        await expect(page.locator("html")).toHaveClass(/\bdark\b/);
      } else {
        await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
      }
      await expect(page.getByText("Checking authentication configuration…")).toHaveCount(0);
      await expect(page.getByRole("heading").first()).toBeVisible({ timeout: 30_000 });
      await page.waitForTimeout(400);
      await page.screenshot({
        animations: "disabled",
        path: testInfo.outputPath(`${name}-${colorScheme}-1440.png`),
      });
    }
    expect(shaderErrors).toEqual([]);
  });
}

test("dark mode tokens and #0F766E / #75D4C5 contrast ratios meet WCAG AA", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });

  await page.goto("/login");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);

  const tokens = await page.evaluate(() => {
    const s = getComputedStyle(document.documentElement);
    return {
      bg: s.getPropertyValue("--background").trim().toLowerCase(),
      card: s.getPropertyValue("--card").trim().toLowerCase(),
      primary: s.getPropertyValue("--primary").trim().toLowerCase(),
      ring: s.getPropertyValue("--ring").trim().toLowerCase(),
      primaryText: s.getPropertyValue("--primary-text").trim().toLowerCase(),
    };
  });
  expect(tokens.bg).toBe("#18191c");
  expect(tokens.card).toBe("#25272b");
  expect(tokens.primary).toBe("#0f766e");
  expect(tokens.ring).toBe("#75d4c5");
  expect(tokens.primaryText).toBe("#75d4c5");

  const submit = page.locator('button[type="submit"]');
  await expect(submit).toBeVisible();
  const submitColors = await submit.evaluate((el) => {
    const cs = getComputedStyle(el);
    return {
      bg: cs.backgroundColor,
      fg: cs.color,
      border: cs.borderColor,
    };
  });
  expect(submitColors.bg).toBe("rgb(15, 118, 110)");
  expect(submitColors.fg).toBe("rgb(255, 255, 255)");
  expect(contrastRatio(parseRgb(submitColors.fg), parseRgb(submitColors.bg))).toBeGreaterThanOrEqual(4.5);

  const cardBgRgb = parseRgb(
    await page.locator(".login-card, main").first().evaluate((el) => getComputedStyle(el).backgroundColor),
  );
  // #75D4C5 light-teal focus/link accent vs charcoal card (#25272B) exceeds 8:1
  expect(contrastRatio([117, 212, 197], cardBgRgb)).toBeGreaterThanOrEqual(4.5);
});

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

test("2D white-sheet preview & beforeprint/afterprint canvas recoloring in dark mode", async ({ page, request }, testInfo) => {
  const seeded = await ensureThemeTestProject(request);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  if (seeded.token) {
    await page.addInitScript((tok: string) => {
      window.localStorage.setItem("geoai_access_token", tok);
    }, seeded.token);
  }
  await page.goto(
    seeded.liveBackend && seeded.projectId
      ? `/projects/${seeded.projectId}/studios/architecture`
      : "/projects/999999/workspace?local=1",
  );

  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  const mode2d = page.getByTestId("viewport-mode-canvas_2d");
  await expect(mode2d).toBeVisible({ timeout: 30_000 });
  await mode2d.click();

  const workbench = page.locator('[data-testid="arch-2d-workbench"], [data-testid="studio-2d-workbench"]').first();
  await expect(workbench).toBeVisible({ timeout: 30_000 });
  await expect(workbench).toHaveAttribute("data-theme", "dark-cad");

  const statusBar = page.getByTestId("arch-2d-status-bar");
  await expect(statusBar).toHaveCSS("background-color", "rgb(37, 39, 43)");

  // Toggle White Sheet preview: sheet turns white-paper print-light while surrounding UI stays dark graphite
  const toggleBtn = page.getByTestId("arch-2d-theme-toggle");
  await toggleBtn.click();
  await expect(workbench).toHaveAttribute("data-sheet-preview", "white");
  await expect(workbench).toHaveAttribute("data-theme", "print-light");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expect(statusBar).toHaveCSS("background-color", "rgb(37, 39, 43)");
  await page.screenshot({
    animations: "disabled",
    path: testInfo.outputPath("arch-2d-white-sheet-preview-dark.png"),
  });

  // Close white-sheet preview -> dark-cad restored
  await toggleBtn.click();
  await expect(workbench).toHaveAttribute("data-theme", "dark-cad");

  // Trigger beforeprint -> canvas recolors to print-light white sheet; afterprint restores dark-cad
  await page.evaluate(() => window.dispatchEvent(new Event("beforeprint")));
  await expect(workbench).toHaveAttribute("data-theme", "print-light");
  await page.evaluate(() => window.dispatchEvent(new Event("afterprint")));
  await expect(workbench).toHaveAttribute("data-theme", "dark-cad");
});

test("narrow viewport Desktop Required gate follows dark mode", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.goto("/projects/999999/workspace?local=1");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expect(page.getByRole("heading", { name: "Desktop Required" })).toBeVisible();
  const backLink = page.getByRole("link", { name: "Back to Dashboard" });
  await expect(backLink).toBeVisible();
  await expect(backLink).toHaveCSS("background-color", "rgb(15, 118, 110)");
  await page.screenshot({
    animations: "disabled",
    path: testInfo.outputPath("desktop-required-dark-390.png"),
  });
});
