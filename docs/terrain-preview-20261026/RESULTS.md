# StruvoCivil product development and 3D acceptance

Observed 26 October 2026 IST (25 October 2026 UTC). Local source corrections and focused mocked regressions PASS. Fresh GPU acceptance BLOCKED. Independent acceptance and release permission are not granted.

## Completed product work

- PASS — Actual homepage EngineeringTerrain now replaces a lost WebGL context with its existing clearly labelled illustrative fallback, unmounting the Canvas. The listener is removed on unmount. Startup rendering errors retain the error-boundary fallback. Recovery is by remount/reload; no automatic retry loop was introduced.
- PASS — Dam reservoir and shoreline now honor the hydrology toggle, matching the existing river behavior. This JSX correction is type/lint checked; GPU behavior remains unverified.
- PASS — Separate synthetic staging sources prepared using the actual EngineeringTerrain, StructuralDetails, engineeringSite and sceneContext files, plus independent controls and restrictive HTML CSP. Exact application package/lock snapshots and SHA256 source manifest retained. No package changes or installs.
- BLOCKED — Reproducible executable bundle: source/lock preparation is complete, but bundler pinning, dependency closure qualification, native build and repeatability are outstanding. The staging copy is source preparation, not a working tested build.

## Actual checks this task

- PASS — 5 tests, 1 file: EngineeringTerrain.test.tsx, Vitest 3.2.6, mocked Canvas/renderer and jsdom. Initial canvas branch, context-loss fallback and preventDefault, listener removal, post-cleanup event rejection, renderer initialization error fallback. Runtime 6.03 seconds; reported test time 87 ms. No GPU created and no Landscape geometry rendered by these tests.
- PASS — Scoped application TypeScript, no emit/incremental output; exit 0. Uses the existing master-completion scoped configuration. This is not an unrestricted whole-project/production-build pass.
- PASS — ESLint on EngineeringTerrain.tsx, sceneContext.ts and EngineeringTerrain.test.tsx, zero warnings, exit 0.
- PASS — git diff --check for landing sources, exit 0.
- BLOCKED / not executed — Native build, browser, real WebGL2, RTX 3050 renderer identity, context-loss GPU extension, timings, responsive screenshots, camera/control visual acceptance at 1280×900 and 1600×900. No actual test failure was observed in this task. Build/browser attempts were not made because the execution gate remains unqualified.

Commands use the existing installed Node 24.22.1 validation runtime, with NODE_OPTIONS loading docs/release-phase-c/master-completion/frontend-guard.cjs. Frontend cwd commands: node_modules/vitest/vitest.mjs run --config scripts/terrain-preview-vitest.config.mjs --configLoader=native; node_modules/typescript/bin/tsc --project ../docs/release-phase-c/master-completion/tsconfig.scoped.json --noEmit --incremental false; node_modules/eslint/bin/eslint.js components/landing/EngineeringTerrain.tsx components/landing/sceneContext.ts components/landing/EngineeringTerrain.test.tsx --max-warnings 0. The inherited process guard denies network, private data reads and native children; it is only justification for these focused cooperative checks, not a native/browser isolation boundary.

## Acceptance answers

1. PASS — Product improvements: context-loss fallback and consistent hydrology visibility; isolated synthetic source preview prepared.
2. UNKNOWN — Actual scene rendering now: not established. Source inspection and mocked tests cannot prove WebGL2 rendering.
3. UNKNOWN — Road, bridge, pipeline and dam all exist in the actual scene source and staging copy; none received fresh visual/GPU verification.
4. BLOCKED — No new screenshots captured. Historical screenshots were not reused as fresh acceptance.
5. PASS — 5 mocked tests, scoped TypeScript, scoped lint and whitespace check; native/GPU tests blocked as above.
6. PASS — Two scoped frontend defects corrected; no layout redesign or engineering formula changes.
7. BLOCKED — Original-data-denying OS/process-tree boundary remains unqualified. Existing master-completion RESULTS.md and REMAINING-LAUNCH-BLOCKERS.md establish the prior gate; it was not bypassed. Existing evidence is historical and was not rerun unnecessarily.
8. BLOCKED — Highest next priority: qualify a source-only, offline, GPU-capable execution boundary, then pin/build the staged preview and perform the recorded eight-view GPU matrix. Do this before claiming a working internal 3D preview.
9. UNKNOWN — Mission Control publication is tracked separately in RECEIPT-DELIVERY.md after publisher execution. A scoped receipt never approves a product milestone.

## Four release targets

- Internal 3D preview: BLOCKED for acceptance; implementation/source preparation progressed, native build and real GPU proof missing.
- Public demonstration website: BLOCKED; additionally needs full homepage browser/accessibility/responsive checks, public claims/legal/privacy review and separate release permission. A synthetic-only demo need not await full engineering capability, but must keep its illustrative limits explicit.
- Restricted engineering beta: BLOCKED; historical evidence still identifies authentic standards applicability, independent engineer review, complete demand provenance and supported member checks, real identity/cross-user denial, isolated PostgreSQL/PostGIS/private storage/Redis and recovery qualification.
- Paid engineering platform: BLOCKED; additionally needs production transport/security/observability/backups, durable shared history/accounting and budget recovery, applicable legal/terms/privacy and commercial operations review. None is established by local frontend tests.

## Remaining product priorities from existing release evidence

Homepage/frontend: finish the real browser/GPU matrix including fallback and keyboard/reduced-motion behavior. Project workflows: qualify authenticated owned/current revisions, file/result boundaries and recoverability on isolated infrastructure. Engineering: authenticate standards/amendment/adoption packs and independent applicability review; complete absent shear/serviceability/detailing/column capabilities without duplicating existing solvers. Auth/security: real provider lifecycle, revocation, logout/account changes, recovery/linking and cross-user denials. Backend/infrastructure: qualify new-only schema/grants, private storage route/IAM integration, actual distributed limiter recovery, durable assistant/history/budgets. Reliability: qualified native build and integration boundary, reproducible builds, outage/restore evidence. Legal/public launch: review illustrative claims, terms/privacy/commercial policies and obtain explicit release approval. These are carried-forward blockers, not newly executed investigations or accepted milestones.

## Preservation and limits

Existing Git changes were retained. Only the landing scene was edited, with new scoped helper/tests/config and synthetic/report artifacts. No backend database, credentials, customer/CAD/private engineering results, solvers, auth activation, production services, security/Hyper-V changes, package installation or external execution was used. No new original-data integrity assertion is made. Engineering geometry remains illustrative; no structural validation, engineer acceptance or launch approval follows.
