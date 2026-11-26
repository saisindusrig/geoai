# Gate 2W — standards qualification evidence and stop report

24 October 2026, Asia/Calcutta. **OVERALL: BLOCKED.** Documentation review complete; standards qualification stopped because the authoritative base text and complete applicable amendment pack were not available for authentication. No code, formula, UI, saved evidence or runtime setting changed.

## Decision and meaning of PASS

PASS below means only the named documentation/static-evidence task passed. It never means current IS compliance, safe construction, professional approval or release permission. BLOCKED means the qualification needs evidence or independent review not obtained here.

| Qualification item | Status | Finding |
|---|---|---|
| Identify implemented profile | PASS | `IS456_2000_RECTANGULAR_BEAM_FLEXURE_LIMITED_V1`; accepted profile `IS456_2000_LIMITED_BEAM_PROVISIONS`. This is a historical 2000 subset, not an authenticated consolidated edition. |
| Identify relevant base edition | PASS, identification only | IS 456:2000, fourth revision, is the claimed basis and appears in official BIS identification/indexed records. This does not establish current applicability. |
| Authenticate complete base clauses and annexes | BLOCKED | BIS preview target returned404. No complete BIS-issued copy was acquired, authenticated or hashed. |
| Establish exact amendment effects for every rule | BLOCKED | Amendment6 is indexed; direct target returned404. Full amendments1–6 unavailable in this review; rule-by-rule unchanged status cannot be certified. |
| Establish current supersession/withdrawal/adoption | BLOCKED | No authenticated current IS456-specific consolidated status/transition decision. Related-standard catalog references and draft revisions are insufficient. |
| Map implementation, assumptions and exclusions | PASS | Static clause map below, with provisional clause attribution explicitly distinguished from normative authentication. |
| Link recorded arithmetic to reviewed implementation | PASS, bounded evidence | All4 source hashes in Gate2V's recorded numerical manifest match current source bytes. No calculation/test rerun and no professional validation implied. |
| Qualify current standard-supported calculations | BLOCKED | Educational/government-hosted corroboration in Gate2V remains supporting evidence; it does not replace the unavailable source pack. |
| Retain strict limited-profile/domain rejection | PASS, static inspection only | Existing Literal/profile/unit/geometry/action gates and rejected-domain null outputs remain unchanged; no new run-time qualification. |
| Independent engineer approval | BLOCKED | No reviewer appointed, authenticated source pack accepted, signed clause decisions or professional sign-off obtained. |
| Preservation of reviewed source/evidence | PASS, selected files only | See preservation records; no original database or historical CAD/result/accounting access. |
| Public launch / full beam adequacy | BLOCKED | This gate grants neither. |

**Stop boundary:** the two direct BIS retrieval failures below were observed during this gate. Further normative qualification stopped; no inaccessible provision was marked verified and no mirror, draft, educational handout or another standard was substituted. The remainder of this report records existing evidence and the unresolved review requirements.

## Source and amendment register

Source status distinguishes (a) available metadata/search-index snippets, (b) content actually retrieved, and (c) authenticated normative text. An official-domain URL or index hit alone is not category(c). No standards PDF was downloaded into the repository, no purchase/login attempted and no copyrighted text reproduced.

