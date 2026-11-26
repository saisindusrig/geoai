# Gate 2U — Indian Standards source and applicability record

Public authoritative-source research, 24 October 2026. No copyrighted standard text reproduced. A catalog preview, educational calculation or synthetic benchmark is not the authorized complete standard/amendment pack or a jurisdiction's adoption decision.

## Selected flexure check

- **Verified identification:** official [BIS preview of IS456:2000](https://www.services.bis.gov.in/tmp/SR456.pdf) identifies the fourth revision and general RC scope. Its old reaffirmation date is not proof of complete current status.
- **Confirmed existence, incomplete acquisition:** BIS's indexed [Amendment6 record](https://www.services.bis.gov.in/tmp/CED19013804_03062024_1.pdf) identifies amendments to IS456:2000. Direct retrieval returned404; [Gazette target from Gate2O](https://egazette.gov.in/WriteReadData/2024/254982.pdf) returned502. Full amendments1–6, any subsequent final revision/withdrawal and clause-by-clause impact were **not** authenticated here. The existing IS456-2000-A1A2 profile remains explicitly legacy/unqualified for current full-code use.
- **Verified independent technical derivation:** [IIT Kharagpur/NPTEL lesson5](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m3l5.pdf), equations3.15–3.24/Table3.2, corroborates the existing force/lever-arm model and rounded Fe415/Fe500 limits. The implementation retains 0.87fyAs, 0.36fckb·xu and lever arm d−0.42xu; no approximate rounded moment coefficient substituted. The inverse uses the existing bounded iteration.
- The tabulated limits are rounded conventions. The narrowed Es=200000-MPa boundary avoids silently reusing them for arbitrary modulus assumptions. Concrete cube strength stays distinct from the separate cylinder-based nominal calculation.
- **Verified in software:** required inputs, bounded pure-bending arithmetic and rejection/evidence behavior. **Not verified:** full current-code compliance, material certificates, site-specific assumptions, legal adoption or construction safety.
- The existing footing minimum/detailing provisions were retained, not newly certified. Beam-specific minimum steel, shear, fatigue, development, crack/deflection limits, axial force, prestress/compression steel and ductile detailing remain outside this completed section scope.

## Related standards — no automatic load/detailing implementation

| Standard | Authoritative edition finding | Applicability / remaining qualification |
|---|---|---|
| IS875 Part1 | [BIS catalog record](https://standards.bis.gov.in/website/standard-details?encryptedId=eyJpdiI6ImVrdnhOdWpjOWMwcllRRDltUndRaWc9PSIsInZhbHVlIjoiYlBlZmhFT3lIa0RUK0NnSmxIRWtIdz09IiwibWFjIjoiZDJmYzQ3MWYxNjMwZWExMTkyOWIxN2NjYmEwYjhkMTFhNjYyMjNmNGYzYjgxN2I1NGI0YTgzYTg2NzEwMmE4YiIsInRhZyI6IiJ9) explicitly lists 1987 withdrawn20September2026, superseded by2026. | Supplied section moment is not generated from densities. Existing generic IS875-1987 context must not be represented as current Part1 load qualification. No load-standard value or old record rewritten. |
| IS875 Parts2/3/5 | Current official indexed records support Part2:1987, Part3:2015, Part5:1987; complete amendments/adoption not authenticated. [BIS catalog](https://standards.bis.gov.in/). | Factored actions/combinations require engineer sources. This gate generates no imposed/wind/special loads or factors; not load-code validation. |
| IS1893 | [Government PIB1April2026](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2247533&lang=2&reg=48) says Part1:2016 zoning remains current after revised zoning withdrawal in March2026. | Does not establish every clause/part's transition status or a building's seismic applicability. No seismic demand/capacity design implemented; amendment/withdrawal reconciliation still required. |
| IS13920 | [BIS catalog](https://standards.bis.gov.in/website/standard-details?encryptedId=eyJpdiI6Ik9yaTN1NC9ERTFvYVN5b1UwTG1ZUVE9PSIsInZhbHVlIjoiRHdrTlIzRloyOXg1WXFqMUN6ZTVBdz09IiwibWFjIjoiNmM5NTg5NzU4ZTIwOTNlMDkwMjcyZDg1MzM1MjEzMmNlNGYwMjc2MGVjMWFjYjM2ODdjYWRhOGQyNzE2MDU1NiIsInRhZyI6IiJ9) identifies2016 and amendments2017/2020. | Scope is ductile seismic design/detailing; full amendment text not qualified. No capacity-design, joints, confinement, anchorage/lap or seismic reinforcement claims. |

For a future enabled design profile obtain authorized complete sources/amendments, record hashes and exact provisions, establish local applicability and independent professional review. Engineer must confirm action provenance/factoring, section orientation, effective depth, cube grade, steel grade/modulus, material evidence and which other checks govern. Do not infer these from conceptual CAD or a passing flexure result.

No full IS875/1893/13920 compliance is implied by retaining an explicitly supplied moment. Source equations are technically corroborated; the complete current standard profile remains **NOT QUALIFIED**.
