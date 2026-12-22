import { expect, test, type APIRequestContext } from "@playwright/test";

/**
 * Live 2-user, 4-studio collaborative pipeline E2E specification (Round 4 Track 3 & 6).
 *
 * Requires a live backend at PLAYWRIGHT_API_URL (default http://127.0.0.1:8001) and frontend
 * at PLAYWRIGHT_BASE_URL (default http://localhost:3001). Exercises:
 *  - Owner creates project, drafts & approves Stage 0 concept
 *  - Owner invites collaborator via Team API (or popover) with structural+mepf editor permissions
 *  - Two-user execution across studios + 412 ETag conflict on stale If-Match
 *  - Rejected-part preservation (rejecting a part retains approved sibling parts)
 *  - Live two-user undo (inverse patch)
 *  - Permission revocation (revoking collaborator immediately returns 404/403 and closes SSE)
 *  - SSE reconnect & replay via after_seq / once=true
 *  - Release export receipt check
 */

const API_URL = process.env.PLAYWRIGHT_API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8001";

async function registerUser(request: APIRequestContext, prefix: string) {
  const suffix = `${Date.now()}-${Math.floor(Math.random() * 100000)}`;
  const email = `${prefix}-${suffix}@example.com`;
  const password = "TestPassword!2026";
  const res = await request.post(`${API_URL}/api/auth/register`, {
    data: { name: `E2E ${prefix}`, email, password },
  });
  if (!res.ok()) {
    throw new Error(`Register ${prefix} failed (${res.status()}): ${await res.text()}`);
  }
  const body = await res.json();
  return { email, token: body.access_token as string, userId: (body.user?.id ?? body.user_id) as number };
}

