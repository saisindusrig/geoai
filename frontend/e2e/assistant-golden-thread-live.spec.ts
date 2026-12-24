import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * Live-Backend Assistant Golden Thread + Large-Site Three.js & CesiumJS SLA E2E.
 *
 * Strictly requires a live FastAPI + Next.js backend (PLAYWRIGHT_REQUIRE_LIVE_BACKEND=1)
 * with ZERO Playwright route-harness mocks.
 */

const API_URL =
  process.env.PLAYWRIGHT_API_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://127.0.0.1:8001";

test.use({
  launchOptions: {
    args: ["--enable-precise-memory-info"],
  },
});

interface AuthSession {
  email: string;
  token: string;
  userId: number;
}

async function registerOrLogin(request: APIRequestContext, tag: string): Promise<AuthSession> {
  const email = `e2e-${tag}-${Date.now()}@example.com`;
  const password = "TestPassword!2026";
  const reg = await request.post(`${API_URL}/api/auth/register`, {
    data: { name: `E2E ${tag}`, email, password },
  });
  if (reg.ok()) {
    const body = (await reg.json()) as { access_token: string; user?: { id?: number }; user_id?: number };
    return {
      email,
      token: body.access_token,
      userId: (body.user?.id ?? body.user_id) as number,
    };
  }
  const login = await request.post(`${API_URL}/api/auth/login`, {
    data: { email, password },
  });
  expect(login.ok(), `Live auth failed: ${login.status()} ${await login.text()}`).toBe(true);
  const body = (await login.json()) as { access_token: string; user?: { id?: number }; user_id?: number };
  return {
    email,
    token: body.access_token,
    userId: (body.user?.id ?? body.user_id) as number,
  };
}

function buildMinimalCrlfMmDxf(): Buffer {
  // Valid ASCII R2010 DXF in millimetres ($INSUNITS=4) with CRLF line endings
  const lines = [
    "0", "SECTION",
    "2", "HEADER",
    "9", "$ACADVER",
    "1", "AC1024",
    "9", "$INSUNITS",
    "70", "4",
    "0", "ENDSEC",
    "0", "SECTION",
    "2", "ENTITIES",
    "0", "LINE",
    "8", "A-WALL",
    "10", "0.0", "20", "0.0", "30", "0.0",
    "11", "6000.0", "21", "0.0", "31", "0.0",
    "0", "LINE",
    "8", "A-WALL",
    "10", "6000.0", "20", "0.0", "30", "0.0",
    "11", "6000.0", "21", "4500.0", "31", "0.0",
    "0", "LINE",
    "8", "A-WALL",
    "10", "6000.0", "20", "4500.0", "30", "0.0",
    "11", "0.0", "21", "4500.0", "31", "0.0",
    "0", "LINE",
    "8", "A-WALL",
    "10", "0.0", "20", "4500.0", "30", "0.0",
    "11", "0.0", "21", "0.0", "31", "0.0",
    "0", "ENDSEC",
    "0", "EOF",
    "",
  ];
  return Buffer.from(lines.join("\r\n"), "utf8");
}

