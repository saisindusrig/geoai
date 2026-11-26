# StruvoCivil — consolidated local completion results

24 October 2026. **Bounded local corrections and isolated regressions PASS. Overall engineering, real authentication, protected staging and public launch remain BLOCKED.** This report does not declare every requested capability complete.

The owner’s Master Completion Task supersedes a sequence of separate prompts. Existing Gates 2U–2W calculations/provenance, Gates 2A–2I authentication and Gates 2P–2R infrastructure boundaries were reused. No second solver, editor, authentication service or cloud deployment was created. Work continued on independent local checks when authoritative standards and infrastructure qualification blocked further engineering functionality.

## Actual application changes

1. **`backend/app/services/design/beam_demand.py`:** malformed saved JSON containers (null/scalar inputs, case lists, graphs, members, applied loads, elements or samples) could raise `AttributeError` outside the route’s existing rejected-input handling. The public inspector now translates structural container failures to `ValueError`; the existing route returns HTTP 422. It neither repairs nor accepts incomplete sources. Provenance version is now `BEAM_DEMAND_PROVENANCE_V2`. Existing beam method manifests hash this module, so requests carrying an earlier implementation hash must reload; historical records are untouched. Arithmetic, coefficients, saved-result ownership/revision gates and reference-only status are unchanged.
2. **`backend/app/db/readiness.py`:** column-compatible schemas could pass without declared primary keys, unconditional unique constraints or ownership foreign keys. Read-only qualification now checks those guarantees, including ordered FK columns/targets/schema, delete/update actions and deferred-enforcement settings. Constraint names do not matter; partial indexes cannot stand in for declared unique constraints. Errors fail closed through the existing infrastructure probe. No migration, DDL, data query or normal backend startup was executed. No independent startup blocker was removed.

These are the only two modified application files. All other new files are retained test tooling, synthetic evidence and reports inside this directory. Normal launchers, dependencies, frontend application/UI, authentication configuration, numerical solvers and stored engineering data were not edited.

## Verification completed now

- **57 backend checks PASS**, [backend-final-3.log](backend-final-3.log). Includes existing independent Decimal/SI flexure benchmarks, beam/footing separation, domain rejection, current source/revision/digest checks; new malformed-payload/422 and schema-contract regressions; synthetic Firebase claims, audit-linked identity, private-storage authorization order and limiter failure contracts.
- **78 frontend checks across 10 files PASS**, [frontend-checks-4.log](frontend-checks-4.log). Covers Google/password preparation and popup failures, memory sessions, logout/account switching, delayed responses, rejected tokens, no legacy fallback, API/file boundaries, beam and footing evidence displays. SDK/network/API results are mocked. One jsdom warning says document navigation is not implemented; this is not browser-navigation proof.
- **Application-only TypeScript PASS**, [typescript-scoped.log](typescript-scoped.log); **scoped ESLint PASS**, [eslint.log](eslint.log). Commands and limitations are in [TEST-EVIDENCE.md](TEST-EVIDENCE.md).
- **Whole-project TypeScript incomplete under isolation**, [typescript.log](typescript.log): historical engineering JSON imports outside the allowlist were denied and appear unresolved, with consequent implicit-any errors. Those private/historical paths were not opened or broadly allowed. The scoped pass must not be reported as an unrestricted whole-project pass.
- **Production build and fresh browser/GPU checks NOT RUN.** The normal build requires native child processes; adequate original-data denial across that process tree was not established. No normal service, existing build, website or read-only preview was restarted or used as a fixture. Historical successful builds/screenshots remain historical evidence, not fresh acceptance of this change.

Earlier failed harness attempts are retained. The Python guard initially denied a Windows hostname probe and installed package metadata. A process-only architecture stub and a narrow installed-library allowance resolved these without a socket exemption. Vite/esbuild native child creation remained denied; the successful frontend tests used an explicitly separate in-process TypeScript transform. No dependency or normal build configuration changed.

## Engineering and standards outcome

The existing limited rectangular singly reinforced beam workflow remains available with manual unverified demand, exact optional saved-source references and clear exclusions. New Indian gravity factors, shear, deflection/cracking/detailing, column interaction, steel design and seismic design **were not enabled**: complete authoritative provisions/amendments, applicable profiles and independent review were insufficient. Official BIS PDF retrievals failed; search-index metadata and IIT teaching material cannot substitute for the current authenticated standards pack. See [ENGINEERING-VALIDATION.md](ENGINEERING-VALIDATION.md).

No change to existing flexural formulas, load normalization arithmetic, material strengths, coordinates, geometry, source hashes in stored records, engineering methods or solver execution. No automatic Apply/Save/design approval.

## Backend/authentication outcome

Schema qualification is stricter locally. PostgreSQL/PostGIS execution, new-only identity schema provisioning, least-privilege grants, private-GCS route integration/IAM, actual Redis atomicity/recovery and shared durable assistant/history/budgets remain unqualified. Existing factories and protected startup still refuse admission. See [SECURITY-READINESS.md](SECURITY-READINESS.md).

Both Firebase login providers retain the existing disabled, per-tab in-memory integration. No configuration activation, credential discovery, managed ADC admission, user creation, account merge or live sign-in occurred. Offline mocks are not F01–F07 acceptance.

## Preservation scope

[preservation-before.json](preservation-before.json), [preservation-after.json](preservation-after.json) and [comparison](preservation-comparison.json): **35 selected non-data files; 33 unchanged, two intended application corrections**. Normal/fresh launchers and selected auth/startup/engineering/frontend source remain byte-identical. All application databases, CAD/private results and credential/environment files were excluded from reads/hashes. In particular **no access, stat, hash, copy, SQL connection or test involving `backend/dev.db`** was performed.

No original records, fresh-store records, accounting, files or history were intentionally written. No database engine was created by these tests. Fresh-store emptiness is carried forward from the historical baseline, **not newly queried or re-proven**. No comprehensive present-time CAD/database integrity assertion is made. The Gate 2R-I development-data exception remains unresolved; its prior report is preserved and no restore or content investigation was attempted.

## Readiness decision

**GO only for retaining these local source corrections and synthetic regression evidence. BLOCKED for full engineering compliance, authenticated project editing on protected infrastructure, genuine Firebase acceptance and public launch.** [FEATURE-STATUS.md](FEATURE-STATUS.md) distinguishes implemented subsets from missing features. [REMAINING-LAUNCH-BLOCKERS.md](REMAINING-LAUNCH-BLOCKERS.md) gives the concrete approval and qualification boundaries. No additional milestone, cloud action or normal cutover was started.

