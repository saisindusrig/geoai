# Gate 2V — Indian RCC beam flexure, limited validation

24 October 2026. **One bounded beam-section capability implemented and locally verified. No engineering approval, full IS compliance or public launch.**

## Implemented scope and exact application files

| File | Change |
|---|---|
| backend/app/services/design/beam_flexure.py | New strict beam input/domain validation, beam reinforcement rules, read-only geometry/source binding, calculation evidence and implementation manifest. |
| backend/app/services/design/foundation_system.py | Extracts Gate 2U equilibrium/inverse into is_rectangular_flexure_core. Member-specific minima stay in adapters: existing footing wrapper retains its 0.12%-gross rule; beam never calls that wrapper. |
| backend/app/api/routes/physical_frames.py | Adds GET /api/projects/{id}/engineering/assembly/beam-flexure-context and POST /beam-flexure-validate to the existing registered router. Reuses current-revision, ownership and saved-result freshness gates; no database writes or solver calls. |
| frontend/components/model-editor/BeamFlexurePanel.tsx | New **Beam Flexure — Limited Validation** input/evidence panel; no defaults for critical engineering values and no Apply/Save/approval. |
| frontend/components/model-editor/StructuralVisualPanel.tsx | Opens the panel for the selected saved beam inside the existing structural-results workflow. No renderer/editor duplication. |
| frontend/components/model-editor/BeamFlexurePanel.test.tsx | Eight isolated component/session/identity tests. |

New gate evidence/tooling: this RESULTS.md, test_beam_flexure.py, run_focused.py, vitest.config.mjs, numerical-evidence.json under disposable/, focused logs, verification-results.json and three preservation JSON files. No other application source or launcher changed. No Git command was used.

## Supported beam checks

Horizontal independent rectangular box beam, local X length/Y width/Z depth, unit scale, no parent or roll/tilt; saved metric local ENU geometry. Positive bending/bottom tension only, no axial force/torsion. Cube grades M20/25/30/35/40; Fe415/Fe500; Es=200000 MPa; D<=750 mm implementation boundary. Sources and reviewed assumptions required. D and b must match the saved model; d must be finite, positive and less than D. Units explicitly MM_MPA_KNM.

- Reuses Gate 2U's rectangular section equilibrium, bounded 90-step steel-area inverse and rounded neutral-axis limits: .48d Fe415 / .46d Fe500.
- **Beam minimum:** As,min=0.85bd/fy. **Beam maximum:** As,max=0.04bD, using total D rather than effective d. The footing minimum is never applied.
- Governing required steel is max(flexural area, beam minimum), only inside the supported singly reinforced domain and gross maximum.
- Above-limit moment, over-reinforcement or above-gross-maximum provision returns REJECTED_UNSUPPORTED_DOMAIN with required steel and provided resistance null. A below-minimum or insufficient valid section returns EXCEEDS_LIMITED_CHECKS, not approval.
- Missing/invalid dimensions, nonfinite/negative demand, wrong units/grades/modulus, unsupported profile/shape/tension face or nonzero axial/torsional demand fail validation. No code coefficient is extrapolated to another edition.
- Evidence includes provided/required area, limiting moment/area, trial neutral axis, input assumptions, inverse reconstruction/force residuals, source references and engineering_approval=DISABLED.

Effective depth and provided steel area are explicit source declarations; no cover/bar arrangement/material inferred from CAD. Bar fit and detailing remain excluded. A trial yielded-steel axis beyond the limit is diagnostic only, never accepted as a resistance solution.

## Source-demand, revision and ownership

The context endpoint checks existing user ownership and latest saved revision, returns the server-computed document digest and implementation manifest. Validation checks these again and binds exact project/revision/component geometry, canonical input digest, declared factored demand/load-case/source digest, implementation hashes and response digest. Manifest covers beam, shared section, nominal RC and strict-input modules; response also records the adapter source hash.

**Factored action is independently declared, not authenticated by a text field.** No saved unfactored peak is automatically factored or substituted. The read-only API additionally supports an optional saved physical-frame reference only when exact result ID, digest and load case are supplied together and existing ownership/current-status checks pass. Missing/stale/wrong-case references fail. Its sample peak remains REFERENCE_ONLY_NOT_FACTORED_DEMAND. The initial UI uses explicitly declared factored action and does not auto-link any saved result.

The UI clears results/assumption review on edits, hides results during a model draft/preview, remounts on project/revision/component changes, discards delayed responses and rejects mismatched returned identities. Existing API session authorization remains mandatory. All results are **unsaved**; neither model nor engineering-result persistence is invoked. Saved historical evidence is never relabeled.

## Standards and exact qualification

**Selected basis: historical IS 456:2000 limited beam provisions, not a fully verified current amendment/adoption profile.**

