import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * Full Multi-Studio Federated BIM Collaboration E2E Specification (M6 / SPEC §7.1–7.2).
 *
 * Exercises the complete 4-studio federated workflow across live FastAPI + Next.js
 * (falling back to a stateful Playwright route harness only when no backend is
 * reachable at PLAYWRIGHT_API_URL and PLAYWRIGHT_REQUIRE_LIVE_BACKEND !== "1"):
 *  - Architecture Studio (/projects/{id}/studios/architecture): 5-zone StudioShell,
 *    plain-English defaults (zero DAG/ETag/WASM/emoji clutter), Advanced Engineering drawer
 *  - Plan -> Design authoring in 2D+3D split mode -> Save Draft -> Publish Architecture
 *  - Switching to Structural & MEPF via top Studio Switcher -> live upstream update / Pull,
 *    publish-triggered revalidation & clash isolation in Review (Locate in 2D / 3D)
 *  - Review stage: Compare Draft visual diff, Revision History, AI proposal Apply/Dismiss,
 *    and role-gated Approve Studio (editor disabled vs owner/reviewer enabled)
 *  - Deliver stage: Export Readiness Gate (Blocked -> Ready for Issue), shared tools
 *    (/cost, /estimate, /timeline, /scenarios, /report), and /workspace?studio=mepf compatibility
 */

const API_URL =
  process.env.PLAYWRIGHT_API_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://127.0.0.1:8001";

interface TestUser {
  email: string;
  token: string;
  userId: number;
}

interface CatalogComponentFixture {
  id: string;
  name: string;
  category: string;
  catalog_id: string;
  identity: { component_id: string; catalog_id: string };
  visible: boolean;
  locked: boolean;
  geometry: { kind: "box"; size: [number, number, number] };
  transform: {
    position: [number, number, number];
    rotation_deg: [number, number, number];
    scale: [number, number, number];
  };
  material: {
    name: string;
    family: string;
    color: string;
    roughness: number;
    metalness: number;
  };
  universal: {
    identity: { component_id: string; catalog_id: string; family: string; variant: string };
    geometry: {
      profile: string;
      width_mm: number;
      thickness_mm: number;
      height_mm: number;
      length_mm: number;
    };
    material: { family: string; grade: string; density_kg_m3: number };
    quantities: { volume_m3: number; mass_kg: number; length_m: number; area_m2: number };
  };
  metadata: { element_uid: string; owner_studio: string; rebar_cage?: Record<string, string> };
}

function makeCatalogComponent(opts: {
  id: string;
  name: string;
  category: string;
  catalogId: string;
  family: string;
  variant: string;
  profile: string;
  ownerStudio: "architecture" | "structural" | "mepf" | "civil";
  size: [number, number, number];
  position: [number, number, number];
  materialName: string;
  materialFamily: string;
  color: string;
  density: number;
  rebarCage?: Record<string, string>;
}): CatalogComponentFixture {
  const [w, d, h] = opts.size;
  const vol = Number((w * d * h).toFixed(4));
  return {
    id: opts.id,
    name: opts.name,
    category: opts.category,
    catalog_id: opts.catalogId,
    identity: { component_id: opts.id, catalog_id: opts.catalogId },
    visible: true,
    locked: false,
    geometry: { kind: "box", size: opts.size },
    transform: {
      position: opts.position,
      rotation_deg: [0, 0, 0],
      scale: [1, 1, 1],
    },
    material: {
      name: opts.materialName,
      family: opts.materialFamily,
      color: opts.color,
      roughness: 0.7,
      metalness: opts.materialFamily === "steel" ? 0.6 : 0.05,
    },
    universal: {
      identity: {
        component_id: opts.id,
        catalog_id: opts.catalogId,
        family: opts.family,
        variant: opts.variant,
      },
      geometry: {
        profile: opts.profile,
        width_mm: w * 1000,
        thickness_mm: d * 1000,
        height_mm: h * 1000,
        length_mm: Math.max(w, d, h) * 1000,
      },
      material: {
        family: opts.materialFamily,
        grade: opts.materialName,
        density_kg_m3: opts.density,
      },
      quantities: {
        volume_m3: vol,
        mass_kg: Number((vol * opts.density).toFixed(2)),
        length_m: Math.max(w, d, h),
        area_m2: Number((w * d).toFixed(3)),
      },
    },
    metadata: {
      element_uid: opts.id,
      owner_studio: opts.ownerStudio,
      ...(opts.rebarCage ? { rebar_cage: opts.rebarCage } : {}),
    },
  };
}

const ARCH_WALL_FIXTURE = makeCatalogComponent({
  id: "arch-wall-e2e-1",
  name: "North Facade Wall",
  category: "wall",
  catalogId: "arch_masonry_cavity_wall",
  family: "masonry_wall",
  variant: "EXT-AAC-230-CAVITY",
  profile: "masonry_wall",
  ownerStudio: "architecture",
  size: [6.0, 0.23, 3.0],
  position: [3.0, -3.0, 1.5],
  materialName: "AAC Masonry",
  materialFamily: "masonry",
  color: "#E7DFD1",
  density: 750,
});

const STR_COL_FIXTURE = makeCatalogComponent({
  id: "str-col-e2e-1",
  name: "Grid A1 Column",
  category: "columns",
  catalogId: "str_rcc_column",
  family: "rcc_column",
  variant: "RCC-COL-400X400",
  profile: "rcc_column",
  ownerStudio: "structural",
  size: [0.45, 0.45, 3.4],
  position: [0.0, 0.0, 1.7],
  materialName: "M30 Concrete",
  materialFamily: "concrete",
  color: "#94a3b8",
  density: 2400,
  rebarCage: { main_bars: "8-T16", ties: "T8@150" },
});

const STR_BEAM_FIXTURE = makeCatalogComponent({
  id: "str-beam-e2e-1",
  name: "Main Frame Beam B1",
  category: "beams",
  catalogId: "str_rcc_beam",
  family: "rcc_beam",
  variant: "RCC-BM-300X500",
  profile: "rcc_beam",
  ownerStudio: "structural",
  size: [5.0, 0.35, 0.5],
  position: [2.5, 0.0, 3.15],
  materialName: "M30 Concrete",
  materialFamily: "concrete",
  color: "#64748b",
  density: 2400,
  rebarCage: { top: "3-T16", bottom: "4-T16" },
});

const MEP_DUCT_CLASH_FIXTURE = makeCatalogComponent({
  id: "mep-duct-e2e-1",
  name: "Level 1 Supply Duct",
  category: "mep",
  catalogId: "mep_hvac_duct_rect",
  family: "hvac_duct",
  variant: "DUCT-600X300",
  profile: "mep_duct_rect",
  ownerStudio: "mepf",
  size: [2.0, 0.4, 0.3],
  position: [2.5, 0.0, 3.15],
  materialName: "GI Sheet",
  materialFamily: "steel",
  color: "#38bdf8",
  density: 7850,
});

