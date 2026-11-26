# Rescheduled 11:00 proposal: current verification is in VERIFY-RESULTS.json.
# This document includes historical assertions from its v4 parent; use START-HERE.md for current execution admission.

# StruvoCivil Trial 04B v4 manual-only, 11:00–13:00 IST candidate

**Verdict: BLOCKED.** This is a separately versioned, schedule-bound executable candidate prepared locally from the verified v4 manual draft. It has not been admitted or run. No cloud resource, package, billing setting, live service or production system was changed; no spending or schedule was approved.

## Schedule and bindings

The user-specified `SCHEDULE-PROPOSAL.json` SHA-256 `abe8afcf29c6db6abc5c4fcb8b328b0ae92502ba5ea104378696027dfb074d46` was copied byte-for-byte to `schedule.json`. The existing cutoff parser accepts it and the budget check passes at the proposed start. It binds the unchanged run ID `struvocivil-b2i-20261029-04b-v4`; no resource exists under that ID according to the latest supplied admission packet, which requires a fresh preflight.

| Deadline | IST, 30 October 2026 | UTC, 30 October 2026 |
|---|---|---|
| Earliest creation / start | 11:00 | 05:30Z |
| In-VM work stop | 12:15 | 06:45Z |
| Off-VM evidence hash | 12:30 | 07:00Z |
| Manual cleanup starts | 12:45 | 07:15Z |
| Manual VM deletion | 12:55 | 07:25Z |
| VM, boot disk and two rules absent | 13:00 | 07:30Z |

The new schedule hash is literal in `launch_bootstrap_v2.py`, twice in `native_probe_v04b.sh`, and in the runbook, admission text and schedule regression test. The old 02:00 schedule is retained here as `schedule.0200-original.json` for comparison and remains unchanged in the parent candidate. The new candidate manifest and SHA256SUMS cover the runtime schedule and every packet file. No deadline can be extended in place. If preflight or approval is incomplete at 11:00 IST, this packet expires.

## Local changes and evidence

| File | SHA-256 |
|---|---|
| `schedule.json` | `abe8afcf29c6db6abc5c4fcb8b328b0ae92502ba5ea104378696027dfb074d46` |
| `native_probe_v04b.sh` | `80c0c3de6d91adbdd40b5fcf818da3ec2e4a768f8707bd9ae43e8050f9e348dc` |
| `launch_bootstrap_v2.py` | `a3831a504afa1312b20548be96e75652c4b97192955c28cf4bf4e038bc2e9420` |
| `RUNBOOK.md` | `d8820cc8389ed750883708649df8a7093f71f4966658d14f9a2d16494d6da3ef` |
| `MANUAL-ONLY-ADMISSION.md` | `2c06b68d36f73e4a1d951fbd3629c3ee0bbe0232569822a77128f39e8589717f` |
| `CLOUD-COMMANDS-REVIEW.md` | `2976f45a0c6e4ab12f10cf82522ac1145ecc97c2c6d14177b499e4302c27458d` |
| `test_v4_schedule.py` | `6819d4bbae406951ff87ac1b76d39504786f125509d39468cb1c3790e7ebd4a7` |
| `LOCAL-VALIDATION-0800.json` | `cea28ac5c14523bb469eb88acfafd3e50f86ca3b3e18dbee84efae6741e9e521` |
| `PRESERVATION-0800.json` | `49042a2a36049b139baf78a6c6484930c4fa0a9bd45eccf65dc9bf9e9b2ba9f9` |
| `PARENT-V4-BASELINE.json` | `9809205d5d6c1c79f78458f091b29bc74523ecbe00b7bd562629f42a04c3d9cf` |

The affected candidate suite passed **48/48 normal and 48/48 optimized executions**, zero failures and zero skips. All Python sources parse. Both Linux shell files have zero CR/NUL bytes; the unchanged syntax-gate script retains SHA-256 `6ae1a255420508adde4b87b68bde74e7d301dfe72253fbb8569d064e4c0f303d`. Windows Git Bash `-n` passed both as supplemental evidence. The changed native probe hash above is **not covered by the earlier independent Linux Bash 5.2.37 report**. WSL has no installed Linux distribution on this workstation, so genuine Linux `/bin/bash -n` for the changed bytes remains **PENDING**. Synthetic tests do not establish native Ubuntu acceptance.

The parent v4 directory's **45/45 files** rehash to `PARENT-V4-BASELINE.json`; zero source failures. The original v4 ZIP remains SHA-256 `40eb226fb493dab9ab075d1645792cb15417005a18e6aa2471279d378512a14c`. Original v3/v4 files, Trial 03 evidence and signed ACL package pins remain untouched. The only seven copied candidate files changed before this report/manifests are schedule, native probe, launcher, runbook, admission text, cloud command text and schedule test. The parent v4's earlier 326 historical/candidate test executions and 93 preservation checks remain prior evidence, not rerun claims for this candidate.

## Retained controls and remaining blockers

The ACL bootstrap, package inventory and dependency/hash pins, chrony and named `_apt` functional gates, independent cutoff-before-install ordering, preparation-unit isolation, signed five-source offline APT controls, root-fallback rejection, real dpkg status, simulation-only six pins, package-cache closure and no-unapproved-upgrade/service rule retain their source bytes. The future timer stops work only; it does not delete the billable VM.

The latest supplied Cloud admission companion R2 ZIP (`39fed27c8f7d02a365cc850aad30c2eb06db14a835cb8f79b66e8a2a25252c7c`, CRC and 4/4 checksums passed) reports project `struvocivil-918c9`, zone `asia-south1-a`, default network/subnet, Ubuntu image `ubuntu-2404-noble-amd64-v20261024` ID `4575951068918267275`, quota inventory, IAP API and OS Login profile. These are operator-provided observations, not fresh live checks here. **Before owner admission**, recheck exact image ID, e2-standard-8 capacity/quota, disk-type quota, resource-name absence, effective firewall/hierarchical rules, target tag, IAP SSH/sudo and OS Login. The review-only creation commands keep no public IP, IPv4 only, no service account/scopes, targeted IAP TCP/22 allow at priority 800 and deny other ingress at 900. No cloud firewall/IAM/API change is authorized by this packet.

The **₹500 gross INR before credits, including applicable tax and contingency** gate has no current account-specific estimate in R2 or this candidate and is **NOT SATISFIED**. Billing enabled, zero past usage and available quota are not a cost proof. The owner must separately admit a current gross estimate and accept sole-operator manual cleanup risk. The external resource ledger is blank until a separately approved creation; cleanup must compare numeric IDs, self-links, creation timestamps, network/tag/disk attachment before exact deletion, then record four genuine NOT_FOUND results. There is no backup operator or cloud auto-delete backstop.

Owner admission of the new schedule, packet hashes and security/cost controls, any exact ACL installation, firewall creation, paid VM creation and native APT qualification are separate pending decisions. No Redis, PostgreSQL, PostGIS or application installation belongs to this trial. Any missing check at 11:00 IST means **STOP and reversion to a newly versioned future proposal**, never silent deadline extension.

**Final verdict: BLOCKED.** The candidate is locally schedule-bound and tested, but genuine Linux syntax for its changed shell bytes and cloud/cost/owner gates remain open.
