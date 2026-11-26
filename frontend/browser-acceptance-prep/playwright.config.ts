// UNEXECUTED. Deliberately outside default e2e discovery. Never starts a server.
import { defineConfig } from "@playwright/test";
import { loadAdmission, assertGuestOutput, ORIGIN } from "./admission";
const approval = loadAdmission();
export default defineConfig({
  testDir: ".", testMatch: "homepage.acceptance.ts",
  outputDir: assertGuestOutput(approval.root),
  fullyParallel: false, workers: 1, retries: 0, forbidOnly: true,
  timeout: 45000, globalTimeout: 8 * 60 * 1000,
  expect: { timeout: 10000 }, reporter: "list",
  // No webServer, stored profile, authentication state or software/unsafe flags.
  use: { baseURL: ORIGIN, browserName: "chromium", headless: false,
    launchOptions: { executablePath: approval.chromiumExecutable, chromiumSandbox: true, timeout: 30000 },
    acceptDownloads: false, serviceWorkers: "block", permissions: [],
    contextOptions: { reducedMotion: "reduce" }, deviceScaleFactor: 1, isMobile: false, hasTouch: false,
    trace: "off", video: "off", screenshot: "off", actionTimeout: 10000, navigationTimeout: 20000 },
  projects: [1280, 1600].map(width => ({ name: `desktop-${width}x900`, use: { viewport: { width, height: 900 } } })),
});
