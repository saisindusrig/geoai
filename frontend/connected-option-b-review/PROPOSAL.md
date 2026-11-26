# Option B — review-only test composition proposal

**TEST COMPOSITION PROPOSED — NOT EXECUTED — NOT QUALIFIED.**

26 October 2026. Builds on the unchanged connected-acceptance/HANDOFF.md and C00–C12 specification. This folder is not a server, migration, seed script or approved test environment. No application modules were imported or executed. No production source or historical approval/manifest was changed. New file hashes and static results are recorded separately.

## Exact interface findings and the stop boundary

| Existing interface | Relevant source behavior | Disposition |
| --- | --- | --- |
| app.db.models.Base/User/Project/DesignScenario/ModelRevision | models.py imports db.session.IS_POSTGRES; two conditional Geometry declarations depend on it | Cannot import model metadata without global session/settings resolution. A session-neutral, explicit PostgreSQL metadata construction interface is missing. Do not force IS_POSTGRES with a fake module. |
| app.db.session.get_db / SessionLocal | engine, IS_POSTGRES and sessionmaker resolve at module import; development PostgreSQL failure can select SQLite | FastAPI get_db override is too late. Need separately reviewed session-provider construction with no engine/default-store side effect before admission. No SQLite fallback proposed. |
| app.core.config.settings | Settings() and enforce_startup run at import; protected settings prevent normal dotenv reads and intentionally block unqualified infrastructure | Keep unchanged. Need an explicit, non-global test configuration composition seam; do not select development to evade protected checks or substitute app.core.config in sys.modules. |
| projects.router, model_revisions.router, site_workspace.router, exports.router | Import global models/session/security/settings and additional service modules | Actual routes/business logic are the selected targets, but they cannot safely be imported through a normal factory today. No AST-extracted route execution or duplicate endpoint implementation is proposed. |
| get_current_user_id / get_current_user / get_owned_project | Actor resolver feeds actual User row read and project ownership checks | Only the test app's dependency_overrides[get_current_user_id] is proposed. Do not override get_current_user, get_owned_project, scenario scope, proposal checks, Save or PDF verification. Production app and global dependencies remain untouched. |
| storage.save_file(key, data, content_type) | Reads global settings and can mkdir/write; normal Save calls generate_glb and save_file | Real Save requires admitted GLB conversion assets and new private storage writes. Need explicit test-owned storage/config binding, not a dummy URL or suppressed file write. No solver/provider work is required by this primitive geometry workflow. |
| SiteProfileService(retrieval=None, derivation=None) | Defaults instantiate retrieval; prepare/build/read depend on captured model/site state, manifests, evidence and currentness | Injection constructor exists, but no complete retrieval-free current-profile fixture constructor has been qualified. Stop provisioner here; do not fabricate current=true, hash constants or evidence. |
| revision_report_snapshot / build_revision_pdf | Deep-copy saved model, verify declared Python sorted-json-utf8-v1 digest, generate real limited PDF bytes | Reuse unchanged after import/storage/tool admission. A separate real SQL witness supplies the independently computed document digest. Header/signature checks do not prove embedded content. |
| installed Playwright test/APIRequestContext | Can issue actual TCP HTTP without browser fixtures | Reused in http-lane.proposed.ts. Its config, spec and input loader deliberately reject execution. No webServer, browser, retry or normal launcher is used. |

**Stop:** a runnable composition/provisioner cannot be safely assembled from current import interfaces without shims, startup bypass or separately reviewed source refactoring. bootstrap.proposed.py always rejects before importing anything from app or a database package. These missing seams are proposed future interface work, not modifications made now. This is not a claim that Option B requires qualifying Firebase/GCS/Redis production behavior; it needs an explicit test-only construction path that never invokes or alters that production admission path.

## Minimal future composition design

