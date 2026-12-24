import { expect, test, type Page } from "@playwright/test";

const projectId = 5;
const model = "gemini-2.5-pro";
const workspace = `/projects/${projectId}/workspace`;
const context = { project_id: projectId, revision_id: 17, selected_ids: [], dirty: false };
const reply = [
  "## Saved site evidence",
  "",
  "Check **site coverage** against the selected revision and confirm the following inputs.",
  "",
  "| Reference | Evidence source | Review outcome | Revision |",
  "| --- | --- | --- | --- |",
  "| The current footprint and model geometry | Saved site and surveying context | Pending engineering review | Retained prior revision |",
  "",
  "```text",
  "VeryLongUnbrokenComponentIdentifier".repeat(10),
  "```",
].join("\n");

const history = [
  ...Array.from({ length: 5 }, (_, index) => ({
    id: `previous-${index}`,
    status: "SUCCEEDED",
    request: { ...context, message: `Earlier question ${index + 1}`, model },
    reply: "The saved site inputs are available in the project workspace.",
    events: [],
  })),
  { id: "saved-review", status: "SUCCEEDED", request: { ...context, message: "Review the saved design", model }, reply, events: [] },
];

type TurnMode = "success" | "pending" | "quota";

async function mockAssistant(page: Page) {
  let mode: TurnMode = "success";
  let tasks: Array<Record<string, unknown>> = [...history];
  let releasePending = () => {};
  const turns: Record<string, unknown>[] = [];
  const inspectionRequests: Record<string, unknown>[] = [];
  const approvalRequests: Record<string, unknown>[] = [];
  await page.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (!["localhost", "127.0.0.1"].includes(url.hostname)) return route.abort();
    if (url.pathname.endsWith("/api/geocode/map-runtime-config")) {
      return route.fulfill({ json: { cesium_ion_token: null, google_maps_api_key: null } });
    }
    if (url.pathname.endsWith("/api/auth/config")) {
      return route.fulfill({ json: { mode: "local_development", firebase_project_id: null, local_auth_emulator: false, password_login_allowed: true, registration_allowed: true, firebase: { enabled: false, ready: false, code: "DISABLED", message: "" } } });
    }
    if (url.pathname.endsWith("/api/auth/me")) {
      return route.fulfill({ json: { id: 1, name: "E2E User", email: "e2e@example.com", role: "admin" } });
    }
    if (url.pathname === `/api/projects/${projectId}`) {
      return route.fulfill({ json: { id: projectId, name: "Assistant Refresh Project", project_type: "building", units: "metric", location_name: "Bengaluru", center_lat: 12.9716, center_lng: 77.5946 } });
    }
    if (url.pathname === `/api/projects/${projectId}/scenarios`) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === `/api/projects/${projectId}/exports/files`) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === `/api/projects/${projectId}/estimates` || url.pathname === `/api/projects/${projectId}/site-analysis`) {
      return route.fulfill({ status: 404, json: { detail: "Not found" } });
    }
    if (url.pathname === `/api/projects/${projectId}/standards/status`) {
      return route.fulfill({ json: { project_id: projectId, updates_available: false, findings: [] } });
    }
    if (url.pathname === `/api/projects/${projectId}/studios/manifest`) {
      return route.fulfill({ json: { project_id: projectId, default_studio: "architecture", studios: [], dag_nodes: [], dag_edges: [], dirty_dag_nodes: [], latest_revision_id: 17 } });
    }
    if (url.pathname === `/api/v2/projects/${projectId}/studios/overview`) {
      return route.fulfill({ json: { project_id: projectId, federated_head_revision_id: 17, federated_head_etag: '"fed-17"', export_eligible: true, export_blockers: [], studios: {} } });
    }
    if (url.pathname.includes(`/api/v2/projects/${projectId}/studios/`) && url.pathname.endsWith("/working-model")) {
      return route.fulfill({ json: { project_id: projectId, studio_id: "architecture", status: "draft", working_revision_number: 1, working_etag: '"wip-1"', working_doc_sha256: "sha", base_federated_revision_id: 17, federated_head_revision_id: 17, has_upstream_updates: false, upstream_update_summaries: [], authoritative_doc: { components: [], studio_parameters: {} }, federated_underlay_components: [], shared_interface_context: {}, open_clashes_for_studio: [], revalidation_status: "idle", pending_ai_proposals: [], readiness_state: "DETAILED", export_eligible: true, export_blockers: [], permissions: { role: "owner", can_view: true, can_edit: true, can_publish: true, can_approve: true, can_reject: true, can_rollback: true, allowed_studios: ["architecture", "structural", "mepf", "civil"] } } });
    }
    if (url.pathname.includes(`/api/v2/projects/${projectId}/studios/`) && url.pathname.endsWith("/history")) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname.includes(`/api/v2/projects/${projectId}/studios/presence`)) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname === `/api/v2/projects/${projectId}/events`) {
      return route.fulfill({ contentType: "text/event-stream", body: "event: ping\ndata: {}\n\n" });
    }
    if (url.pathname.includes("/model-revisions/latest")) {
      return route.fulfill({ json: { id: 17, project_id: projectId, design_scenario_id: 1, revision_number: 1, document_json: { schema_version: 1, project_id: projectId, scenario_id: 1, project_type: "building", units: "metric", origin: { lng: 77.5946, lat: 12.9716, elevation_m: 0, heading_deg: 0 }, generator_parameters: {}, components: [], metadata: {} } } });
    }
    if (url.pathname.endsWith("/api/assistant/status")) {
      return route.fulfill({ json: { enabled: true, state: "AVAILABLE", message: "Ready", models: [model], requestAllowance: 3 } });
    }
    if (url.pathname.endsWith("/api/assistant/history")) return route.fulfill({ json: { tasks } });
    if (url.pathname.endsWith("/api/assistant/threads")) return route.fulfill({ json: { threads: [] } });
    if (url.pathname.endsWith("/api/assistant/drafts")) return route.fulfill({ json: { drafts: [] } });
    if (url.pathname.endsWith("/api/assistant/workspace/history")) return route.fulfill({ json: { outcomes: [] } });
    if (url.pathname.endsWith("/api/assistant/inspect-cad")) {
      inspectionRequests.push(request.postDataJSON());
      return route.fulfill({ json: { revisionId: 17, inspected: 0, total: 0, notice: "Fixture inspection", items: [], contacts: [], nextOffset: null, isolatedInSelection: [] } });
    }
    if (url.pathname.endsWith("/api/assistant/approve-proposal")) {
      approvalRequests.push(request.postDataJSON());
      return route.fulfill({ json: { status: "queued" } });
    }
    if (url.pathname.endsWith("/api/assistant/turn")) {
      const body = request.postDataJSON();
      turns.push(body);
      if (mode === "pending") {
        await new Promise<void>(resolve => { releasePending = resolve; });
        return route.abort().catch(() => {});
      }
      if (mode === "quota") {
        return route.fulfill({ status: 429, json: { detail: { code: "DAILY_REQUEST_LIMIT", availability: "RATE_LIMITED", message: "Assistant daily request limit reached." } } });
      }
      const text = "The **proposal is ready to review**. Confirm the dimensions before applying it.";
      const events = [
        { type: "delta", text: "The **proposal" },
        { type: "delta", text: text.slice("The **proposal".length) },
        { type: "tool_result", name: "generate_3d_model", ok: true, result: {
          kind: "review_proposal", name: "generate_3d_model", projectId, requestRevisionId: body.revision_id,
          proposalId: "fixture-proposal", taskId: body.request_id, selectedIds: body.selected_ids, arguments: { floors: 2 },
        } },
      ];
      const task = { id: body.request_id, status: "SUCCEEDED", model, request: body, reply: text, events };
      tasks = [...tasks, task];
      return route.fulfill({ contentType: "text/event-stream", body: [...events, { type: "task", task }].map(event => `data: ${JSON.stringify(event)}\n\n`).join("") });
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(request.method())) return route.abort();
    return route.continue();
  });
  return { turns, approvalRequests, inspectionRequests, selectMode: (next: TurnMode) => { mode = next; }, release: () => releasePending() };
}

