# Codex task — StruvoCivil R3 evidence-driven local review (READ-ONLY)

Work in `D:\layout project` and review the finalized R3 trial evidence. This is a **local-only review**, not authorization for cloud operations or production changes. Read `docs/release-phase-c` history and the reviewed R3 candidate. The finalized Windows backup is:

`C:\Users\ADMIN\Downloads\struvocivil-r3-final-20261031.tar`

Expected SHA-256:
`93272b714c09880f92c927205cfface5c94de7fd10303f755431016f46f98f2d`

The backup contains the external operator folder and the nested file `struvocivil-04b-r3-1400-evidence.tgz` with SHA-256:
`093ef88db6638c39e54ac9d1eb47f7adc5832842485328b22ed5bd17b366353a`.

**First, verify both hashes before trusting any content.** Inspect archives without unsafe path extraction or following attacker-controlled symlinks/hardlinks. Do not modify, rename, rewrite or delete these files. If missing, stop the detailed evidence audit and report the exact missing path; do not fabricate a PASS.

## Required work

1. Produce a file-and-hash indexed, read-only **R3-EVIDENCE-ACCEPTANCE.md** under a fresh local review folder `docs/release-phase-c/r3-posttrial-local-review/`. Inspect the raw archived documents, not only prior summary claims. Check exact VM and boot image identity; native ACL readiness; Ubuntu prep systemd unit properties; private network and other isolation; five offline signed repository chains including trusted fingerprints and metadata freshness; 169 cached DEB hash/size/identity entries; 77 selected APT operations and signed-origin reconciliation; simulated update and package baseline; chrony state; export and cleanup proof. Distinguish observed/source-backed PASS from UNKNOWN, NOT_RUN and OWNER_REVIEW_PENDING.
2. Produce **R3-CUTOFF-DEFECT.md**. Actual timer fired at 31 Oct 2026 09:45:00 UTC, but exit was `5/NOTINSTALLED` because both transient ACL and preparation units were not loaded; at 09:55:27 UTC a read-only review showed both units inactive, PID 0, and no matching running services or apt/dpkg/gpgv processes. Inspect `cutoff_v2.py::timer_command` and tests. Explain design failure without calling the action successful. Propose future-version-only regression tests and fail-closed handling; DO NOT patch historical R3 runtime or create a replacement timer/VM.
3. Produce **APPLICATION-QUALIFICATION-MATRIX.md**. Identify already-reported local application tests vs remaining genuine native Redis `WAITAOF` integration, PostgreSQL/PostGIS target-version execution, Linux file/publication permissions and process-restart/recovery, plus structural engineering standards/source/sign-off. Avoid claiming R3 installed Redis/Postgres/PostGIS; only simulated 77 operations.
4. Report any evidence inconsistencies, missing logs, questionable origin/fingerprint matches, or unexpected resource residues as BLOCKED rather than marking them accepted. Produce a concise final owner GO/NO-GO recommendation *for evidence acceptance only*; do not authorize deployment.
5. If a future code repair seems necessary, draft an isolated, separately versioned patch plan and tests only. Do not edit production application/solver, `backend/dev.db`, live auth, cloud accounts, resources, firewall, IAM, billing, or launch configs. No cloud creation, spending, migrations or live service restart. No external network required.

**End with:** exact files created, SHA-256 of new reports, commands/tests actually run (if any), observed outcomes, exclusions and unresolved gates. Historical artifact hashes and original evidence must remain unchanged.
