import { test, expect } from "@playwright/test";

const MODEL = "gemini-3.5-flash-lite";

const FORBIDDEN_JARGON = [
  "lambda_LT",
  "λLT",
  "prying",
  "panel zone",
  "Vpz",
  "development length",
  "buckling class",
  "Perry-Robertson",
  "gamma_m0",
  "γm0",
  "CCD cone",
];

test("non-engineer steel workflow: binary mesh upload, zero-jargon clarification, dual-audience cards & .nc1/IFC actions", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    window.localStorage.setItem("geoai_access_token", "e2e-test-jwt-token");
  });

  let turnCount = 0;
  let ingestCalls = 0;
  let nc1Downloads = 0;
  let ifcDownloads = 0;
  const unexpectedWrites: string[] = [];
  const pageErrors: string[] = [];
  let history: unknown[] = [];

  page.on("pageerror", (err) => pageErrors.push(err.message));

  await page.route("**/*", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (!["localhost", "127.0.0.1"].includes(url.hostname)) {
      return route.abort();
    }
    if (url.pathname.endsWith("/api/geocode/map-runtime-config")) {
      return route.fulfill({ json: { cesium_ion_token: null, google_maps_api_key: null } });
    }
    if (url.pathname.endsWith("/api/auth/me")) {
      return route.fulfill({
        json: { id: 1, name: "Dev User", email: "dev@example.com", role: "admin", plan: "admin" },
      });
    }
    if (url.pathname.endsWith("/api/projects/805")) {
      return route.fulfill({
        json: {
          id: 805,
          name: "Pune Steel Warehouse",
          project_type: "building",
          center_lng: 73.8567,
          center_lat: 18.5204,
          created_at: "2026-01-01T00:00:00Z",
        },
      });
    }
    if (url.pathname.endsWith("/api/projects/805/scenarios")) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname.endsWith("/api/projects/805/exports/files")) {
      return route.fulfill({ json: [] });
    }
    if (url.pathname.endsWith("/api/projects/805/estimates") || url.pathname.endsWith("/api/projects/805/site-analysis")) {
      return route.fulfill({ status: 404, json: { detail: "Not found" } });
    }
    if (url.pathname.endsWith("/api/projects/805/site-suggestions")) {
      return route.fulfill({ json: { suggestions: [] } });
    }
    if (url.pathname.endsWith("/api/assistant/status")) {
      return route.fulfill({
        json: {
          enabled: true,
          state: "AVAILABLE",
          message: "Mock availability for steel E2E.",
          defaultModel: MODEL,
          models: [MODEL],
          requestAllowance: 10,
          usage: { daily_requests: 0, accounted_daily_tokens: 1000, accounted_usd: 0.001 },
          dailyTokenAllowance: 200000,
        },
      });
    }
    if (url.pathname.endsWith("/api/assistant/history")) {
      return route.fulfill({ json: { tasks: history } });
    }
    if (url.pathname.endsWith("/api/assistant/threads")) {
      return route.fulfill({ json: { threads: [] } });
    }
    if (url.pathname.endsWith("/api/assistant/workspace/history")) {
      return route.fulfill({ json: { outcomes: [] } });
    }
    if (url.pathname.endsWith("/api/assistant/attachments/ingest")) {
      ingestCalls += 1;
      return route.fulfill({
        status: 200,
        json: {
          attachment_id: "att-e2e-mesh-01",
          filename: "warehouse_massing.glb",
          sha256: "d".repeat(64),
          byte_size: 992,
          detected_format: "glb",
          quarantined: false,
          quarantine_reason: null,
          preflight_quality: {},
          extracted_facts: { triangle_count: 12, watertight: true },
          confidence_summary: { geometry: "MEASURED_HIGH_CONF" },
          provenance_tag: "GEOMETRY_REFERENCE_ONLY",
          readiness_cap: "PRELIMINARY",
          requires_clarification: false,
          clarification_reasons: [],
        },
      });
    }
    if (url.pathname.endsWith("/api/assistant/turn")) {
      turnCount += 1;
      const body = req.postDataJSON() as Record<string, unknown>;
      expect(body.model).toBe(MODEL);

      if (turnCount === 1) {
        expect(body.attachment_ids).toEqual(["att-e2e-mesh-01"]);
        const clarificationResult = {
          kind: "engineering_clarification",
          clarificationId: "clar-steel-01",
          projectId: 805,
          title: "Quick Warehouse Building Preferences",
          contextSummary:
            "I reviewed your 3D reference shape (warehouse_massing.glb) as a geometry reference and resolved Pune wind & earthquake zones.",
          detectedAmbiguities: ["Overhead crane need not stated", "Wall enclosure preference not stated"],
          questions: [
            {
              id: "crane",
              question: "Do you need an overhead crane inside the warehouse?",
              whyItMatters: "An overhead crane adds runway beams and stronger columns.",
              options: ["No overhead crane", "10-ton overhead crane", "20-ton heavy overhead crane"],
              recommendedIndex: 1,
            },
            {
              id: "walls",
              question: "Should the building have enclosed metal walls or stay an open roof shelter?",
              whyItMatters: "Enclosed walls change wind pressure on the frame.",
              options: ["Fully enclosed metal walls & roof", "Open-sided roof shelter"],
              recommendedIndex: 0,
            },
          ],
          nextActionAfterAnswers: "generate_3d_directly",
        };
        const events = [
          { type: "progress", text: "Evaluating warehouse brief and attached geometry reference" },
          { type: "engineering_clarification", clarification: clarificationResult },
          {
            type: "tool_result",
            name: "ask_engineering_clarification",
            ok: true,
            result: clarificationResult,
          },
          { type: "delta", text: "Please confirm these two quick choices so I can size the warehouse." },
        ];
        const task = {
          id: body.request_id,
          request: body,
          status: "SUCCEEDED",
          reply: "Please confirm these two quick choices so I can size the warehouse.",
          events,
          model: MODEL,
        };
        history = [...history, task];
        return route.fulfill({
          contentType: "text/event-stream",
          body: [...events, { type: "task", task }].map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
        });
      }

      if (turnCount === 2) {
        const dualAudienceResult = {
          kind: "dual_audience_steel_report",
          project_id: 805,
          owner_summary: {
            title: "20 m × 40 m PEB Crane Warehouse (Pune)",
            dimensions_summary: "20.0 m wide × 40.0 m long × 8.0 m clear height",
            steel_tonnage_t: 42.6,
            foundation_summary: "RCC pedestals on stepped pad footings (12Ø @ 150 top, 16Ø @ 150 bottom mats)",
            readiness_state: "COMPUTATIONALLY_VERIFIED",
            assumed_inputs: ["Soil bearing capacity 150 kPa ASSUMED until site geotech report is attached"],
            signoff_notice:
              "COMPUTATIONALLY_VERIFIED — Pending licensed PE/SE review and sign-off before construction.",
          },
          engineer_deliverables: {
            readiness_state: "COMPUTATIONALLY_VERIFIED",
            gate1_locked: false,
            dstv_nc1_ready: true,
            max_utilization_ratio: 0.846,
            ifc_available: true,
            ifc4x3_pset: "Pset_StruvoIS800",
            ifc_export_url: "/api/projects/805/exports/model.ifc?revision_id=12",
            dstv_nc1_url: "/api/projects/805/exports/model.nc1?revision_id=12",
            audit_entries: [
              {
                check_id: "steel_rafter_ltb",
                title: "ISMB 350 Rafter Lateral-Torsional Buckling",
                code_clause: "IS 800:2007 Cl. 8.2.2",
                demand: 171.0,
                capacity: 202.18,
                utilization_ratio: 0.846,
                status: "PASS",
              },
            ],
            piece_mark_bom: [
              { piece_mark: "C-1", section: "ISHB 350", grade: "E250BR", quantity: 14, net_mass_kg: 8110.0 },
              { piece_mark: "B-1", section: "ISMB 350", grade: "E250BR", quantity: 14, net_mass_kg: 7336.0 },
            ],
          },
        };
        const events = [
          { type: "progress", text: "Sizing steel portal frame, crane girders, and stepped foundations" },
          {
            type: "tool_result",
            name: "design_steel_structure",
            ok: true,
            result: dualAudienceResult,
          },
          { type: "delta", text: "Your 20 m × 40 m PEB warehouse design (42.6 t steel) is ready for review." },
        ];
        const task = {
          id: body.request_id,
          request: body,
          status: "SUCCEEDED",
          reply: "Your 20 m × 40 m PEB warehouse design (42.6 t steel) is ready for review.",
          events,
          model: MODEL,
        };
        history = [...history, task];
        return route.fulfill({
          contentType: "text/event-stream",
          body: [...events, { type: "task", task }].map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
        });
      }
      const lockedResult = {
        kind: "dual_audience_steel_report",
        project_id: 805,
        owner_summary: {
          title: "20 m × 40 m PEB Crane Warehouse — Overloaded Crane Option",
          dimensions_summary: "20.0 m wide × 40.0 m long × 8.0 m clear height",
          steel_tonnage_t: 44.1,
          foundation_summary: "RCC pedestals on stepped pad footings",
          readiness_state: "PRELIMINARY",
          assumed_inputs: ["50 t crane load exceeds ISMB 350 rafter capacity"],
          signoff_notice: "PRELIMINARY — Over-utilized member blocks CNC fabrication export.",
        },
        engineer_deliverables: {
          readiness_state: "PRELIMINARY",
          gate1_locked: true,
          dstv_nc1_ready: false,
          dstv_lock_reason: "Gate 1 blocked: max utilization UR=1.180 > 1.0 on B-1",
          max_utilization_ratio: 1.18,
          ifc_available: true,
          ifc4x3_pset: "Pset_StruvoIS800",
          ifc_export_url: "/api/projects/805/exports/model.ifc?revision_id=13",
          dstv_nc1_url: "/api/projects/805/exports/model.nc1?revision_id=13",
          audit_entries: [
            {
              check_id: "steel_rafter_ltb",
              title: "ISMB 350 Rafter Lateral-Torsional Buckling",
              code_clause: "IS 800:2007 Cl. 8.2.2",
              demand: 238.5,
              capacity: 202.18,
              utilization_ratio: 1.18,
              status: "FAIL",
            },
          ],
          piece_mark_bom: [
            { piece_mark: "B-1", section: "ISMB 350", grade: "E250BR", quantity: 14, net_mass_kg: 7336.0 },
          ],
        },
      };
      const lockedEvents = [
        { type: "progress", text: "Re-checking frame under 50 t crane load" },
        {
          type: "tool_result",
          name: "design_steel_structure",
          ok: true,
          result: lockedResult,
        },
        { type: "delta", text: "50 t crane upgrade exceeds capacity (UR 1.18); fabrication export is locked." },
      ];
      const lockedTask = {
        id: body.request_id,
        request: body,
        status: "SUCCEEDED",
        reply: "50 t crane upgrade exceeds capacity (UR 1.18); fabrication export is locked.",
        events: lockedEvents,
        model: MODEL,
      };
      history = [...history, lockedTask];
      return route.fulfill({
        contentType: "text/event-stream",
        body: [...lockedEvents, { type: "task", task: lockedTask }].map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
      });
    }
    if (url.pathname.endsWith("/api/projects/805/exports/model.nc1")) {
      expect(req.headers()["authorization"]).toBe("Bearer e2e-test-jwt-token");
      nc1Downloads += 1;
      return route.fulfill({
        status: 200,
        contentType: "text/plain",
        body: "ST\n  B-1\nEN\n",
      });
    }
    if (url.pathname.endsWith("/api/projects/805/exports/model.ifc")) {
      expect(req.headers()["authorization"]).toBe("Bearer e2e-test-jwt-token");
      ifcDownloads += 1;
      return route.fulfill({
        status: 200,
        contentType: "application/x-step",
        body: "ISO-10303-21;\nEND-ISO-10303-21;\n",
      });
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(req.method())) {
      unexpectedWrites.push(`${req.method()} ${url.pathname}`);
      return route.abort();
    }
    return route.continue();
  });

  await page.goto("/projects/805/workspace", { waitUntil: "domcontentloaded" });
  const launcher = page.getByRole("button", { name: "StruvoCivil Assistant", exact: true });
  await expect(launcher).toBeVisible({ timeout: 60000 });
  if ((await launcher.getAttribute("aria-expanded")) !== "true") {
    await launcher.click();
  }
  const panel = page.getByRole("complementary", { name: "StruvoCivil Assistant" });

  // 1. Upload binary .glb reference mesh and verify GEOMETRY_REFERENCE_ONLY pill badge
  const fileInput = panel.getByLabel("Attach CAD file, BIM model, PDF, or image");
  await fileInput.setInputFiles({
    name: "warehouse_massing.glb",
    mimeType: "model/gltf-binary",
    buffer: Buffer.from("glTF\x02\x00\x00\x00", "binary"),
  });
  expect(ingestCalls).toBe(1);
  await expect(panel.getByText("GEOMETRY_REFERENCE_ONLY")).toBeVisible();

  // 2. Submit plain-English prompt -> expect zero-jargon multiple-choice clarification card
  await panel.getByRole("textbox").fill("Design a 20m x 40m warehouse shed in Pune with 8m clear height");
  await panel.getByRole("button", { name: "Send", exact: true }).click();

  await expect(panel.getByText("Quick Warehouse Building Preferences")).toBeVisible();
  await expect(panel.getByText("10-ton overhead crane")).toBeVisible();
  const clarText = await panel.innerText();
  for (const term of FORBIDDEN_JARGON) {
    expect(clarText.toLowerCase()).not.toContain(term.toLowerCase());
  }

  // 3. Confirm plain-English answers -> expect Owner Summary + collapsible Licensed Engineer Deliverables
  await panel.getByText("10-ton overhead crane").click();
  await panel.getByRole("button", { name: /Confirm & Continue/i }).click();

  const dualCard = panel.getByTestId("dual-audience-steel-card");
  await expect(dualCard).toBeVisible();
  await expect(dualCard.getByText(/42\.6\s*t/i)).toBeVisible();
  await expect(dualCard.getByText(/COMPUTATIONALLY_VERIFIED/)).toBeVisible();
  await expect(dualCard.getByText(/Soil bearing capacity 150 kPa ASSUMED/i)).toBeVisible();
  await expect(dualCard.getByText(/Pending licensed PE\/SE review and sign-off before construction/i)).toBeVisible();

  const deliverablesBtn = dualCard.getByRole("button", { name: /Engineer Deliverables|Licensed Engineer/i });
  await deliverablesBtn.click();
  await expect(dualCard.getByText(/IS 800:2007 Cl\. 8\.2\.2/)).toBeVisible();
  await expect(dualCard.getByText("C-1")).toBeVisible();
  await expect(dualCard.getByText("ISHB 350")).toBeVisible();

  const nc1Btn = dualCard.getByTestId("dstv-nc1-download-link");
  const ifcBtn = dualCard.getByRole("button", { name: /IFC 4x3|Download IFC/i });
  await expect(nc1Btn).toBeEnabled();
  await expect(ifcBtn).toBeEnabled();

  const nc1ResponsePromise = page.waitForResponse(
    (res) => res.url().includes("/api/projects/805/exports/model.nc1") && res.status() === 200,
  );
  await nc1Btn.click();
  await nc1ResponsePromise;

  const ifcResponsePromise = page.waitForResponse(
    (res) => res.url().includes("/api/projects/805/exports/model.ifc") && res.status() === 200,
  );
  await ifcBtn.click();
  await ifcResponsePromise;

  expect(nc1Downloads).toBe(1);
  expect(ifcDownloads).toBe(1);

  await panel.getByRole("textbox", { name: "Message StruvoCivil Assistant" }).fill("Switch crane to 50 t");
  await panel.getByRole("button", { name: "Send", exact: true }).click();

  const lockedCard = panel.getByTestId("dual-audience-steel-card").last();
  await expect(lockedCard).toBeVisible();
  await lockedCard.getByRole("button", { name: /Engineer Deliverables|Licensed Engineer/i }).click();
  await expect(lockedCard.getByTestId("dstv-nc1-locked-button")).toBeDisabled();
  await expect(lockedCard.getByTestId("dstv-lock-reason")).toContainText(/UR=1\.180/i);

  expect(turnCount).toBe(3);
  expect(unexpectedWrites).toEqual([]);
  expect(pageErrors).toEqual([]);
});
