# Gate 2T — read-only Google Cloud staging verification

24 October 2026, Asia/Calcutta. **Read-only inspection completed with partial coverage. Staging execution and public launch remain BLOCKED.**

An existing authorized browser session opened the Google Cloud and Firebase Consoles without another login. No local Google credentials, CLI, credential files, keys, impersonation or live application authentication were used. This was Console inspection, not F01–F07 acceptance.

## Decision summary

| Item | Status | Evidence and consequence |
|---|---|---|
| Project identity | **Verified** | Console dashboard: StruvoCivil, `struvocivil-918c9`, number **811049052914** (E01). |
| Firebase plan | **Verified** | Firebase overview explicitly shows **Spark**, No-cost ($0/month); registered Web app **StruvoCivil Staging** visible (E03). |
| Billing linkage | **Verified** | Project Billing page explicitly says **no billing account** (E02). No link/trial/upgrade was selected. |
| Run services / GCS buckets | **Verified** | Empty Run Services table and GCS “No rows to display” (E06/E08). This is bounded inventory evidence, not an all-product zero-resource certificate. |
| Dedicated managed verifier | **Verified** | Proposed `struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com` absent from the unfiltered visible service-account list; one different Firebase Admin SDK account shown (E05). No managed identity qualified. |
| SQL / Redis inventory | **Blocked** | SQL redirects to Get Started/Enable billing; Redis redirects to a billing prompt (E07/E09). Neither is certified empty. |
| Registry inventory | **Blocked** | Redirect to Artifact Registry API activation page; Enable not selected (E10). |
| VPC inventory | **Blocked** | “Data could not be loaded”; no Continue/configuration action (E11). |
| Logging configuration | **Verified** | Existing _Default and _Required buckets are **global**, with 30/400-day retention (E13). No log entries/audit records opened. |
| Project-wide current spend / full resource inventory | **Not verified** | No billing ledger/report available through the unlinked project page; gated products and incomplete inventory remain. API calls are visible but not proof of charges (E12). |
| Mumbai service availability | **Verified — public documentation only** | Run, SQL, GCS, Redis, registry and regional Logging listed. This is not project quota, capacity, IAM, policy or readiness verification. See IAM-AND-REGION.md. |
| ₹1,600 /48h sufficient or enforceable | **Not verified** | Remains Gate 2S's provisional operating proposal, not approval, invoice maximum or guaranteed cap. |

The existing Firebase Admin SDK account visibly holds Firebase Authentication Admin and Service Account Token Creator in addition to its SDK service-agent role. It must **not** be substituted for the narrowly scoped proposed runtime identity. No grant, removal or remediation was performed.

## Effect on Gate 2S

Spark/no-billing and absent dedicated identity are now actual Console observations, replacing those specific unknowns. Regional service support is confirmed from current official documentation. Gated inventory, quotas, exact commercial eligibility, network path, IAM conditions, project policy, credentials, real SDK behavior and recovery remain unqualified. Existing global logging and enabled Gemini APIs require explicit residency/cost review; no Gemini feature was invoked.

Linking Cloud Billing to this Firebase project would also move it to Blaze; those are coupled consequences requiring explicit owner approval. This phase grants neither. The 48h mixed estimate remains about ₹1,166 including its tax reserve; proposed review budget ₹1,600 and retained-infrastructure exposure about ₹540/day are **historical Gate 2S planning amounts**, not observed charges.

## Files and boundaries

- [CONSOLE-VERIFICATION.md](CONSOLE-VERIFICATION.md): evidence register, limitations and exact manual follow-up.
- [IAM-AND-REGION.md](IAM-AND-REGION.md): observed IAM, proposed minimal grants and public regional evidence.
- [BILLING-DECISION.md](BILLING-DECISION.md): billing consequences, residual costs and approval boundary.

Only this new documentation folder was written. No application source, configuration, launcher, package, original CAD/engineering/solver file, user record, audit content, accounting or fresh store was opened or changed. No database was accessed or hashed. No build/test/website restart/Git/install/deploy/resource mutation/API enablement/Firebase user action/inference/solver occurred. Ordinary read-only Console navigation may itself produce provider-side access telemetry; no cloud audit history was read or altered by us.

Gate 2R-I's development-database preservation exception remains **unresolved**. The incident report was read as documentation only; no new content/hash verification was attempted. Gate 2R is not relabeled passed.

**Smallest next action:** owner reviews these results and resolves the documented incident/isolation decisions. Any subsequent billing linkage (and automatic Blaze transition), dedicated identity creation/grants, API activation, infrastructure or live-user acceptance must receive separately scoped authorization. Do not press Start free, Enable, Link, Upgrade, Create or Deploy under this gate.

**STOP after Gate 2T. Public launch and genuine staging authentication remain BLOCKED.**
