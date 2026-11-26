# Trial 04B candidate v2 — difference and admission register

**READY FOR OWNER APPROVAL for local candidate admission.** This is not approval to provision, spend, install or execute native qualification. All new controls are source-reviewed and synthetically tested; actual Ubuntu acceptance remains pending.

Candidate v1, the recovered Trial 03 sources, recovery review v1, historical evidence and their manifests are immutable. V2 is a separate directory and transfer allowlist. `candidate-manifest-v2.json` records every v2 member and target; `SHA256SUMS` authenticates the manifest and local packet. Its digest must be admitted through an independent owner channel. Target hash verification cannot authenticate its own untrusted replacement. Local-only tests/reports/evidence are not runtime payloads.

The original bootstrap archive remains owner-pinned to `38cff68fd88795a8efc1b8bcec160ad1e92f55be169928787a8c4ce01e29fcc8`; recovered v2 is `09d18c44fe4e95e60c1e4f0a196d201fbc59628db91e40892ac0b2682d54780b`. No recovered script was run. The package pins remain:

| Input | SHA-256 |
|---|---|
| acl_2.3.2-1build1.1_amd64.deb | `0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58` |
| libacl1_2.3.2-1build1.1_amd64.deb | `f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3` |
| apt-inputs.json | `6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7` |
| Schedule proposal, schedule.json | `5a5cbd8d4319b54a32846b02c06b6da7d8e1b27afcba89ffb4dde8647b9d3310` |

The recovered SHA256SUMS confirms both package pins. It does not contain DEBs or Ubuntu signed metadata; preserve the prior authenticated provenance and require exact package bytes/provenance admission before native work. No new package download or dependency upgrade is allowed. Libacl1 must already be installed at the exact version; libc6 must already be fully installed at >=2.38. Both pinned DEBs must be present for metadata/hash checks; only ACL may be installed.

## V1-to-v2 executable changes

- `acl_bootstrap_v04b.py`: explicit absent-state handling and strict inventory validation; successful nonempty whole-system query required; chrony installed/running/version/unit/configuration baselines before/after ACL operation and native probe; mandatory real `_apt` named ACL, traversal, read and write-denial probe; durable numbered JSON command/failure evidence; exact no-op inventory equality; direct-entry unit/namespace/timer verification; readiness receipt only after all acceptance gates.
- `cutoff_v2.py` (new): SHA-pinned UTC schedule parsing, execution/export/cleanup/backstop budget validation, actual timer and trigger-service inspection, exact next firing and stop-action verification, context verification and creation-before-launch sequencing. Timestamp/action/property ambiguity fails closed.
- `launch_bootstrap_v2.py` (new): plan-only default; future explicitly approved launch creates and verifies independent systemd timer, persists proof, then starts the bounded isolated ACL unit. Timer/evidence verification failure cannot start the bootstrap. Bootstrap rechecks timer immediately before dpkg. Flags alone are not owner authorization.
- `native_probe_v04b.sh`: v2 overlay/unit/evidence/verification-copy paths; entry gate requires matching successful functional bootstrap receipt, same boot, same schedule and current package inventory. Verifies live cutoff and >=1860 seconds remaining for the 1800-second APT unit plus stop/headroom. Does not install service packages.
- `repair_layout.py`: only the fixed destination changes relative to the established repair, from Trial -02 to `/srv/struvocivil-apt-b2i-20261029-04b-v2`; exact-source comparator OLD remains untouched. Separate-copies/ACL/hash/inventory/source controls remain unchanged.
- `apt-inputs.json`, `gate_update.py`, `cache_closure_v04b.py`: byte-identical to candidate v1. Closure imports the v2 inventory parser from its admitted directory.
- Tests: retain 9 v1 contracts with only v2 destination expectation updated; add 30 focused tests. All 39 v2 tests run in both modes. No safety check depends on Python `assert`.

## Disposition of the 23 recovery-comparison items