| ID / document | Availability / authentication | Permitted use and remaining gap |
|---|---|---|
| S01 — IS456:2000, fourth revision, [BIS LIMS identification](https://lims.bis.gov.in/home/search_is_number/?is_number__doc_no=456) | Official search result available on this date; identifies standard/year/title. **Normative text BLOCKED.** | Identification only. Laboratory scopes/validity dates are not standard reaffirmation, amendment or withdrawal evidence. |
| S02 — [BIS base preview target](https://www.services.bis.gov.in/tmp/SR456.pdf) | Direct open **404 Not Found**. Full text not authenticated. | No clause, figure, annex, note or strength-factor requirement verified from this target. |
| S03 — amendments1–5 to IS456:2000 | Not retrieved/authenticated here. Individual issue dates, texts, applicability and possible corrigenda **BLOCKED**. | All5 must be obtained individually or explicitly included in an authenticated consolidated copy. Do not infer they are irrelevant to flexure because their text is missing. |
| S04 — [Amendment6 target, indexed as April2024](https://services.bis.gov.in/tmp/CED19013804_03062024_1.pdf) | Direct open **404 Not Found**. Identification inherited from official indexed record/Gate2V; complete content unverified. | Its existence is not proof that 26.5.1.1/38.1/AnnexG remain unchanged. No amendment text approved. |
| S05 — [BIS committee programme](https://www.services.bis.gov.in/php/BIS_2.0/bisconnect/pow_new/Pow/download_pow_pdf_dept_commtt/63/190/) | Current search index lists IS456:2000 and an amendment count6; full row/header context not authenticated in this bounded review. | Metadata lead only. The indexed February2026 date is not interpreted as a publication/reaffirmation date without the column header. No new consolidated/current status asserted. |
| S06 — [BIS catalog search](https://standards.bis.gov.in/) | Search returned related-standard pages that reference IS456:2000; no authenticated exact current IS456 status pack obtained. | Do not mistakenly attribute another standard's amendment count or withdrawal status to IS456. Supersession remains BLOCKED. |
| S07 — [IIT Kharagpur/NPTEL lesson5](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m3l5.pdf) | Retrieved/corroborated in Gate2V; not re-fetched after this gate's stop. Educational reference, not BIS normative source. | Equations3.15–3.24 and Table3.2 support historical stress-block/neutral-axis arithmetic. Cannot authenticate amendment effects or legal adoption. |
| S08 — [NPTEL lesson16](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m6l16.pdf), PDF p9 §6.16.8(a) | Gate2V educational corroboration only. | Historical beam minimum and overall-D maximum; not a license to implement its torsion design or infer current conformity. |
| S09 — [NPTEL lesson9](https://archive.nptel.ac.in/content/storage2/courses/105105104/pdf/m4l9.pdf), PDF p11 | Gate2V published numerical corroboration only. | 212.5/5750 mm² reinforcement limits for its b250,d500,D575,Fe500 example. Its doubly reinforced calculation is outside this feature. |
| S10 — [government-hosted NBC2016 PDF](https://fire.py.gov.in/sites/default/files/nbc-2016-volume-1.pdf) | Gate2V indexed excerpt; full retrieval exceeded tool size limit. Not newly authenticated here. | Supporting historical minimum/maximum only, not IS456 text or a current NBC/adoption substitute. |
| S11 — [Tamil Nadu Buildings guide](https://www.tnrd.tn.gov.in/buildings_design/Buildings.pdf) | Gate2V index renders maximum ambiguously as lowercase bd. | Do not use as sole authority for effective-versus-total depth. No formula change proposed from that transcription alone. |

**Exact qualified amendment set: NONE authenticated.** Exact implemented edition claim is historical IS456:2000 limited provisions. For every normative row below, amendments1–6 (plus any later amendment/corrigendum/revision) require an explicit impact determination. “Not verified” must never become “no effect” by omission.

## Clause-by-clause implementation traceability

All clause numbers below are **claimed historical mappings pending confirmation against the complete authorized text**. Code locations are current source references, not a statement that clauses were authenticated.

Abbreviations: b=width, D=overall depth, d=effective depth, fck=cube characteristic strength, fy=steel yield strength, As=tension area. mm/MPa/mm²/kN·m are canonical.

| ID / rule | Claimed historical provision / edition | Current code and evidence | PASS/BLOCKED / engineer decision |
|---|---|---|---|
| T01 — rectangular pure-bending idealization, plane-section/strain assumptions | IS456:2000 §38.1; applicability outside simple flexure must be reviewed | [shared core](</D:/layout project/backend/app/services/design/foundation_system.py:75>); beam shape/face/zero axial/torsion fields [Section](</D:/layout project/backend/app/services/design/beam_flexure.py:26>) | Mapping PASS; normative/applied assumption qualification BLOCKED. No strain field or compression-steel analysis performed. |
| T02 — T=0.87fyAs, C=0.36fck·b·xu, xu=T/(0.36fckb) | §38.1 stress/strain model; AnnexG rectangular-section relations | [core coefficients](</D:/layout project/backend/app/services/design/foundation_system.py:85>); Gate2V Decimal/SI benchmarks | Historical arithmetic corroborated; normative support BLOCKED. Confirm coefficients, rounding, material/strain assumptions and amendment effects; do not substitute 1/1.15 or another edition automatically. |
| T03 — lever arm d−0.42xu; M=T(d−0.42xu)/10^6 | §38.1 stress block / AnnexG; exact subparagraph to confirm | [core](</D:/layout project/backend/app/services/design/foundation_system.py:86>); sample142.1947285 kN·m | Arithmetic record PASS; authoritative clause/figure authentication BLOCKED. Confirm concrete block domain and design-versus-nominal terminology. |
| T04 — xu,lim/d=.48 Fe415, .46 Fe500, Es=200000 MPa | §38.1 tensile-strain requirement and associated tabulated limits; AnnexG | [limits](</D:/layout project/backend/app/services/design/foundation_system.py:84>); grade/modulus fields at line59 | BLOCKED normative qualification. Reviewer must reconcile rounded tabular limits with the exact strain expression at the boundary. No unsupported assertion that rounding is an implementation defect or is universally permitted. |
| T05 — limiting As and limiting M from T=C at xu,lim | Derived from T02–T04, not an independent new code coefficient | [limiting equations](</D:/layout project/backend/app/services/design/foundation_system.py:86>) | Derivation trace PASS; standard-supported domain BLOCKED until T02–T04 authenticated. |
| T06 — required flexural area by monotonic bounded bisection; zero/tiny action; reconstructed moment residual | Numerical implementation of T02–T05, not a BIS-prescribed iterative algorithm | [90-step inverse](</D:/layout project/backend/app/services/design/foundation_system.py:93>); Decimal quadratic reference | Numerical method evidence PASS (prior tests only); acceptance tolerance and boundary interpretation need independent reviewer confirmation. |
| T07 — beam As,min=0.85bd/fy | §26.5.1.1(a), historical2000; amendment impact unknown | [beam minimum](</D:/layout project/backend/app/services/design/beam_flexure.py:101>); NPTEL lesson16; sample276.506024096 mm² | Beam/footing separation PASS; normative current applicability BLOCKED. No 0.12%-gross substitution. |
| T08 — beam As,max=0.04bD | §26.5.1.1(b), historical2000; D=overall depth | [beam maximum](</D:/layout project/backend/app/services/design/beam_flexure.py:102>); NPTEL/NBC corroboration | Overall-D implementation trace PASS; exact clause/notes/amendments BLOCKED. 4% does not establish bar fit/compaction. |
| T09 — required area=max(flexural,min), no extrapolation above limiting or gross maximum | Composition of T05–T08 plus conservative software domain policy | [calculate](</D:/layout project/backend/app/services/design/beam_flexure.py:97>); null outputs on rejected domain | Static policy PASS; no complete section/member approval. Below-minimum result is EXCEEDS_LIMITED_CHECKS, not rejected input; confirm intended review semantics. |
| T10 — cube M20–M40 selected set, Fe415/500 only, explicit d<D, unit bounds | Material/geometry definitions under IS456; exact grade/Es/d clauses must be confirmed from base text; IS1786 as applicable | [inherited input model](</D:/layout project/backend/app/services/design/foundation_system.py:59>) and beam Section | Software allowlist PASS; grade certification, E, effective depth/cover, reinforcement evidence and material standard qualification BLOCKED. No cylinder→cube conversion or source authentication. |
| T11 — D<=750 mm, horizontal box, positive bending/bottom face, zero axial/torsion | §26.5.1.3 side-face threshold is historical context; other geometry restrictions are software limits, not universal IS applicability rules | [bounded beam](</D:/layout project/backend/app/services/design/beam_flexure.py:40>), [geometry](</D:/layout project/backend/app/services/design/beam_flexure.py:64>) | Static restrictions PASS; whole-beam applicability BLOCKED. D<=750 does not exclude deep beams, establish span/depth, lateral stability, fit or ductility. |
| T12 — explicit factored demand; saved sample peak is reference only | IS456 action/material factors and applicable loading/combination standards; **not implemented or qualified by this feature** | [saved_reference](</D:/layout project/backend/app/services/design/beam_flexure.py:84>), [review binding](</D:/layout project/backend/app/services/design/beam_flexure.py:129>) | Declaration/reference separation PASS; project action authenticity, sign convention, governing combinations, load path and whole-span envelope BLOCKED. Never infer them from a text source string/hash. |
| T13 — revision/result/method hashes, source identity, no save/approval | Software provenance requirement; **not an IS clause** | [owned current route](</D:/layout project/backend/app/api/routes/physical_frames.py:185>), [UI](</D:/layout project/frontend/components/model-editor/BeamFlexurePanel.tsx:42>) | Static trace PASS; prior mocked/AST tests do not prove live authorization or engineering acceptance. |
| T14 — shear, deflection, cracking, anchorage, spacing, seismic detailing and columns excluded | Relevant IS456 detailing/serviceability/shear/column provisions and IS13920/IS1893 require separate scope/source packs | Explicit backend/UI limitations | Exclusion disclosure PASS; each excluded capability BLOCKED/unqualified. Do not treat flexure passing as whole-member adequacy. |

No specific amendment is mapped as “irrelevant” or “already implemented” without its complete text. Annex/figure/subclause attributions must be checked and corrected, if needed, during authorized source review.

## Review of existing calculation evidence

Reviewed existing Gate2V files only: [report](../gate-2v/RESULTS.md), [synthetic numerical record](../gate-2v/disposable/numerical-evidence.json), [test source](../gate-2v/test_beam_flexure.py), [recorded checks](../gate-2v/verification-results.json), backend/frontend logs. **No tests/calculations/solver were rerun.**

The retained example uses b300,D500,d450 mm, fck25 MPa cube, fy415 MPa, Es200000 MPa, As1000 mm² and an independently declared100 kN·m action. It records:
- As,min276.506024096 mm²; As,max6000 mm²; required671.819536138 mm².
- Trial xu133.722222222 mm; limit216 mm; provided M142.1947285 kN·m; limiting M209.532096 kN·m.
- Inverse moment/force residuals0 at recorded precision; approval DISABLED; saved=false.

The old tests use independent Decimal quadratic and SI-unit approaches and cover domain boundaries. Their23 backend/13 frontend passes, TypeScript/lint success are **historical Gate2V results**, not new Gate2W qualification or independent professional certification.

The4 implementation module hashes stored in that numerical record **match all4 current source files**: [method-evidence-review.json](method-evidence-review.json). This ties the reviewed arithmetic record to the current calculation sources. It does not authenticate standard texts, source declarations, legal adoption or the unseen project's geometry/demands. That fixture was generated by the pure service; it does not prove live HTTP/database/session behavior or adapter-source binding at runtime.

**Answer to “do calculations remain supported?”** Their historical mathematical/educational support remains documented and no source-byte drift was found. **Support against an authenticated complete IS456 base/amendment set cannot be established; qualification remains BLOCKED.** No result was upgraded, withdrawn, recalculated or rewritten.

## Independent structural engineer review and sign-off

All items require a qualified structural engineer competent in Indian RCC design; applicable registration/licensing and independence/conflicts must be recorded. No person is assumed approved. Software authors' alternative arithmetic is not independent professional sign-off.

- [ ] Obtain the authorized BIS base edition and amendments1–6, all later applicable amendments/corrigenda/revision/withdrawal notices. Record acquisition authority, issuer/title/issue date, allowed retention, file hashes and exact page/clause references. Do not put licensed full texts into public source control.
- [ ] Confirm current national publication status and the governing jurisdiction/project-date adoption, transition and exclusions. Sign an explicit chosen profile; reject an unresolved edition.
- [ ] For **every T01–T14 row**, record applicable source passages by reference only, amendment effects (including explicitly evidenced “no effect”), implementation lines/hash, benchmark IDs, reviewer reasoning and PASS/BLOCKED decision.
- [ ] Resolve rounded .48/.46 limits versus exact strain requirements; validate allowable strengths, design stress coefficients, effective-depth definition, pure-bending assumptions and maximum rule/notes. Accept/reject boundary tolerances explicitly.
- [ ] Verify beam-specific minima/maxima against authorized text; review bar placement, compaction, cover, material/grade certification, section classification, deep-beam/lateral-stability and seismic applicability. Excluded checks must not be silently waived.
- [ ] Independently reproduce the benchmark and boundary/material grid from authenticated inputs; provide signed calculations, units, rounding/tolerance rationale and reference-source identity. Separate arithmetic error from normative nonconformity.
- [ ] Review project/revision/component orientation and source-demand provenance, load-case/factor/combination selection and critical-section signs. No actual project is evaluated in this gate.
- [ ] Confirm the UI/status/report language cannot be interpreted as full member adequacy; approve a deliberately limited usage policy or require a qualification gate before any actual-project use.
- [ ] Record reviewer name/qualification/registration where applicable, employer/independence, date, conflicts, source pack hashes, code manifest, accepted/excluded clauses, unresolved actions, signature and scope-specific release decision. Do not insert an automatic approval flag into historical evidence.

**Sign-off status: BLOCKED — no signed review exists.**

## Potential code changes — recommendations only, no implementation authorized

No source-supported numerical correction can be mandated from unavailable texts. The following are candidate changes to review and separately approve after source acquisition, not permission to expand capabilities:

1. Add a versioned standards-evidence manifest with base/amendment document IDs/hashes, exact clauses, review decision and current/adopted status bound into method/result identity. Existing implementation hashes alone do not supply this.
2. Add/adjust an explicit qualification/usage gate if the accepted release policy requires preventing engineer-declared real-input use before professional/source qualification. Current `ENGINEER_DECLARED_UNVERIFIED` calculations remain possible with warning; a checkbox is not professional approval. No gate was changed here.
3. If authenticated provisions require different strain-limit handling, coefficients, reinforcement rules or edition applicability, change them **only under a separately approved versioned method**, with boundary/reference regressions. Never silently relabel/recompute historical results.
4. Strengthen applicability rejection only if required for the accepted section scope (e.g. explicit deep-beam/stability/ductility exclusions). Currently geometry checks do not establish those member conditions. No new solver or whole-member design proposed under this gate.
5. Resolve the shared core's legacy A1A2 evidence label versus the beam profile when an authenticated source pack is available; do not infer a complete amendment set from that inherited label.

## Preservation and release blockers

New files only under this gate directory. Selected14 application/source/launcher/Gate2V evidence files fingerprinted before/after; all unchanged, including the4 matched calculation modules. [Before](preservation-before.json), [after](preservation-after.json), [comparison](preservation-comparison.json). This is targeted source/evidence preservation, not a fresh database/CAD/solver-tree audit.

**No backend/dev.db access of any kind; no other database, original CAD/model/result, accounting/audit record or fresh-store access.** No website restart, UI/theme change, application import, tests, numerical execution, credential/cloud/paid API access, installs, Git operations or deployment. The earlier dev.db incident remains unresolved; no new preservation claim about its contents.

Release blockers:
- **BLOCKED:** complete authenticated base/amendment/supersession evidence and each clause's impact decision.
- **BLOCKED:** signed independent engineer acceptance and jurisdiction/adoption applicability.
- **BLOCKED:** accepted usage/qualification policy and separately approved code changes if the review requires them.
- **BLOCKED:** full beam/member checks, current compliance and any construction-safety claim.
- **BLOCKED:** public launch and all independent security/infrastructure/incident gates; this report supersedes none.

Smallest next action: obtain an authorized complete BIS source pack through the owner's/engineer's lawful access and nominate the independent reviewer. No purchase, credential request, paid API, code correction or source upload is automatically authorized.

**STOP after Gate2W report. Standards qualification and public launch remain BLOCKED.**
