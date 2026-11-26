# Gate 2W — RCC beam load-demand provenance implementation

24 October 2026. **Bounded provenance/rejection capability implemented and locally verified. Indian load-combination calculation and full compliance remain BLOCKED.**

The earlier Gate2W standards-qualification report was preserved byte-identically as [STANDARDS-QUALIFICATION-PRIOR-RESULTS.md](STANDARDS-QUALIFICATION-PRIOR-RESULTS.md) before replacing this results file with the newly requested implementation scope. Its original evidence/preservation files remain untouched; their code-hash findings describe that earlier snapshot, not the new implementation.

## Actual improvements / exact changed application files

| File | Change |
|---|---|
| backend/app/services/design/beam_demand.py | New pure saved-result provenance inspector. No solver, persistence, Indian factors or new load generator. |
| backend/app/services/design/beam_flexure.py | Calls the inspector with the current document, hashes the new implementation module, adds explicit manual-demand qualification to every section result. Existing flexural formulas/coefficients unchanged. |
| backend/app/api/routes/physical_frames.py | Requires both row and result revision identity, existing owned/current verified source status and exact source digest before inspection. Passes current saved document to provenance checks. No new write or solver route. |
| frontend/components/model-editor/BeamFlexurePanel.tsx | Optional exact source-result ID/digest/case entry; qualification, signed samples, combination identifiers/factors, units and freshness display. Manual demand remains separate and unverified. |
| frontend/components/model-editor/BeamFlexurePanel.test.tsx | Adds4 demand-provenance tests to the existing8 UI tests. Historical recorded evidence is not edited. |

New gate tooling/evidence: test_demand_provenance.py, run_demand_checks.py, vitest-demand.config.mjs, demand-disposable/evidence.json, demand-* test/check/preservation files and the prior report archive. No frame-load schema, solver, model editor, source geometry, standards coefficient, normal launcher or cloud/authentication configuration changed.

## Review findings: what existing saved actions mean

This was **source-contract and synthetic-fixture review**, not an inventory/query of original saved databases.

- frame_loads.LoadCase has name/source, explicit nodal/uniform actions and optional self-weight. It has **no trusted DL/IL/WL/EL category, characteristic/service/factored designation or approved standard profile**.
- frame_loads.Combination accepts explicitly supplied factors. physical_frame.run marks independent cases INDEPENDENT_LINEAR_LOAD_CASE and combinations LINEAR_SUPERPOSITION_VERIFIED_AGAINST_COMBINED_SOLVE. That verifies numerical linear superposition, **not Indian combination factors or design-action applicability**.
- Physical frame inputs support SI or N-mm solver input. elastic_frame converts results back to canonical planar metres, forces N and moment_nm in N·m. The original solver-input unit label must not cause a second /1000 conversion of canonical moment outputs.
- Local analytical X=East, Y=Up, rotation about −North. The saved moment diagram uses −Mi+Vi·x+qlocal_y·x²/2. Existing evidence does not provide an independently qualified beam-bottom-tension design mapping or complete section action envelope.
- Therefore no currently reviewed schema can certify a saved action as factored or unfactored solely from its name, a factor>1, “VERIFIED” status, load-source text or signed/absolute peak. Both factor status and Indian-code applicability remain **UNQUALIFIED**. No original result was relabeled.

## Implemented qualification boundaries

**Manual moment:** every beam calculation now includes demand_provenance:
MANUAL_DECLARED_UNVERIFIED / DECLARED_FACTORED_NOT_VERIFIED; verified_saved_design_demand=false. Existing WITHIN_LIMITED_CHECKS is explicitly arithmetic on declared inputs, not approval or source verification. Linking saved reference evidence never replaces the manually supplied value or promotes it to a verified saved design demand.

**Optional saved reference:** existing request triplet must identify exact result ID, result digest and case/combination name together. Existing backend ownership/current-revision/source freshness remains mandatory. Inspector rejects:
- result/document/revision/input digest mismatches, missing numerical verification metadata or units;
- absent/ambiguous case identity, conflicting duplicate primary/subcase records;
- independent/combination type conflicts, unknown/duplicate case references, inconsistent factors/source/superposition evidence;
- applied nodal/uniform/self-weight vectors inconsistent with exact declared inputs, reconstructed using the **existing pure frame_loads.normalize/combine** functions;
- missing or unsupported coordinate mapping, unknown component/member, non-East member, rotated/scaled source mapping or conflicting saved section sizes;
- nonfinite signed moment/axial samples, missing/reversed/sloping sample axes or invalid planar positions.

