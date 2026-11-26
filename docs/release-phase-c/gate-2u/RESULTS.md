# Gate 2U — bounded RCC flexure validation implemented

24 October 2026. **Completed one local implementation scope: strain-domain and required-steel validation in the existing IS rectangular RCC footing-strip flexure workflow.** This is not a complete beam/column design feature, full IS compliance or engineering approval. Public launch remains BLOCKED.

## Selection and existing capability review

The existing foundation workflow already has IS stress-block and inverse-area calculations, saved revision/source/method hashes, explicit calculation approval and temporary reinforcement overlays. Extending that path avoids a parallel editor, new solver or an unqualified beam-design interface.

| Capability | Classification after source/evidence review |
|---|---|
| Rectangular nominal RC section mechanics; bounded IS footing flexure | Implemented with independent arithmetic benchmarks; current-edition and independent professional validation insufficient. This gate improves the latter path's domain controls and evidence. |
| RCC beam member design / column interaction and slenderness design | Incomplete/missing as qualified Indian design workflows. Physical column mapping and conceptual beam creation do not establish capacity/design. |
| Steel design | Indian IS800 adapter explicitly NOT_IMPLEMENTED in engineering_codes.py; existing US nominal anchor term is not an Indian substitute. |
| Loading | frame_loads.py implements explicit sourced cases, self-weight and manually supplied combinations. Occupancy/wind/current IS875 automatic generation and comprehensive envelopes not qualified. |
| Seismic / ductile detailing | Complete IS1893/IS13920 implementation missing/not demonstrated; OpenSees availability is not code qualification. No solver executed. |
| Traceability / 3D | Existing foundation API binds project/revision/document/source-demand and implementation hashes. Ownership/approval paths reused unchanged; complete runtime/API regression not executed here. Editor uses temporary ENU overlays and separate Apply/Save. |

Review inputs: Gate 2O standards matrix; foundation_system.py, rc_flexure.py, engineering_codes.py, physical_column.py, frame_loads.py, foundation API and existing editor/overlay components. Older tests/evidence were reviewed, not assumed to prove current full compliance.

## Actual application changes

- **backend/app/services/design/foundation_system.py:** foundation method V1 → V2. Extracted its existing IS equations/bounded 90-step inverse into a validated section helper, used by both existing mat directions. Requires explicit MM_MPA_KNM units, finite positive geometry/area, nonnegative moment, supported cube grades/Fe415 or Fe500 and Es=200000 MPa. Missing fields, mixed unit declarations, numeric strings and invalid dimensions fail validation. The existing IS profile now rejects other steel modulus values rather than applying the same tabulated limit silently.
- Zero moment gives zero flexural steel plus the separately identified existing footing minimum. Above-limit demand cannot return an extrapolated required area. Over-reinforced provided sections cannot return yielded-steel resistance. A minimum-area requirement outside the supported domain is also rejected. Direct rc_checks calls reject nonfinite geometry/action/pressure and negative action/pressure.
- New evidence records canonical inputs, units, provided neutral axis versus limit, limiting steel/moment, domain statuses, inverse reconstruction/residual, edition limitations and approval DISABLED. Existing API already retains original input sources, load/revision identity and implementation hashes. No new persistence route or automatic write introduced. Historical rows were not changed; the existing method-manifest freshness mechanism requires re-review rather than relabeling old results.
- **frontend/components/model-editor/ISFlexureEvidence.tsx:** displays these limits and unsupported-domain warnings in **FoundationSystemPanel.tsx**. Stale results hide numerical limits; missing/unknown evidence is not revalidated. Explicitly distinguishes footing minimum from beam minimum and lists excluded checks. **frontend/lib/foundation-visual.ts** adds optional evidence typing only; renderer equations/transforms unchanged.
- No material, geometry, code load factor, soil value, support or connection was invented or changed in any saved project.

This is a footing-strip section check, although the rectangular-section bending equations are also building blocks for beams. **Do not use its 0.12%-gross footing minimum as beam reinforcement design.** No beam member, compression-steel, axial-column or seismic design was added.

## Numerical evidence

Synthetic hand-declared section: b=300 mm, h=500 mm, d=450 mm, cube fck=25 MPa, fy=415 MPa, Es=200000 MPa, As=1000 mm², supplied factored M=100 kN·m.

