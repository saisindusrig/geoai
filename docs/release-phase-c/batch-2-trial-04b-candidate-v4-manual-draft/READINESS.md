# StruvoCivil Trial 04B v4 manual-only scheduled proposal — 30 October 2026 IST

**Verdict: BLOCKED. No Trial 04B execution or spending authorization.** The sole operator has committed to personal cleanup, but the owner has not admitted this packet, and current project quota, IAP/firewall state, immutable image, account-specific gross cost and genuine Linux syntax for the changed shell script remain unverified. No cloud resource, setting, package, live service or production system was changed.

## Fixed two-hour proposal and expiry

At 00:39 IST on 30 October, the next full-hour two-hour window with more than an hour of local review lead was selected as **02:00–04:00 IST on 30 October 2026**. This is a proposal, not a finding that the start is safe. All deadlines are absolute; the JSON is UTC and the SHA-256 is `3ffcd2f0e527ed85c58bb8ca13691dfe3e9ed5792446c7569add10e0bf7fe350`.

| Control | IST, 30 Oct 2026 | UTC, 29 Oct 2026 |
|---|---|---|
| Start / earliest VM creation | 02:00 | 20:30Z |
| In-VM work stop | 03:15 | 21:45Z |
| Off-VM evidence hash verified | 03:30 | 22:00Z |
| Begin exact manual cleanup | 03:45 | 22:15Z |
| Manually delete VM | 03:55 | 22:25Z |
| VM, boot disk and two rules absent | 04:00 | 22:30Z |

If any prerequisite is open at 02:00 IST, **the proposal expires**. Never provision late, shorten cleanup, rearm the cutoff or extend deadlines silently. A later window needs a separately hashed schedule and new admission. The launcher still requires `--launch-approved`; ACL installation additionally requires separate `--install-approved` authorization when ACL is absent. Flags are controls, not evidence of owner consent. `vm_delete` is an operator deadline only. There is no unattended cloud VM deletion.

## Source and preservation

The original manual-only v3 ZIP remains 92,703 bytes at SHA-256 `fcdf5075f4e19f88dbbc7e1a2bdb71c06cd296415f9e86ed269b65d8f4b5ec82`. ZIP CRC, all 23 internal SHA256SUMS entries and all 23 manifest records (including the separately pinned companion readiness report) passed during baseline admission. The current recheck in `preservation-v4-scheduled.json` reports **93/93 PASS**: original ZIP digest/CRC, 25 ZIP member hashes and sizes, 62 historical source/evidence hashes and four preserved pre-schedule draft hashes. No original v3 member, Trial 03 evidence, historical script or signed package pin was changed.

The pre-schedule v4 draft manifest, SHA256SUMS, readiness report and invalid schedule template remain byte-for-byte in this directory as `candidate-manifest-v4.pre-schedule.json` (`561b45b128550d295412bd5e4eb9bb9afb0d3591cbcebca625784e0762d6259d`), `SHA256SUMS.pre-schedule` (`e0a0b98877151ba529e153475703bba2880163e8aa61684f85d1a363354a8916`), `READINESS.pre-schedule.md` (`7a582d90bc5017376ada1260d038bfa821dc7086ad45a9f72ad45b5fdb0541ff`) and `schedule.unadmitted-template.json` (`7e9bcd8b13424aca08e44e5d739d016ac520789227e479a101ef6743f4de272b`). These are local history, never runtime inputs.

Authenticated historical pins remain: Trial 03 bootstrap archive `38cff68fd88795a8efc1b8bcec160ad1e92f55be169928787a8c4ce01e29fcc8`; recovered `acl-native-v2.sh` `09d18c44fe4e95e60c1e4f0a196d201fbc59628db91e40892ac0b2682d54780b`; ACL DEB `0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58`; matching libacl1 DEB `f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3`; original transfer archive `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c`. None was reauthenticated against live Ubuntu metadata in this local pass.

## Changed v4 files and hashes

| File | Purpose | SHA-256 |
|---|---|---|
| `schedule.json` | Fixed proposed window | `3ffcd2f0e527ed85c58bb8ca13691dfe3e9ed5792446c7569add10e0bf7fe350` |
| `native_probe_v04b.sh` | Two literal schedule bindings and explanatory comment | `cfc10cda0b78103bf91b85bb06c731d508b4277f91280fa3686adaeb8adc211d` |
| `launch_bootstrap_v2.py` | Literal schedule pin and mismatch rejection before launch | `b4b5d5b00543a234a122cb3d5c49af00987068a49cd9cb182d711a79b0431499` |
| `RUNBOOK.md` | Exact IST/UTC deadlines, hash, command companion | `1784a1344e5cdd093abeb71aa8a06b9e814307b4f602f5ed44b60dab85ddb17f` |
| `MANUAL-ONLY-ADMISSION.md` | Sole-operator exposure and fixed proposal | `8a3ffecb2fd0c47de9ee7f90c44ab748059efd208b9f2471f36f67a9bdb01884` |
| `CLOUD-COMMANDS-REVIEW.md` | Read-only preflight, review-only creation/export/cleanup commands | `14f8849fc8feb7c31c750d06c36c9a8c53562f2dfdc07023049b29e9425deeae` |
| `test_v4_schedule.py` | New hash, valid budget, launcher mismatch and manual-only command references | `46f9344fc87766c82d2cf503fddb775ab025007ce4284c0a4d043d2e57088953` |
| `local-tests-v4-scheduled.json` | Full rerun transcript | `55763a5534788d13cc76d562a46f296226ebae0d2f249a4aef41dfcdb4396a75` |
| `local-syntax-v4-scheduled.json` | Byte, Python and supplemental Bash evidence | `c0a57e4dafbbe41eeb08f27d19791f663695f43b7937e4e2d2418d20ece8d5cf` |
| `preservation-v4-scheduled.json` | Historical rehash and ZIP internal checksum evidence | `bcbcfb313c5b0127b4286afbf8ceda19526c60cd6524ddf725e4df63610efb78` |