The ordinary result format duplicates its primary case within load_case_results. Identical relevant case payloads are recognized deterministically; conflicting duplicates fail. Legacy/incomplete sources now fail explicitly rather than receiving guessed default units or a default “Saved case.”

Consistent saved evidence returns **REFERENCE_ONLY** / UNQUALIFIED_FACTORED_STATUS_NOT_IDENTIFIED, never an approved design moment. It retains signed N·m and kN·m samples, source-input units, exact case/combination identity/factors, sample digest and current-at-request freshness. design_moment_knm=null and verified_saved_design_demand=false even for a numerically verified combination. These checks establish format/metadata consistency, not that a saved solver result was independently re-solved or that its declared loads are physically correct.

**UI:** clearly shows manually declared versus referenced demand, exact result digest and case/combination, current revision, signed sample range and units, user-declared factor list and unqualified factored status. Partial source identity disables validation. Wrong returned reference identity is rejected; stale/unauthorized-source failures do not retry without the source. Existing project/revision/component switching, edit invalidation, delayed-response rejection and no Apply/Save/approval behavior remain.

Sign is **preserved**, not guessed: an absolute peak is diagnostic only and cannot be mapped automatically to positive bottom-tension design. Axial sample values are retained but no pure-bending applicability is inferred from them. Reference-only sources cannot feed an automatic capacity/demand decision. A source may be current at request time; no continuous server push freshness guarantee is claimed.

## Indian Standards evidence and blocked calculation

