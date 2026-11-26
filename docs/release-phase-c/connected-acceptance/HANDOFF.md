# Connected synthetic acceptance — single reviewer handoff

26 October 2026. **PREPARED; UNEXECUTED; NOT AUTHORIZED FOR RUNTIME.** No product source, fixtures, existing manifests, historical approvals or gates changed. SCENARIOS.json is the deterministic case/input plan, not manufactured output. verification.json records source-only checks and hashes.

## What can actually be reused

| Existing input | Reuse | Limit / admission decision |
| --- | --- | --- |
| backend/tests/conftest.py; test_model_revisions.py | Actual route calls through FastAPI TestClient; synthetic geometry conversion, initial/base Save, 409 conflicts, immutable history | TestClient is in-process ASGI, not a live TCP server. sqlite:// + StaticPool shares one in-memory connection/session; not durable storage/restart or PostgreSQL concurrency proof. conftest imports app.main and app.db.session before applying get_db override. NOT approved to execute as-is. |
| backend/tests/test_site_workspace.py | Synthetic selection geometry/schema and current profile relationships; two-owner patterns | site_db is fixture setup, not account/project creation acceptance. profile() can invoke retrieval; do not call unmodified or treat synthetic profiles as authoritative terrain. |
| backend/tests/test_auth_ownership.py | Ownership-denial case concepts | Imports global SessionLocal/app and creates TestClient at module scope; uses generated legacy JWTs and toggles auth settings. NOT an approved real-auth or isolated-store driver. Do not import it for fixtures. |
| docs/release-phase-c/master-completion/test_specialist_draft_preview.py, test_specialist_authoring.py, test_revision_report.py | Read-only/persistence contracts, manual dimensions, candidate binding, PDF snapshot/digest assertions | Source bodies use mocked rows/transactions. Guarded runners forbid engines/network. Do not replace their mocks and claim a qualified application test. |
| frontend/lib/specialist-authoring.test-fixture.ts, specialist-preview.test-fixture.ts | Synthetic input shapes, expected mm-to-m conversion, append-only/UNVALIDATED concepts | Fake hashes, fixed IDs, fabricated approvals and review results are ONLY mock data. Never submit those outputs as genuine server evidence. Server must produce real hashes/IDs. |
| frontend/hooks/useEditableModelEditor*.test.tsx; components/workspace/SpecialistDraftWorkflow.test.tsx; SpecialistProposalAuthor.test.tsx | Existing connected React hook/components and explicit Preview/review/Apply/Save assertions | Mock APIs and synthetic renderer events; no browser, real rendering, HTTP or SQL durability. Retain as guarded regression evidence. |
| frontend/lib/revision-comparison.test.ts; RevisionsPanel.test.tsx | Exact reorder/no-mutation/array/numeric comparison checks | Latest recorded workflow suite: 278 unique passes, 0 failures. Not rerun for unchanged source. Apply assertions to actual reread documents in future acceptance. |
| frontend/components/project-results/RevisionReportExport.test.tsx; lib/report-export.test.ts | Exact-mode requests, response identity/header checks, no latest fallback and cancellation | Mock transport; actual PDF bytes and persistence still need real acceptance. |
| Installed Playwright test runner / APIRequestContext; existing httpx/TestClient dependency in backend requirements | Smallest future real-HTTP driver is the existing Playwright runner using request fixtures/APIRequestContext, without page/browser launch. Backend pytest/TestClient remains useful for a separately qualified in-process lane. | No complete current spec implements the new chain over a qualified real server/database. Tools/versions/native dependencies still require admission. Do not start a browser merely to issue API requests. |
| frontend/e2e/ai3d-workspace-acceptance.spec.ts and platform-workspace-acceptance.spec.ts | Selector/navigation ideas only | Legacy /build persists before the new explicit Apply/Save sequence; assumptions/selectors differ. Not the correct executable acceptance for this workflow. |
| frontend/browser-acceptance-prep | Existing unchanged desktop homepage-only preparation | UNEXECUTED/UNAPPROVED; its deny policy intentionally forbids project/API writes. Do not broaden it or claim homepage tests cover project editing. |
| backend/scripts/create_*_workspace_fixture.py and serve_workspace_review_local.py | Reviewed historical patterns only | Reviewed platform script imports SessionLocal/settings/tests, requires mock provider and mutates settings; old server imports another launcher. Not admitted clean protected-startup/provisioning entrypoints. No historical fixture script is selected for execution. |

No new API, app factory, persistence layer, auth override, browser runner or test driver was added. A partial new driver with unqualified setup/auth would not close the missing integration boundary. The minimum missing test addition is one APIRequestContext spec consuming an independently admitted provisioning receipt and actual server responses. Prepare that only after its explicit test-composition/auth/store contracts are chosen; do not invent an operational command for a nonexistent spec now.