The remaining runtime Python sources, `apt-inputs.json`, `cache_closure_v04b.py`, `gate_update.py`, `linux-bash-syntax-gate.sh` and v3 hardening tests retain their previous hashes. The new `candidate-manifest-v4.json` and `SHA256SUMS` bind every packet file; deliver the SHA256SUMS digest through an independent owner channel. A co-delivered manifest alone does not establish provenance.

## Local checks

Historical APT repair 15+15, installation rehearsal 7+7, candidate v1 9+9, v2 39+39, v3 45+45 and v4 48+48 passed in normal and optimized Python modes: **326 test executions, zero failed runs, zero skips**. `local-tests-v4-scheduled.json` records each command, exit and output. All local Python sources parse. Both shell scripts contain zero CR and NUL bytes. Windows Git Bash `-n` passed both scripts outside the sandbox as a supplemental check; sandboxed Git Bash failed to start due an MSYS named-object permission error, which the syntax record preserves. **Genuine Linux `/bin/bash -n` is unavailable locally:** WSL is accessible but lists no installed distribution; no usable Docker CLI/runtime exists. The earlier independent v3 Linux syntax pass cannot certify changed v4 shell bytes. No native Ubuntu ACL, systemd or APT qualification occurred.

## Cloud and security gates still open

The workstation has no `gcloud` command. The read-only Cloud console inspection could not proceed because Computer Use stopped when it could not verify the browser URL. Therefore `asia-south1-a` e2-standard-8 capacity, regional vCPU/VM/disk quota, current resource-name absence, IAP permission, OS Login, effective firewall and hierarchical policy state are **unverified**. The proposed create command does not select an unreviewed network, subnet or mutable image; those values are intentionally required from a separately admitted ledger. No API activation, IAM/firewall modification or cloud resource creation occurred. [Google's quota guide](https://docs.cloud.google.com/compute/quotas-limits) describes regional/project read-only checks; [IAP documentation](https://docs.cloud.google.com/iap/docs/using-tcp-forwarding) identifies the TCP-forwarding source range and access requirements.

The **₹500 gross INR ceiling before credits, including tax** is not enforceable by this packet and cannot be confirmed from public list prices. Current account-specific VM, disk, IAP/egress/ancillary SKU rates, exchange rate, tax treatment and contingency were unavailable. [Google's billing-account Pricing table](https://docs.cloud.google.com/billing/docs/how-to/pricing-table) supplies current account-specific SKUs; [Google's India tax guidance](https://docs.cloud.google.com/billing/docs/resources/vat-overview) shows that GST treatment depends on billing entity and account tax status, and SKU prices exclude tax. Do not infer permission to spend from a credit balance. The sole operator has stated personal cleanup responsibility; owner admission must explicitly accept the risk that disconnection or incapacity leaves the VM charging with no backup and no automatic cloud deletion. Obtain a fresh gross estimate and compare it to ₹500 before any owner decision.

Native security acceptance remains separate: exact offline ACL/libacl1 hashes and dependencies, chrony preservation, real named `_apt` ACL traversal, signed five-source APT metadata and freshness, no root fallback, six pinned packages, real dpkg status, cache closure and no unapproved upgrades/services. The existing bootstrap, preparation isolation gate, simulation-only APT probe and cutoff ordering remain unchanged except for the new schedule binding; the launcher now rejects any digest other than the literal v4 schedule pin. The future work-stop timer must be armed and verified before ACL work. No failed gate may be relaxed or retried into a partial run.

## Admission and stop conditions

Before **02:00 IST**, the owner must separately admit packet/checksum hashes, exact immutable image/network/subnet and firewall design, project quota/IAP/OS Login evidence, genuine Linux syntax on the exact v4 shell hash, fresh gross cost within ₹500, single-operator manual cleanup exposure, exact transfer/evidence destination and native ACL/APT scope. The operator must be present through 04:00 IST with an external ledger and functional IAP path. Any missing evidence or late approval makes this fixed proposal expire. On a future authorized run, stop on a bad signature, hash, ACL/chrony/package status, isolation property, root-fallback warning, cache gap, budget shortfall or evidence failure; preserve evidence and clean only ledger-matched resources at the original deadlines. No service installation is included.

**Final verdict: BLOCKED.** The proposed window and local packet are prepared for review, but Linux syntax, cloud quota/access/firewall, exact image/network and gross cost cannot be verified here; owner admission and all native authorization remain pending.
