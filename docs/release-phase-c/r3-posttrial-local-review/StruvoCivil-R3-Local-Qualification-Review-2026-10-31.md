# StruvoCivil — Trial 04B R3 local qualification review

**Review date:** 31 October 2026 (IST)  
**Run:** `struvocivil-b2i-20261031-04b-r3-1400`  
**Status:** Infrastructure trial and manual cloud cleanup **completed**; native offline APT preparation **passed its observed evidence checks**; production/application qualification and formal owner acceptance **not complete**.

## Scope and evidence classification

This is a **local, read-only review**, not authorization to create a cloud VM, install production services, change firewall/IAM/billing, run application migrations, or certify structural calculations.

Evidence basis:

1. **Operator-observed output in the conversation:** native Ubuntu systemd, cache closure, APT update/simulation, package/chrony preservation, signature-check summaries, evidence hashes, cutoff journal, resource-absence verification and Windows backup verification. These are reported outcomes, not direct inspection of the underlying logs by this review.
2. **Candidate packet inspected locally:** `struvocivil-trial04b-r3-1400-native-candidate.zip`, SHA-256 `ce81c777fba033b4a601abb86f9aa7a8bc4f62c82589229d626d4ca21dfc0812`. Its `cutoff_v2.py` SHA-256 is `e393fb08c5440ff00593f7e449ed1dfd2f6535e323a9c2d4666249975bbe20b4`.
3. **Independent local unit-test reproduction:** 85/85 passing in normal Python mode and 85/85 passing in optimized mode (170 total executions). The historical sibling fixture `batch-2-apt-security-repair/repair_layout.py` was restored from `batch-2-trial-04b-offline-repair-v1.zip`. Without that fixture the test suite reports one fixture-path `FileNotFoundError`; that is an incomplete standalone test environment, not a production test assertion failure. These are synthetic/local tests, **not** genuine Ubuntu application integration tests.
4. **Unavailable for direct forensic inspection in this session:** `struvocivil-r3-final-20261031.tar` (170 KB) and its nested native evidence. The user's Windows PowerShell separately confirmed the final archive's SHA-256 `93272b714c09880f92c927205cfface5c94de7fd10303f755431016f46f98f2d` as `True`. Upload that exact archive to permit independent detailed inspection of its contents. Do not modify it.

## Trial results: evidence-supported disposition

| Gate | Observed result | Disposition |
|---|---|---|
| Ubuntu boot image / SSH / isolation | Ubuntu 24.04.5, image numeric ID `4575951068918267275`, OS Login, IAP SSH, no external IP, 100 GB boot disk | **PASS** for trial environment |
| ACL bootstrap | `BOOTSTRAP_NATIVE_FUNCTIONAL_READY`, bootstrap service exit 0 | **PASS** for approved bootstrap scope |
| Native prep service | Exit 0, ~37.5 s, private systemd preparation unit | **PASS** for service execution |
| Offline APT cache closure | `CACHE_CLOSURE_PASS_REQUIRES_OWNER_OPERATION_REVIEW`; 169 cached DEB records, 77 selected operations | **Technical gate PASS / owner operation review pending** |
| Signed offline repo evidence | Five named `gpgv` logs contained `VALIDSIG`; APT update exit 0 | **Preliminary PASS; verify exact trusted fingerprints, metadata freshness and origins from raw logs** |
| Simulation and preservation | APT simulation exit 0; audit empty; package inventory, chrony config and chrony unit unchanged | **PASS** for simulated/no-install scope |
| Work-stop timer | Triggered at 15:15 IST; service `Result=exit-code`, `ExecMainStatus=5` | **DEFECT — enforcement action did not exit successfully** |
| Post-cutoff work status | ACL/prep `not-found`, `inactive`, `MainPID=0`; no matching running trial services or apt/dpkg/gpgv process names at 15:25:27 IST | **PASS for observed quiescence only**; not proof cutoff action succeeded |
| Evidence preservation | Off-VM evidence SHA-256 `093ef88db6638c39e54ac9d1eb47f7adc5832842485328b22ed5bd17b366353a`; final Windows backup digest verified | **PASS for transfer/hash integrity** |
| Cloud cleanup | `operator_ledger.py absence` returned four explicit not-found confirmations at 15:37:33 IST, before 16:00 deadline | **PASS** |

**No Redis, PostgreSQL, PostGIS, or StruvoCivil application service installation was authorized or demonstrated by this trial.** Do not interpret the 77 APT operations as completed installs; they were simulated.

## High-priority finding CUTOFF-01: temporary units missing at cutoff

Observed journal at 15:15 IST:

