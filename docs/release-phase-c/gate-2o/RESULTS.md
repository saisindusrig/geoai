# Gate 2O — restricted Indian cloud staging approval plan

24 October 2026. **Documentation complete; infrastructure NOT STARTED. Real authentication, engineering compliance claims and public launch remain BLOCKED.**

## Recommendation

Approve design review first, then a separately budgeted **48-hour restricted Mumbai staging trial**: one IAM-protected Cloud Run FastAPI service (1 vCPU, 2 GiB, request billing, minimum 0 / maximum 1), one fresh dedicated-core zonal Cloud SQL PostgreSQL instance (1 vCPU, 3.75 GiB, 20 GiB SSD), one private regional GCS bucket and one 1-GiB Standard Tier Memorystore instance with TLS, AUTH and RDB snapshots. Use Direct VPC egress, no connector, NAT, load balancer, public domain or always-on frontend. Approved operators use the existing local frontend through a future reviewed local IAM-authenticated proxy. Never expose a generic token-injecting public proxy.

This is the smallest managed architecture recommended here that reuses the existing Redis limiter and permits recovery testing without a second limiter implementation. It is **not ready to deploy**. Zonal SQL explicitly accepts staging downtime; proposed recovery targets are RPO <=15 minutes and RTO <=4 hours, subject to actual restore qualification. No production availability claim follows. A cheaper shared-core database or Basic Redis is not recommended as equivalent reliability. PostgreSQL-backed rate limiting could remove Redis cost, but is unimplemented and requires a separate design/qualification decision.

Provisional tax-inclusive cost at assumed ₹90/USD: **₹1,111 / 48h, ₹3,888 / 7d, ₹16,662 / 30d**; allow 30% uncertainty: approximately **₹1,444 / ₹5,054 / ₹21,661**. These are planning figures, not approved spending ceilings or verified Mumbai quotations. Regional SKU/INR confirmation is a prerequisite to billing approval. See [line items and exposure](INR-COST-ESTIMATE.md).

## Deliverables

- [Architecture and service/network verification](INDIA-CLOUD-ARCHITECTURE.md)
- [INR quantities, provisional rates, residual costs and shutdown plan](INR-COST-ESTIMATE.md)
- [Keyless identity, role boundaries and Firebase acceptance](IDENTITY-AND-IAM-PLAN.md)
- [Fresh schemas, private storage, migrations and recovery](DATABASE-AND-STORAGE-PLAN.md)
- [Separate Indian engineering standards matrix](INDIAN-STANDARDS-MATRIX.md)
- [Indian privacy commencement and cross-border flows](INDIA-PRIVACY-AND-SECURITY.md)
- [Ten independent human approval gates](APPROVAL-CHECKLIST.md)

## Confirmed gaps carried from Gate 2N

No flag-only transition is safe. ADC intentionally rejects `ADC_IDENTITY_NOT_QUALIFIED`. Settings/database imports can reach normal dotenv paths and development SQLite before lifespan admission. Nonproduction startup and the demo route can seed records. Firebase-off backend branches accept legacy authentication. GCS has no qualified native keyless adapter. Identity-link schema is outside application Base/Alembic provisioning. SQLite assistant history/accounting and JSONL sidecars are not durable shared Cloud Run persistence. Redis failover/snapshot loss must not reopen abuse windows. These require separately authorized implementation and isolated verification, not undocumented deployment adjustments. See [Gate 2N findings](../gate-2n/RESULTS.md).

## Important findings

Mumbai service availability is documented, but project quota/capacity, billing state and exact region-specific INR prices were not inspected. Cloud SQL's supported PostgreSQL 16 PostGIS version differs from the repository's old compose baseline; fresh migrations need real-engine testing. Firebase Authentication processes data in the US: Mumbai deployment cannot establish India-only processing. [Google Cloud regions](https://docs.cloud.google.com/run/docs/locations), [Cloud SQL extensions](https://docs.cloud.google.com/sql/docs/postgres/extensions), [Firebase privacy](https://firebase.google.com/support/privacy).

Do not carry old edition labels into a compliance claim. Official BIS records list SP 7:2026; the government's April 2026 statement says revised seismic zonation was withdrawn in March 2026. Current publication, withdrawal scope and actual local adoption require separate checks. [BIS](https://www.bis.gov.in/), [government seismic clarification](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2247533&lang=2&reg=48).

## Verification and preservation

Only these eight documentation files were added. No application/runtime/environment/dependency/launcher settings changed. No credential or cloud-account discovery, service activation, login, migration, solver, inference, deletion or Git operation occurred. Public documentation research is not cloud qualification. No tests/build/browser suites were needed for Markdown planning; bounded documentation, cost arithmetic, preservation and read-only preview checks are recorded below. Previous mock results remain mock evidence and are not reclassified.

The original Gate 2N preservation scope contains 22 selected files, including normal/preview launchers, auth/startup/storage/frontend source, three original database files and two fresh database files. This comparison does not establish an exhaustive historical CAD audit or a transaction-consistent backup. Existing historical engineering evidence was not opened or transferred. See the final verification record below.

## Decision

**GO for owner review of the plan only. BLOCKED for resource creation, genuine authentication, numerical compliance and public launch.** No gate in this document grants another gate's authorization. Operators, verified rates and enforceable operating limits must be named before execution.


## Final bounded verification record

- Exactly **8 requested Markdown files** present; local cross-document links resolved, zero missing local targets.
- Cost formulas independently recomputed for 48/168/720 hours: tax-inclusive totals ₹1,110.815184 / ₹3,887.853144 / ₹16,662.227760 before whole-rupee rounding; 30% uncertainty totals rounded ₹1,444 / ₹5,054 / ₹21,661.
- **22/22 selected file hashes match Gate 2N** `preservation-after.json`. Initial ordinary hash read of active `backend/dev.db` was denied by its sharing mode; a read-only shared file stream succeeded and exactly matched `95f74aaf97a357d7a8df10609ee6e7b02d79c180b7d18caf93dec73a21e110e5`. No lock was removed, no process stopped and no original SQL query made. This remains a bounded file comparison, not a live transaction-consistent backup.
- Both Gate 2K fresh database fingerprints matched; the previous zero-row/table evidence is reused, not a new SQL/count audit. No existing engineering or accounting data was written/copied.
- One read-only request to `http://127.0.0.1:3027/` returned **HTTP 200** and StruvoCivil branding. The sandbox initially denied loopback sockets; the permitted read-only retry succeeded. No project/file/download/accounting request, browser sign-in, service restart or normal-runtime cutover occurred.
- No backend/frontend code changed, so no TypeScript, build, broad regressions or solver tests were run. These documentation checks do not qualify actual cloud services, Firebase authentication, IAM grants, restoration, numerical methods or privacy compliance.

The requested Markdown deliverables are the review artifact. The Canvas skill's specific-deliverable exception applies; no additional dashboard, application or project copy was created.