| Quantity | Checked result |
|---|---:|
| T and C in supported stress-block equilibrium | 361050 N |
| xu / tabulated limit | 133.722222222 /216 mm |
| Section design-stress-block moment | 142.1947285 kN·m |
| Independently inverted flexural area | 671.819536138 mm² |
| Existing footing minimum / governing required area | 180 /671.819536138 mm² |
| Limiting singly reinforced moment | 209.532096 kN·m |
| Reconstructed moment / residual | 100 /0 kN·m |

Independent 50-digit Decimal calculation solves the quadratic in neutral-axis depth; production retains area bisection. Separate m/Pa/Nm arithmetic checks conversion and equilibrium, plus geometric scaling. Ten concrete/steel combinations check limiting moments. Tests bracket Fe415/500 limits, over-reinforcement, zero/tiny moment, missing/invalid inputs and low-depth minimum conflict. These are independent calculation approaches by the implementation author, **not an independent engineer's certification**. Rounded published xu/d limits retained explicitly.

## Focused verification

- **10 backend tests passed**, 0.002s: [final log](backend-tests-final.log); [numerical evidence](disposable/numerical-evidence.json).
- **5 frontend tests passed**, 1.46s total: [log](frontend-tests-complete.log). Includes stale/missing/malformed evidence and pure synthetic 3D overlay orientation: 16 bars, EW/NS axes, mm→ENU-m depths and no input mutation.
- **TypeScript passed**, noEmit/incremental=false, Node24.22.1: [log](typescript-final.log).
- New evidence component/test and touched type module **scoped ESLint passed**: [log](lint-final.log).
- Including the parent panel with max-warnings=0 reports **one pre-existing Next navigation warning** at window.location.assign, zero errors: [log](lint.log). It was not changed to expand this engineering task.
- No production build or live browser/GPU test. Associated UI and overlay were checked with isolated fixtures; normal website/3D scene was not opened or restarted. Actual saved-result/API flow and GPU rendering remain unproven by this run.
- Early frontend attempts failed before tests: Node preload Windows path quoting, then existing config's __dirname under native loader. Retained logs; final isolated config disables env loading and puts caches in this gate's disposable folder. No dependency/config upgrade.

## Isolation and preservation

The reviewed standalone [bootstrap](run_focused.py) bypasses backend pytest/conftest, imports no application startup/routes/settings, rejects every SQLite connection and database/env file open, blocks network/children and DB/Firebase/OpenSees imports, and restricts Python writes to a new disposable directory. Only section arithmetic/rc_checks executes; no soil/contact/structural solver run. Frontend process guard denies backend/private-store/database/env reads and external network calls; Node24 and native config loading used. Guards are cooperative process controls, not a hostile-native-code sandbox or qualification of the earlier broad suite.

**35 selected before/after SHA-256/size records match**: [comparison](preservation-comparison.json). This reuses the incident manifest's allowlisted paths, excluding dev.db entirely and the deliberately modified foundation module. Includes other selected historical databases/accounting files, both fresh databases, Firebase/security boundaries and normal/fresh launchers; hashes only, no DB connection. No CAD/result/history data was copied into fixtures. Full CAD/solver-storage trees were not rehashed, so this is selected-file evidence, not a full historical-data certification.

**backend/dev.db was never accessed, statted, hashed, copied or tested.** The earlier incident remains unresolved and Gate 2R not fully passed. No website restart, data migration, live auth/ADC change, cloud/billing/Git/install/inference/solver or original cleanup.

## Standards and next task

[STANDARDS.md](STANDARDS.md) separates confirmed source/edition facts from missing amendment/adoption qualification. Current full IS-code compliance remains blocked.

Recommended next engineering task, **not started**: qualify a narrowly scoped RCC rectangular beam member workflow using reviewed current IS456 provisions, beam-specific minimum/maximum steel and strain/domain checks, sourced factored demand, then independent engineer benchmarks. Reuse these section mathematics but never import footing minimum/detailing rules into beams. Shear, serviceability and seismic detailing require their own qualification before member adequacy.

**STOP after Gate 2U.**