- `systemctl stop struvocivil-b2i-20261031-04b-r3-1400-acl.service struvocivil-b2i-20261031-04b-r3-1400-prep.service`
- `Failed to stop ...-acl.service: Unit ... not loaded.`
- `Failed to stop ...-prep.service: Unit ... not loaded.`
- `Main process exited ... status=5/NOTINSTALLED`.

**Identified design mechanism in the candidate:** `cutoff_v2.py` lines 61–67 build a timer action that runs one unconditional `systemctl stop ACL_UNIT PREP_UNIT`; this command can exit nonzero if either transient unit has already been unloaded. `launch_bootstrap_v2.py` creates an ACL unit with `systemd-run --wait`, and the separate preparation unit also ran to completion. The packet tests validate timer schedule/arming and target command identity, but do **not** simulate the completed-and-unloaded-unit-at-cutoff case. This is a **probable root cause consistent with the journal**, not a claim that an unobserved process was running.

**Disposition:** Log as a reproducible cutoff-control defect, not a passed cutoff-action test. Preserve the original packet and evidence as immutable history.

**Recommended remediation for a *future*, newly versioned local candidate (no cloud execution):**

- Design a pinned, audit-producing cutoff action that handles two cases explicitly: loaded active trial units must be stopped and verified inactive; already-completed/unloaded transient units must be conclusively verified quiescent and recorded as `NO_ACTIVE_UNIT`, not treated as a fatal stop failure. Unexpected systemd errors, active process/cgroup residue, untrusted unit identity or missing evidence remain hard failures.
- Add explicit regression cases for both units absent, one present/one absent, both active, failed stop, disappearing unit during stop, running trial process with missing unit, timer-not-fired and nonzero helper exit. Require evidence of the *actual action outcome* at the scheduled deadline, not only a preflight timer-armed check.
- Do **not** modify historical R3 digests, do not rearm the expired timer and do not open a replacement cloud trial without new owner approval and cost/security gates.

## Review gates that still require evidence

### 1. Independent native-evidence audit — **PENDING**

Inspect the final 170 KB archive read-only and record an owner decision: inspect 169 **per-record** cached DEB SHA-256, size and `dpkg-deb --show` identity checks; reconcile all 77 selected operations to the authenticated signed package indexes; inspect **full** five repository signature/fingerprint/freshness evidence rather than `VALIDSIG` presence alone; review systemd unit/mount/network isolation raw records, process safety, chrony and package preservation; reconcile any warning/stderr; verify cutoff logs and four independent cloud-absence audit records. Record paths, hashes and evidence excerpts. A prior status string is not a substitute for source record inspection.

### 2. Linux application qualification — **BLOCKED / NOT RUN by R3**

Earlier StruvoCivil application tests reported: 89 PostgreSQL assertions, 36 SQL-role restriction assertions, 83 backend tests, and 170 distinct frontend tests (195 executions), with local application qualification still blocked. Reassess this test baseline from the latest project files. Remaining genuine environment gates include Redis 7.2+ `WAITAOF` application integration/restart durability, correct native Linux filesystem ownership/atomic publication behavior, application execution on approved Linux/PostgreSQL 17/PostGIS 3.6.4, and real process-restart/recovery verification. Run these only under a **separate approved** test plan; R3 supplies packaging/infrastructure preparation evidence, not these results.

### 3. Structural calculation and release authority — **BLOCKED**

The separate engineering Gate 2W report previously recorded incomplete authoritative BIS/amendment source evidence and missing independent engineer sign-off. Do not assume that the APT trial closes code compliance, engineering certification, security review or public-launch permission.

## Proposed next local-only sequence

1. Verify immutable Windows backup digest `93272b714c09880f92c927205cfface5c94de7fd10303f755431016f46f98f2d` and **read** the nested evidence without mutating the archive or application data.
2. Produce `R3-EVIDENCE-ACCEPTANCE.md` with source-file-and-hash traceability, 169/77 detailed reconciliation, signature and isolation checks, unresolved issues, and a final owner acceptance recommendation.
3. Produce `R3-CUTOFF-DEFECT.md` documenting the real journal and a proposed **new-version-only** patch/test plan. Keep this separate from old R3 evidence.
4. Update a test matrix showing **passed local tests vs. genuinely pending Linux/Redis/PostGIS/application/engineer gates**. Classify `NOT_RUN` correctly.
5. Halt before any cloud creation, paid service, application installation, production database change, solver change or public launch. Any such next trial needs a separately versioned plan, explicit owner approval and cost/security gates.

**Working verdict:** `R3_PREPARATION_AND_CLEANUP_COMPLETE; CUTOFF_ENFORCEMENT_DEFECT_OPEN; OWNER_EVIDENCE_REVIEW_PENDING; FULL_APPLICATION_AND_RELEASE_QUALIFICATION_BLOCKED`.