## Source trace and the important setup limitations

1. NewProjectDialog → POST /api/projects → get_current_user/get_owned_project. Project creation returns 201 and records a project.create usage event in the selected store. New synthetic accounting writes are expected in that store only; original accounting is never a test target.
2. useProjectData → existing scenario reads. The reviewed POST /design/generate creates a scenario AND queues a generation job. There is no reviewed plain create-scenario endpoint for this acceptance. Do not call generation to prepare fixtures or claim an ORM-provisioned scenario proves scenario-creation UI.
3. PersistentAssistant → SpecialistProposalAuthor → /specialist-proposals/validate and /specialist-proposals; saved current selection/profile and exact scenario/source revision are required. Validation is nonpersisting; explicit proposal creation stores proposal/conversation/source metadata, not a model revision.
4. ProposalReview → useEditableModelEditor.previewSpecialist → /proposals/versions/{id}/draft-preview. Existing candidate assembly is nonpersisting with no_autoflush and exact source/current hashes. Backend returns candidate identity and approval contract.
5. AiEditReview → actual renderer confirmation plus engineer checkbox → applySpecialist. Approval route and approved-preview recheck happen before local commit. There is no server Apply endpoint to invent: Apply is a frontend transaction. An API-only run can test approval and candidate persistence preconditions, not prove that the real UI performed Apply.
6. Explicit Save → POST /scenarios/{id}/model-revisions. Owner/project/scenario checks, project lock, latest base and specialist candidate binding remain. Response is checked against the submitted document and advancing revision. Reopen uses exact/latest reads; compare fetches immutable saved documents and never persists them.
7. exact_revision PDF → verified owner, scenario/revision row, detached snapshot, sorted-json-utf8-v1 digest → limited saved-model PDF. Exact response metadata is checked by frontend. No latest result, engineering approval or mutable calculation is silently included.

**Protected runtime cannot currently be admitted through a configuration toggle.** startup_security.enforce_qualified_dependencies unconditionally rejects protected startup with independent verifier/private-GCS/durable-assistant/limiter/identity qualification blockers. db.session resolves its engine at import; development PostgreSQL failure can fall back to the original development store. main.lifespan calls init_db, whose development path can migrate/create/seed. A get_db override applied after import is too late. Alembic env.py imports settings/models, so it also requires a reviewed configuration/import boundary before use. Do not switch to development, disable auth, monkeypatch startup or remove lifespan to manufacture acceptance.

## Deterministic scenario and receipt contract

Execute C00–C12 in SCENARIOS.json only after their individual gates are accepted. Treat the chain as three different evidence lanes:
- A: existing guarded React/source contracts (recorded, mocked, no original data).
- B: future real TCP HTTP + real disposable SQL + real application route/services/PDF generation, with an explicitly qualified identity policy. No mocked request transport/storage/generator responses. If a test-only identity verifier is separately approved, label identity verification MOCKED and test actual ownership independently; never call it Firebase acceptance. No such test-only composition or override is authorized/implemented here.
- C: later existing frontend/browser/rendering workflow with real context, actual candidate preview, reviewed Apply and Save. A real HTTP candidate does not constitute a renderer receipt. Do not forge the geoai:specialist-preview-rendered event.

Before B, independently reviewed provisioning must provide new-only OWNER_A/B, project/scenario/profile/selection linkage, initial source model and migrations. Use actual response IDs and returned hashes. Fixed numbers from unit fixtures are illustrative, never discovered records. The source box is 0.3 x 0.4 x 3 m at [0,0,1.5]; the proposed mm inputs must yield 0.3 x 0.4 x 3 m at [5,0,1.5]. This is unit/geometry validation only, not a structural calculation.

Capture a sanitized run receipt with run ID; admitted source/tool/schema/store identifiers; actual synthetic identity aliases and returned object IDs; transaction/request correlation IDs; before/after row counts by approved synthetic tables; source/candidate/saved document hashes; assertions; UTC times; exit/status; and independent dispositions. Do not include bearer tokens, raw credentials, DSNs, full environment, private prompts or profiles. Proposal creation intentionally adds synthetic conversation/source metadata; initial empty counts need not stay zero after approved actions. Preview alone must not create rows/files/jobs. Isolated project/export usage and denial-audit events must be explicitly allowlisted; no paid inference or solver activity.

Fresh-session reread is not crash recovery. Separately approve a bounded test-owned backend stop/restart and database recovery procedure if restart durability is claimed. Do not restart the normal website. For concurrency, use independent requests/connections and a recorded rendezvous; one acceptance and one 409 are required for a shared base, not merely two sequential requests.

## Fresh database/storage setup — plan only