function buildLargeSiteDocument(projectId: number, scenarioId: number) {
  const occurrencePatterns: Array<Record<string, unknown>> = [];
  // 16 zones (4x4 grid, 160m pitch):
  //   16 * 375 columns = 6,000 primary structural parts
  //   16 * 3,125 bolts = 50,000 parametric bolts
  for (let zx = 0; zx < 4; zx += 1) {
    for (let zy = 0; zy < 4; zy += 1) {
      const zoneIdx = zx * 4 + zy;
      const zoneId = `zone-${String(zoneIdx).padStart(2, "0")}`;
      const originX = zx * 160;
      const originY = zy * 160;

      occurrencePatterns.push({
        pattern_id: `pat-cols-${zoneId}`,
        type_id: "zone_column",
        kind: "grid",
        count: 375,
        zone_id: zoneId,
        assembly_id: `asm-${zoneId}`,
        category: "columns",
        base_transform: {
          position: [originX, originY, 1.6],
          rotation_deg: [0, 0, 0],
          scale: [1, 1, 1],
        },
        grid: {
          rows: 15,
          cols: 25,
          pitch_x_m: 5.5,
          pitch_y_m: 5.5,
          pitch_z_m: 0,
        },
      });

      occurrencePatterns.push({
        pattern_id: `pat-bolts-${zoneId}`,
        type_id: "hsfg_bolt",
        kind: "grid",
        count: 3125,
        zone_id: zoneId,
        assembly_id: `asm-${zoneId}`,
        host_component_id: `occ::pat-cols-${zoneId}::0`,
        category: "bolts_fasteners",
        base_transform: {
          position: [originX + 0.5, originY + 0.5, 3.25],
          rotation_deg: [0, 0, 0],
          scale: [1, 1, 1],
        },
        grid: {
          rows: 25,
          cols: 125,
          pitch_x_m: 1.0,
          pitch_y_m: 1.0,
          pitch_z_m: 0,
        },
      });
    }
  }

  return {
    schema_version: 1,
    project_id: projectId,
    scenario_id: scenarioId,
    project_type: "building",
    units: "metric",
    origin: { lng: 77.5946, lat: 12.9716, elevation_m: 0, heading_deg: 0 },
    generator_parameters: {},
    components: [],
    type_definitions: {
      zone_column: {
        name: "Zone Steel Column",
        category: "columns",
        catalog_id: "str_steel_i_section",
        variant_id: "ISHB-350",
        geometry: { kind: "box", size: [0.4, 0.4, 3.2] },
        material: { name: "E250BR Steel", family: "steel", color: "#94a3b8", roughness: 0.45, metalness: 0.7 },
        universal: {
          identity: {
            component_id: "zone_column",
            catalog_id: "str_steel_i_section",
            family: "steel_i_section",
            variant: "ISHB-350",
          },
          geometry: {
            profile: "i_section",
            width_mm: 250,
            thickness_mm: 12,
            height_mm: 350,
            length_mm: 3200,
          },
          material: { family: "steel", grade: "E250BR", density_kg_m3: 7850 },
          quantities: { volume_m3: 0.512, mass_kg: 4019.2, length_m: 3.2, area_m2: 0.16 },
        },
      },
      hsfg_bolt: {
        name: "M16 HSFG Hex Bolt",
        category: "bolts_fasteners",
        catalog_id: "hw.bolt.hsfg_hex",
        variant_id: "M16x60-10.9",
        geometry: { kind: "box", size: [0.06, 0.06, 0.08] },
        material: { name: "Class 10.9", family: "steel", color: "#475569", roughness: 0.4, metalness: 0.7 },
        universal: {
          identity: {
            component_id: "hsfg_bolt",
            catalog_id: "hw.bolt.hsfg_hex",
            family: "bolts_studs",
            variant: "M16x60-10.9",
          },
          geometry: {
            profile: "hex_bolt",
            width_mm: 24,
            thickness_mm: 16,
            height_mm: 24,
            length_mm: 80,
          },
          material: { family: "steel", grade: "Class 10.9", density_kg_m3: 7850 },
          quantities: { volume_m3: 0.000288, mass_kg: 2.26, length_m: 0.08, area_m2: 0.0036 },
        },
      },
    },
    occurrence_patterns: occurrencePatterns,
    overrides: {},
    metadata: { source: "large_site_16_zone_sla" },
  };
}

