// TEST COMPOSITION PROPOSED — NOT EXECUTED — NOT QUALIFIED.
// Actual HTTP proposal using existing Playwright; no page/browser or webServer.
import { test, expect, type APIRequestContext, type APIResponse } from "@playwright/test";
import { compareDocuments, sameSavedDocument } from "../lib/revision-comparison";
import { verifySpecialistCandidate, type SpecialistCandidate } from "../lib/specialist-preview";
import type { EditableModelDocument, ModelRevision } from "../lib/types";

throw new Error("REVIEW_ONLY_HTTP_COMPOSITION_AND_RUNTIME_RECEIPT_NOT_ADMITTED");

type Receipt = {
  runId: string; projectA: number; projectB: number; scenarioA: number; scenarioB: number;
  selectionVersion: string; profileVersion: string; sourceDocument: EditableModelDocument;
  projectCreationEvidenceReference: string; expiresUtc: string;
};
type Witness = {
  // Must use independent real PostgreSQL connections; never mock these results.
  countRevisions(project: number, scenario: number): Promise<number>;
  inspectRevision(id: number): Promise<{ document: EditableModelDocument; documentSHA256: string }>;
  // Must compare admitted fixture-table/file/job snapshots, not just row counts.
  snapshotEffects(): Promise<string>;
  assertNoPreviewPersistence(snapshotId: string): Promise<void>;
};
type Inputs = { receipt: Receipt; tokens: { ownerA: string; ownerB: string }; sql: Witness };
function admittedInputs(): Inputs {
  // Intentionally no disk/env token discovery or truthy-flag activation.
  throw new Error("BLOCKED: reviewed runtime receipt, synthetic token delivery and real SQL witness interfaces missing");
}
function reverseObjectKeys(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(reverseObjectKeys);
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).reverse().map(([k,v]) => [k, reverseObjectKeys(v)]));
  return value;
}
async function json(response: APIResponse, status = 200) {
  expect(response.status(), "HTTP status only; never log raw response secrets").toBe(status);
  return response.json();
}