async function getAssistantToggle(page: Page) {
  return page.locator('[data-testid="studio-ai-toggle"], button[aria-label="StruvoCivil Assistant"]').first();
}

async function openAssistant(page: Page) {
  await page.goto(workspace, { waitUntil: "domcontentloaded" });
  const assistant = page.getByRole("complementary", { name: "StruvoCivil Assistant", exact: true });
  if (!(await assistant.isVisible().catch(() => false))) {
    const ask = await getAssistantToggle(page);
    await expect(ask).toBeVisible({ timeout: 60000 });
    const expanded = (await ask.getAttribute("aria-expanded")) ?? (await ask.getAttribute("aria-pressed"));
    if (expanded !== "true") await ask.click();
  }
  await expect(assistant).toBeVisible({ timeout: 30000 });
  await expect(assistant.getByText("Saved site evidence", { exact: true })).toHaveCount(1);
  return assistant;
}

for (const width of [1280, 1440, 1920]) {
  for (const theme of ["light", "dark"] as const) {
    test(`assistant transcript and dock fit at ${width}px in ${theme}`, async ({ page }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      const fixture = await mockAssistant(page);
      const assistant = await openAssistant(page);
      if (theme === "dark") {
        await expect(page.locator("html")).toHaveClass(/\bdark\b/);
      } else {
        await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
      }
      const composer = assistant.getByRole("textbox", { name: "Message StruvoCivil Assistant" });
      const transcript = assistant.getByRole("region", { name: "Assistant task history" });
      const panelColor = await assistant.evaluate(node => getComputedStyle(node).getPropertyValue("--card").trim());
      if (theme === "dark") {
        expect(panelColor.toLowerCase()).toBe("#25272b");
        const primaryFill = await assistant.evaluate(node => getComputedStyle(node).getPropertyValue("--primary").trim());
        expect(primaryFill.toLowerCase()).toBe("#0f766e");
      } else {
        expect(["#ffffff", "#fff"]).toContain(panelColor.toLowerCase());
      }
      const map = page.locator('[data-testid="unified-studio-viewport"], .workspace-map-viewport').first();
      await expect(map).toBeVisible();
      const compactBtn = assistant.getByRole("button", { name: "Compact assistant" });
      if (await compactBtn.isVisible().catch(() => false)) {
        await compactBtn.click();
      }
      const [compactBounds, compactMap] = await Promise.all([assistant.boundingBox(), map.boundingBox()]);
      await expect(composer).toBeInViewport();
      expect(compactBounds!.x).toBeGreaterThanOrEqual(compactMap!.x + compactMap!.width - 2);
      await assistant.getByRole("button", { name: "Expand assistant" }).click();
      const [expandedBounds, expandedMap] = await Promise.all([assistant.boundingBox(), map.boundingBox()]);
      expect(expandedBounds!.width).toBeGreaterThan(compactBounds!.width + 40);
      expect(expandedBounds!.x).toBeGreaterThanOrEqual(expandedMap!.x + expandedMap!.width - 2);
      await expect(composer).toBeInViewport();
      expect(await transcript.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1);
      for (const selector of [".assistant-table-wrap", ".assistant-markdown pre"]) {
        const codeOrTable = transcript.locator(selector);
        await expect(codeOrTable).toHaveCount(1);
        expect(await codeOrTable.evaluate(node => node.scrollWidth > node.clientWidth && getComputedStyle(node).overflowX === "auto")).toBe(true);
      }
      await expect.poll(() => transcript.evaluate(node => node.scrollHeight - node.scrollTop - node.clientHeight)).toBeLessThanOrEqual(2);
      await transcript.evaluate(node => { node.scrollTop = 0; });
      const jump = assistant.getByRole("button", { name: "Jump to latest" });
      await expect(jump).toBeVisible();
      await expect(composer).toBeInViewport();
      await jump.click();
      await expect(jump).toBeHidden();
      await expect(transcript).toBeFocused();
      await expect.poll(() => transcript.evaluate(node => node.scrollHeight - node.scrollTop - node.clientHeight)).toBeLessThanOrEqual(2);
      await page.screenshot({ path: testInfo.outputPath("assistant.png") });
      expect(fixture.turns).toEqual([]);
    });
  }
}

