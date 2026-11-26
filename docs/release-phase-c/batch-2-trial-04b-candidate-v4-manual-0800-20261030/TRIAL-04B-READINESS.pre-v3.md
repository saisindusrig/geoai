# StruvoCivil Trial 04B candidate v2 readiness

29 October 2026. **READY FOR OWNER APPROVAL** of the separately versioned local candidate v2. The four technical blockers are corrected in candidate code and covered by synthetic regression tests. This is not authorization to provision, spend, install packages or execute Trial 04B. Native Ubuntu qualification remains pending.

Candidate directory: `docs/release-phase-c/batch-2-trial-04b-candidate-v2/`.

The [difference and admission register](docs/release-phase-c/batch-2-trial-04b-candidate-v2/DIFFERENCES-AND-ADMISSION.md) addresses every item in the 23-item recovered-bootstrap comparison. The [v2 runbook](docs/release-phase-c/batch-2-trial-04b-candidate-v2/RUNBOOK.md) contains the exact future launcher, systemd preparation commands, paths, deadlines, evidence requirements and cleanup controls. It supersedes v1's execution ordering. No recovered scripts or native commands were executed.

## Technical closure

| Blocker | V2 correction |
|---|---|
| Clean absence | Accept no ACL row in a successful populated whole-system inventory, or exactly `unknown ok not-installed` with blank/amd64 architecture and blank/exact approved version. Reject query failures, empty entire inventory, malformed fields/status, duplicates, residual configuration, partial/error state and mismatched/ambiguous architecture or version. No suppressed query errors. |
| Chrony | Require fully installed, active/running chrony and unchanged package version/status, PID/unit properties, conffiles, all /etc/chrony files and unit-fragment hashes before/after ACL work and after the functional probe. Already-installed/no-op gets the same checks. Missing/linked/unexpected configuration stops. |
| Functional ACL | Require actual setfacl/getfacl named `_apt` ACL/mask checks, then a real credential-dropped child with no supplementary groups to traverse/read and be denied file writes/directory creation. Retain owned probe path/inode and command/failure evidence. Package-only success cannot emit readiness. |
| Cutoff ordering | Launcher creates the absolute timer, verifies actual active/waiting state, trigger, UTC firing, accuracy/randomization and exact stop action, then durably records proof BEFORE starting the ACL unit. Bootstrap independently verifies isolation/timer and rechecks budget immediately before dpkg. Timer creation, verification or evidence-persistence failure prevents launch. |

These are local implementation closures, not native verification. Actual Ubuntu systemd properties, filesystem ACL behavior, chrony layout, package state and signed metadata must pass future fail-closed gates. No compatibility failure may be bypassed to force a pass.

## Preserved security controls

Only the exact approved ACL DEB may be installed, using one local dpkg --install command after separate approval. Libacl1 must already match 2.3.2-1build1.1; libc6 must already be fully installed at >=2.38. Neither dependency is installed/upgraded. Both pinned DEBs are checked for exact SHA and package/version/architecture; ACL Depends is checked. There is no resolver, package repair, force flag, glob, new download or service package installation.

Full inventory comparison rejects unrelated changes. Already-installed ACL is a no-op with exact full inventory equality, mandatory chrony and native ACL checks. Missing ACL without approval returns `INSTALL_APPROVAL_REQUIRED_NOT_READY`. Only complete acceptance emits `BOOTSTRAP_NATIVE_FUNCTIONAL_READY` and a boot/schedule/package-bound receipt. The APT preparation script refuses an absent/stale receipt or changed package inventory.

Sanitized environments, absolute tools, trusted root-owned paths, strict command/audit errors, real dpkg status, five signed offline repositories, six version pins, root-fallback/warning rejection and cache closure are retained. `apt-inputs.json`, `gate_update.py` and `cache_closure_v04b.py` are byte-identical to v1. Repair layout changes only its fixed destination relative to the established original; the archived source-path comparator remains unchanged. Held installed dependencies remain accepted without altering holds; ambiguous libacl1 multiarch hosts stop. These eligibility choices require explicit owner admission.

## Validation results

| Suite | Normal | Optimized | Total | Failures/errors | Skips |
|---|---:|---:|---:|---:|---:|
| Historical APT repair | 15 | 15 | 30 | 0 | 0 |
| Historical installation rehearsal | 7 | 7 | 14 | 0 | 0 |
| Candidate v1, unchanged | 9 | 9 | 18 | 0 | 0 |
| Candidate v2: 9 retained + 30 focused tests | 39 | 39 | 78 | 0 | 0 |
| **Total** | **70** | **70** | **140** | **0** | **0** |

`local-tests-v2.json` preserves exact interpreter/commands/stdout/stderr/exits/counts. Commands use `python [-O] -B -m unittest discover -s <suite-directory> -p test_*.py -v`. Python/embedded-Python compilation and Git for Windows Bash -n syntax-only validation passed (`syntax-checks-v2.json`). An initial 35-test development run passed with a regex escape warning; that warning was corrected before final complete runs. No executable changed after those final runs.

Tests use mocked native commands, identities and ACLs plus synthetic local files. They cover absent/no-op states, malformed queries, dependencies/hashes, package drift, chrony inactivity/config changes, functional ACL access/denial failures, retained failure evidence, timeout output, disabled/wrong/late timers, creation/persistence failures, insufficient cleanup budget and wrong PID/cgroup/isolation. They do not establish native Ubuntu functionality.

## Source hashes and preservation