1. Trusted operator first qualifies filesystem/process-tree/network/tool boundary and supplies authenticated admission evidence out of band. A JSON flag/reference is not independent approval. Bootstrap must refuse before any app/config/model/driver import if evidence is missing. Check code/tool identities and reject links, environment/proxy/credential selectors, host mounts and original-data paths using independently reviewed admission tools—not application probes.
2. Qualify the exact new PostgreSQL identity through admitted provisioning/inspection tooling before app imports. Match expected database name, server endpoint/certificate, current_user, migration head, owner, role grants and per-run nonce marker. Actual database identity cannot be proven merely by parsing a DSN; it requires the separately authorized connection and independent receipt. No such connection is made now.
3. Only after session-neutral interfaces exist, construct one real PostgreSQL engine/sessionmaker against that approved database; a fresh Session per request, rollback on exception and close in finally. No StaticPool, copied session, shared transaction or engine fallback. A separate least-privilege SQL witness uses independent real connections for counts, full snapshot comparisons and rereads.
4. Construct a new test-only FastAPI composition containing the actual existing routers/dependencies/business services, with explicit approved configuration/session/storage providers. Never import app.main as a shortcut, mutate the global production app, suppress enforce_startup, monkeypatch Settings, replace modules in sys.modules or reuse dev startup/lifespan. Test composition is not protected-production startup acceptance.
5. Add a deny-before-handler route/method policy for only the exact approved project/scenario/revision/manual-proposal/approval/PDF operations and runtime IDs. Do not expose demo, auth signup, /design/generate, legacy /build, AI runtime, file browsing, arbitrary export or solver endpoints merely because a router also defines them. Keep actual ownership checks inside permitted handlers. OS/server outbound denial is independently mandatory; route policy alone is not process isolation.
6. Install only the explicit synthetic actor resolver in that owned test app. Use two newly provisioned non-admin User records. identity.proposed.py drafts the opaque 64-hex token-to-internal-ID mapping, no email association, browser-provided user ID, JWT decoding, Firebase claims, provisioning or implicit fallback. Missing/unknown token rejects. Actual get_current_user must still load the matching real row through the fresh session; actual project/scenario/proposal authorization remains active. Source remains disabled; it implements neither real revocation nor Firebase/session acceptance. Per-run expiry, token delivery/revocation-on-shutdown and immutable binding admission need review before enabling a later version.
7. Permit only expected synthetic model/GLB/PDF/proposal/source/audit/usage effects. No default storage, accounts or history. Assertion snapshots must include values/identity/file/job effects, not counts alone. Unknown writes/egress abort; no automatic retry or record deletion.

## Provisioner: safe drafted contract, blocked implementation

provisioner.contract.json describes the required handoff. No seed script or SQL was implemented because exact model-import/current-profile interfaces are missing.

- A new namespace starts empty, then explicit fixture setup creates two synthetic User rows through approved model/provisioning interfaces. Role=user; any quota/entitlement must use reviewed ordinary policy. Do not grant admin or disable usage limits merely to pass a test.
- C01 creates projects A/B through actual authenticated HTTP under their synthetic actors. Capture IDs and request receipts. Provisioner then creates only scenarios A/B and the approved synthetic selection/profile relationships in that same new store. This is an intentional checkpoint, not a second API or evidence that scenario creation works through the UI.
- No job queue: do not call /design/generate, profile retrieval, provider runtime, solver or old fixture scripts. Do not import old test modules to obtain helpers. Reuse the real geometry converter for the initial source document; first revision is saved through actual HTTP.
- Current profile fixtures require real SelectionInput/MessageContext/SiteProfileVersion/DependencyManifest contracts and actual dependency_capture/currentness semantics. Evidence/terrain/engineering values must be explicitly synthetic or unknown. The service imports jobs/retrieval and computes model/site dependencies, so a complete reviewed retrieval-free adapter/construction interface is still required. Existing canned unit-test payloads cannot replace it.
- Profile dependency timing must be reviewed: initial revision creation can change captured MODEL/currentness. The API proposal requires a current selection/profile at authoring time. Do not force a stale profile current. If the chosen dependency profile requires the initial revision first, split the checkpoint accordingly and update the received real profile IDs before C03; the current API draft's initial-revision/profile ordering is an unresolved fixture qualification condition.
- Do not assume no database writes after setup: proposal creation legitimately stores synthetic conversation/source/approval rows, Save produces a model/GLB record and export can record synthetic usage. None is an AI charge or engineering calculation, but all are expected only in the new namespace.

## API proposal and C00–C12 mapping

One installed-Playwright APIRequestContext test source is proposed. No browser/page fixture, webServer or duplicate transport/persistence exists. It consumes future receipt/tokens/SQL-witness interfaces; admittedInputs deliberately throws. C01–C02 setup receipts must come from the operator checkpoint above; the driver does not pretend to create an already-provisioned context from nothing.