const MEP_DUCT_CLEAR_FIXTURE = makeCatalogComponent({
  id: "mep-duct-e2e-1",
  name: "Level 1 Supply Duct",
  category: "mep",
  catalogId: "mep_hvac_duct_rect",
  family: "hvac_duct",
  variant: "DUCT-600X300",
  profile: "mep_duct_rect",
  ownerStudio: "mepf",
  size: [2.0, 0.4, 0.3],
  position: [2.5, 0.0, 2.45],
  materialName: "GI Sheet",
  materialFamily: "steel",
  color: "#38bdf8",
  density: 7850,
});

async function registerUser(request: APIRequestContext, prefix: string): Promise<TestUser> {
  const email = `e2e-${prefix}@example.com`;
  const password = "TestPassword!2026";
  const loginFirst = await request.post(`${API_URL}/api/auth/login`, {
    data: { email, password },
  });
  if (loginFirst.ok()) {
    const body = (await loginFirst.json()) as {
      access_token: string;
      user?: { id?: number };
      user_id?: number;
    };
    return {
      email,
      token: body.access_token,
      userId: (body.user?.id ?? body.user_id) as number,
    };
  }
  const res = await request.post(`${API_URL}/api/auth/register`, {
    data: { name: `E2E ${prefix}`, email, password },
  });
  if (!res.ok()) {
    throw new Error(`Register ${prefix} failed (${res.status()}): ${await res.text()}`);
  }
  const body = (await res.json()) as {
    access_token: string;
    user?: { id?: number };
    user_id?: number;
  };
  return {
    email,
    token: body.access_token,
    userId: (body.user?.id ?? body.user_id) as number,
  };
}

async function waitForStudioCollabLoad(
  page: Page,
  projectId: number,
  studioId: "architecture" | "structural" | "mepf" | "civil",
  trigger: () => Promise<unknown>,
) {
  const overviewP = page.waitForResponse(
    (res) => res.url().includes(`/api/v2/projects/${projectId}/studios/overview`) && res.ok(),
  );
  const workingP = page.waitForResponse(
    (res) =>
      res.url().includes(`/api/v2/projects/${projectId}/studios/${studioId}/working-model`) &&
      res.ok(),
  );
  const historyP = page.waitForResponse(
    (res) =>
      res.url().includes(`/api/v2/projects/${projectId}/studios/${studioId}/history`) &&
      res.ok(),
  );
  const presenceP = page.waitForResponse(
    (res) => res.url().includes(`/api/v2/projects/${projectId}/studios/presence`) && res.ok(),
  );
  await trigger();
  await Promise.all([overviewP, workingP, historyP, presenceP]);
  // Allow React state updates from Promise.all in StudioShell to flush
  await page.waitForTimeout(150);
}

async function stubMapRuntimeConfig(page: Page) {
  await page.route("**/api/geocode/map-runtime-config", (route) =>
    route.fulfill({
      json: { cesium_ion_token: null, google_maps_api_key: null },
    }),
  );
}

/**
 * Installs a deterministic stateful multi-studio API harness only when no live
 * backend is reachable (e.g. local runs using playwright.config.ts alone).
 */