| Source | Verified finding and limitation |
|---|---|
| [BIS official standard identification](https://lims.bis.gov.in/home/search_is_number/?is_number__doc_no=456), [BIS preview index](https://www.services.bis.gov.in/tmp/SR456.pdf) | Official records identify IS456:2000, fourth revision. Direct preview retrieval returned404; catalog references to other standards do not certify IS456 amendment completeness. |
| [BIS Amendment6, April2024](https://services.bis.gov.in/tmp/CED19013804_03062024_1.pdf) | Official indexed amendment exists. Direct retrieval returned404. Full amendments1–6, any later supersession and legal adoption remain unqualified; absence of a found replacement is not proof none exists. |
| [IIT Kharagpur/NPTEL lesson5](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m3l5.pdf), equations3.15–3.24/Table3.2 | Corroborates the historical stress-block equations and rounded grade limits reused from Gate2U. |
| [IIT Kharagpur/NPTEL lesson16](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m6l16.pdf), PDF page9, §6.16.8(a) | Explicitly maps IS456 clause26.5.1.1 and distinguishes minimum with d from maximum with overall D. Only those beam reinforcement provisions used; no torsion design imported from this lesson. |
| [Government-hosted BIS NBC2016](https://fire.py.gov.in/sites/default/files/nbc-2016-volume-1.pdf), §25.5.1.1 indexed excerpt | Corroborates minimum and 0.04bD maximum. Full PDF exceeds retrieval limit; indexed corroboration only, not an NBC/current-code substitute or complete authenticated source pack. |
| [Tamil Nadu government guide](https://www.tnrd.tn.gov.in/buildings_design/Buildings.pdf) | Its indexed maximum uses ambiguous lowercase bd. Not adopted as sole authority; the explicit overall-D sources above govern this historical implementation. |

Mathematical and historical provision corroboration is separate from current-code qualification. **Current-edition compliance, amendment effects and engineer/jurisdiction acceptance remain unsupported.** A request for a current/full-compliance profile is rejected rather than falling back. Shear, deflection, cracking, anchorage, spacing/fit, ductile/seismic detailing, stability and whole-member adequacy remain unqualified.

## Independent numerical evidence

Hand-declared synthetic b=300 mm, D=500 mm, d=450 mm, fck=25 MPa cube, fy=415 MPa, Es=200000 MPa, provided As=1000 mm², declared factored M=100 kN·m:

| Quantity | Result |
|---|---:|
| Beam minimum / maximum | 276.506024096 /6000 mm² |
| Required flexural area and governing required area | 671.819536138 mm² |
| Trial xu / limit | 133.722222222 /216 mm |
| Provided section moment / limiting moment | 142.1947285 /209.532096 kN·m |
| Compression / tension | 361050 /361050 N |
| Inverse moment residual / force residual | 0 kN·m /0 N |

50-digit Decimal arithmetic solves the independent quadratic in xu instead of production area bisection. Separate m/Pa/Nm equilibrium checks units. Ten concrete/steel combinations, limit boundaries, zero/tiny demand, over-reinforcement, gross maximum and below-minimum provision tested. The [published NPTEL lesson9 example](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m4l9.pdf), PDF page11, independently corroborates min212.5 and max5750 mm² for b250,d500,D575,Fe500. Only these reinforcement bounds are benchmarked; its doubly reinforced design is not supported here.

These are independent calculation approaches and a published numerical reference, **not an independent licensed engineer's certification**. [Complete synthetic calculation and hashes](disposable/numerical-evidence.json).

## Focused verification

- **23 backend tests passed:** 13 beam/binding/route-body cases plus all10 Gate2U regressions, including the existing ACI benchmark. [Log](backend-tests-final.log).
- **13 frontend tests passed:** 8 beam tests plus5 existing footing UI/overlay tests. [Log](frontend-tests-complete.log).
- **TypeScript passed** (noEmit, incremental=false) using portable Node24.22.1.
- **Scoped ESLint passed** on both new component files and the modified StructuralVisualPanel, max-warnings=0. Initial unused-import/cleanup-ref warnings fixed; original log retained.
- [Recorded command exit results](verification-results.json). No installation, production build, app startup, normal-site browser run or structural solver.
- Backend ownership/freshness tests execute AST-extracted read-only handler bodies with synthetic context/result stubs. They are **not HTTP integration, live database or real authentication qualification**. Pydantic contracts and pure arithmetic run directly.
- Standalone bootstrap bypasses backend conftest/startup; rejects every SQLite connect, database/env open, app/DB/Firebase/OpenSees import, socket/child process and out-of-fixture Python write. Frontend uses mocked API, disabled env loading, disposable cache and the prior process guard. These are cooperative test controls, not a hostile-native-code sandbox.

## Preservation and remaining limits

**35 selected SHA-256/size records match before/after:** [comparison](preservation-comparison.json). Includes selected historical databases/accounting, both fresh stores, Firebase/security code and normal/fresh launchers. Fingerprint-only reads; no records queried. The allowlist is reused from Gate2U and excludes the deliberately edited section module. No full CAD/solver-storage rehash was repeated; selected-file evidence is not a blanket historical-data certificate.

**backend/dev.db was never accessed, statted, hashed, copied or tested.** Its prior incident remains unresolved. No original CAD/model/revision/result/history/accounting mutation, fresh-store seeding, launcher/runtime switch, Firebase/ADC activation, live user, cloud/billing/deploy/Git/install/inference/solver/cleanup.

The normal website was not restarted. UI/API wiring is implemented in the existing application but was verified offline; current running-service availability is not claimed. Real project material/demand authentication, a complete current standards pack, independent engineering review and complete beam/column/member checks remain blockers.

**STOP after Gate2V. Public launch and automatic engineering approval remain BLOCKED.**