test("proposed C03-C11 real HTTP/SQL lane; C00-C02 are external provisioning, C05 remains blocked", async ({ playwright }, info) => {
  const { receipt: f, tokens, sql } = admittedInputs();
  expect(f.projectCreationEvidenceReference).toBeTruthy(); // External C01 witness, not recreated here.
  expect(f.runId).toMatch(/^[a-f0-9]{32}$/);
  for (const id of [f.projectA, f.projectB, f.scenarioA, f.scenarioB]) expect(Number.isSafeInteger(id) && id > 0).toBe(true);
  expect(f.sourceDocument.project_id).toBe(f.projectA);
  expect(f.sourceDocument.scenario_id).toBe(f.scenarioA);
  expect(f.sourceDocument.units).toBe("metric");
  for (const token of [tokens.ownerA, tokens.ownerB]) expect(token).toMatch(/^[a-f0-9]{64}$/);
  expect(tokens.ownerA).not.toBe(tokens.ownerB);
  const origin = "http://127.0.0.1:18002";
  const project = `/api/projects/${f.projectA}`;
  const revisions = `${project}/scenarios/${f.scenarioA}/model-revisions`;
  const allowed = new Set([project, `/api/projects/${f.projectB}`, `${project}/scenarios`,
    `${project}/scenarios/${f.scenarioA}`, revisions, `${revisions}/latest`,
    `${project}/specialist-proposals/validate`, `${project}/specialist-proposals`, `${project}/proposals/approve`]);
  const contexts: APIRequestContext[] = [];
  const create = async (token?: string) => {
    const c = await playwright.request.newContext({ baseURL: origin, timeout: 15000,
      extraHTTPHeaders: token ? { Authorization: `Bearer ${token}` } : {} });
    contexts.push(c); return c;
  };
  const request = async (client: APIRequestContext, method: "GET" | "POST", path: string, data?: unknown) => {
    expect(Date.now()).toBeLessThan(Date.parse(f.expiresUtc));
    if (!allowed.has(path)) throw new Error("UNAPPROVED_TEST_REQUEST");
    // No redirects, retries, query destinations, proxy discovery or arbitrary URLs.
    return client.fetch(path, { method, data, maxRedirects: 0, maxRetries: 0 });
  };
  try {
    const a = await create(tokens.ownerA), competingA = await create(tokens.ownerA), b = await create(tokens.ownerB), anonymous = await create();
    await json(await request(a, "GET", project));
    await json(await request(b, "GET", project), 404);
    await json(await request(anonymous, "GET", project), 401);
    await json(await request(a, "GET", `${project}/scenarios/${f.scenarioA}`));
    expect(await sql.countRevisions(f.projectA, f.scenarioA)).toBe(0);
    const source: ModelRevision = await json(await request(a, "POST", revisions,
      { base_revision_id: null, document: f.sourceDocument, source: "manual_edit" }));
    expect(source.project_id).toBe(f.projectA); expect(source.scenario_id).toBe(f.scenarioA);
    expect(source.revision_number).toBe(1); expect(sameSavedDocument(f.sourceDocument, source.document)).toBe(true);
    const sourcePath = `${revisions}/${source.id}`; allowed.add(sourcePath);
    const input = { client_request_id: `manual-${f.runId}`, scenario_id: f.scenarioA, source_revision_id: source.id,
      site_selection_version_id: f.selectionVersion, site_profile_version_id: f.profileVersion,
      title: "Synthetic manual boxes", units: "mm", boxes: [{ id: "box-1", role: "BOX", dimensions: [300,400,3000], center: [5000,0,1500], heading_deg: 0 }] };
    const validationBaseline = await sql.snapshotEffects();
    const review = await json(await request(a, "POST", `${project}/specialist-proposals/validate`, input));
    expect(review.persisted).toBe(false); expect(review.source_revision_id).toBe(source.id);
    await sql.assertNoPreviewPersistence(validationBaseline);
    const created = await json(await request(a, "POST", `${project}/specialist-proposals`, { ...input, review_hash: review.review_hash }));
    expect(created.model_persisted).toBe(false);
    expect(await sql.countRevisions(f.projectA, f.scenarioA)).toBe(1);
    const p = created.proposal;
    const previewPath = `${project}/proposals/versions/${encodeURIComponent(p.id)}/draft-preview`;
    allowed.add(previewPath);
    const binding = { scenario_id: f.scenarioA, source_revision_id: source.id,
      proposal_hash: p.contentHash, dependency_hash: p.dependencyHash, validation_hash: p.validationHash, require_approved: false };
    const previewBaseline = await sql.snapshotEffects();
    const raw: SpecialistCandidate = await json(await request(a, "POST", previewPath, binding));
    const candidate = verifySpecialistCandidate(raw, source.document!, source.id, p.id, binding);
    await sql.assertNoPreviewPersistence(previewBaseline);
    expect([403,409]).toContain((await request(a, "POST", previewPath, { ...binding, require_approved: true })).status());
    expect((await request(b, "POST", previewPath, binding)).status()).toBe(404);
    await json(await request(a, "POST", `${project}/proposals/approve`, candidate.approval));
    const approved = verifySpecialistCandidate(await json(await request(a, "POST", previewPath, { ...binding, require_approved: true })), source.document!, source.id, p.id, binding);
    expect(approved.candidate_id).toBe(candidate.candidate_id);
    expect(sameSavedDocument(candidate.candidate_document, approved.candidate_document)).toBe(true);
    expect(await sql.countRevisions(f.projectA, f.scenarioA)).toBe(1);

    // C05 is NOT performed: API-only candidate submission is not frontend Apply.
    // Execution approval must explicitly permit this API precondition/persistence test.
    const saved: ModelRevision = await json(await request(a, "POST", revisions, {
      base_revision_id: source.id, document: candidate.candidate_document, source: "ai_edit", specialist_preview: candidate.binding,
    }));
    expect(saved.id).not.toBe(source.id); expect(saved.revision_number).toBe(2);
    expect(sameSavedDocument(candidate.candidate_document, saved.document)).toBe(true);
    const savedPath = `${revisions}/${saved.id}`; allowed.add(savedPath);
    const reread: ModelRevision = await json(await request(competingA, "GET", savedPath));
    expect(sameSavedDocument(candidate.candidate_document, reread.document)).toBe(true);
    const witness = await sql.inspectRevision(saved.id);
    expect(sameSavedDocument(candidate.candidate_document, witness.document)).toBe(true);
    expect(witness.documentSHA256).toMatch(/^[a-f0-9]{64}$/);
    const doc = reread.document!;
    const reordered = reverseObjectKeys(doc) as EditableModelDocument;
    expect(compareDocuments(doc, reordered).every(c => c.status === "UNCHANGED")).toBe(true);
    const changed = structuredClone(doc), box = changed.components.find(c => c.geometry.kind === "box")!;
    if (box.geometry.kind !== "box") throw Error("Missing synthetic box");
    box.geometry.size = [...box.geometry.size].reverse() as [number,number,number];
    expect(compareDocuments(doc, changed).some(c => c.geometryChanged)).toBe(true);
    const numeric = structuredClone(doc), numericBox = numeric.components.find(c => c.id === box.id)!;
    if (numericBox.geometry.kind !== "box") throw Error("Missing synthetic box");
    numericBox.geometry.size[0] += 0.000001;
    expect(compareDocuments(doc, numeric).some(c => c.status === "MODIFIED" && c.geometryChanged)).toBe(true);
    const one = structuredClone(doc), two = structuredClone(doc);
    one.components[0].name = "SYNTHETIC concurrent A"; two.components[0].name = "SYNTHETIC concurrent B";
    const race = await Promise.all([request(a, "POST", revisions, { base_revision_id: saved.id, document: one, source: "manual_edit" }),
      request(competingA, "POST", revisions, { base_revision_id: saved.id, document: two, source: "manual_edit" })]);
    expect(race.map(r => r.status()).sort()).toEqual([200,409]);
    expect(await sql.countRevisions(f.projectA, f.scenarioA)).toBe(3);
    expect((await request(a, "POST", revisions, { base_revision_id: saved.id, document: one, source: "manual_edit" })).status()).toBe(409);
    expect((await request(b, "GET", savedPath)).status()).toBe(404);
    expect((await request(a, "POST", previewPath, { ...binding, scenario_id: f.scenarioB })).status()).toBe(409);
    const old: ModelRevision = await json(await request(a, "GET", sourcePath));
    expect(sameSavedDocument(f.sourceDocument, old.document)).toBe(true);
    const pdfPath = `${project}/exports/pdf?mode=exact_revision&scenario_id=${f.scenarioA}&revision_id=${saved.id}`;
    allowed.add(pdfPath);
    const pdf = await request(a, "GET", pdfPath); expect(pdf.status()).toBe(200);
    const headers = pdf.headers();
    expect(headers["x-struvo-report-mode"]).toBe("exact_revision");
    expect(headers["x-struvo-project-id"]).toBe(String(f.projectA));
    expect(headers["x-struvo-scenario-id"]).toBe(String(f.scenarioA));
    expect(headers["x-struvo-revision-id"]).toBe(String(saved.id));
    expect(headers["x-struvo-document-sha256"]).toBe(witness.documentSHA256);
    expect(headers["content-type"]).toMatch(/^application\/pdf/);
    expect((await pdf.body()).subarray(0,5).toString("ascii")).toBe("%PDF-");
    expect((await request(b, "GET", pdfPath)).status()).toBe(404);
    const mismatchedPdf = `${project}/exports/pdf?mode=exact_revision&scenario_id=${f.scenarioB}&revision_id=${saved.id}`;
    allowed.add(mismatchedPdf);
    expect((await request(a, "GET", mismatchedPdf)).status()).toBe(404);
    const invalidPdf = `${project}/exports/pdf?mode=exact_revision&scenario_id=${f.scenarioA}&revision_id=0`;
    allowed.add(invalidPdf);
    expect((await request(a, "GET", invalidPdf)).status()).toBe(422);
    await info.attach("api-scope.json", { contentType: "application/json", body: JSON.stringify({
      runId: f.runId, identityVerification: "MOCKED_SYNTHETIC_ONLY", browserApply: "NOT_PERFORMED_C05_BLOCKED",
      pdfContentInspection: "UNQUALIFIED_PENDING_ADMITTED_READER", restartRecovery: "NOT_PERFORMED",
      status: "PARTIAL_API_ASSERTIONS_ONLY_NOT_COMPLETE_ACCEPTANCE",
    }) });
  } finally {
    const disposal = await Promise.allSettled(contexts.map(context => context.dispose()));
    if (disposal.some(result => result.status === "rejected")) throw Error("OWNED_REQUEST_CONTEXT_CLEANUP_FAILED");
    // No DROP, deletion, server stop, reset, automatic retry or record cleanup.
  }
});
