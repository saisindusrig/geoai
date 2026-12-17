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

  let turnCount = 0;
  let ingestCalls = 0;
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

      const dualAudienceResult = {
        kind: "dual_audience_report",
        projectId: 805,
        ownerSummary: {
          title: "20 m × 40 m PEB Crane Warehouse (Pune)",
          dimensionsSummary: "20.0 m wide × 40.0 m long × 8.0 m clear height",
          steelTonnageT: 42.6,
          foundationSummary: "RCC pedestals on stepped pad footings (12Ø @ 150 top, 16Ø @ 150 bottom mats)",
          readinessState: "COMPUTATIONALLY_VERIFIED",
          assumedInputs: ["Soil bearing capacity 150 kPa ASSUMED until site geotech report is attached"],
          peReviewNotice: "COMPUTATIONALLY_VERIFIED — Pending licensed PE/SE review and sign-off before construction.",
        },
        engineerDeliverables: {
          readinessState: "COMPUTATIONALLY_VERIFIED",
          gate1Unlocked: true,
          maxUr: 0.846,
          ifcExportUrl: "/api/projects/805/exports/model.ifc?revision_id=12",
          dstvExportUrl: "/api/projects/805/exports/model.nc1?revision_id=12",
          auditEntries: [
            {
              check_id: "steel_rafter_ltb",
              title: "ISMB 350 Rafter Lateral-Torsional Buckling",
              code_clause: "IS 800:2007 Cl. 8.2.2",
              demand_value: 171.0,
              capacity_value: 202.18,
              utilization_ratio: 0.846,
              status: "PASS",
            },
          ],
          pieceMarkBom: [
            { piece_mark: "C-1", section: "ISHB 350", grade: "E250BR", quantity: 14, total_mass_kg: 8110.0 },
            { piece_mark: "B-1", section: "ISMB 350", grade: "E250BR", quantity: 14, total_mass_kg: 7336.0 },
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
    if (url.pathname.endsWith("/api/projects/805/exports/model.nc1")) {
      return route.fulfill({
        status: 200,
        contentType: "text/plain",
        body: "ST\n  B-1\nEN\n",
      });
    }
    if (url.pathname.endsWith("/api/projects/805/exports/model.ifc")) {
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
  await expect(dualCard.getByText(/Pending licensed PE\/SE review/i)).toBeVisible();

  const deliverablesBtn = dualCard.getByRole("button", { name: /Engineer Deliverables|Licensed Engineer/i });
  await deliverablesBtn.click();
  await expect(dualCard.getByText(/IS 800:2007 Cl\. 8\.2\.2/)).toBeVisible();
  await expect(dualCard.getByText("C-1")).toBeVisible();
  await expect(dualCard.getByRole("button", { name: /\.nc1|DSTV/i })).toBeEnabled();
  await expect(dualCard.getByRole("button", { name: /IFC 4x3|Download IFC/i })).toBeEnabled();

  expect(turnCount).toBe(2);
  expect(unexpectedWrites).toEqual([]);
  expect(pageErrors).toEqual([]);
});