| Established source | SHA-256 |
|---|---|
| Recovered Trial 03 archive | `38cff68fd88795a8efc1b8bcec160ad1e92f55be169928787a8c4ce01e29fcc8` |
| Original acl-native-v2.sh | `09d18c44fe4e95e60c1e4f0a196d201fbc59628db91e40892ac0b2682d54780b` |
| Recovered package SHA256SUMS | `d8fa7f86b33aea2e72c65b2ae835112f3761560356705d5b90114a83a6e325f5` |
| ACL DEB | `0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58` |
| Libacl1 DEB | `f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3` |
| Original outer transfer archive | `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c` |
| Unchanged APT input inventory | `6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7` |
| Required historical patched verifier | `363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6` |
| V2 proposed schedule | `5a5cbd8d4319b54a32846b02c06b6da7d8e1b27afcba89ffb4dde8647b9d3310` |

V2 `candidate-manifest-v2.json` records new sizes/hashes and an explicit runtime transfer allowlist; its `SHA256SUMS` covers the packet and manifest. Owner admission must authenticate the digest independently before transfer and verify exact bytes again at target. Do not derive trust from an untrusted co-delivered manifest.

`preservation-before.json` and `preservation-verification.json` bind 48 existing historical/candidate/recovery files including original manifests and archives. The prior root report is preserved byte-for-byte in `TRIAL-04B-READINESS.pre-v2.md`, digest `660740d33fb61be5c79675aafbb9465df4fedd2698d2f4c065e72000ada721b1`. The older v1 report remains preserved in recovery-review-v1 with digest `93e0bb302544653f9353b8bf119c589643c67c70ba04796a501d6abdf3d7c20d`. Historical manifests still refer to those report snapshots, not this new root revision. Never waive their mismatch against the current report or change their established pins. V2's manifest binds this report separately.

Trial 03 native ACL, transfer and 461-hardlink evidence remains historical and unchanged. Recovered package pins match; the recovery archive contains no DEBs or signed Ubuntu indexes. Exact package bytes and authenticated provenance remain future admission inputs; no new signature-chain result is claimed.

## Future sequence, bounds and cleanup

Follow RUNBOOK.md only after separate approvals: admit exact hashes/package provenance/image/resource scope/cost/operators/schedule; safely stage immutable archives and separate verification copy; verify original manifests before patching only that copy; arm and verify the cutoff BEFORE ACL startup; require chrony and functional ACL acceptance; then permit signed offline APT update and exact real-status simulation/cache closure. Never remove --simulate or start services/application suites.

Proposed schedule, not approved, on 30 October 2026:

| Milestone | UTC | IST |
|---|---|---|
| Start | 04:30 | 10:00 |
| Absolute work cutoff | 05:45 | 11:15 |
| Evidence verified off-VM | 06:00 | 11:30 |
| Exact manual resource deletion | 06:15 | 11:45 |
| Fixed VM DELETE backstop | 06:25 | 11:55 |
| Independent absence verification | 06:30 | 12:00 |

Bootstrap requires >=360 seconds remaining for 300-second runtime, 30-second stop grace and headroom. APT entry requires >=1860 seconds for its 1800-second unit. Schedule validation reserves >=900 seconds for export, >=900 for cleanup, >=600 to VM backstop and >=300 for absence verification, within two hours. Expired/unsuitable windows need a separately versioned schedule and regenerated pinned packet, never automatic extension. The timer is outside the workload cgroups but inside the VM; external operator and fixed cloud deletion backstop remain mandatory independent controls.

Planning estimate: one e2-standard-8 (8 vCPU/32 GiB), one auto-delete 100 GiB pd-balanced disk, immutable Ubuntu24.04 amd64 image pending owner selection; no external IP, service account/scopes, IPv6 or application ingress. Proposed resource prefix `struvocivil-b2i-20261029-04b-v2`, project `struvocivil-918c9`, zone `asia-south1-a`, with `-boot`, `-iap22`, `-deny-in` suffixes. No resources are created by this plan. Use fresh account-specific two-hour VM/disk/ancillary/tax/overrun estimates and explicit gross cap. Reserve at least 8 GiB free plus growth; independent APT copies add 459,570,649 bytes.

Any failed hash/state/ACL/signature/freshness/namespace/config/budget check, service/package change, nonzero exit, timeout, missing evidence or insufficient capacity is STOP/FAIL. Retain timer and evidence; do not repair, loosen controls, reuse partial paths or restart the clock. Independent operator stops only recorded cgroups, checks owned descendants/cgroup.events, exports exact evidence/control paths with off-VM SHA verification, and deletes only separately authorized exact resources after numeric ID/self-link/creation-time checks. Explicit NOT_FOUND is required for VM/disk/two rules; access/network errors are not absence. Fixed VM DELETE does not prove disk/firewall deletion. Owned policy cleanup requires stopped descendants and matching inode/owner/hash. Preserve historical archives.

## Pending approvals versus technical readiness

Pending owner decisions: candidate-v2/hash/eligibility admission; exact package/provenance and transfer approval; immutable image/resource/network scope; current gross cost/tax cap; named primary/backup cleanup operators and external backstop; adopted absolute schedule; explicit native-preparation approval and, only if needed, exact ACL installation approval. Service installation and application qualification require later separate authorization. No spending or cloud action is authorized here.

Actual Ubuntu compatibility and genuine security acceptance are future measured gates. The four identified code/procedure defects are locally resolved with negative regressions. **Final verdict: READY FOR OWNER APPROVAL. Trial 04B has not started.**
