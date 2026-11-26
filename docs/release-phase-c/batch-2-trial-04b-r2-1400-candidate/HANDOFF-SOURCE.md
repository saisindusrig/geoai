# StruvoCivil Trial 04B rerun — prepare schedule-bound packet, offline only

## Authority and scope
This candidate moves the earlier *proposed* 16:00–18:00 window to 14:00–16:00 IST at the owner's request. It **replaces** the earlier preparation handoff; do not combine the two schedules. This is not owner approval to incur cost or create resources.

This is a preparation task for Codex working in `D:\layout project`. It is **not** approval to spend, provision resources, install software, or start a native trial. The proposed 2026-10-30 14:00–16:00 IST window and unique run ID below require the owner's **separate explicit acceptance** after local results and the final cost/security admission. No existing 08:00/11:00 packet may be used for resource creation.

## Inputs (inspect; don't overwrite)
- Existing local repair directory: `docs\release-phase-c\batch-2-trial-04b-offline-repair-v1\` and its `RESULTS.md`.
- Uploaded `batch-2-trial-04b-offline-repair-v1.zip`, SHA-256 `8c38390d9a5691829a08ed0e1f98894f521100897a384009a827319d4ad97ec4` if that copy is used.
- Last validated baseline: `baseline-1100/` inside the repair directory; the expired 11:00 ZIP was SHA-256 `cfc0520f537a909611c6bd7c9e42d0072fab43645a9d6ca06434558d97504a81`.
- Original transfer payload SHA-256 `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c`; preserve its original contents and nested `SHA256SUMS.final`.
- Recovered original verifier SHA-256 `5652ae9965fd483b98bcd96610016f7ae31a59ee08f343f3b17f0e82f70a27ef`; historical patcher `a84bdfffdf4432110af19ac8e51cd74a3ff2ea19d24b4d7f6c3496c896edf5b1`; resulting patched verifier `363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6`. Use the independent verifier copy only.
- Verified ACL DEBs: `acl_2.3.2-1build1.1_amd64.deb` SHA-256 `0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58`; `libacl1_2.3.2-1build1.1_amd64.deb` SHA-256 `f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3`.
- Trial 04B cleanup on 2026-10-30 was reported verified at 11:51 IST: VM, 100 GB disk, IAP ALLOW, and inbound DENY all absent. Do not touch those historical resources.
- Earlier v4 same-name ZIP discrepancy remains unresolved: exclude it from launch baseline.

## Proposed new schedule (NOT approved)
Reference supplied `schedule.proposed.json` **exact bytes**, SHA-256 `5b84e29723b47d7bb6f8540bf0decc83c3d337d2a287ff95bed5a07b33ca139f`. Any change must create a new digest and propagate it; do not hand-edit after tests.

| Milestone | India time, 2026-10-30 | UTC |
| --- | --- | --- |
| Earliest VM creation | 14:00 | 08:30Z |
| Stop qualification work | 15:15 | 09:45Z |
| Evidence exported and hashed off VM | 15:30 | 10:00Z |
| Begin owner manual cleanup | 15:45 | 10:15Z |
| VM deleted | 15:55 | 10:25Z |
| Four resources verified absent | 16:00 | 10:30Z |

Unique run ID: `struvocivil-b2i-20261030-04b-r2-1400`. Require new, unused VM/boot disk/firewall names, tag, directories, systemd units, evidence paths and ledger scoped to this run; never inherit 11:00 run identities or unit names. Retain no external IP, no VM service account, OS Login through IAP, restrictive ingress DENY priority 900 and IAP SSH ALLOW priority 800, immutable Ubuntu numeric image pin, e2-standard-8, 100 GiB pd-balanced and manual cleanup only. Do not provision anything in this Codex task.

## Implementation (new separate candidate directory)
1. Inspect first. Record exact source/manifest hashes and preserve every historical file, test and report. Work only under a new `docs/release-phase-c/batch-2-trial-04b-r2-1400-candidate/` directory. Identify and fix documentation hash errors; do not confuse corrected narrative with executable/hash authority.
2. Generate a **new** schedule-bound runtime launcher, native probe, cutoff module, ACL bootstrap bindings, named systemd units, ledger, runbook, owner approval template, SHA256SUMS, candidate manifest and a short guarded cloud creation/cleanup workflow. Bind the same run ID and schedule SHA in all relevant files. Fail closed if any file hash, time, identity or owner receipt differs. Show the actual output SHA for each newly generated file. Re-run Linux `bash -n` on every changed shell script. Ensure the generated packet cannot create resources before 14:00 IST, and expires at its stated latest permitted launch time (do not silently roll to later hours).
3. Integrate the **authenticated historical verifier patch** into the new runtime delivery: stage two independently verified copies (original + verifier), patch only the verifier copy, preserve the full `881/881` manifest checks and hardlink containment, and require exact patched SHA `363f5d...698a6`. No archive mutation or unsafe extraction. Correctly handle existing source files and owner identity.
4. Preserve cutoff-first ordering: establish the real named systemd timer and action at the fixed cutoff, check timer is active/waiting, exact trigger/deadline/action and durable proof **before** any ACL installation or APT preparation. Fail closed if unarmed, insufficient time, or receipt write failure. Never auto-delete VM. Make explicit guard against terminal disconnects, ambiguous state and retries after partial creation/installation.
5. ACL: only if absent and separately authorized, install exactly the two hash-pinned packages (or ACL alone when matching libacl1 is already installed) in the approved disposable VM; no general `apt install/upgrade`; prove `setfacl/getfacl`, `chrony` unchanged, dpkg health, and `_apt` filesystem exclusion. The no-op ACL path must still verify isolation and chrony.
6. Preserve signed offline APT checks (five repositories, `gpgv`, expiry/fingerprints), repository isolation, cache closure, exact Redis/PostgreSQL/PostGIS pins, `apt-get update --error-on=any` and **simulation only** (`--simulate --no-download --no-remove --no-install-recommends`), and no service/application installation. Fail on drift, removals, upgrades or forbidden network; no root fallback.
7. Protect cloud operation: independent private off-VM ledger must record project, zone/network, exact names, numeric IDs, self-links, creation times and disk attachment after each resource creation. Deletion must compare immutable identities and require four true NOT_FOUND results; 403/timeout cannot be called absence. Use short separately hash-checked steps, durable per-step logs and exit receipts; never a giant multi-action Cloud Shell paste. If any step fails mid-flight, perform read-only state assessment before deciding on cleanup; never retry blindly. No cloud commands may execute as part of local tests. If final packet, operator ledger, independent hash checks, owner admission, live cloud and cost checks are not complete before 14:00 IST, mark this window NO-GO; do not compress the safety gates or attempt to extend an expired schedule in place.
8. Run full normal + optimized tests, preservation/fingerprint checks, Python static parse, shell syntax in genuine Linux, negative tests (wrong schedule, bad hash, missing patch, inactive timer, failed proof, altered systemd target, partial transfer, stale run ID, duplicate cloud names, terminal disconnect, incorrect resource ID), and a simulated end-to-end offline rehearsal. Ensure the local preflight returns at most `GO_CANDIDATE`, not actual native qualification.

## Deliverables and STOP rule
- A separately versioned ZIP with complete internal SHA256SUMS, a *new* immutable schedule digest and all reviewed cloud/runtime commands; offline tests and actual SHA-256 hashes in a `RESULTS.md`.
- A concise `GO-NOGO.md` listing every owner/paid and native gate as PENDING until externally verified, plus one-page short Cloud Shell procedure, ledger lifecycle and manual cleanup commands.
- Verify project/billing/capacity/IAP/firewall policy/image and current gross INR costing **after** packet acceptance and before paid creation, with owner's new-window approval. Budget: ₹500 gross planning ceiling including taxes and ancillary costs, **not technically enforceable**; require a fresh conservative estimate and owner acceptance.
- Do NOT create or change any GCP resources, run paid services, install packages, weaken access controls, or claim native Ubuntu qualification. If the schedule is already too close/expired before admission, output NO-GO and propose a new schedule rather than rushing.
