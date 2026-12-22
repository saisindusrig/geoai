import { expect, test, type Page } from "@playwright/test";

const API_URL =
  process.env.PLAYWRIGHT_API_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://127.0.0.1:8001";

async function ensureProject5OrRouteFallback(page: Page) {
  const probe = await page.request.get(`${API_URL}/api/projects/5`).catch(() => null);
  const hasLiveProject5 = Boolean(probe && probe.ok());

  if (hasLiveProject5) {
    await page.route("**/api/geocode/map-runtime-config", (route) =>
      route.fulfill({ json: { cesium_ion_token: null, google_maps_api_key: null } }),
    );
    return;
  }

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;

    if (path.endsWith("/api/geocode/map-runtime-config")) {
      return route.fulfill({ json: { cesium_ion_token: null, google_maps_api_key: null } });
    }
    if (path.endsWith("/api/auth/config")) {
      return route.fulfill({
        json: {
          mode: "local_development",
          firebase: { enabled: false, ready: false, code: "DISABLED", message: "disabled" },
          firebase_project_id: null,
          local_auth_emulator: false,
          password_login_allowed: true,
          registration_allowed: false,
        },
      });
    }
    if (path.endsWith("/api/projects/5")) {
      return route.fulfill({
        json: {
          id: 5,
          name: "Layout Verification Tower",
          project_type: "building",
          units: "metric",
          location_name: "Bengaluru",
          center_lat: 12.9716,
          center_lng: 77.5946,
          boundary_geojson: null,
          alignment_geojson: null,
        },
      });
    }
    if (path.endsWith("/api/projects/5/scenarios")) {
      return route.fulfill({
        json: {
          scenarios: [
            {
              scenario_id: 5,
              project_id: 5,
              name: "Main",
              status: "ready",
            },
          ],
        },
      });
    }
    if (path.endsWith("/api/projects/5/scenarios/5")) {
      return route.fulfill({
        json: {
          id: 5,
          scenario_id: 5,
          project_id: 5,
          name: "Main",
          status: "ready",
          input_parameters_json: {},
          design_output_json: {},
          assumptions_json: [],
          generated_files: [],
        },
      });
    }
    if (path.endsWith("/api/projects/5/exports/files") || path.endsWith("/api/projects/5/estimates")) {
      return route.fulfill({ json: [] });
    }
    if (path.endsWith("/api/projects/5/site-analysis")) {
      return route.fulfill({ status: 404, json: { detail: "No site analysis" } });
    }
    if (path.endsWith("/model-revisions/latest")) {
      return route.fulfill({ status: 404, json: { detail: "No revisions" } });
    }
    if (path.endsWith("/model-revisions")) {
      return route.fulfill({ json: { revisions: [] } });
    }
    if (path.includes("/api/projects/5/studios/manifest")) {
      return route.fulfill({
        json: {
          project_id: 5,
          default_studio: "architecture",
          studios: [],
          dag_nodes: [],
          dag_edges: [],
          dirty_dag_nodes: [],
          latest_revision_id: 1,
        },
      });
    }
    if (path.endsWith("/api/v2/projects/5/studios/overview")) {
      const card = (studio_id: string) => ({
        studio_id,
        status: "draft",
        working_revision_number: 1,
        working_etag: `"wip-${studio_id}-1"`,
        has_upstream_updates: false,
        open_clashes_count: 0,
        revalidation_status: "idle",
        readiness_state: "PRELIMINARY",
        pending_proposals_count: 0,
        active_collaborators: [],
      });
      return route.fulfill({
        json: {
          project_id: 5,
          federated_head_revision_id: null,
          federated_head_etag: '"rev-0-empty"',
          export_eligible: false,
          export_blockers: [],
          studios: {
            architecture: card("architecture"),
            structural: card("structural"),
            mepf: card("mepf"),
            civil: card("civil"),
          },
        },
      });
    }
    if (path.endsWith("/working-model")) {
      return route.fulfill({
        json: {
          project_id: 5,
          studio_id: "architecture",
          status: "draft",
          working_revision_number: 1,
          working_etag: '"wip-architecture-1"',
          working_doc_sha256: "abc123",
          base_federated_revision_id: null,
          federated_head_revision_id: null,
          has_upstream_updates: false,
          upstream_update_summaries: [],
          authoritative_doc: { components: [], studio_parameters: {} },
          federated_underlay_components: [],
          shared_interface_context: {},
          open_clashes_for_studio: [],
          revalidation_status: "idle",
          pending_ai_proposals: [],
          readiness_state: "PRELIMINARY",
          export_eligible: false,
          export_blockers: [],
          permissions: {
            role: "owner",
            can_view: true,
            can_edit: true,
            can_publish: true,
            can_approve: true,
            can_reject: true,
            can_rollback: true,
            allowed_studios: ["architecture", "structural", "mepf", "civil"],
          },
        },
      });
    }
    if (path.endsWith("/history") || path.endsWith("/presence") || path.endsWith("/presence/heartbeat")) {
      return route.fulfill({ json: [] });
    }
    if (path.endsWith("/api/v2/projects/5/events")) {
      return route.fulfill({ contentType: "text/event-stream", body: "event: ping\ndata: {}\n\n" });
    }
    if (path.endsWith("/api/assistant/status")) {
      return route.fulfill({
        json: { enabled: true, state: "AVAILABLE", message: "Assistant ready", models: ["gemini-2.5-flash"] },
      });
    }
    if (path.endsWith("/api/assistant/history") || path.endsWith("/api/assistant/workspace/history")) {
      return route.fulfill({ json: { tasks: [], outcomes: [] } });
    }
    if (path.includes("/cad2d/document")) {
      return route.fulfill({
        json: {
          project_id: 5,
          studio_id: "architecture",
          etag: '"cad2d-1"',
          journal_seq: 1,
          document: {
            schema_version: "1.0",
            studio_id: "architecture",
            units: "m",
            active_sheet_id: "sheet-1",
            layers: [{ id: "A-WALL", name: "Walls", color: "#0F766E", visible: true, locked: false }],
            sheets: [
              {
                id: "sheet-1",
                name: "A-101 Floor Plan",
                title: "A-101 Floor Plan",
                scale_denom: 100,
                paper: "ISO_A1",
                bounds: [0, 0, 20, 15],
                entities: [],
              },
            ],
            entities: [],
          },
        },
      });
    }
    if (path.includes("/cad2d/underlay/federated")) {
      return route.fulfill({ json: { entities: [] } });
    }
    if (path.includes("/cad2d/locks")) {
      return route.fulfill({ json: { locks: [] } });
    }
    if (path.includes("/bim-coordination/summary")) {
      return route.fulfill({ json: { issues: [] } });
    }
    return route.fulfill({ json: {} });
  });
}

