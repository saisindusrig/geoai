# StruvoCivil Trial 04B v4 manual-only draft — 30 October 2026 IST

**Verdict: BLOCKED. SCHEDULE_NOT_ADMITTED.** This is a separately versioned local candidate built from the user-named v3 manual-only ZIP. No date, operator window, cloud spending or execution is approved. The new `schedule.json` contains invalid placeholders by design; the existing launcher rejects it before creating a timer or ACL unit. Native Ubuntu APT, systemd, ACL, IAP and signed-metadata acceptance remain pending. No cloud resource, package or production system was changed.

## Baseline admission

Original ZIP: `C:/Users/ADMIN/Downloads/struvocivil-trial04b-v3-manual-20261030.zip`, 92,703 bytes, SHA-256 `fcdf5075f4e19f88dbbc7e1a2bdb71c06cd296415f9e86ed269b65d8f4b5ec82` **MATCH**. ZIP CRC **PASS**; 25 safe entries, no duplicate paths; all 23 internal SHA256SUMS entries **PASS**. All 23 manifest records match size/hash, with the external `TRIAL-04B-READINESS.md` companion supplied by the local project at its pinned digest `25f80731edce470569a91b62fa75699a83bebf66f5c2a8bf72a44666457ff56f`. This verifies the supplied baseline bytes, not a new provenance signature. `SOURCE-BASELINE.json` and `preservation-v4.json` record every original member/hash. The original ZIP, historical candidate v3, Trial 03 evidence and signed package pins remain untouched.

The copied baseline has 15 byte-identical members and 10 intentionally changed members; new local records are separately listed in `preservation-v4.json`. Original v3 admission, manifest, SHA256SUMS, expired schedule and readiness snapshots are retained in this directory under `.original-v3`, `.expired-v3` or original historical names. The v4 manifest distinguishes runtime inputs from local-only history and evidence.

## Changes and exact SHA-256

| File | Change | SHA-256 |
|---|---|---|
| `schedule.json` | Invalid owner-selection template; no approved date | `7e9bcd8b13424aca08e44e5d739d016ac520789227e479a101ef6743f4de272b` |
| `native_probe_v04b.sh` | V4 paths/run ID and two embedded schedule-hash bindings; LF only | `8ab2b245aab17966e71ead68431b71fe894e5687eda142c4fdf0b383ca53a741` |
| `cutoff_v2.py` | V4 unit prefix; unchanged cutoff validation logic | `a096fbc4113284f6f95b783104e0baa500fed7e82e091649a294db9b450d4929` |
| `launch_bootstrap_v2.py` | V4 overlay/control paths; unchanged launch gate | `2c56e565f74f76795a327a24d589af430b6f6ccf2b9741bc823ea7ed60e076ef` |
| `prep_unit_gate_v3.py` | V4 preparation unit; unchanged fail-closed property checks | `22bca03b373fe3084efd68dd4bec5f00767c83f9ead11e400178492ebbaf340e` |
| `repair_layout.py` | V4 dedicated APT destination only | `fd29a7e7f8a0b674d32fbd753c2cf5e1b44e2629ba3cab55c8bb74193bb99114` |
| `RUNBOOK.md` | V4 paths, manual cleanup and unadmitted relative schedule | `e9c13d8187ab6548ccd0ca1be3ed127ea1a6912d90012e7b228fe26755a441ac` |
| `MANUAL-ONLY-ADMISSION.md` | V4 risks, approval gates and cleanup ledger | `03789bace3ef5dda328bf7d88acbfb982ba2894649f7fe5e662cc3ba9dc23632` |
| `test_retained_contracts.py` | V4 path expectation | `bf1524bd6f737aa69749787204983bd2d98c313f12aad2c6d7f3d85035dedc76` |
| `test_v2_guards.py` | Uses explicitly synthetic expired-date fixture only | `981d14f660c272f56a1e38ede05342903e2795ba2033483a37a9c46083f061b4` |