async function installStatefulFallbackHarness(page: Page, projectId: number) {
  type StudioKey = "architecture" | "structural" | "mepf" | "civil";
  const studios: StudioKey[] = ["architecture", "structural", "mepf", "civil"];

  let federatedHeadRev = 0;
  let editorModeRole: "owner" | "editor" = "owner";

  const working: Record<
    StudioKey,
    {
      status: "draft" | "published" | "approved" | "rejected" | "stale" | "needs_pull";
      rev: number;
      etag: string;
      baseFedRev: number | null;
      pubFedRev: number | null;
      hasUpstream: boolean;
      upstreamSummaries: string[];
      components: CatalogComponentFixture[];
      params: Record<string, unknown>;
      revalStatus: string;
      proposals: Array<{
        proposal_id: string;
        source_studio: StudioKey;
        target_studio: StudioKey;
        title: string;
        plain_english_summary: string;
        severity: "critical" | "major" | "minor";
        proposed_component_patches: Array<Record<string, unknown>>;
        proposed_parameter_patches: Record<string, unknown>;
        affected_element_uids: string[];
        status: "pending" | "applied_to_draft" | "dismissed";
        created_at: string;
      }>;
      history: Array<{
        id: number;
        project_id: number;
        studio_id: StudioKey;
        action: string;
        working_revision_number: number;
        federated_revision_id: number | null;
        diff_summary: Record<string, unknown>;
        qa_passed: boolean;
        blocking_clash_count: number;
        actor_id: number;
        comment: string;
        created_at: string;
      }>;
    }
  > = {
    architecture: {
      status: "draft",
      rev: 1,
      etag: '"wip-architecture-1-seed"',
      baseFedRev: null,
      pubFedRev: null,
      hasUpstream: false,
      upstreamSummaries: [],
      components: [ARCH_WALL_FIXTURE],
      params: { occupancy: "office", floors: 4 },
      revalStatus: "idle",
      proposals: [],
      history: [],
    },
    structural: {
      status: "draft",
      rev: 1,
      etag: '"wip-structural-1-seed"',
      baseFedRev: null,
      pubFedRev: null,
      hasUpstream: false,
      upstreamSummaries: [],
      components: [STR_COL_FIXTURE, STR_BEAM_FIXTURE],
      params: { frame_material: "rcc" },
      revalStatus: "idle",
      proposals: [],
      history: [],
    },
    mepf: {
      status: "draft",
      rev: 1,
      etag: '"wip-mepf-1-seed"',
      baseFedRev: null,
      pubFedRev: null,
      hasUpstream: false,
      upstreamSummaries: [],
      components: [MEP_DUCT_CLASH_FIXTURE],
      params: { hvac_system: "vrf" },
      revalStatus: "idle",
      proposals: [],
      history: [],
    },
    civil: {
      status: "published",
      rev: 1,
      etag: '"wip-civil-1-seed"',
      baseFedRev: null,
      pubFedRev: null,
      hasUpstream: false,
      upstreamSummaries: [],
      components: [],
      params: {},
      revalStatus: "idle",
      proposals: [],
      history: [],
    },
  };

  let clashIssues: Array<{
    id: number;
    title: string;
    description: string;
    disciplineA: string;
    disciplineB: string;
    severity: "critical" | "major" | "minor";
    status: "open" | "in_review" | "resolved";
    assignedTo: string;
    componentAId: string;
    componentBId: string;
    centroidXyz: [number, number, number];
    penetrationMm: number;
  }> = [];

  const getBlockers = () => {
    const blockers: Array<Record<string, unknown>> = [];
    for (const iss of clashIssues) {
      if (iss.status === "open" || iss.status === "in_review") {
        blockers.push({
          code: "BLOCKING_CLASH",
          severity: iss.severity,
          title: iss.title,
          plain_english_reason: iss.description,
          target_studio: "mepf",
          target_stage: "review",
          focus_element_uids: [iss.componentAId, iss.componentBId],
          unblock_role: "editor",
        });
      }
    }
    for (const sid of studios) {
      if (working[sid].status === "stale" || working[sid].status === "needs_pull") {
        blockers.push({
          code: `STUDIO_${working[sid].status.toUpperCase()}`,
          severity: "critical",
          title: `${sid} studio requires attention`,
          plain_english_reason: `Review and align ${sid} studio before issuing final deliverables.`,
          target_studio: sid,
          target_stage: "review",
          focus_element_uids: [],
          unblock_role: "editor",
        });
      }
    }
    return blockers;
  };

  const buildWorkingPayload = (sid: StudioKey) => {
    const st = working[sid];
    const blockers = getBlockers();
    const underlay = studios
      .filter((other) => other !== sid && working[other].pubFedRev !== null)
      .flatMap((other) => working[other].components);
    const openForStudio = clashIssues.filter(
      (i) =>
        (i.status === "open" || i.status === "in_review") &&
        (sid === "mepf" || sid === "structural"),
    );
    const isEditor = editorModeRole === "editor";
    return {
      project_id: projectId,
      studio_id: sid,
      status: st.status,
      working_revision_number: st.rev,
      working_etag: st.etag,
      working_doc_sha256: `sha-${sid}-${st.rev}`,
      base_federated_revision_id: st.baseFedRev,
      federated_head_revision_id: federatedHeadRev || null,
      has_upstream_updates: st.hasUpstream,
      upstream_update_summaries: st.upstreamSummaries,
      authoritative_doc: {
        components: st.components,
        studio_parameters: st.params,
      },
      federated_underlay_components: underlay,
      shared_interface_context: {},
      open_clashes_for_studio: openForStudio,
      revalidation_status: st.revalStatus,
      pending_ai_proposals: st.proposals,
      readiness_state: blockers.length === 0 ? "COMPUTATIONALLY_VERIFIED" : "DETAILED",
      export_eligible: federatedHeadRev > 0 && blockers.length === 0,
      export_blockers: blockers,
      permissions: {
        role: editorModeRole,
        can_view: true,
        can_edit: true,
        can_publish: true,
        can_approve: !isEditor,
        can_reject: !isEditor,
        can_rollback: true,
        allowed_studios: studios,
      },
    };
  };

  const buildOverview = () => {
    const blockers = getBlockers();
    const cards = Object.fromEntries(
      studios.map((sid) => {
        const st = working[sid];
        const openCount =
          sid === "mepf" || sid === "structural"
            ? clashIssues.filter((i) => i.status === "open" || i.status === "in_review").length
            : 0;
        return [
          sid,
          {
            studio_id: sid,
            status: st.status,
            working_revision_number: st.rev,
            working_etag: st.etag,
            base_federated_revision_id: st.baseFedRev,
            published_federated_revision_id: st.pubFedRev,
            has_upstream_updates: st.hasUpstream,
            open_clashes_count: openCount,
            revalidation_status: st.revalStatus,
            readiness_state: blockers.length === 0 ? "COMPUTATIONALLY_VERIFIED" : "DETAILED",
            pending_proposals_count: st.proposals.filter((p) => p.status === "pending").length,
            active_collaborators: [],
          },
        ];
      }),
    );
    return {
      project_id: projectId,
      federated_head_revision_id: federatedHeadRev || null,
      federated_head_etag: `"fed-${federatedHeadRev}"`,
      export_eligible: federatedHeadRev > 0 && blockers.length === 0,
      export_blockers: blockers,
      studios: cards,
    };
  };

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    const method = req.method();

    if (path.endsWith("/api/geocode/map-runtime-config")) {
      return route.fulfill({ json: { cesium_ion_token: null, google_maps_api_key: null } });
    }
    if (path.endsWith("/api/auth/config")) {
      return route.fulfill({ json: { auth_required: false, firebase_enabled: false } });
    }
    if (path.endsWith("/api/auth/me")) {
      return route.fulfill({
        json: { id: 1, name: "E2E Owner", email: "owner@example.com", role: "admin" },
      });
    }
    if (path.endsWith(`/api/projects/${projectId}`)) {
      return route.fulfill({
        json: {
          id: projectId,
          name: "E2E Four-Studio Tower",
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
    if (path.endsWith(`/api/projects/${projectId}/scenarios`)) {
      return route.fulfill({
        json: { scenarios: [{ id: 1, project_id: projectId, name: "Main", status: "ready" }] },
      });
    }
    if (path.includes("/model-revisions/latest") || path.endsWith("/model-revisions")) {
      const comps = studios.flatMap((sid) => working[sid].components);
      const revObj = {
        id: Math.max(1, federatedHeadRev),
        project_id: projectId,
        design_scenario_id: 1,
        revision_number: Math.max(1, federatedHeadRev),
        document_json: {
          schema_version: 1,
          project_id: projectId,
          scenario_id: 1,
          project_type: "building",
          units: "metric",
          origin: { lng: 77.5946, lat: 12.9716, elevation_m: 0, heading_deg: 0 },
          generator_parameters: {},
          components: comps,
          metadata: { source: "federated" },
        },
      };
      if (path.endsWith("/model-revisions")) {
        return route.fulfill({ json: { revisions: [revObj] } });
      }
      return route.fulfill({ json: revObj });
    }
    if (path.includes(`/api/projects/${projectId}/studios/manifest`)) {
      return route.fulfill({
        json: {
          project_id: projectId,
          default_studio: "architecture",
          studios: [],
          dag_nodes: [
            { node_id: "arch_spatial_program_and_massing", studio: "architecture" },
            { node_id: "frame_topology_and_2nd_order_analysis", studio: "structural" },
            { node_id: "mepf_hvac_plumbing_fire_networks", studio: "mepf" },
            { node_id: "geotech_stratigraphy_and_fem", studio: "civil" },
          ],
          dag_edges: [
            ["arch_spatial_program_and_massing", "frame_topology_and_2nd_order_analysis"],
            ["frame_topology_and_2nd_order_analysis", "mepf_hvac_plumbing_fire_networks"],
          ],
          dirty_dag_nodes: [],
          latest_revision_id: Math.max(1, federatedHeadRev),
        },
      });
    }
    if (path.endsWith(`/api/v2/projects/${projectId}/studios/overview`)) {
      return route.fulfill({ json: buildOverview() });
    }
    if (path.endsWith(`/api/v2/projects/${projectId}/studios/presence`)) {
      return route.fulfill({ json: [] });
    }
    if (path.endsWith(`/api/v2/projects/${projectId}/studios/presence/heartbeat`)) {
      return route.fulfill({ json: [] });
    }
    if (path.endsWith(`/api/v2/projects/${projectId}/events`)) {
      return route.fulfill({
        contentType: "text/event-stream",
        body: "event: ping\ndata: {}\n\n",
      });
    }
    if (path.includes("/cad2d")) {
      if (path.endsWith("/underlay/federated")) {
        return route.fulfill({ json: { entities: [] } });
      }
      if (path.includes("/locks")) {
        return route.fulfill({ json: { locks: [] } });
      }
      if (path.endsWith("/document") || path.includes("/cad2d/document")) {
        return route.fulfill({
          json: {
            project_id: projectId,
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
      return route.fulfill({ json: {} });
    }

    const studioRunMatch = path.match(/\/api\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/run$/);
    if (studioRunMatch && method === "POST") {
      const sid = studioRunMatch[1] as StudioKey;
      working[sid].rev += 1;
      working[sid].etag = `"wip-${sid}-${working[sid].rev}"`;
      return route.fulfill({
        json: {
          studio_id: sid,
          project_id: projectId,
          scenario_id: 1,
          revision_id: Math.max(1, federatedHeadRev),
          revision_number: Math.max(1, federatedHeadRev),
          etag: working[sid].etag,
          jurisdiction: "IN",
          solver_backend: `struvocivil-${sid}-deterministic`,
          geometry_backend: "cad3d",
          readiness_state: "DETAILED",
          readiness_blockers: [],
          compliance_claim_allowed: false,
          independent_verification: {
            verifier_id: `${sid}-verifier`,
            verifier_version: "1.0.0",
            passed: true,
            global_equilibrium_residual_kn: 0,
            deltas: [],
            blockers: [],
          },
          bim_qa: { passed: true, floating_parts: 0, violations: [] },
          governance: { assumed_inputs: [], readiness_state: "DETAILED" },
          owner_summary: { safety_status_plain: "All checks passed." },
          engineer_deliverables: {},
          metrics: {},
          overlays: {},
          views_2d: [],
          schedules: [],
          dirty_dag_nodes: [],
        },
      });
    }

    const workingMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/working-model$/);
    if (workingMatch) {
      return route.fulfill({ json: buildWorkingPayload(workingMatch[1] as StudioKey) });
    }

    const historyMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/history$/);
    if (historyMatch) {
      return route.fulfill({ json: working[historyMatch[1] as StudioKey].history });
    }

    const draftMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/draft$/);
    if (draftMatch && method === "PUT") {
      const sid = draftMatch[1] as StudioKey;
      const body = req.postDataJSON() as { components?: CatalogComponentFixture[]; studio_parameters?: Record<string, unknown> };
      if (Array.isArray(body.components) && body.components.length > 0) {
        working[sid].components = body.components;
      }
      if (body.studio_parameters) {
        working[sid].params = { ...working[sid].params, ...body.studio_parameters };
      }
      working[sid].rev += 1;
      working[sid].etag = `"wip-${sid}-${working[sid].rev}"`;
      working[sid].status = "draft";
      return route.fulfill({ json: buildWorkingPayload(sid) });
    }

    const publishMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/publish$/);
    if (publishMatch && method === "POST") {
      const sid = publishMatch[1] as StudioKey;
      federatedHeadRev += 1;
      working[sid].status = "published";
      working[sid].baseFedRev = federatedHeadRev;
      working[sid].pubFedRev = federatedHeadRev;
      working[sid].hasUpstream = false;
      working[sid].upstreamSummaries = [];
      working[sid].history.unshift({
        id: working[sid].history.length + 1,
        project_id: projectId,
        studio_id: sid,
        action: "publish",
        working_revision_number: working[sid].rev,
        federated_revision_id: federatedHeadRev,
        diff_summary: { added: 1, modified: 0, removed: 0 },
        qa_passed: true,
        blocking_clash_count: 0,
        actor_id: 1,
        comment: `Published ${sid}`,
        created_at: new Date().toISOString(),
      });
      if (sid === "architecture") {
        for (const downstream of ["structural", "mepf"] as StudioKey[]) {
          working[downstream].hasUpstream = true;
          working[downstream].upstreamSummaries = [
            "Architecture published updated spaces and envelope dimensions.",
          ];
          working[downstream].revalStatus = "passed";
        }
      }
      if (sid === "mepf") {
        const duct = working.mepf.components[0];
        const beam = working.structural.components.find((c) => c.id === "str-beam-e2e-1");
        const dz = duct?.transform.position[2] ?? 0;
        const bz = beam?.transform.position[2] ?? 10;
        if (Math.abs(dz - bz) < 0.35) {
          clashIssues = [
            {
              id: 701,
              title: "STR Beam B1 × MEP Supply Duct clash",
              description: "Supply duct intersects structural frame beam B1 at z=3.15m.",
              disciplineA: "STR",
              disciplineB: "MEP",
              severity: "critical",
              status: "open",
              assignedTo: "mepf",
              componentAId: "str-beam-e2e-1",
              componentBId: "mep-duct-e2e-1",
              centroidXyz: [2.5, 0.0, 3.15],
              penetrationMm: 300,
            },
          ];
          working.mepf.revalStatus = "attention_required";
          working.mepf.proposals = [
            {
              proposal_id: "prop-lower-duct-701",
              source_studio: "structural",
              target_studio: "mepf",
              title: "Lower Supply Duct below Beam B1 soffit",
              plain_english_summary:
                "Shift Level 1 Supply Duct down to z=2.45 m so it clears the structural beam.",
              severity: "critical",
              proposed_component_patches: [
                {
                  id: "mep-duct-e2e-1",
                  transform: {
                    position: [2.5, 0.0, 2.45],
                    rotation_deg: [0, 0, 0],
                    scale: [1, 1, 1],
                  },
                },
              ],
              proposed_parameter_patches: {},
              affected_element_uids: ["mep-duct-e2e-1"],
              status: "pending",
              created_at: new Date().toISOString(),
            },
          ];
        } else {
          clashIssues = [];
          working.mepf.revalStatus = "passed";
        }
      }
      return route.fulfill({ json: buildWorkingPayload(sid) });
    }

    const pullMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/pull$/);
    if (pullMatch && method === "POST") {
      const sid = pullMatch[1] as StudioKey;
      working[sid].baseFedRev = federatedHeadRev;
      working[sid].hasUpstream = false;
      working[sid].upstreamSummaries = [];
      return route.fulfill({ json: buildWorkingPayload(sid) });
    }

    const compareMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/compare$/);
    if (compareMatch) {
      const sid = compareMatch[1] as StudioKey;
      return route.fulfill({
        json: {
          project_id: projectId,
          studio_id: sid,
          from_label: `Shared v${Math.max(1, federatedHeadRev)}`,
          to_label: `Draft v${working[sid].rev}`,
          added_count: 0,
          removed_count: 0,
          modified_count: 1,
          items: [
            {
              element_uid: working[sid].components[0]?.id ?? "el-1",
              name: working[sid].components[0]?.name ?? "Studio element",
              owner_studio: sid,
              change_type: "modified",
              transform_delta: { position: [0, 0, -0.7] },
              parameter_deltas: {},
              clash_impact_count: 0,
            },
          ],
        },
      });
    }

    const propApplyMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/proposals\/([^/]+)\/apply$/);
    if (propApplyMatch && method === "POST") {
      const sid = propApplyMatch[1] as StudioKey;
      const pid = propApplyMatch[2];
      const prop = working[sid].proposals.find((p) => p.proposal_id === pid);
      if (prop) {
        prop.status = "applied_to_draft";
        working[sid].components = [MEP_DUCT_CLEAR_FIXTURE];
        working[sid].rev += 1;
        working[sid].etag = `"wip-${sid}-${working[sid].rev}"`;
        working[sid].status = "draft";
      }
      return route.fulfill({ json: buildWorkingPayload(sid) });
    }

    const propDismissMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/proposals\/([^/]+)\/dismiss$/);
    if (propDismissMatch && method === "POST") {
      const sid = propDismissMatch[1] as StudioKey;
      const pid = propDismissMatch[2];
      const prop = working[sid].proposals.find((p) => p.proposal_id === pid);
      if (prop) prop.status = "dismissed";
      return route.fulfill({ json: buildWorkingPayload(sid) });
    }

    const approveMatch = path.match(/\/api\/v2\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)\/approve$/);
    if (approveMatch && method === "POST") {
      const sid = approveMatch[1] as StudioKey;
      working[sid].status = "approved";
      return route.fulfill({ json: buildWorkingPayload(sid) });
    }

    if (path.endsWith(`/api/projects/${projectId}/bim-coordination/summary`)) {
      return route.fulfill({ json: { issues: clashIssues } });
    }
    if (path.endsWith(`/api/projects/${projectId}/bim-coordination/run`) && method === "POST") {
      return route.fulfill({ json: { issues: clashIssues } });
    }
    const issuePatch = path.match(/\/api\/projects\/\d+\/bim-coordination\/issues\/(\d+)$/);
    if (issuePatch && method === "PATCH") {
      const iid = Number(issuePatch[1]);
      const body = req.postDataJSON() as { status: "open" | "in_review" | "resolved" };
      clashIssues = clashIssues.map((it) => (it.id === iid ? { ...it, status: body.status } : it));
      if (body.status === "resolved") {
        working.mepf.revalStatus = "passed";
      }
      return route.fulfill({ json: { id: iid, status: body.status } });
    }

    if (path.endsWith("/engineering-dossier")) {
      return route.fulfill({ json: { entries: [] } });
    }

    // Fallback role switcher header for testing RBAC in fallback mode
    const roleHeader = req.headers()["x-e2e-role"];
    if (roleHeader === "editor" || roleHeader === "owner") {
      editorModeRole = roleHeader;
    }

    return route.fulfill({ json: {} });
  });

  return {
    setRole: (role: "owner" | "editor") => {
      editorModeRole = role;
    },
  };
}