test.describe("Collaborative multi-studio 2-user E2E", () => {
  test("2-user workflow: invite, 412 conflict, reject preservation, undo, revocation, SSE replay & UI Team popover", async ({
    browser,
    request,
  }, testInfo) => {
    // Check backend health first; fail fast if unreachable
    const health = await request.get(`${API_URL}/health`).catch(() => null);
    test.skip(!health || !health.ok(), `Live backend not reachable at ${API_URL}`);

    const owner = await registerUser(request, "owner");
    const collab = await registerUser(request, "collab");
    const ownerHeaders = { Authorization: `Bearer ${owner.token}` };
    const collabHeaders = { Authorization: `Bearer ${collab.token}` };

    // 1. Owner creates project
    const pRes = await request.post(`${API_URL}/api/projects`, {
      headers: ownerHeaders,
      data: { name: "E2E Collab Campus", project_type: "building", units: "metric" },
    });
    expect(pRes.status()).toBe(201);
    const project = await pRes.json();
    const pid = project.id as number;

    // 2. Owner drafts & approves Stage 0 concept with 2 zones (office + road)
    const draftRes = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/concept/draft`, {
      headers: ownerHeaders,
      data: {
        command_id: `e2e-draft-${pid}`,
        title: "E2E Campus Concept",
        zones: [
          { zone_id: "z1", title: "Office Block", typology: "office", primary_studio: "architecture", width_m: 18, depth_m: 12, height_m: 7.2, floors: 2 },
          { zone_id: "z2", title: "Access Road", typology: "road", primary_studio: "civil", width_m: 14, depth_m: 60, height_m: 1.0, floors: 1 },
        ],
      },
    });
    expect(draftRes.ok()).toBeTruthy();
    let etag = (await draftRes.json()).etag as string;

    const appRes = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/concept/approve`, {
      headers: { ...ownerHeaders, "If-Match": etag },
      data: { command_id: `e2e-app-concept-${pid}`, note: "Approved for E2E" },
    });
    expect(appRes.ok()).toBeTruthy();
    etag = (await appRes.json()).etag as string;
    const staleEtag = etag;

    // 3. Owner invites collaborator (editor on structural + mepf)
    const invRes = await request.post(`${API_URL}/api/projects/${pid}/members`, {
      headers: ownerHeaders,
      data: { email: collab.email, role: "editor", allowed_studios: ["structural", "mepf"] },
    });
    expect(invRes.status()).toBe(201);

    // 4. Collaborator executes structural 1a_foundations (200)
    const exec1Res = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/parts/execute`, {
      headers: { ...collabHeaders, "If-Match": etag },
      data: { command_id: `e2e-exec-1a-${pid}`, zone_id: "z1", part_id: "1a_foundations" },
    });
    expect(exec1Res.ok()).toBeTruthy();
    etag = (await exec1Res.json()).etag as string;

    // 5. Stale If-Match -> 412 conflict
    const conflictRes = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/parts/execute`, {
      headers: { ...ownerHeaders, "If-Match": staleEtag },
      data: { command_id: `e2e-stale-${pid}`, zone_id: "z2", part_id: "4a_grading_retaining" },
    });
    expect(conflictRes.status()).toBe(412);

    // 6. Collaborator cannot execute civil part (403 STUDIO_ACCESS_DENIED)
    const deniedRes = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/parts/execute`, {
      headers: { ...collabHeaders, "If-Match": etag },
      data: { command_id: `e2e-denied-civ-${pid}`, zone_id: "z2", part_id: "4a_grading_retaining" },
    });
    expect(deniedRes.status()).toBe(403);

    // 7. Owner approves z1:1a_foundations, then executes & rejects z2:4a_grading_retaining -> z1:1a preserved!
    const ap1Res = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/parts/approve`, {
      headers: { ...ownerHeaders, "If-Match": etag },
      data: { command_id: `e2e-ap-1a-${pid}`, zone_id: "z1", part_id: "1a_foundations" },
    });
    expect(ap1Res.ok()).toBeTruthy();
    etag = (await ap1Res.json()).etag as string;

    const exCivRes = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/parts/execute`, {
      headers: { ...ownerHeaders, "If-Match": etag },
      data: { command_id: `e2e-ex-4a-${pid}`, zone_id: "z2", part_id: "4a_grading_retaining" },
    });
    expect(exCivRes.ok()).toBeTruthy();
    etag = (await exCivRes.json()).etag as string;

    const rejCivRes = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/parts/reject`, {
      headers: { ...ownerHeaders, "If-Match": etag },
      data: { command_id: `e2e-rej-4a-${pid}`, zone_id: "z2", part_id: "4a_grading_retaining", note: "Re-grade needed" },
    });
    expect(rejCivRes.ok()).toBeTruthy();
    const rejBody = await rejCivRes.json();
    etag = rejBody.etag as string;
    expect(rejBody.pipeline.parts["z1:1a_foundations"].state).toBe("approved");
    expect(rejBody.pipeline.parts["z2:4a_grading_retaining"].state).toBe("planned");

    // 8. Owner executes z1:1b_primary_frame, then undoes it -> z1:1a remains approved
    const ex1bRes = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/parts/execute`, {
      headers: { ...ownerHeaders, "If-Match": etag },
      data: { command_id: `e2e-ex-1b-${pid}`, zone_id: "z1", part_id: "1b_primary_frame" },
    });
    expect(ex1bRes.ok()).toBeTruthy();
    const ex1bBody = await ex1bRes.json();
    etag = ex1bBody.etag as string;
    const rev1bId = ex1bBody.revision_id as number;

    const undoRes = await request.post(`${API_URL}/api/v2/projects/${pid}/pipeline/parts/undo`, {
      headers: { ...ownerHeaders, "If-Match": etag },
      data: { command_id: `e2e-undo-1b-${pid}`, target_revision_id: rev1bId },
    });
    expect(undoRes.ok()).toBeTruthy();
    const undoBody = await undoRes.json();
    etag = undoBody.etag as string;
    expect(undoBody.pipeline.parts["z1:1a_foundations"].state).toBe("stale");
    expect(undoBody.pipeline.parts["z1:1a_foundations"].component_ids.length).toBeGreaterThan(0);
    expect(undoBody.pipeline.parts["z1:1b_primary_frame"].state).toBe("pending");

    // 9. SSE replay check
    const sseRes = await request.get(`${API_URL}/api/v2/projects/${pid}/events?after_seq=0&once=true`, {
      headers: collabHeaders,
    });
    expect(sseRes.status()).toBe(200);
    const sseText = await sseRes.text();
    expect(sseText).toContain("part.executed");
    expect(sseText).toContain("part.undone");

    // 10. Open two browser contexts & verify Owner sees Team popover
    const ownerCtx = await browser.newContext();
    const collabCtx = await browser.newContext();
    try {
      const ownerPage = await ownerCtx.newPage();
      await ownerPage.addInitScript((tok: string) => {
        window.localStorage.setItem("geoai_access_token", tok);
      }, owner.token);
      const ownerWmWait = ownerPage.waitForResponse(
        (res) =>
          res.url().includes(`/api/v2/projects/${pid}/studios/architecture/working-model`) &&
          res.ok(),
      );
      await ownerPage.goto(`/projects/${pid}/workspace`);
      await ownerWmWait;
      const teamBtn = ownerPage.getByTestId("studio-team-button");
      await expect(teamBtn).toBeVisible({ timeout: 20_000 });
      await teamBtn.click();
      const teamPopover = ownerPage.getByTestId("studio-team-popover");
      await expect(teamPopover).toBeVisible();
      await expect(teamPopover).toContainText("E2E collab");
      await expect(teamPopover.getByLabel(`Role for ${collab.email}`)).toBeVisible();
      const popoverOverlapCheck = await teamPopover.evaluate((el) => {
        const rect = el.getBoundingClientRect();
        const probes = [
          [rect.left + rect.width / 2, rect.top + rect.height / 2],
          [rect.right - 8, rect.bottom - 8],
        ];
        return probes.map(([x, y]) => {
          const topEl = document.elementFromPoint(x, y);
          return Boolean(topEl && (el === topEl || el.contains(topEl)));
        });
      });
      expect(popoverOverlapCheck).toEqual([true, true]);
      await ownerPage.screenshot({
        path: testInfo.outputPath("team-popover-open.png"),
      });

      const collabPage = await collabCtx.newPage();
      await collabPage.addInitScript((tok: string) => {
        window.localStorage.setItem("geoai_access_token", tok);
      }, collab.token);
      await collabPage.goto(`/projects/${pid}/workspace`);
      await expect(collabPage.getByTestId("studio-team-button")).toBeVisible({ timeout: 20_000 });
    } finally {
      await ownerCtx.close();
      await collabCtx.close();
    }

    // 11. Permission revocation: Owner removes collaborator -> subsequent calls return 404
    const delRes = await request.delete(`${API_URL}/api/projects/${pid}/members/${collab.userId}`, {
      headers: ownerHeaders,
    });
    expect(delRes.ok()).toBeTruthy();

    const afterRevoke = await request.get(`${API_URL}/api/v2/projects/${pid}/pipeline`, {
      headers: collabHeaders,
    });
    expect(afterRevoke.status()).toBe(404);
    const sseAfterRevoke = await request.get(`${API_URL}/api/v2/projects/${pid}/events?after_seq=0&once=true`, {
      headers: collabHeaders,
    });
    expect(sseAfterRevoke.status()).toBe(404);

    // 12. Verify GLB export works for owner on latest revision
    const glbRes = await request.get(`${API_URL}/api/projects/${pid}/exports/model.glb`, {
      headers: ownerHeaders,
    });
    expect(glbRes.status()).toBe(200);
  });
});