| Reference | Evidence available / conclusion |
|---|---|
| [IS456 official BIS preview target](https://www.services.bis.gov.in/tmp/SR456.pdf) | Direct retrieval returned404 in this implementation review. Historical2000 profile remains unqualified against complete base/amendment pack. |
| [IS456 Amendment6 target](https://services.bis.gov.in/tmp/CED19013804_03062024_1.pdf) | Direct retrieval returned404. Amendments1–6 and possible later supersession/corrigenda not authenticated as a complete pack. No Table18 factors implemented from memory/index snippets. |
| [BIS IS875 Part1 catalog](https://standards.bis.gov.in/website/standard-details?encryptedId=eyJpdiI6ImVrdnhOdWpjOWMwcllRRDltUndRaWc9PSIsInZhbHVlIjoiYlBlZmhFT3lIa0RUK0NnSmxIRWtIdz09IiwibWFjIjoiZDJmYzQ3MWYxNjMwZWExMTkyOWIxN2NjYmEwYjhkMTFhNjYyMjNmNGYzYjgxN2I1NGI0YTgzYTg2NzEwMmE4YiIsInRhZyI6IiJ9) | Official indexed record identifies Part1:1987 superseded by2026. This is edition metadata, not authenticated2026 densities/provisions or a legal adoption decision. No old density table or blanket1987 profile substituted. |
| IS875 Part2:1987 imposed loads / Part5:1987 combinations | Identified in prior Gate2O/2W matrix and official indexed references; complete current clauses/amendments/adoption not acquired. Occupancy, characteristic actions, reductions and governing combinations unqualified. |
| [Government PIB, 1April2026](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2247533&lang=2&reg=48) | Reports Part1:2016 seismic zoning remains current after revised zoning withdrawal. This does not establish all IS1893 parts/clauses/transition provisions. Seismic factors/demand excluded. |

**Decision:** source schema lacks authenticated action categories and factor basis; authoritative combination provisions are insufficient. Accordingly this gate implements **only safe provenance/rejection behavior**, as explicitly permitted by the request. No Indian gravity factor profile, wind/seismic combination, automatic load factoring or new solver is enabled. The existing user-factor arithmetic is reused solely to check saved metadata consistency and stays NOT_CODE_QUALIFIED.

Current full IS456/875/1893 applicability, complete standards pack and independent engineer acceptance remain BLOCKED. The previous [standards matrix/checklist](STANDARDS-QUALIFICATION-PRIOR-RESULTS.md) remains available. Source-code changes in this gate implement the newly authorized provenance scope, not the earlier report's unapproved standards/formula recommendations.

## Numerical cases and focused verification

Synthetic independent case has signed samples −40000,+80000,−20000 N·m. Displayed signed range is **−40 to +80 kN·m**, even when the solver input label is N-mm, because saved outputs are already canonical N·m. Decimal division independently verifies80000/1000=80; no absolute-value sign promotion.

Synthetic L case is −10000,+20000,−5000 N·m. An **arbitrary non-code** existing-format combination with supplied factors1.2D+1.3L records −61000,+122000,−30500 N·m (−61 to+122 kN·m). Hand arithmetic1.2×80000+1.3×20000=122000. This is not an IS factor set, not a newly performed structural solve, and not qualified as a design action. The separate typed100 kN·m remains100; neither80 nor122 silently substitutes.

| Check | Result / evidence |
|---|---|
| Backend | **30 tests passed**, [log](demand-backend-tests-complete.log):11 new provenance/route-body tests,9 retained Gate2V arithmetic/domain tests and10 Gate2U regressions. |
| Frontend | **17 tests passed**, [log](demand-frontend-tests-final.log):12 beam UI tests and5 existing footing evidence/overlay tests. |
| TypeScript | **PASS**, portable Node24.22.1, tsc --noEmit --incremental false, exit0. [Recorded results](demand-verification.json). |
| Scoped ESLint | **PASS**, BeamFlexurePanel and its test, max-warnings=0, exit0. |
| Database/solver/live auth | **Not executed.** No production build, browser/normal service restart or cloud connection. |

New negatives cover wrong ownership/project/revision, source digest and stale status; absent/ambiguous case or component; malformed units/mapping/positions; altered input/factor/applied-vector metadata; false factored labels; partial UI source identities, wrong returned case and no source-free fallback retry. Numerical sources remain unqualified even when source claims FACTORED_VERIFIED.

Tests use disposable synthesized objects and a reviewed bootstrap that blocks database/env opens/connections, app startup/DB/Firebase/OpenSees imports, network and child execution. Existing pure load normalization and section arithmetic only. Route tests execute AST-extracted read-only handler bodies with ownership/current-result stubs, **not live HTTP/database/authentication qualification**. Prior Gate2V's old permissive reference fixtures are not rerun as passing current provenance contracts; their historical files remain unchanged. Frontend uses mock API, prior process guard, disabled env loading and disposable Vite output.

No independent structural engineer has signed these test assumptions; test arithmetic and code review do not approve engineering safety.

## Preservation and remaining limits

**35 selected pre/post SHA-256/size records unchanged**: [comparison](demand-preservation-comparison.json), [before](demand-preservation-before.json), [after](demand-preservation-after.json). Same selected allowlist as Gate2V, including original separate accounting/history databases, fresh stores, security/auth and normal/fresh launchers; fingerprint-only reads, no SQL connections. Full original CAD/solver/result trees were not rehashed; this is selected-file evidence, not blanket original-data certification.

**backend/dev.db was never accessed, statted, hashed, copied or tested.** Its prior incident remains unresolved. No historical CAD/model/revision/solver/result/history/accounting mutation, no fresh-store seeding, original cleanup, normal launcher/runtime change, website restart, cloud/billing/deployment/Firebase/ADC activation, inference, Git or installation. The archived prior standards report matched its original bytes before this RESULTS update; its hash is retained in the demand preservation comparison.

Remaining blockers: authoritative standards/amendment/adoption qualification, trusted characteristic/factored load types, signed bottom-tension action mapping, complete critical-section/envelope and axial/torsional applicability, independent engineer acceptance. Existing beam section limits still exclude shear, deflection, cracking, anchorage, seismic/ductile detailing and whole-member design. Complete fresh/live API authorization behavior and the unresolved database incident are not qualified by offline stubs.

**STOP after Gate2W. Bounded provenance implementation complete; Indian load-combination calculation, full Indian Standards compliance, automatic engineering approval and public launch remain BLOCKED.**