`acl_bootstrap_v04b.py`, `apt-inputs.json`, `cache_closure_v04b.py`, `gate_update.py`, `linux-bash-syntax-gate.sh` and `test_v3_hardening.py` are unchanged from the verified ZIP. The new `test_v4_schedule.py` proves that the template cannot be admitted, that old dates are fixture-only and that the runbook keeps simulation/manual-only controls. `candidate-manifest-v4.json` and `SHA256SUMS` carry final sizes/hashes and must be authenticated through an independent owner channel. No old pin was replaced in place.

## Proposed relative operating window; no date selected

Let **T0** be an owner-approved, recorded UTC start time after all separate approvals. Proposed T0+75 min: in-VM absolute work-stop timer; T0+90: off-VM evidence hash verified; T0+105: begin exact manual cleanup; T0+115: manually delete the VM; T0+120: independently verify VM, boot disk and two owned firewall rules absent. The source schema still names the T0+115 field `vm_delete`, but it means **manual operator deadline**, not an automatic cloud action. Before any later run, choose precise IST and UTC timestamps with primary/backup operator coverage, generate a new schedule and embedded hashes, retest, independently admit the new packet and never reset/extend the resulting deadlines. The expired 30 October 00:30–02:30 IST schedule is historical only.

## Local validation

All historical and candidate suites were rerun in normal and optimized Python modes: historical APT repair 15+15, installation rehearsal 7+7, candidate v1 9+9, v2 39+39, v3 45+45 and v4 48+48 = **326 executions, zero failed runs, zero skips**. Exact commands/exits/stdout/stderr are in `local-tests-v4.json`. Python parse checks passed for all local `.py` files. Both `.sh` files have zero CR and NUL bytes; Windows Git Bash `-n` passed as a supplemental check. The verified v3 independent Linux Bash result applies only to the original v3 script hashes. Genuine Linux `/bin/bash -n` validation of the changed v4 shell script is **pending**; no WSL Linux distribution is available locally. These static tests are not native Ubuntu qualification.

## Manual cleanup, network, authentication and cost blockers

Manual-only cleanup has **no unattended VM deletion backstop**. If the operator disconnects, a named backup must reconnect and act before fixed deadlines; if only one operator is available, the owner must explicitly accept that exposure. The boot disk's `autoDelete=true` only acts when the VM is manually deleted. An external ledger must capture project/zone, numeric VM/disk/firewall IDs, self-links, creation times, target tag, immutable image ID, operator identities, cost forecast, UTC deadlines and evidence destination. Before deletion, describe each exact resource and compare that ledger; delete only matching VM and two rules, verify boot disk absence or separately delete only the matching disk, and record explicit NOT_FOUND for all four. Failed authentication, transport or permissions are not absence. Export/hash evidence before normal deletion; evidence loss does not extend the deadline. No wildcard cleanup or policy relaxation.

IAP/OS Login access, no public IP, effective target-scoped IAP TCP/22 allow plus explicit deny of other ingress, firewall priority and no service-account/scopes need current project-specific review. Five signed `file:` APT sources, current InRelease validity/fingerprints and hash/index/package chain must be proven on the eventual Ubuntu host; static hashes and prior Trial 03 ACL success do not establish current metadata freshness or `_apt` acquisition. Keep `apt-get update --error-on=any`, reject even exit-zero root fallback warnings, bind real `/var/lib/dpkg/status`, check cache closure and six exact package pins. APT remains `--simulate --no-download --no-remove --no-install-recommends`; Redis/PostgreSQL/PostGIS and application installation are prohibited in this trial. ACL installation, if missing, needs separate exact approval.

The ₹500 **gross before credits, including tax** ceiling is proposed and not technically enforced. Obtain a fresh account-specific estimate for `asia-south1-a` e2-standard-8, 100 GiB pd-balanced disk, IAP/egress/ancillary usage and taxes over the full cleanup window, with contingency. Do not infer that prior balance, credit or approval authorizes spending. Owner must separately approve the cleanup risk, operators, network/firewall design, resource scope, current estimate/cap, precise schedule, packet hashes, transfer and native action. Any stale/missing/incorrect evidence is STOP.

**Final verdict: BLOCKED.** Await owner-selected schedule and operator window, fresh cost/network/admission approvals, independent Linux syntax on changed shell bytes and future native acceptance. Trial 04B has not started.