| Item | V2 disposition / explicit admission choice |
|---|---|
| 1 Execution model | Launcher defaults to plan-only; bootstrap never installs without separate flag/approval. A missing package without install approval returns explicit NOT_READY. |
| 2 Identity/platform | Keep Linux root/Ubuntu24.04/amd64 restrictions; enforce actual PID/cgroup/isolation properties and private loopback-only namespace before package work. |
| 3 Filesystem trust | Keep absolute root-owned non-writable ancestor checks and regular/symlink rejection; overlay, schedule and package directories must be admitted privately. |
| 4 Hashes | Both exact DEB pins retained; ACL rehashed immediately before install. No change to authenticated archive pins. |
| 5 Package metadata | Both exact package/version/architecture checks retained. Real dpkg-deb formatting remains a native stop gate. |
| 6 Dependencies | Exact Depends set, matching installed libacl1 and installed libc6 minimum retained; no resolver/repair/upgrade. |
| 7 Libacl1 hold/multiarch | Keep installed hold acceptance without modifying hold; reject ambiguous multiple architectures. Owner must accept this conservative eligibility policy. |
| 8 Libc6 state | Keep full installed status (install or hold) plus dpkg version comparison; never install/upgrade it. |
| 9 Query/audit failures | All command failures propagate. Empty entire inventory fails; malformed fields/statuses/duplicates fail. No `|| true` or guessed missing query. |
| 10 Clean absence | RESOLVED: no ACL row in successful populated inventory, or exactly `unknown ok not-installed`, is missing. Explicit absence may have blank/amd64 architecture and blank/exact approved version. Other architecture/version, duplicate/ambiguous ACL rows, config-files and other not-installed desired states stop. |
| 11 Already installed | No-op still requires exact ACL/dependencies/hashes, unchanged full inventory, chrony pre/post and native ACL acceptance. It cannot silently reinstall. |
| 12 Baselines | Complete typed inventory retained; dependency baseline bound into qualification; unrelated changes and even ACL desired-state changes on no-op fail. |
| 13 Install scope | Exactly one pinned local ACL DEB through dpkg --install. Never libacl1/libc6, service packages, APT install, package glob or force flag. |
| 14 Post-state | Exact installed ACL, full other-package equality and empty successful audit; final inventory checked again after functional probe. |
| 15 Chrony | RESOLVED: executable checks before, immediately before install, after package operation, and after ACL probe; no-op included. Require active/running, same PID/unit properties, package version/status, actual conffile hashes, all /etc/chrony files and unit fragment. Linked/missing/obsolete-unexpected configs fail conservatively. |
| 16 Deadlines | RESOLVED: launcher arms and verifies actual timer before starting ACL unit. Bootstrap verifies independently and again immediately before dpkg; >=360 seconds work budget and fixed export/cleanup margins required. No historical expired cutoff reuse. |
| 17 Environment/tools | Absolute tools and sanitized child environment retained. Unit root/PrivateTmp/PrivateNetwork/ProtectHome/NoNewPrivileges enforced. No fallback when a binary/property is unavailable. |
| 18 Native ACL | RESOLVED IN CODE: setfacl/getfacl named UID and effective mask verified on private probe directories/file; actual `_apt` child with no supplementary groups traverses and reads, must be denied writes/creation. Only full pass can yield readiness. Native execution pending. |
| 19 Evidence/cleanup | Persist created probe device/inode/owner/path before ACL work; retain probe and all command/failure outputs on failure. No recursive host cleanup. Owned VM cleanup removes remaining synthetic data after export. |
| 20 Failures/timeouts | Persist stdout/stderr/return codes/timeouts; failure triggers best-effort post-inventory/audit/chrony diagnostics without suppressing original error. PID1 cgroup runtime/kill and absolute external stop remain mandatory. |
| 21 Services | Chrony guard restored; service package installation prohibited. Preserve approved policy-rc.d/service observation controls as separate future prerequisites; this task does not create/alter service policy or claim maintainer scripts have been natively qualified. |
| 22 Success semantics | READY receipt only after native ACL + chrony + inventory + live cutoff checks; missing/unapproved install returns NOT_READY. APT entry refuses missing/stale/different-boot receipts. |
| 23 Broader APT | Five signed file repositories, exact six pins, real dpkg status, warning/root-fallback rejection and cache closure preserved. The new checks do not inherit Trial 03's native PASS. |

## Admission requirements and remaining approvals

Owner review must adopt this exact candidate v2, intended stricter eligibility choices, package/provenance inputs, new overlay/paths and schedule hash. The proposal uses 30 October 2026 04:30–06:30 UTC (10:00–12:00 IST); an expired or unsuitable window requires a newly versioned schedule, regenerated literal schedule pin in the APT probe, and new manifests before execution. Never patch admitted schedules in place or reset the clock.

Still pending: immutable Ubuntu image ID, exact resource and transfer approval, fresh account-specific gross cost/tax cap, named primary and backup cleanup operators, independent fixed VM deletion/absence verification, explicit native-preparation approval and (if ACL missing) separate exact ACL installation approval. No service install or application suites are included.

Technical corrections are locally complete. Systemd show-format/property compatibility, real namespace/ACL support, chrony file layout, actual package state, signatures/freshness and native APT/cache behavior are future fail-closed acceptance gates, not claims established by Windows mocks.