| Case | Proposed coverage | Remaining condition |
| --- | --- | --- |
| C00 | Permanent bootstrap rejection and explicit configuration contract | Independent OS/tool/DB identity qualification; real safe construction interfaces missing |
| C01 | Required project-creation receipt plus owner/foreign/no-auth HTTP controls | External actual project-creation phase, no old IDs/test modules |
| C02 | New scenario receipt; actual first revision POST with base=null, exact source document | Scenario/profile provisioner and profile-vs-initial-revision dependency timing unresolved |
| C03 | Real validate/create/preview routes; actual returned evidence/identity; no preview persistence witness | Real independent SQL/files/jobs snapshot witness not implemented/admitted |
| C04 | Unapproved require_approved rejection; exact approval; approved candidate recheck; no model write | All real business checks remain, but identity verifier is mocked |
| C05 | Explicitly NOT performed; no forged renderer event, UI Apply or Save click | Separate existing workspace/browser/rendering qualification; API candidate POST is not Apply |
| C06 | Exact initial/candidate Save; separate request-context reread and independent SQL witness | Real app/storage/session composition; no restart/crash durability claim |
| C07 | Calls actual compareDocuments on actual reread docs with reversed object keys and independent array/numeric edits | Driver remains unexecuted; saved documents are not rewritten for this display comparison |
| C08 | Independent request contexts, overlapping Promise.all saves; [200,409], one new revision, stale base rejection | Actual PostgreSQL sessions/lock order, barrier/trace and storage side effects need observation; overlap alone is not proof both requests reached the DB concurrently |
| C09 | Foreign owner project/preview/revision/PDF denial; no-auth, scenario mismatch, invalid exact revision | Comprehensive wrong/missing/deleted source matrix and approved audit-only denial effects must be added after fixture receipt supports them |
| C10 | Older exact saved revision after newer save; exact headers, real PDF signature, independent saved-document digest | No admitted PDF content reader, embedded metadata check or before/after PDF-byte comparison; remain UNQUALIFIED |
| C11 | Cleanup of owned HTTP contexts; stale/invalid failure assertions | Full timeout/uncertain commit, cancellation, outage injection and UI late-response recovery remain unimplemented in this source draft |
| C12 | No automatic DELETE/DROP/reset/server stop; context disposal only | Explicit operator disposal procedure below; no test code can self-authorize cleanup |

No successful subset or runner exit code may become full connected acceptance. The attachment explicitly says PARTIAL_API_ASSERTIONS_ONLY_NOT_COMPLETE_ACCEPTANCE, MOCKED_SYNTHETIC_ONLY and C05 blocked. No evidence or calculation result has been manufactured. The SQL witness callback is a missing test-support interface, not a mocked substitute: countRevisions, inspectRevision, snapshotEffects and assertNoPreviewPersistence must use real new-store connections and approved filesystem/job observations. inspectRevision must independently calculate the backend's Python numeric/Unicode sorted-json-utf8-v1 digest, not JavaScript stringify or the display normalizer.

## Database, schema, roles and isolation prerequisites

- New disposable **PostgreSQL/PostGIS**, exact database struvocivil_acceptance_<32-lowercase-hex-run-id>. Never connect to, inspect, fingerprint, mount or restore the original development database or protected records. Restrict all guest mounts/identities so initial, worker, server, HTTP client and descendants cannot access them. Do not probe the original path to demonstrate denial; use synthetic canaries and existing independent acceptance procedures.
- Separate schema-admin/migration, runtime, fixture-provisioner and read-only SQL-witness roles. Runtime gets only needed table/sequence operations, no schema DDL, superuser, role creation or cross-database ownership. New namespace privileges are independently inspected; do not invent role grants from offline mocks.
- DBA admits server/TLS/driver/tool versions, exact migration head plus schema/PK/FK/unique/trigger/sequence contracts. Include PostGIS geometry metadata: models currently branch on IS_POSTGRES, so an explicit PostgreSQL model construction must not silently drop those columns. No create_all or normal init_db; no copied data.
- Alembic env.py currently imports settings/models. It cannot serve as the new session-neutral migration path until that dependency issue is reviewed. Any future boundary/refactoring must preserve the ordinary production migration and startup behavior. Do not fake an applied revision or stamp head without migrations.
- Guest root proposed C:\StruvoConnectedAcceptance\<run-id>; private data/output subpaths admitted by exact manifest, ancestor/link/volume/ACL review and sufficient resource headroom. Real Save generates GLB and writes through existing storage; retain only approved new artifacts. PDF content inspection needs a separately admitted reader; no downloads/installation now.
- Only fixed guest loopback HTTP 127.0.0.1:18002 and exact separately admitted local database endpoint. No external DNS/proxy/metadata/Firebase/AI/service access. No network or VM changes occur here. Lack of NIC or JSON booleans is not sufficient isolation proof.
- Independent H01–H11/M01–M04 review, source/tool/media admission and evidence-export approval remain mandatory. V2 user-reported build success is not helper execution or formal isolation qualification. Production auth/ADC/cloud gates remain unchanged.

