# Feature status — implemented subsets and outstanding work

24 October 2026. “Implemented” describes source functionality, not live-service qualification or approved engineering designs. Evidence from earlier gates is explicitly historical; the current checks are listed in TEST-EVIDENCE.md.

## 1. Engineering calculations

- **Limited beam flexure: IMPLEMENTED / bounded arithmetic tested.** Existing `beam_flexure.py` uses the section equilibrium core and beam-specific reinforcement minimum/maximum. Exact local-ENU box geometry, b/D consistency, declared units/materials/effective depth, positive bottom tension and zero axial/torsion are required. Over-reinforced and above-limit cases reject capacity/inverse extrapolation. This is not complete beam adequacy.
- **Beam load-demand provenance: IMPLEMENTED / factored-demand qualification BLOCKED.** Existing physical-frame route checks owned/current saved revision, result digest and current numerical verification. `beam_demand.py` binds exact case, units, graph, component and signed samples; arbitrary saved user factors remain unqualified. New malformed-container rejection is covered by direct and extracted-route tests. No peak is automatically converted to a design action.
- **Indian load combinations: BLOCKED.** Input schema lacks trusted action category, characteristic/factored basis and an authenticated combination profile. Existing normalization/superposition consistency is not IS combination approval.
- **IS beam shear: MISSING/UNQUALIFIED.** No new concrete shear table, interpolation, stirrup design or resistance enabled. Other existing method labels must not be relabeled as IS beam shear.
- **Beam deflection, cracking, anchorage and detailing: MISSING/UNQUALIFIED.** No qualified support/span, sustained action, creep/shrinkage or bar/detailing evidence chain. Displacement visualization alone is not a serviceability acceptance test.
- **RCC column axial/bending: MISSING/UNQUALIFIED.** Existing frame columns/conceptual primitives are not axial–biaxial section resistance, slenderness or interaction design. No column design formula was introduced.
- **Footing/beam consistency: IMPLEMENTED bounded shared mechanics.** Existing section equilibrium and inverse are reused; beam minimum is not the footing mat minimum. Current deterministic tests cover both. Existing foundation integration and soil/contact idealizations remain limited to their recorded profiles and exclusions.
- **Traceability: PARTIAL.** Current beam validation binds method/document/component/input/source/result identities and manual/reference qualification. No full authenticated load-to-current-code-to-whole-member approval chain exists.

## 2. Indian Standards

**PARTIAL evidence register; complete current compliance BLOCKED.** Historical IS456 flexural rules have academic corroboration and deterministic benchmarks. Complete current base/amendment/adoption packs are not authenticated here. IS800, IS875, IS1893, IS13920, IS1786 and NBC/SP7 remain subject to the explicit qualifications in ENGINEERING-VALIDATION.md. No country selector, material label, draft or catalog record enables an unimplemented calculation.

## 3. Backend/storage

- **Fail-closed configuration and startup: IMPLEMENTED / offline source contracts.** Secure selectors and independent infrastructure qualification gates remain. No SQLite/dev-auth or memory-service fallback is admitted to protected staging.
- **PostgreSQL/PostGIS: PARTIAL.** Migration source chain and read-only contract exist; this task strengthens PK/unique/FK checks. No actual fresh PostgreSQL migration, schema grants, extension/runtime behavior or restore was executed. Check constraints, triggers, row/security policies and full catalog/IAM semantics are not proven by the new comparison.
- **Identity-link provisioning: PARTIAL.** Read-only resolver with exact issuer/UID, unique mappings and matching admin audit exists. Link metadata is outside Base; existing Gate2R review-only SQL is not an executed/new qualified Alembic migration. Empty-only provisioning/admin bootstrap remains separately controlled.
- **Fresh stores: PREPARED HISTORICALLY, unchanged by this task’s actions.** No old users/projects/results/history/ledger were imported. Historical empty SQLite stores are not production PostgreSQL or shared cloud durability.
- **Private GCS: PARTIAL.** Prepared owner-before-object boundary, project namespace, private/Mumbai bucket checks, generation/hash integrity and create-only bounded transfer. Actual keyless client admission, all file-route integration, least-privilege IAM and live denial/recovery remain blocked.
- **Distributed limiter: PARTIAL.** Atomic-Lua/epoch boundary prepared; current tests check mocked replies/outage and refusal. Actual Redis execution, failover and durable recovery admission remain blocked. It is not distributed AI monetary accounting.
- **Durable assistant history/accounting: MISSING for shared Cloud Run.** Existing local stores and accounting remain preserved. No shared durable history/reservation transaction implementation or recovery proof; inference stays disabled.

## 4. Firebase and website

- **Google/password browser flow: IMPLEMENTED offline, disabled by default.** Existing official modular SDK boundary and popup flow; current mocked regression tests pass.
- **Session/cache isolation: IMPLEMENTED offline.** In-memory per-tab persistence, ID-token transport, logout/identity-change invalidation and stale async response rejection. Reload/multi-tab/global-revocation limitations remain.
- **Backend token/UID authorization: IMPLEMENTED prepared boundary, live qualification BLOCKED.** Official Admin verification, revoked/disabled checks and audited internal links retained. No identity is granted by email, display name or OAuth access token.
- **Managed keyless identity: PREPARED / BLOCKED.** Prior Gate2Q offline tests are historical, not fresh real metadata/IAM proof. No developer ADC, downloaded key or existing credential was used.
- **Recovery/provider linking: PARTIAL / BLOCKED for live use.** Existing approved-policy recovery boundary; explicit reauthentication/admin approval remains necessary. No live linking, reset delivery or account bootstrap.
- **Website/3D integration: existing functionality RETAINED.** No branding, layout, preview, renderer, graphics controls or launchers changed. Current evidence-panel component tests pass. Fresh full browser/GPU acceptance not performed under this task’s isolation constraints.

## 5. Security/reliability

Two confirmed local fail-closed gaps corrected. Focused mocked regressions pass. Full 40-control launch acceptance, genuine cross-service isolation, real recovery, distributed financial reservations, deployment transport controls and the original database incident remain outstanding. **No public release approval follows from these passes.**