test.describe("Four-Studio Federated BIM Collaboration E2E (M6)", () => {
  test("Architecture -> Structural -> MEPF cross-studio authoring, revalidation, clash isolation, role-gated approval, export gate & workspace compat", async ({
    browser,
    request,
  }) => {
    test.setTimeout(180_000);
    const health = await request.get(`${API_URL}/health`).catch(() => null);
    const liveBackend = Boolean(health && health.ok());
    if (process.env.PLAYWRIGHT_REQUIRE_LIVE_BACKEND === "1") {
      expect(liveBackend, `Expected live backend at ${API_URL}`).toBe(true);
    }

    let projectId = 901;
    let owner: TestUser | null = null;
    let editor: TestUser | null = null;

    if (liveBackend) {
      owner = await registerUser(request, "m6-owner");
      editor = await registerUser(request, "m6-editor");
      const ownerHeaders = { Authorization: `Bearer ${owner.token}` };

      const createRes = await request.post(`${API_URL}/api/projects`, {
        headers: ownerHeaders,
        data: {
          name: `M6 Four-Studio Tower ${Date.now()}`,
          project_type: "building",
          units: "metric",
          location_name: "Bengaluru",
          center_lat: 12.9716,
          center_lng: 77.5946,
        },
      });
      expect(createRes.status()).toBe(201);
      const createdProject = (await createRes.json()) as { id: number };
      projectId = createdProject.id;

      // Invite an editor-only collaborator across all 4 studios to verify RBAC gating on Review approval
      const invRes = await request.post(`${API_URL}/api/projects/${projectId}/members`, {
        headers: ownerHeaders,
        data: {
          email: editor.email,
          role: "editor",
          allowed_studios: ["architecture", "structural", "mepf", "civil"],
        },
      });
      expect(invRes.status()).toBe(201);

      // Seed initial drafts on Structural & MEPF working models so publish tests cross-studio clash + revalidation cleanly
      const strInit = await request.get(
        `${API_URL}/api/v2/projects/${projectId}/studios/structural/working-model`,
        { headers: ownerHeaders },
      );
      expect(strInit.ok()).toBeTruthy();
      const strState = (await strInit.json()) as { working_etag: string };
      const strSave = await request.put(
        `${API_URL}/api/v2/projects/${projectId}/studios/structural/draft`,
        {
          headers: { ...ownerHeaders, "If-Match": strState.working_etag },
          data: {
            components: [STR_COL_FIXTURE, STR_BEAM_FIXTURE],
            studio_parameters: { frame_material: "rcc" },
            comment: "Seed structural frame",
          },
        },
      );
      expect(strSave.ok()).toBeTruthy();

      const mepInit = await request.get(
        `${API_URL}/api/v2/projects/${projectId}/studios/mepf/working-model`,
        { headers: ownerHeaders },
      );
      expect(mepInit.ok()).toBeTruthy();
      const mepState = (await mepInit.json()) as { working_etag: string };
      const mepSave = await request.put(
        `${API_URL}/api/v2/projects/${projectId}/studios/mepf/draft`,
        {
          headers: { ...ownerHeaders, "If-Match": mepState.working_etag },
          data: {
            components: [MEP_DUCT_CLASH_FIXTURE],
            studio_parameters: { hvac_system: "vrf" },
            comment: "Seed MEPF duct aligned with beam soffit",
          },
        },
      );
      expect(mepSave.ok()).toBeTruthy();
    }

    const ownerCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const ownerPage = await ownerCtx.newPage();
    await ownerPage.addLocatorHandler(
      ownerPage.getByRole("button", { name: "Dismiss standards update banner" }),
      async (btn) => {
        await btn.click();
      },
    );

    try {
      let fallbackHarness: Awaited<ReturnType<typeof installStatefulFallbackHarness>> | null = null;
      if (liveBackend && owner) {
        await ownerPage.addInitScript((tok: string) => {
          window.localStorage.setItem("geoai_access_token", tok);
        }, owner.token);
        if (process.env.PLAYWRIGHT_REQUIRE_LIVE_BACKEND !== "1") {
          await stubMapRuntimeConfig(ownerPage);
        }
      } else {
        fallbackHarness = await installStatefulFallbackHarness(ownerPage, projectId);
      }

      const heartbeatErrors: string[] = [];
      ownerPage.on("response", (res) => {
        if (res.url().includes("/studios/presence/heartbeat") && res.status() >= 500) {
          heartbeatErrors.push(`${res.status()} ${res.url()}`);
        }
      });
      // -----------------------------------------------------------------------
      // 1. Open Architecture Studio & verify 5-zone StudioShell + plain-English defaults + Advanced Drawer
      // -----------------------------------------------------------------------
      await waitForStudioCollabLoad(ownerPage, projectId, "architecture", () =>
        ownerPage.goto(`/projects/${projectId}/studios/architecture`),
      );
      const shell = ownerPage.getByTestId("studio-shell");
      await expect(shell).toBeVisible({ timeout: 30_000 });
      await expect(shell).toHaveAttribute("data-active-studio", "architecture");
      await expect(shell).toHaveAttribute("data-active-stage", "plan");

      await expect(ownerPage.getByTestId("studio-top-bar")).toBeVisible();
      await expect(ownerPage.getByTestId("studio-tool-rail")).toBeVisible();
      await expect(ownerPage.getByTestId("unified-studio-viewport")).toBeVisible();
      await expect(ownerPage.getByTestId("studio-stage-panel")).toBeVisible();
      await expect(ownerPage.getByTestId("studio-bottom-drawer")).toBeVisible();
      await expect(ownerPage.getByRole("button", { name: "Collapse bottom drawer" })).toHaveCount(0);

      for (const step of ["plan", "design", "analyze", "review", "deliver"] as const) {
        await expect(ownerPage.getByTestId(`workflow-step-${step}`)).toBeVisible();
      }

      // Plain-English default check: zero raw DAG/ETag/WASM/emoji clutter in default view
      const defaultText = (await shell.textContent()) ?? "";
      for (const forbidden of [
        /\bDAG\b/,
        /\bETag\b/,
        /seq\s*#/,
        /\bWASM\b/,
        /Coverage Registry/i,
        /SBC\s*kPa/,
        /\bDCR\b/,
        /BMD\s*\/\s*SFD/,
        /🔒/,
      ]) {
        expect(defaultText).not.toMatch(forbidden);
      }

      // Toggle Advanced Engineering drawer open & closed
      await ownerPage.getByTestId("studio-advanced-drawer-trigger").click();
      const advDrawer = ownerPage.getByTestId("studio-advanced-drawer");
      await expect(advDrawer).toBeVisible();
      await advDrawer.getByRole("tab", { name: "24-Node DAG" }).click();
      await advDrawer.getByRole("tab", { name: "CAD, Pipeline & Registry" }).click();
      await expect(advDrawer.getByText("Coverage Registry Inspector")).toBeVisible();
      await ownerPage.getByRole("button", { name: "Close Advanced Engineering drawer" }).click();
      await expect(advDrawer).toBeHidden();

      // -----------------------------------------------------------------------
      // 2. Author in Plan & Design (2D+3D split mode) -> Save Draft -> Publish Architecture
      // -----------------------------------------------------------------------
      const planPanel = ownerPage.getByTestId("plan-stage-panel");
      await expect(planPanel).toBeVisible();
      await planPanel
        .getByPlaceholder(/Describe your architecture goals/i)
        .fill("4-storey office building with shaded north facade and daylight core");
      const confirmButtons = planPanel.getByRole("button", { name: "Confirm", exact: true });
      const confirmCount = await confirmButtons.count();
      for (let i = 0; i < confirmCount; i += 1) {
        await confirmButtons.first().click();
      }

      // Switch to Design stage & activate 2D+3D split viewport
      await ownerPage.getByTestId("workflow-step-design").click();
      await expect(ownerPage.getByTestId("design-stage-panel")).toBeVisible();
      await ownerPage.getByTestId("viewport-mode-split_2d_3d").click();

      const viewport = ownerPage.getByTestId("unified-studio-viewport");
      await expect(viewport).toHaveAttribute("data-viewport-mode", "split_2d_3d");
      await expect(ownerPage.getByTestId("precision-cad-viewport")).toBeVisible({ timeout: 20_000 });
      await expect(ownerPage.getByTestId("arch-2d-workbench")).toBeVisible({ timeout: 20_000 });

      // Save catalog-compliant Architecture wall into working draft, then Publish from Design UI
      if (liveBackend && owner) {
        const archGet = await request.get(
          `${API_URL}/api/v2/projects/${projectId}/studios/architecture/working-model`,
          { headers: { Authorization: `Bearer ${owner.token}` } },
        );
        const archState = (await archGet.json()) as { working_etag: string };
        const archPut = await request.put(
          `${API_URL}/api/v2/projects/${projectId}/studios/architecture/draft`,
          {
            headers: {
              Authorization: `Bearer ${owner.token}`,
              "If-Match": archState.working_etag,
            },
            data: {
              components: [ARCH_WALL_FIXTURE],
              studio_parameters: { occupancy: "office", floors: 4 },
              comment: "Author North Facade Wall in Architecture draft",
            },
          },
        );
        expect(archPut.ok(), await archPut.text()).toBeTruthy();
        await waitForStudioCollabLoad(ownerPage, projectId, "architecture", () => ownerPage.reload());
        await expect(ownerPage.getByTestId("studio-shell")).toBeVisible({ timeout: 30_000 });
        await ownerPage.getByTestId("workflow-step-design").click();
        await expect(ownerPage.getByTestId("precision-cad-viewport")).toContainText("1 element", {
          timeout: 15_000,
        });
      }

      const publishWait = ownerPage.waitForResponse(
        (res) =>
          res.url().includes(`/api/v2/projects/${projectId}/studios/architecture/publish`) &&
          res.request().method() === "POST",
      );
      await ownerPage.getByTestId("design-publish-btn").click();
      const archPubRes = await publishWait;
      expect(archPubRes.ok(), await archPubRes.text()).toBeTruthy();

      // -----------------------------------------------------------------------
      // 3. Switch to Structural Studio -> verify Upstream Update & Pull -> Publish Structural
      // -----------------------------------------------------------------------
      await waitForStudioCollabLoad(ownerPage, projectId, "structural", () =>
        ownerPage.getByTestId("studio-switch-structural").click(),
      );
      await ownerPage.waitForURL(`**/projects/${projectId}/studios/structural`);
      await expect(ownerPage.getByTestId("studio-shell")).toHaveAttribute(
        "data-active-studio",
        "structural",
      );

      // Upstream update notification visible in Plan stage
      await ownerPage.getByTestId("workflow-step-plan").click();
      const pullCard = ownerPage.getByTestId("plan-pull-upstream-card");
      await expect(pullCard).toBeVisible({ timeout: 15_000 });
      const pullWait = ownerPage.waitForResponse(
        (res) =>
          res.url().includes(`/api/v2/projects/${projectId}/studios/structural/pull`) &&
          res.request().method() === "POST",
      );
      await pullCard.getByRole("button", { name: "Pull Latest Updates" }).click();
      expect((await pullWait).ok()).toBeTruthy();
      await expect(pullCard).toBeHidden();

      // Publish Structural frame (Column + Beam B1)
      await ownerPage.getByTestId("workflow-step-design").click();
      const strPubWait = ownerPage.waitForResponse(
        (res) =>
          res.url().includes(`/api/v2/projects/${projectId}/studios/structural/publish`) &&
          res.request().method() === "POST",
      );
      await ownerPage.getByTestId("design-publish-btn").click();
      expect((await strPubWait).ok()).toBeTruthy();

      // -----------------------------------------------------------------------
      // 4. Switch to MEPF Studio -> Publish intersecting Duct -> Clash Isolation + Review Flow
      // -----------------------------------------------------------------------
      await waitForStudioCollabLoad(ownerPage, projectId, "mepf", () =>
        ownerPage.getByTestId("studio-switch-mepf").click(),
      );
      await ownerPage.waitForURL(`**/projects/${projectId}/studios/mepf`);
      await expect(ownerPage.getByTestId("studio-shell")).toHaveAttribute(
        "data-active-studio",
        "mepf",
      );

      await ownerPage.getByTestId("workflow-step-design").click();
      await ownerPage.getByTestId("viewport-mode-split_2d_3d").click();
      await expect(ownerPage.getByTestId("studio-2d-workbench")).toBeVisible({ timeout: 20_000 });

      const mepPubWait = ownerPage.waitForResponse(
        (res) =>
          res.url().includes(`/api/v2/projects/${projectId}/studios/mepf/publish`) &&
          res.request().method() === "POST",
      );
      await ownerPage.getByTestId("design-publish-btn").click();
      expect((await mepPubWait).ok()).toBeTruthy();

      // Go to Review -> verify clash & click Locate in 2D / 3D for isolation
      await ownerPage.getByTestId("workflow-step-review").click();
      const reviewPanel = ownerPage.getByTestId("review-stage-panel");
      await expect(reviewPanel).toBeVisible();
      await expect(reviewPanel.getByText(/Interference & Clash Checks/)).toBeVisible();

      // Ensure clash list is loaded (run scan if async revalidation hasn't surfaced yet)
      const locateBtn = reviewPanel.getByRole("button", { name: "Locate in 2D / 3D" }).first();
      if ((await locateBtn.count()) === 0) {
        await reviewPanel.getByRole("button", { name: "Check Clashes" }).click();
      }
      await expect(locateBtn).toBeVisible({ timeout: 15_000 });
      await locateBtn.click();
      await expect(reviewPanel.getByText(/Focused on clash/)).toBeVisible();
      await expect(ownerPage.getByTestId("precision-cad-clash-focus-badge")).toBeVisible();
      await reviewPanel.getByRole("button", { name: "Clear Focus" }).click();

      // Check Revision History in Bottom Drawer
      const bottomDrawer = ownerPage.getByTestId("studio-bottom-drawer");
      await bottomDrawer.getByRole("tab", { name: /Revision History/ }).click();
      await expect(bottomDrawer.getByText("Published to Project").first()).toBeVisible({
        timeout: 10_000,
      });
      await ownerPage.getByRole("button", { name: "Collapse bottom drawer" }).click();

      // Apply AI proposal (or save a clean draft adjustment) so Draft differs from Published for visual diff
      const applyProposalBtn = reviewPanel.getByRole("button", { name: "Apply to Draft" }).first();
      if ((await applyProposalBtn.count()) > 0) {
        await reviewPanel.getByRole("button", { name: "Preview" }).first().click();
        await expect(reviewPanel.getByText(/Applying updates your draft only/)).toBeVisible();
        const applyWait = ownerPage.waitForResponse(
          (res) => res.url().includes("/proposals/") && res.url().includes("/apply"),
        );
        await applyProposalBtn.click();
        expect((await applyWait).ok()).toBeTruthy();
      } else if (liveBackend && owner) {
        const mepGet = await request.get(
          `${API_URL}/api/v2/projects/${projectId}/studios/mepf/working-model`,
          { headers: { Authorization: `Bearer ${owner.token}` } },
        );
        const mepStateDiff = (await mepGet.json()) as { working_etag: string };
        const mepDraftWait = await request.put(
          `${API_URL}/api/v2/projects/${projectId}/studios/mepf/draft`,
          {
            headers: {
              Authorization: `Bearer ${owner.token}`,
              "If-Match": mepStateDiff.working_etag,
            },
            data: {
              components: [MEP_DUCT_CLEAR_FIXTURE],
              studio_parameters: { hvac_system: "vrf" },
              comment: "Lower duct below beam soffit in draft",
            },
          },
        );
        expect(mepDraftWait.ok(), await mepDraftWait.text()).toBeTruthy();
      }

      // Compare Draft visual diff against Published revision
      await reviewPanel.getByRole("button", { name: "Compare Draft" }).click();
      await expect(reviewPanel.getByText(/added · .* updated · .* removed/)).toBeVisible({
        timeout: 15_000,
      });
      await expect(ownerPage.getByTestId("precision-cad-diff-legend")).toBeVisible();
      await reviewPanel.getByRole("button", { name: "Clear Highlight" }).click();

      // -----------------------------------------------------------------------
      // 5. Export Readiness Gate (Blocked state before clash resolution)
      // -----------------------------------------------------------------------
      await ownerPage.getByTestId("workflow-step-deliver").click();
      const deliverPanel = ownerPage.getByTestId("deliver-stage-panel");
      await expect(deliverPanel).toBeVisible();
      const blockedBanner = ownerPage.getByTestId("export-readiness-banner");
      await expect(blockedBanner).toHaveAttribute("data-ready", "false");
      await expect(blockedBanner).toContainText("Blocked — Review Required Before Final Issue");
      await expect(ownerPage.getByTestId("deliverables-zip-btn")).toBeDisabled();

      // Jump back to Review via "Fix in Review" blocker CTA if visible
      const fixInReviewBtn = deliverPanel.getByRole("button", { name: "Fix in Review" }).first();
      if ((await fixInReviewBtn.count()) > 0) {
        await fixInReviewBtn.click();
      } else {
        await ownerPage.getByTestId("workflow-step-review").click();
      }
      await expect(ownerPage.getByTestId("review-stage-panel")).toBeVisible();

      // -----------------------------------------------------------------------
      // 6. Role-Gated Approval: Editor cannot approve; Owner approves after clash resolution
      // -----------------------------------------------------------------------
      if (liveBackend && editor) {
        const editorCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
        try {
          const editorPage = await editorCtx.newPage();
          await editorPage.addLocatorHandler(
            editorPage.getByRole("button", { name: "Dismiss standards update banner" }),
            async (btn) => {
              await btn.click();
            },
          );
          await editorPage.addInitScript((tok: string) => {
            window.localStorage.setItem("geoai_access_token", tok);
          }, editor.token);
          if (process.env.PLAYWRIGHT_REQUIRE_LIVE_BACKEND !== "1") {
            await stubMapRuntimeConfig(editorPage);
          }
          await waitForStudioCollabLoad(editorPage, projectId, "mepf", () =>
            editorPage.goto(`/projects/${projectId}/studios/mepf`),
          );
          await expect(editorPage.getByTestId("studio-shell")).toBeVisible({ timeout: 30_000 });
          await editorPage.getByTestId("workflow-step-review").click();
          await expect(editorPage.getByTestId("review-approve-btn")).toBeDisabled();
          await expect(editorPage.getByTestId("review-reject-btn")).toBeDisabled();
          await expect(
            editorPage.getByText(/Only a project reviewer or owner can approve/),
          ).toBeVisible();
        } finally {
          await editorCtx.close();
        }
      } else if (fallbackHarness) {
        fallbackHarness.setRole("editor");
        await ownerPage.reload();
        await ownerPage.getByTestId("workflow-step-review").click();
        await expect(ownerPage.getByTestId("review-approve-btn")).toBeDisabled();
        await expect(ownerPage.getByTestId("review-reject-btn")).toBeDisabled();
        fallbackHarness.setRole("owner");
        await ownerPage.reload();
        await ownerPage.getByTestId("workflow-step-review").click();
      }

      // Resolve clash & republish clean non-clashing MEPF duct so ExportReadinessGate unlocks
      const resolveBtn = reviewPanel.getByRole("button", { name: "Mark Resolved" }).first();
      if ((await resolveBtn.count()) > 0) {
        await resolveBtn.click();
      }
      if (liveBackend && owner) {
        const mepGet = await request.get(
          `${API_URL}/api/v2/projects/${projectId}/studios/mepf/working-model`,
          { headers: { Authorization: `Bearer ${owner.token}` } },
        );
        const mepLatest = (await mepGet.json()) as { working_etag: string };
        const cleanDraft = await request.put(
          `${API_URL}/api/v2/projects/${projectId}/studios/mepf/draft`,
          {
            headers: {
              Authorization: `Bearer ${owner.token}`,
              "If-Match": mepLatest.working_etag,
            },
            data: {
              components: [MEP_DUCT_CLEAR_FIXTURE],
              studio_parameters: { hvac_system: "vrf" },
              comment: "Relocate duct below beam soffit",
            },
          },
        );
        expect(cleanDraft.ok()).toBeTruthy();
        const cleanState = (await cleanDraft.json()) as { working_etag: string };
        const cleanPub = await request.post(
          `${API_URL}/api/v2/projects/${projectId}/studios/mepf/publish`,
          {
            headers: {
              Authorization: `Bearer ${owner.token}`,
              "If-Match": cleanState.working_etag,
            },
            data: { comment: "Publish clash-free MEPF routing" },
          },
        );
        expect(cleanPub.ok(), await cleanPub.text()).toBeTruthy();
        await waitForStudioCollabLoad(ownerPage, projectId, "mepf", () => ownerPage.reload());
        await expect(ownerPage.getByTestId("studio-shell")).toBeVisible({ timeout: 30_000 });
        await ownerPage.getByTestId("workflow-step-review").click();
      } else {
        await ownerPage.getByTestId("workflow-step-design").click();
        const cleanPubWait = ownerPage.waitForResponse(
          (res) =>
            res.url().includes(`/api/v2/projects/${projectId}/studios/mepf/publish`) &&
            res.request().method() === "POST",
        );
        await ownerPage.getByTestId("design-publish-btn").click();
        expect((await cleanPubWait).ok()).toBeTruthy();
        await ownerPage.getByTestId("workflow-step-review").click();
      }

      // Owner approves MEPF studio
      const approveWait = ownerPage.waitForResponse(
        (res) =>
          res.url().includes(`/api/v2/projects/${projectId}/studios/mepf/approve`) &&
          res.request().method() === "POST",
      );
      await expect(ownerPage.getByTestId("review-approve-btn")).toBeEnabled({ timeout: 15_000 });
      await ownerPage.getByTestId("review-approve-btn").click();
      expect((await approveWait).ok()).toBeTruthy();

      // -----------------------------------------------------------------------
      // 7. Deliver: Ready for Issue unlocked + Shared Project Tools + /workspace?studio=mepf compat
      // -----------------------------------------------------------------------
      await ownerPage.getByTestId("workflow-step-deliver").click();
      const readyBanner = ownerPage.getByTestId("export-readiness-banner");
      await expect(readyBanner).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
      await expect(readyBanner).toContainText("Ready for Issue");
      await expect(ownerPage.getByTestId("deliverables-zip-btn")).toBeEnabled();

      for (const expectedHref of [
        `/projects/${projectId}/estimate`,
        `/projects/${projectId}/cost`,
        `/projects/${projectId}/timeline`,
        `/projects/${projectId}/scenarios`,
        `/projects/${projectId}/report`,
      ]) {
        await expect(deliverPanel.locator(`a[href="${expectedHref}"]`)).toBeVisible();
      }

      // Backward compatibility: /projects/{id}/workspace?studio=mepf
      await ownerPage.goto(`/projects/${projectId}/workspace?studio=mepf`);
      await expect(ownerPage.getByTestId("studio-shell")).toBeVisible({ timeout: 30_000 });
      await expect(ownerPage.getByTestId("studio-shell")).toHaveAttribute(
        "data-active-studio",
        "mepf",
      );
      expect(heartbeatErrors).toEqual([]);
    } finally {
      await ownerCtx.close();
    }
  });
});
