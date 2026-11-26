# Engineering validation and standards qualification

24 October 2026. **Arithmetic/provenance regression PASS; full Indian Standards and actual design adequacy BLOCKED.** No structural solver was imported or executed. No saved user result or original CAD was used as a test fixture.

## Existing calculation reviewed

`foundation_system.is_rectangular_flexure_core` supplies bounded section equilibrium/inversion. Its footing adapter adds a footing mat minimum. `beam_flexure.calculate` separately supplies beam minimum/maximum and rejects unsupported neutral-axis, demand and reinforcement domains. No formula or material coefficient was changed in this task.

Historical profile traceability, **not authenticated current-code qualification**:

- IS456:2000 clause38.1 / AnnexG: section equilibrium and lever arm. The archived [IIT Kharagpur flexure lesson](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m3l5.pdf), equations3.15–3.24/table3.2, corroborates the historical stress-block mathematics and rounded grade-dependent neutral-axis limits. This is teaching material, not a complete BIS amendment source.
- IS456:2000 clause26.5.1.1(a): beam minimum tension steel. Clause26.5.1.1(b): gross-section maximum using total depth D. The [IIT reinforcement discussion](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m6l16.pdf), section6.16.8(a), corroborates these historical beam requirements. Its broader torsion design is not implemented here.
- Applicability remains one rectangular, singly reinforced, positive bottom-tension section, explicit d<D, supported M20–M40/Fe415 or Fe500, declared Es, zero axial/torsion and D<=750mm. No automatic span, load category, top-tension reversal, flanged/compression-steel section or complete member qualification.

Source acquisition/edition decision and independent engineer approval remain required for every provision. No inaccessible amendment was assumed irrelevant.

## Current authoritative-source availability

Official public references were checked without cloud credentials or application access. No paid document acquisition was undertaken.

1. **IS456 — BLOCKED for complete current source pack.** [BIS base preview target](https://www.services.bis.gov.in/tmp/SR456.pdf) returned404. Amendment6 is identified by the official search index as April2024, but both [www PDF target](https://www.services.bis.gov.in/tmp/CED19013804_03062024_1.pdf) and its non-www form returned404. [Associated authorization target](https://www.services.bis.gov.in/tmp/DCCED19013804_03062024_1.pdf) also returned404. Indexed excerpts are not authenticated full amendments. Complete base, amendments1–6, any later notices and site adoption remain unqualified.
2. **IS800 — BLOCKED.** Official BIS indexed catalog identifies2007/Amendment2; complete clauses, amendment impact and site applicability were not acquired. Existing Indian steel adapter remains NOT_IMPLEMENTED. An ACI nominal steel term cannot substitute.
3. **IS875 — BLOCKED.** Official BIS indexed Part1 record references the2026 replacement; Part2 indexed record identifies1987. Current Part1 text/densities, Part2/Part5 complete amendments, action categories and combination applicability remain unauthenticated. No gravity factor profile was introduced; no legacy density table silently substituted.
4. **IS1893 — BLOCKED.** Catalog/withdrawal/transition identification requires care; current search records mention2016 and a withdrawn2025 record. The prior [government zonation statement](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2247533&lang=2&reg=48) is limited to its stated zoning position, not full clause or all-part qualification. No seismic coefficient/combination enabled.
5. **IS13920 — BLOCKED.** Official indexed catalog identifies2016 and Amendment2. Full ductile-detailing provisions, amendment scope and applicability not authenticated here; no seismic detailing checks enabled.
6. **IS1786 — BLOCKED for material certification.** Official indexed catalog identifies2008 and Amendment4. A declared fy is not certified bar grade, ductility, test evidence or complete amended material compliance.
7. **NBC/SP7 — BLOCKED.** Prior Gate2O records a2016-to-SP7:2026 catalog transition and incomplete Gazette/adoption verification. That finding is carried forward, not newly verified full NBC text. No whole-building, local-law or approval claim.

Exact catalog/Gazette links and historical research remain in [Gate2O’s standards register](../gate-2o/INDIAN-STANDARDS-MATRIX.md). Clause-level prior review is retained in [the archived Gate2W qualification report](../gate-2w/STANDARDS-QUALIFICATION-PRIOR-RESULTS.md). Newly observed index metadata does not promote any of those incomplete source packs to verified.

## Independent numerical checks executed now

Synthetic section b=300mm, D=500mm, d=450mm, fck=25MPa, fy=415MPa, As=1000mm², manually declared M=100kN·m:

- Independent 50-digit Decimal equilibrium: T=361050N, xu=133.7222222222mm. Resistance **142.1947285kN·m**.
- Independent quadratic inversion gives required flexural As **671.8195361380mm²**. This is checked against the existing bounded bisection rather than calling that bisection as the reference solution.
- Beam minimum **276.5060240964mm²**, maximum **6000mm²**. The footing gross-area minimum for this geometry is180mm² and is expressly not used for the beam.
- Historical rounded-limit comparison: xu,lim=216mm, As,lim≈1615.2887411716mm², Mlim≈209.532096kN·m. Current synthetic calculation residuals are0 at reported precision. Rounded published strain-limit treatment still requires independent standards review.
- Separate b250/d500/D575/Fe500 example gives minimum212.5mm² and maximum5750mm². Cross-unit SI force/length calculation agrees with mm/MPa/kN·m output.
- Tests exercise10 concrete/steel combinations, exact/over-limit moments, minimum boundaries, zero/tiny demand, over-reinforcement, invalid/nonfinite/missing dimensions, units, grades and unsupported conditions. Assertions use the existing documented decimal tolerances; they are numerical regression tolerances, not construction tolerances.

Current generated [beam fixture](disposable/beam.json) is synthetic, unsaved and approval-disabled. Its result digest and method manifest bind this implementation snapshot. The full recorded assertions are in the reused Gate2U/2V tests and current [backend log](backend-final-3.log).

## Demand and result evidence

Synthetic saved-format fixtures have signed moments−40000/80000/−20000N·m, displayed as−40/80/−20kN·m. Their original solver-input label N-mm does not cause a second conversion of canonical saved N·m output. An arbitrary synthetic combination1.2D+1.3L has sample extrema−61/+122kN·m. These factors are deliberately **not an IS profile**. Both independent and combined references retain `design_moment_knm=null` and `verified_saved_design_demand=false`.

Owned/current-source route logic is executed by extraction with explicit fixture dependencies, not a real HTTP/SQL/Firebase session. Tests reject wrong project/user/revision/result hash, stale status and source conflicts. New malformed containers become explicit422 rejection. The manual100kN·m input remains independent of the reference80kN·m sample maximum.

## Independent engineer review required

Before enabling any real design profile: obtain and hash authorized full standards/amendments; determine jurisdiction/edition adoption; confirm each flexural clause and rounded-limit interpretation; validate action categories, characteristic/factored basis, axes/sign/face and exact source revision; approve material and reinforcement evidence; establish independent normal/edge benchmarks and tolerances; assess shear/serviceability/detailing/stability and column/connection interactions separately. Record qualified reviewer identity, scope, exclusions and signed disposition. No software banner, mock test or academic corroboration grants construction approval.

**Next engineering implementation after source qualification:** one narrow beam-shear applicability/resistance profile with authenticated tables/provisions, explicit stirrup/material inputs and independent boundary/interpolation benchmarks. It remains a recommendation, not an enabled feature or a solver authorization.