Proposed database namespace: struvocivil_acceptance_<32-lowercase-hex-run-id>. Proposed guest data root: C:\StruvoConnectedAcceptance\<run-id>\data. These are proposed NEW guest-only names, not existing resources. No directories/databases/users were provisioned.

1. Independent operator qualifies the guest/process tree and proves absence of original mounts, host profiles, private files, default stores, credential sources and unapproved network access using approved synthetic evidence only. Existing H01-H11 and M01-M04 apply; V2 helper compilation does not satisfy them. This task performs no commissioning.
2. Admit an already installed/approved local PostgreSQL/PostGIS runtime, tools, TLS/network policy and resource capacity, or record BLOCKED. Do not silently substitute SQLite, assume an uninstalled service, open host ports, install drivers or create cloud resources. SQLite StaticPool can support only explicitly limited local test claims, not protected staging.
3. DBA creates only the new database and separate migration/runtime/link-approval roles. Runtime cannot create/drop schema or transfer ownership. Revoke public access, use correct FK/unique/PK/migration contracts, and validate role grants. Application tables start empty; explicit synthetic identity provisioning is a separate audited setup step. No development import, demo account, test seed on ordinary startup or auto user creation.
4. Admit exact new private object/storage namespace, shared limiting and durable assistant stores required by unchanged startup. No local or memory fallback for protected-mode requirements. All files/results/accounting generated by this run must land only in these stores. The currently missing adapters/qualification evidence must be completed through separate reviewed work, not bypassed.
5. Deliver only approved synthetic runtime identity/configuration through an admitted process channel. Do not discover host .env/ADC, place secrets in the handoff or substitute legacy/dev identity. Genuine Firebase requires its own real-service permissions/network, not granted by an offline VM or this task. An offline synthetic-auth composition is a distinct, currently unapproved test design, not an automatic workaround.
6. Review migrations and the missing minimal scenario/current selection/profile provisioner before execution. Reuse the real model/services and synthetic shapes from reviewed fixtures; do not import entire existing test modules to reach helper functions. No generation job, terrain retrieval, AI provider, result or solver may run for setup.
7. Verify only this NEW namespace: migration head, constraints/ownership/grants, empty initial tables, private storage state, root/link/volume containment, denied other destinations and accepted startup statuses. Record the exact nonce-bound DB identity/endpoint/roles. Stop on mismatch or missing data; do not inspect an original database to compare it.

No functioning complete setup script exists for these constraints. That is an explicit blocker; this document does not pretend the command templates below supply the missing infrastructure/provisioner.

## Future commands — NEVER run under current authorization

All commands refer to admitted guest tools and a staged source copy, never the host project/normal launchers. Operator must separately establish configuration, credentials, tools, filesystem/network denial and independent acceptance BEFORE importing application/settings. Placeholders are deliberate, not runnable defaults. No command below was executed.

Migration, after reviewed tool/configuration and new-database admission, from the staged backend directory:

    <admitted-python.exe> -m alembic -c alembic.ini upgrade head
    <admitted-python.exe> -m alembic -c alembic.ini current

BLOCKED NOW: protected startup/settings prerequisites and exact migration/provisioning policy are unresolved. Do not run create_all/init_db or use existing application startup to create the schema. A DBA must independently create/verify the namespace before migration; no guessed psql location/DSN is supplied.

Server, ONLY after unchanged startup gates genuinely pass and an owned supervisor/cleanup policy is separately approved, from the staged backend directory:

    <admitted-python.exe> -m uvicorn app.main:app --host 127.0.0.1 --port 18002 --workers 1 --no-proxy-headers --timeout-keep-alive 5

BLOCKED NOW. The exact new port must be independently reserved in the guest, not probed on the host. No reload, public bind, production launcher, normal service reuse or settings bypass. Server and every child must be restricted to approved new stores/network. Synthetic server logs must be sanitized; unknown jobs/provider/credential access aborts the run.

Existing in-process route baseline (NOT the TCP/durability/full-chain acceptance):

    <admitted-python.exe> -m pytest tests/test_model_revisions.py::test_revision_api_conflict_and_immutable_history -q

NOT FIT/APPROVED AS-IS: current conftest/global import/startup/auth problems above must first be resolved in separately reviewed test infrastructure. Do not run merely because the command exists; it can seed/use default resources before overrides.

For real HTTP, reuse installed Playwright APIRequestContext (request fixtures, no browser fixture) in the one future reviewed connected spec. Do not run the generic existing Playwright config because it can launch npm dev; do not run the homepage-only prepared config because it denies this workflow. There is NO currently admitted full-chain invocation to provide. A future isolated spec/config must have no webServer, no browser fixture/profile, no retries, exact loopback endpoint/routes/methods, bounded run and fresh provisioned receipt. A configuration approval flag alone does not qualify the endpoint or database.