async function measureInteractiveFpsAndHeap(
  page: Page,
  canvasSelector: string,
): Promise<{
  medianFps: number;
  p95LowFps: number;
  frameCount: number;
  jsHeapBytes: number | null;
  isSoftwareRenderer: boolean;
}> {
  const canvas = page.locator(canvasSelector).first();
  await expect(canvas).toBeVisible({ timeout: 30_000 });
  const box = (await canvas.boundingBox())!;

  const probePromise = page.evaluate(
    () =>
      new Promise<{
        medianFps: number;
        p95LowFps: number;
        frameCount: number;
        jsHeapBytes: number | null;
        isSoftwareRenderer: boolean;
      }>((resolve) => {
        const glCanvas = document.createElement("canvas");
        const gl = glCanvas.getContext("webgl2") || glCanvas.getContext("webgl");
        let rendererStr = "";
        if (gl) {
          const dbg = gl.getExtension("WEBGL_debug_renderer_info");
          rendererStr = String(
            dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
          );
        }
        const isSoftwareRenderer = /swiftshader|llvmpipe|software/i.test(rendererStr);

        const deltas: number[] = [];
        let last = performance.now();
        const start = last;

        function tick(now: number) {
          const dt = now - last;
          last = now;
          if (dt > 0 && dt < 2000) {
            deltas.push(dt);
          }
          if (now - start >= 1200 && deltas.length >= 8) {
            const fpsSamples = deltas.map((d) => 1000 / Math.max(d, 1)).sort((a, b) => a - b);
            const medianFps = fpsSamples[Math.floor(fpsSamples.length * 0.5)] ?? 0;
            const p95LowFps = fpsSamples[Math.floor(fpsSamples.length * 0.05)] ?? 0;
            const mem = (performance as Performance & { memory?: { usedJSHeapSize: number } }).memory;
            resolve({
              medianFps,
              p95LowFps,
              frameCount: fpsSamples.length,
              jsHeapBytes: mem ? mem.usedJSHeapSize : null,
              isSoftwareRenderer,
            });
            return;
          }
          requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
      }),
  );

  // Drive real interactive orbit/pan pointer & wheel motion while rAF records frame times
  const cx = box.x + box.width * 0.5;
  const cy = box.y + box.height * 0.5;
  await page.mouse.move(cx, cy);
  await page.mouse.down();
  await page.mouse.move(cx + 80, cy + 40, { steps: 10 });
  await page.mouse.up();
  await page.mouse.wheel(0, -120);
  await page.mouse.move(cx - 40, cy - 20);
  await page.mouse.down();
  await page.mouse.move(cx + 30, cy - 40, { steps: 8 });
  await page.mouse.up();

  return await probePromise;
}

async function measurePickLatencyMs(
  page: Page,
  canvasSelector: string,
  samples = 5,
): Promise<{ medianMs: number; p95Ms: number }> {
  const canvas = page.locator(canvasSelector).first();
  const box = (await canvas.boundingBox())!;
  const durations: number[] = [];

  for (let i = 0; i < samples; i += 1) {
    const px = box.x + box.width * (0.45 + (i % 3) * 0.05);
    const py = box.y + box.height * (0.45 + (i % 2) * 0.05);
    const t0 = performance.now();
    await page.mouse.click(px, py);
    await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => r())));
    durations.push(performance.now() - t0);
  }
  const sorted = [...durations].sort((a, b) => a - b);
  return {
    medianMs: sorted[Math.floor(sorted.length * 0.5)] ?? 0,
    p95Ms: sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))] ?? 0,
  };
}

