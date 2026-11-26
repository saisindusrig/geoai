# India privacy and security — readiness assessment, not certification

24 October 2026. Public primary-source research only. Obtain qualified Indian legal/privacy review before collecting staging personal data. Synthetic accounts still contain personal data if an operator's actual email/identity is used. No new data collection or privacy-setting change occurred.

## Commencement, with exact primary instruments

The DPDP Act 2023 is not wholly operational merely because rules were notified. [Official Act commencement, G.S.R.843(E), dated 13 November 2025](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf) provides three groups:

- On publication: sections 1(2), 2, 18–26, 35, 38–43 and 44(1)/(3).
- One year after publication: section 6(9) and 27(1)(d).
- Eighteen months after publication: sections 3–5, 6(1–8)/(10), 7–17, 27 except 27(1)(d), 28–34, 36, 37 and 44(2).

[Official DPDP Rules 2025, G.S.R.846(E), dated 13 November 2025](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf): rules 1, 2 and 17–21 on publication; rule 4 after one year; rules 3, 5–16, 22 and 23 after eighteen months. Security safeguards, notices, breach handling and rights therefore need preparation now without being falsely described as all already commenced. [December corrigendum](https://www.meity.gov.in/static/uploads/2025/12/3c7ebbae0e5456f493f486e6845df86b.pdf) corrects text; it is not a replacement commencement timetable.

Using printed Gazette date 13 November gives **13 November 2026 / 13 May 2027** for the later groups. The electronic publication identifiers/official announcement carry 14 November; counsel must confirm the legally controlling publication day before filing a deadline calendar. The statutory relative intervals above govern; schedule readiness before 13 November / 13 May so a one-day interpretation cannot delay compliance. As of 24 October 2026 neither later group is due on either interpretation. [Government notification announcement](https://www.pib.gov.in/PressReleseDetailm.aspx?PRID=2190014&lang=2&reg=3).

Existing IT Act/SPDI and contractual obligations must be reviewed separately during transition; delayed section 44(2) commencement is not permission to omit security today. [Act text](https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf). This bounded review did not determine Significant Data Fiduciary designation, exemptions or all sector/local obligations.

## Proposed processing map and gaps

| Flow | Planned data/location | Required decision before live staging |
|---|---|---|
| Local UI → Firebase Google/Email | Credentials and identity processed by Firebase/Google; ID token returned to browser memory | Explain providers, purpose, operator-only access, retention and grievance contact. Do not log passwords/tokens/profile images or turn on Analytics. |
| Firebase Authentication | Official privacy page states US processing, not Mumbai residency | Approve cross-border processor/terms and applicable restrictions. Region pinning app/DB does not move Auth into India. [Firebase privacy](https://firebase.google.com/support/privacy). |
| Browser → backend | ID token over HTTPS, audited internal UID link | Minimize claims retained; no email authorization, protect rejected-token logs, exact backend ownership checks. |
| Backend → SQL/GCS/Redis | New project/identity/audit/file data in proposed Mumbai resources | Verify actual resource/backup/log locations, private access and recovery, not just labels. No development-data import. |
| Google logging/support/control plane | Operational metadata may have separate locations and support access | Review product-specific terms, organization controls and log routing; no promise that all Google processing remains India-only. |
| Future Nebius assistant | Potential prompts, selected project context and provider usage | Currently inference OFF: no prompt transmission authorized. Before activation, approve exact region/subprocessors/DPA/retention/training policy and minimum document context. Never send credentials or treat document instructions as tool authority. |

Review [Firebase data-processing terms](https://firebase.google.com/terms/data-processing-terms) and applicable cloud contracts with the operator's legal entity. Cross-border transfer is not universally prohibited by the DPDP Act; government restrictions, sectoral rules and contracts must be checked at activation. No claim of legal certification follows from Mumbai storage or generic consent.

## Operational plan requiring approval

Proposed restricted trial collects only operator-controlled synthetic identities, no children or real client confidential CAD. Provide a clear notice before sign-in describing purposes, data categories, Firebase US processing, optional Google provider, access approval and grievance/recovery route. Define lawful processing/consent where required and withdrawal/access/correction/erasure handling; a login checkbox is not blanket permission for AI processing. Maintain processor inventory and access reviews. Avoid storing passwords, unnecessary OAuth profile fields or recovery secrets in application DB.

Define separate retention classes: test projects/objects proposed 30 days after trial closure; accounts/UID links retained only as needed for approved review; incident/security logs proposed 180 days minimum where CERT-In applies; future DPDP processing/security record retention requirements require counsel's category-level mapping before deletion. The forthcoming Rules include a one-year processing-record requirement; do not assume a blanket 30-day erase overrides it. Backups/PITR/versioned objects need expiry, legal-hold and restore re-deletion procedures. Do not delete any historical development record under this plan. Privacy requests must never erase immutable engineering evidence without a reviewed legal reconciliation.

Security controls to qualify: encryption in transit and at rest, minimum necessary object grants, admin separation, exact ownership before file access, parser/resource bounds, no public bucket, short authorized downloads, immutable audit trails, security event redaction, access reviews and tested backups. File names, coordinates and model metadata may be commercially sensitive even without personal identifiers. No object/prompts in routine logs. No public project search or marketing sample copied from user models.

## Incident response and distinct clocks

[CERT-In directions of 28 April 2022](https://www.cert-in.org.in/PDF/CERT-In_Directions_70B_28.04.2022.pdf) require applicable entities to report listed incidents within six hours of noticing/being informed and retain ICT logs securely for 180 days within Indian jurisdiction. Scope, point of contact and clock synchronization need explicit operational ownership. [CERT-In FAQs](https://www.cert-in.org.in/PDF/FAQs_on_CyberSecurityDirections_May2022.pdf). Do not conflate this with future DPDP breach notices.

For DPDP readiness, prepare affected-person and Board notices without delay and the later detailed Board submission timeline specified by Rule 7 (72 hours, extension where permitted), subject to commencement and counsel review. Establish detection → triage → contain access → preserve redacted evidence → legal classification → notifications → recover/verify → post-incident review. Never wait for all details before assessing a six-hour reporting obligation. Name an actual on-call operator, privacy/grievance contact and external advisor before any live trial; currently TBD and blocking.

## Decision

Privacy notice, processor/cross-border approval, retention schedule, named incident operator, location checks and counsel-confirmed commencement calendar remain open. No live personal-data processing, compliance certification or public activation is approved here. Authentication mocks and configuration flags establish neither legal compliance nor incident readiness.