for (const viewport of [
  { width: 1280, height: 768 },
  { width: 1440, height: 893 },
  { width: 1920, height: 917 },
]) {
  test(`5-zone StudioShell chrome fits a ${viewport.width} × ${viewport.height} desktop`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await ensureProject5OrRouteFallback(page);

    await page.goto("/projects/5/workspace");
    const shell = page.getByTestId("studio-shell");
    await expect(shell).toBeVisible({ timeout: 60_000 });

    const topBar = page.getByTestId("studio-top-bar");
    const toolRail = page.getByTestId("studio-tool-rail");
    const stageViewport = page.getByTestId("unified-studio-viewport");
    const stagePanel = page.getByTestId("studio-stage-panel");
    const bottomDrawer = page.getByTestId("studio-bottom-drawer");

    await expect(topBar).toBeVisible();
    await expect(toolRail).toBeVisible();
    await expect(stageViewport).toBeVisible();
    await expect(stagePanel).toBeVisible();
    await expect(bottomDrawer).toBeVisible();

    const layout = await page.evaluate(() => {
      const box = (testId: string) =>
        document.querySelector(`[data-testid="${testId}"]`)!.getBoundingClientRect();
      const top = box("studio-top-bar");
      const rail = box("studio-tool-rail");
      const canvas = box("unified-studio-viewport");
      const panel = box("studio-stage-panel");
      const bottom = box("studio-bottom-drawer");
      return {
        noHorizontalOverflow: document.documentElement.scrollWidth <= window.innerWidth + 1,
        topFits: top.left >= 0 && top.right <= window.innerWidth + 1 && top.top >= 0,
        railBelowTop: rail.top >= top.bottom - 1 && rail.left >= 0,
        railLeftOfCanvas: rail.right <= canvas.left + 1,
        canvasLeftOfPanel: canvas.right <= panel.left + 1,
        panelFitsRight: panel.right <= window.innerWidth + 1,
        bottomBelowCanvas: bottom.top >= canvas.bottom - 1 && bottom.bottom <= window.innerHeight + 1,
      };
    });
    expect(layout).toEqual({
      noHorizontalOverflow: true,
      topFits: true,
      railBelowTop: true,
      railLeftOfCanvas: true,
      canvasLeftOfPanel: true,
      panelFitsRight: true,
      bottomBelowCanvas: true,
    });

    // Bottom drawer expands cleanly for Schedules / Revision History / Live Activity and collapses back
    const collapsedHeight = (await bottomDrawer.boundingBox())!.height;
    await bottomDrawer.getByRole("tab", { name: /Revision History/ }).click();
    await expect(page.getByRole("button", { name: "Collapse bottom drawer" })).toBeVisible();
    const expandedHeight = (await bottomDrawer.boundingBox())!.height;
    expect(expandedHeight).toBeGreaterThan(collapsedHeight + 100);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    await page.getByRole("button", { name: "Collapse bottom drawer" }).click();
    await expect(page.getByRole("button", { name: "Expand bottom drawer" })).toBeVisible();

    // AI Assistant toggle opens StruvoCivil Assistant without overlapping StudioTopBar, and closes cleanly
    await page.getByTestId("studio-ai-toggle").click();
    const assistant = page.getByRole("complementary", { name: "StruvoCivil Assistant", exact: true });
    await expect(assistant).toBeVisible();
    const [topBox, assistantBox] = await Promise.all([
      topBar.boundingBox(),
      assistant.boundingBox(),
    ]);
    expect(assistantBox!.y).toBeGreaterThanOrEqual(topBox!.y + topBox!.height - 1);
    expect(assistantBox!.x + assistantBox!.width).toBeLessThanOrEqual(viewport.width + 1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    await page.getByRole("button", { name: "Close site assistant" }).click();
    await expect(assistant).toBeHidden();

    // At 1440x893, verify all 5 workflow steps, 4 viewport modes, and Advanced Engineering drawer
    if (viewport.width === 1440) {
      for (const step of ["plan", "design", "analyze", "review", "deliver"] as const) {
        await page.getByTestId(`workflow-step-${step}`).click();
        await expect(page.getByTestId(`${step}-stage-panel`)).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
      }

      await page.getByTestId("workflow-step-design").click();
      for (const mode of ["canvas_2d", "split_2d_3d", "cad3d", "cesium"] as const) {
        await page.getByTestId(`viewport-mode-${mode}`).click();
        await expect(stageViewport).toHaveAttribute("data-viewport-mode", mode);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
      }

      await page.getByTestId("studio-advanced-drawer-trigger").click();
      const advDrawer = page.getByTestId("studio-advanced-drawer");
      await expect(advDrawer).toBeVisible();
      await page.getByRole("button", { name: "Close Advanced Engineering drawer" }).click();
      await expect(advDrawer).toBeHidden();
    }
  });
}