test("assistant keeps draft and approval controls available through a mocked conversation", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const fixture = await mockAssistant(page);
  const assistant = await openAssistant(page);
  await page.evaluate(context => window.dispatchEvent(new CustomEvent("geoai:assistant-context", { detail: context })), context);
  const input = assistant.getByRole("textbox", {name: "Message StruvoCivil Assistant"});
  const tools = assistant.getByRole("button", {name: "Assistant tools"});
  const inspect = assistant.getByLabel("Inspect CAD & BIM", {exact: true});
  await expect(assistant.locator("header").getByLabel("Inspect CAD & BIM", {exact:true})).toBeVisible();
  await inspect.click();
  await expect(assistant.getByLabel("Measurement unit")).toBeVisible();
  expect(fixture.inspectionRequests).toHaveLength(0);
  await assistant.getByRole("button", {name: "Inspect first 16 parts"}).click();
  await expect(assistant.getByText("Fixture inspection")).toBeVisible();
  expect(fixture.inspectionRequests[0]).toMatchObject({ project_id: projectId, revision_id: 17 });
  await assistant.getByLabel("Measurement unit").press("Escape");
  await expect(assistant.getByLabel("Measurement unit")).toBeHidden();

  await tools.click();
  await expect(assistant.getByRole("button", {name: "Share viewport"})).toBeVisible();
  await assistant.getByRole("button", {name: "Share viewport"}).click();
  await expect(tools).toBeFocused();
  await tools.click();
  await expect(assistant.getByRole("button", {name: "Share viewport"})).toHaveAttribute("aria-pressed", "false");
  const chooser = page.waitForEvent("filechooser");
  await assistant.getByRole("button", {name: "Attach CAD / photo"}).click();
  await (await chooser).setFiles({ name: "survey.txt", mimeType: "text/plain", buffer: Buffer.from("Parcel width 32 m") });
  await expect(assistant.getByText("survey.txt")).toBeVisible();
  await input.fill("Use the survey");
  const initialHeight = (await input.boundingBox())!.height;
  await input.press("End");
  await input.press("Shift+Enter");
  await input.pressSequentially("Prepare a concept");
  await expect(input).toHaveValue("Use the survey\nPrepare a concept");
  expect((await input.boundingBox())!.height).toBeGreaterThan(initialHeight);
  expect(fixture.turns).toHaveLength(0);
  await input.press("Enter");
  await expect(assistant.getByText("proposal is ready to review", {exact:true})).toBeVisible();
  await expect(input).toBeFocused();
  expect(fixture.turns[0]).toMatchObject({ attached_file: { name: "survey.txt", content: "Parcel width 32 m" }, project_id: projectId });
  expect(fixture.turns[0]).not.toHaveProperty("viewport_image");
  expect(fixture.approvalRequests).toHaveLength(0);
  await assistant.getByText("Review 3D model proposal", {exact: true}).click();
  await expect(assistant.getByRole("button", {name:"Approve and apply change"})).toBeVisible();
  expect(fixture.approvalRequests).toHaveLength(0);
  await assistant.getByRole("button", {name:"Approve and apply change"}).click();
  await expect(assistant.getByText(/Structure Applied & Saved|Request accepted/)).toBeVisible();
  expect(fixture.approvalRequests).toHaveLength(1);
  await page.reload({ waitUntil: "domcontentloaded" });
  const ask = await getAssistantToggle(page);
  await expect(ask).toBeVisible({ timeout: 30000 });
  const askExpanded = (await ask.getAttribute("aria-expanded")) ?? (await ask.getAttribute("aria-pressed"));
  if (askExpanded !== "true") await ask.click();
  await expect(assistant.getByText("proposal is ready to review", {exact:true})).toHaveCount(1);

  fixture.selectMode("pending");
  await input.fill("Keep this draft");
  await input.press("Enter");
  await expect.poll(() => fixture.turns.length).toBe(2);
  await assistant.getByRole("button", {name: "Stop response"}).click();
  fixture.release();
  await expect(assistant.getByRole("alert")).toContainText("Response stopped or timed out");
  await expect(input).toHaveValue("Keep this draft");
  expect(fixture.turns).toHaveLength(2);
  fixture.selectMode("quota");
  await input.press("Enter");
  await expect(assistant.getByRole("alert")).toContainText("test-turn limit");
  await expect(assistant.getByRole("button", {name:"Send", exact:true})).toBeDisabled();
  expect(fixture.turns).toHaveLength(3);
  await assistant.getByRole("button", {name:"Close site assistant"}).click();
  await expect(assistant).toHaveCount(0);
  await expect(ask).toBeFocused();
});

test("assistant preserves draft message and updates surface colors across live device theme switches", async ({ page }) => {
  await mockAssistant(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });

  const assistant = await openAssistant(page);
  const input = assistant.getByLabel("Message StruvoCivil Assistant");
  await input.fill("Draft retained across theme switch");

  await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
  const lightBg = await assistant.evaluate((el) => getComputedStyle(el).backgroundColor);

  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expect(input).toHaveValue("Draft retained across theme switch");
  const darkBg = await assistant.evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(darkBg).not.toBe(lightBg);

  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
  await expect(input).toHaveValue("Draft retained across theme switch");
});
