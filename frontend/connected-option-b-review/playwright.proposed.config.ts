// Disabled source proposal. No webServer and no browser fixture/launch options.
import { defineConfig } from "@playwright/test";
throw new Error("TEST_COMPOSITION_PROPOSED_NOT_EXECUTABLE_IMPORT_AND_PROVISIONING_GATES_MISSING");
export default defineConfig({
  testDir: ".", testMatch: "http-lane.proposed.ts", workers: 1,
  fullyParallel: false, retries: 0, forbidOnly: true,
  timeout: 120000, globalTimeout: 180000, reporter: "list",
  use: { baseURL: "http://127.0.0.1:18002", trace: "off", video: "off" },
  // Future exact guest output path must come from independent admission, not cwd.
});