## Disabled future command templates

These are review descriptions, NOT execution authorization. No active config, tokens, DB connection string, provisioning receipt or server factory is supplied.

Source-only checks that were permitted for this proposal, using existing admitted tools:

    <portable-node24> node_modules/typescript/bin/tsc --project connected-option-b-review/tsconfig.json --noEmit --incremental false
    <portable-node24> node_modules/eslint/bin/eslint.js --config eslint.workflow.config.mjs connected-option-b-review/http-lane.proposed.ts connected-option-b-review/playwright.proposed.config.ts
    <existing-backend-python> -I -S -B frontend/connected-option-b-review/static_review.py

Node checks use the existing master-completion/frontend-guard.cjs preload and run from frontend. The AST checker allows only its three named source inputs and admitted standard-library loader paths, denies database/network/child/application imports and does not import either Python proposal. Its own execution is a static check, not commissioning. Initial strict exec-hook failure while loading stdlib namedtuple is retained; the final checker loads stdlib AST under file/network/driver/child denials before adding the proposal-execution denial hook.

Only after independently approved new interface implementations, new source hashes, actual empty-namespace provisioning and separate runtime authorization, a later version may define:

    <admitted-python> -m alembic -c <reviewed-session-neutral-migration-config> upgrade head
    <admitted-python> -m uvicorn <reviewed-test-factory-module>:create_app --factory --host 127.0.0.1 --port 18002 --workers 1 --no-proxy-headers
    <admitted-node24> node_modules/@playwright/test/cli.js test --config connected-option-b-review/playwright.proposed.config.ts

All are BLOCKED NOW. The current config throws before tests; spec and admittedInputs independently reject; bootstrap has no application imports and always rejects; identity factory refuses while REVIEW_ONLY. Do not merely remove these guards, pass true flags, use development, rewrite production auth/settings/session or run the normal launchers. Future executable filenames/configuration/output root must be separately reviewed; placeholders are not claimed working modules. The current files are intentionally source drafts, not a promised complete executable setup.

## Evidence, abort and cleanup

Retain exact admitted code/tool/schema/store references; run nonce; synthetic actor aliases and actual returned IDs; per-request times/correlation/transaction/session observations; source/candidate/approved/saved hashes; independent DB rereads; expected row/file/job/usage effects; 409 loser; older exact-revision PDF signature/document digest and separate byte hash; and all FAIL/UNQUALIFIED/timeout results. Never export raw tokens/DSNs/environment, private profiles or original records. No automatic paid retry, solver, provider or engineering approval is part of the trial.

Abort on missing isolation/admission/reference, unexpected engine/config import, wrong database/server/user/schema/nonce, original mount, unknown route/method/egress, unexpected write, mismatched identity/digest, response uncertainty, quota error or missing witness. Failed or canceled HTTP does not prove no commit: resolve only through approved new-store reads. Preserve the user's draft semantics in later UI acceptance; do not infer them from this API-only source.

Context disposal is drafted in finally, including partial creation failure. Server/SQL/process supervision is not supplied or qualified. Separate operator authority must bound and stop only owned processes. Retain failed evidence. Disposal requires independent verification of exact new database name/owner/endpoint/run marker and storage root, no unrelated sessions, no links and an explicit destruction approval. No wildcard/force drop, original cleanup, VM reset/checkpoint/disk operation or production service change is proposed.

## Decision

**TEST COMPOSITION PROPOSED — NOT EXECUTED — NOT QUALIFIED.** Review-ready partial sources and exact blockers are available. Safe live assembly and fixture provisioner are deliberately stopped at the current import/current-profile interfaces. Next action is independent review and explicit approval of the minimal session-neutral construction seams and synthetic-only profile/witness contracts; that is source-design approval, not database/server/VM execution. Full connected, Firebase, browser/GPU, engineering and public-launch acceptance remain BLOCKED.