Once server/identity/requests are separately approved, manual HTTP examples can be issued using that same APIRequestContext, with an ephemeral owner token supplied by the approved operator (never captured in command logs):
- POST /api/projects with SCENARIOS.json project payload → 201; capture PROJECT_A.
- GET /api/projects/{PROJECT_A}/scenarios → new setup-provisioned SCENARIO_A, then exact detail read; do not invent POST /scenarios.
- POST /api/projects/{P}/scenarios/{S}/model-revisions with base_revision_id=null, document from the existing real geometry conversion, source=manual_edit → SOURCE_REVISION.
- POST /api/projects/{P}/specialist-proposals/validate with authoring inputs and actual selection/profile/source IDs → review_hash, nonpersisted review.
- POST /api/projects/{P}/specialist-proposals with identical inputs plus returned review_hash → proposal version; no model revision.
- POST /api/projects/{P}/proposals/versions/{V}/draft-preview with scenario_id, source_revision_id, proposal_hash, dependency_hash, validation_hash, require_approved=false → candidate/approval/binding.
- POST /api/projects/{P}/proposals/approve with the exact returned approval → no revision; recheck draft-preview with require_approved=true.
- In the actual frontend, render/review/Apply locally; API-only assertion must not claim that this step happened.
- Explicit POST /api/projects/{P}/scenarios/{S}/model-revisions with accepted base, exact candidate_document, source=ai_edit, specialist_preview=returned binding → SAVED_REVISION.
- Fresh GET exact saved revision and list → same immutable model; rerun comparison assertions on actual reread JSON.
- GET /api/projects/{P}/exports/pdf?mode=exact_revision&scenario_id={S}&revision_id={R} → exact header identities, %PDF- signature, document digest and limited-record content.

PDF reference calculation is SHA256(json.dumps(saved_document, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')) using the API's saved document and admitted Python, matching declared sorted-json-utf8-v1 numeric/Unicode semantics. Independently inspect the PDF's embedded identity/digest and retain the separate PDF byte SHA. Do not use the display comparator's normalized JSON for cryptographic proof. Current requirements declare reportlab generation but no qualified PDF-extraction tool was established; content extraction or controlled human PDF review needs separate tool approval. Header equality alone is not complete PDF content validation.

Expected outputs: real synthetic source/candidate/approved/saved IDs and hashes; independently reopened row/document evidence; preserved older revision digest; 409 loser of the race; owner-denial results; exact selected-revision PDF and sanitized evidence. No result IDs, hashes or success counts are supplied in advance. A missing receipt is UNQUALIFIED, not PASS.

## Abort, retention and destruction

Abort before app import on unresolved identity/isolation/store/tool/startup gates. Abort during execution on unknown endpoint/method, default-store fallback, real-account/provider/cloud/solver request, unexpected file/usage event, mismatched IDs/digests, timeout or lost evidence. Do not repair schema, retry uncertain writes, reconnect to a different database or weaken startup. A canceled/timeout request may have committed; read ONLY the new namespace to resolve it before explicit recovery.

Stop only test-owned processes through the approved supervisor; retain failed/partial receipts and synthetic evidence. No automatic rollback/reset/deletion script is provided. Before separately authorized destruction, independently verify exact database name, owner, run nonce, endpoint and sessions against the setup receipt; verify exact private guest storage root and no links. Close only owned sessions; no force/wildcard drop or recursive cleanup of guessed paths. DBA may drop only that new namespace and revoke its scoped grants; operator may remove only the admitted new storage outputs after evidence retention. Never delete/restore original records, modify VM disks/checkpoints or stop unrelated services. Disposal does not prove backup/crash recovery.

## Readiness and the next decision

Source/contract evidence is available; complete genuine connected runtime acceptance is BLOCKED. There is no approved driver/provisioner/auth composition satisfying the current constraints, and the protected backend's independent qualification blockers remain active.

**Single next actionable decision:** owner and independent reviewer approve the scope/design of an isolated HTTP + disposable-SQL trial, explicitly choosing either (a) unchanged protected startup with all genuine auth/infrastructure prerequisites, or (b) a separately reviewed test-only composition of existing routes with synthetic identity fixtures, clearly excluding genuine Firebase/startup/security acceptance. Option (b) is NOT implemented, authorized or a production fallback. If approved, the next narrow source task is the missing fixture composition plus one APIRequestContext spec; it must preserve actual ownership checks and leave production auth/startup unchanged. Transfer, database setup, server execution and any browser trial still require action-specific authorization after qualification.

No public demo, engineering beta, paid platform, real authentication, GPU or launch acceptance is granted. Browser preparation and isolation-harness evidence remain unchanged and unapproved for execution.