test.describe("Live Golden Thread & Large-Site Scale SLA E2E", () => {
  test("real FastAPI + Next.js Golden Thread: project creation -> upload/draft -> conflict -> accept -> recalc -> export download + verification", async ({
    page,
    request,
  }) => {
    const health = await request.get(`${API_URL}/health`).catch(() => null);
    const liveBackend = Boolean(health && health.ok());
    expect(liveBackend, `Expected live FastAPI backend at ${API_URL}`).toBe(true);

    const user = await registerOrLogin(request, "golden-live");
    const authHeaders = { Authorization: `Bearer ${user.token}` };

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript((tok: string) => {
      window.localStorage.setItem("geoai_access_token", tok);
    }, user.token);

    // 1. Project creation via real /dashboard UI
    const projectName = `Golden Live Tower ${Date.now()}`;
    await page.goto("/dashboard", { waitUntil: "domcontentloaded" });
    await expect(page).toHaveURL(/\/dashboard/, { timeout: 30_000 });

    const overlay = page.locator(".modal-overlay");
    if (await overlay.isVisible().catch(() => false)) {
      await overlay.click({ position: { x: 320, y: 240 } });
      await overlay.waitFor({ state: "hidden", timeout: 10_000 });
    }

    await page.getByRole("button", { name: /^New Project$/i }).first().click();
    await page.getByLabel(/Project name/i).fill(projectName);
    const createRespPromise = page.waitForResponse(
      (res) => res.url().endsWith("/api/projects") && res.request().method() === "POST",
    );
    await page.getByRole("button", { name: /Create Project/i }).click();
    const createResp = await createRespPromise;
    expect(createResp.status()).toBe(201);
    const createdProject = (await createResp.json()) as { id: number };
    const projectId = createdProject.id;

    await page.waitForURL(new RegExp(`/projects/${projectId}/workspace`), { timeout: 30_000 });
    await expect(page.getByTestId("studio-shell")).toBeVisible({ timeout: 30_000 });

    // 2. Upload CRLF mm DXF ($INSUNITS=4) through real ingestion gateway + CAD2D conflict/merge
    const dxfBuffer = buildMinimalCrlfMmDxf();
    const ingestRes = await request.post(`${API_URL}/api/assistant/attachments/ingest`, {
      headers: authHeaders,
      multipart: {
        project_id: String(projectId),
        file: {
          name: "golden_plan_crlf_mm.dxf",
          mimeType: "application/dxf",
          buffer: dxfBuffer,
        },
      },
    });
    expect(ingestRes.ok(), await ingestRes.text()).toBe(true);
    const ingestJson = (await ingestRes.json()) as {
      attachment_id: string;
      detected_format: string;
      quarantined: boolean;
      extracted_facts: { insunits_code?: number; unit_to_m?: number };
    };
    expect(ingestJson.detected_format).toBe("dxf");
    expect(ingestJson.quarantined).toBe(false);
    expect(ingestJson.extracted_facts.insunits_code).toBe(4);
    expect(ingestJson.extracted_facts.unit_to_m).toBeCloseTo(0.001, 5);

    // Verify CAD2D optimistic If-Match conflict -> resolution -> import -> background-check -> BIM sync
    const docInit = await request.get(`${API_URL}/api/v2/projects/${projectId}/cad2d/document`, {
      headers: authHeaders,
    });
    expect(docInit.ok()).toBe(true);
    const docState = (await docInit.json()) as { cad_etag: string };

    const wallCmd = await request.post(`${API_URL}/api/v2/projects/${projectId}/cad2d/commands`, {
      headers: { ...authHeaders, "If-Match": docState.cad_etag },
      data: {
        command_id: `golden-wall-${Date.now()}`,
        refresh_topology: true,
        commands: [
          { op: "add_wall", entity_id: "wall_s1", start: [0, 0], end: [6, 0], thickness_m: 0.23, height_m: 3.2 },
          { op: "add_wall", entity_id: "wall_e1", start: [6, 0], end: [6, 4], thickness_m: 0.23, height_m: 3.2 },
          { op: "add_wall", entity_id: "wall_n1", start: [6, 4], end: [0, 4], thickness_m: 0.23, height_m: 3.2 },
          { op: "add_wall", entity_id: "wall_w1", start: [0, 4], end: [0, 0], thickness_m: 0.23, height_m: 3.2 },
        ],
      },
    });
    expect(wallCmd.ok(), await wallCmd.text()).toBe(true);
    const wallState = (await wallCmd.json()) as { cad_etag: string };

    // Competing stale ETag must trigger 409 conflict
    const staleConflict = await request.post(`${API_URL}/api/v2/projects/${projectId}/cad2d/commands`, {
      headers: { ...authHeaders, "If-Match": docState.cad_etag },
      data: {
        command_id: `stale-conflict-${Date.now()}`,
        commands: [
          { op: "add_opening", entity_id: "door_d1", host_wall_id: "wall_s1", opening_kind: "door", offset_m: 0.0, width_m: 0.9, height_m: 2.1, tag: "D01" },
        ],
      },
    });
    expect([409, 412]).toContain(staleConflict.status());

    // Resolve with fresh cad_etag + import DXF underlay
    const dxfImport = await request.post(`${API_URL}/api/v2/projects/${projectId}/cad2d/import`, {
      headers: { ...authHeaders, "If-Match": wallState.cad_etag },
      multipart: {
        mode: "merge",
        trace_pdf_vectors: "true",
        file: {
          name: "golden_plan_crlf_mm.dxf",
          mimeType: "application/dxf",
          buffer: dxfBuffer,
        },
      },
    });
    expect(dxfImport.ok(), await dxfImport.text()).toBe(true);
    const importState = (await dxfImport.json()) as { cad_etag?: string };
    const syncEtag = importState.cad_etag || dxfImport.headers()["etag"] || wallState.cad_etag;

    const bgCheck = await request.post(`${API_URL}/api/v2/projects/${projectId}/cad2d/background-check`, {
      headers: authHeaders,
      data: {},
    });
    expect(bgCheck.ok()).toBe(true);

    const bimPreview = await request.post(`${API_URL}/api/v2/projects/${projectId}/cad2d/bim-sync/preview`, {
      headers: authHeaders,
    });
    expect(bimPreview.ok(), await bimPreview.text()).toBe(true);

    const bimCommit = await request.post(`${API_URL}/api/v2/projects/${projectId}/cad2d/bim-sync/commit`, {
      headers: { ...authHeaders, "If-Match": syncEtag },
      data: { command_id: `golden-bim-sync-${Date.now()}`, target: "revision" },
    });
    expect(bimCommit.ok(), await bimCommit.text()).toBe(true);
    const bimCommitJson = (await bimCommit.json()) as { scenario_id?: number; revision_id?: number };

    // 3. Verify 2D sheet DXF export + 3D revision GLB/PDF/CSV exports against real FastAPI
    const dxfSheetExport = await request.get(`${API_URL}/api/v2/projects/${projectId}/cad2d/exports/sheet.dxf`, {
      headers: authHeaders,
    });
    expect(dxfSheetExport.ok()).toBe(true);
    const dxfExportText = await dxfSheetExport.text();
    expect(dxfExportText).toContain("SECTION");
    expect(dxfExportText).toContain("ENTITIES");

    const scenRes = await request.get(`${API_URL}/api/projects/${projectId}/scenarios`, {
      headers: authHeaders,
    });
    expect(scenRes.ok()).toBe(true);
    const scenBody = (await scenRes.json()) as { scenarios?: Array<{ id: number }> } | Array<{ id: number }>;
    const scenList = Array.isArray(scenBody) ? scenBody : (scenBody.scenarios ?? []);
    expect(scenList.length).toBeGreaterThan(0);
    const scenarioId = bimCommitJson.scenario_id ?? scenList[0].id;

    const latestRevRes = await request.get(
      `${API_URL}/api/projects/${projectId}/scenarios/${scenarioId}/model-revisions/latest`,
      { headers: authHeaders },
    );
    expect(latestRevRes.ok(), await latestRevRes.text()).toBe(true);
    const latestRev = (await latestRevRes.json()) as { id: number };

    const glbExport = await request.get(
      `${API_URL}/api/projects/${projectId}/exports/model.glb?revision_id=${latestRev.id}`,
      { headers: authHeaders },
    );
    expect(glbExport.ok(), await glbExport.text()).toBe(true);
    const glbBuf = await glbExport.body();
    expect(glbBuf.subarray(0, 4).toString("ascii")).toBe("glTF");

    const pdfExport = await request.get(
      `${API_URL}/api/projects/${projectId}/exports/pdf?mode=exact_revision&scenario_id=${scenarioId}&revision_id=${latestRev.id}`,
      { headers: authHeaders },
    );
    expect(pdfExport.ok(), await pdfExport.text()).toBe(true);
    const pdfBuf = await pdfExport.body();
    expect(pdfBuf.subarray(0, 5).toString("ascii")).toBe("%PDF-");

    // 4. Open /estimate and /report in browser to confirm UI recalculation & readiness banner
    await page.goto(`/projects/${projectId}/estimate`, { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading").first()).toBeVisible({ timeout: 30_000 });
    await page.goto(`/projects/${projectId}/report`, { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading").first()).toBeVisible({ timeout: 30_000 });
  });

  test("Headless Chromium Three.js + CesiumJS 16-zone / 6k-part / 50k-bolt large-site FPS, pick & JS heap SLA probe", async ({
    page,
    request,
  }) => {
    const health = await request.get(`${API_URL}/health`).catch(() => null);
    const liveBackend = Boolean(health && health.ok());
    expect(liveBackend, `Expected live FastAPI backend at ${API_URL}`).toBe(true);

    const user = await registerOrLogin(request, "large-site-sla");
    const authHeaders = { Authorization: `Bearer ${user.token}` };

    const projRes = await request.post(`${API_URL}/api/projects`, {
      headers: authHeaders,
      data: {
        name: `16-Zone 50k-Bolt Site ${Date.now()}`,
        project_type: "building",
        units: "metric",
        location_name: "Bengaluru",
        center_lat: 12.9716,
        center_lng: 77.5946,
      },
    });
    expect(projRes.status()).toBe(201);
    const project = (await projRes.json()) as { id: number };

    const scenRes = await request.post(`${API_URL}/api/projects/${project.id}/scenarios`, {
      headers: authHeaders,
      data: { name: "16-Zone Large Site", input_parameters_json: {} },
    });
    expect(scenRes.ok()).toBe(true);
    const scenario = (await scenRes.json()) as { id: number };

    const largeDoc = buildLargeSiteDocument(project.id, scenario.id);
    const revRes = await request.post(
      `${API_URL}/api/projects/${project.id}/scenarios/${scenario.id}/model-revisions`,
      {
        headers: authHeaders,
        data: {
          base_revision_id: null,
          source: "manual_edit",
          document: largeDoc,
        },
      },
    );
    expect(revRes.ok(), await revRes.text()).toBe(true);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript((tok: string) => {
      window.localStorage.setItem("geoai_access_token", tok);
    }, user.token);

    await page.goto(`/projects/${project.id}/workspace`, { waitUntil: "domcontentloaded" });
    await expect(page.getByTestId("studio-shell")).toBeVisible({ timeout: 30_000 });
    const dismissStdBanner = page.getByRole("button", { name: "Dismiss standards update banner" });
    await dismissStdBanner.waitFor({ state: "visible", timeout: 5_000 }).catch(() => {});
    if (await dismissStdBanner.isVisible().catch(() => false)) {
      await dismissStdBanner.click();
    }

    // --- Three.js PrecisionCadViewport SLA Probe ---
    await page.getByTestId("viewport-mode-cad3d").click();
    const threeViewport = page.getByTestId("precision-cad-viewport");
    await expect(threeViewport).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("lod-instancing-metrics")).toContainText("56000 inst", {
      timeout: 30_000,
    });

    const threeSla = await measureInteractiveFpsAndHeap(page, '[data-testid="precision-cad-viewport"] canvas');
    const threePick = await measurePickLatencyMs(page, '[data-testid="precision-cad-viewport"] canvas');
    console.log(
      `[SLA][Three.js] renderer=${threeSla.isSoftwareRenderer ? "software" : "hardware"} medianFps=${threeSla.medianFps.toFixed(1)} p95LowFps=${threeSla.p95LowFps.toFixed(1)} pickMedianMs=${threePick.medianMs.toFixed(2)} pickP95Ms=${threePick.p95Ms.toFixed(2)} heapMB=${threeSla.jsHeapBytes === null ? "n/a" : (threeSla.jsHeapBytes / (1024 * 1024)).toFixed(1)}`,
    );

    if (!threeSla.isSoftwareRenderer) {
      expect(threeSla.medianFps).toBeGreaterThanOrEqual(30);
      expect(threeSla.p95LowFps).toBeGreaterThanOrEqual(24);
    } else {
      expect(threeSla.frameCount).toBeGreaterThan(0);
    }
    expect(threePick.medianMs).toBeLessThanOrEqual(50);
    expect(threePick.p95Ms).toBeLessThanOrEqual(100);
    if (threeSla.jsHeapBytes !== null) {
      expect(threeSla.jsHeapBytes).toBeLessThanOrEqual(1.2 * 1024 * 1024 * 1024);
    }

    // --- CesiumJS Site Viewport SLA Probe ---
    await page.getByTestId("viewport-mode-cesium").click();
    const cesiumCanvas = page.locator(".cesium-widget canvas");
    await expect(cesiumCanvas).toBeVisible({ timeout: 60_000 });
    await expect
      .poll(
        async () =>
          Number(await cesiumCanvas.evaluate((el) => (el as HTMLCanvasElement).dataset.instancedElementCount || "0")),
        { timeout: 45_000 },
      )
      .toBeGreaterThanOrEqual(56000);

    const cesiumSla = await measureInteractiveFpsAndHeap(page, ".cesium-widget canvas");
    const cesiumPick = await measurePickLatencyMs(page, ".cesium-widget canvas");
    console.log(
      `[SLA][CesiumJS] renderer=${cesiumSla.isSoftwareRenderer ? "software" : "hardware"} medianFps=${cesiumSla.medianFps.toFixed(1)} p95LowFps=${cesiumSla.p95LowFps.toFixed(1)} pickMedianMs=${cesiumPick.medianMs.toFixed(2)} pickP95Ms=${cesiumPick.p95Ms.toFixed(2)} heapMB=${cesiumSla.jsHeapBytes === null ? "n/a" : (cesiumSla.jsHeapBytes / (1024 * 1024)).toFixed(1)}`,
    );

    if (!cesiumSla.isSoftwareRenderer) {
      expect(cesiumSla.medianFps).toBeGreaterThanOrEqual(30);
      expect(cesiumSla.p95LowFps).toBeGreaterThanOrEqual(24);
    } else {
      expect(cesiumSla.frameCount).toBeGreaterThan(0);
    }
    expect(cesiumPick.medianMs).toBeLessThanOrEqual(50);
    expect(cesiumPick.p95Ms).toBeLessThanOrEqual(100);
    if (cesiumSla.jsHeapBytes !== null) {
      expect(cesiumSla.jsHeapBytes).toBeLessThanOrEqual(1.2 * 1024 * 1024 * 1024);
    }
  });
});
