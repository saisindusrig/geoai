# StruvoCivil Trial 04B readiness â€” 29 October 2026

**Verdict: BLOCKED — current candidate admission cannot proceed.** The recovered Trial 03 archive matches the owner-supplied SHA-256, and the original v2 source and recovered package manifest have now been compared. Source retrieval and pin-agreement blockers are closed. The comparison identifies a clean-absence regression and bootstrap checks moved into an incompletely enforced surrounding procedure. A separately versioned corrected candidate and focused regression evidence are required before admission. No script, cloud resource, package installation or native qualification was executed, and no spending was authorized.

## Recovery comparison update — 29 October 2026

The archive `docs/release-phase-c/batch-2-apt-security-repair/struvocivil-trial03-bootstrap-recovery.tar.gz` was verified **before inspection** against `38cff68fd88795a8efc1b8bcec160ad1e92f55be169928787a8c4ce01e29fcc8`. It contains exactly three safe regular members, read directly in memory without extracting or executing scripts:

| Member | SHA-256 |
|---|---|
| acl-native.sh | `1ca3b3ed01a02f9b89f90cb2118aaa93400deb39016a68cb554ed1792e74b4f6` |
| acl-native-v2.sh | `09d18c44fe4e95e60c1e4f0a196d201fbc59628db91e40892ac0b2682d54780b` |
| struvocivil-acl-offline-verified/SHA256SUMS | `d8fa7f86b33aea2e72c65b2ae835112f3761560356705d5b90114a83a6e325f5` |

Both recovered DEB pins exactly match the candidate. The archive has no DEBs or signed Ubuntu repository metadata, so this is an owner-pinned recovery/pin comparison, not a fresh signature-chain verification. Original v1-to-v2 changes only the pre-install condition: v2 permits empty ACL-query output **or exactly `unknown ok not-installed`**. Both original scripts suppress query failures using `|| true`; that behavior must not be restored.

The full [23-item meaningful-difference register](docs/release-phase-c/batch-2-trial-04b-recovery-review-v1/COMPARISON.md) is part of this readiness review. It covers execution/identity/platform, paths/ownership, hashes, package metadata, dependencies, holds/multiarch, all package states, audit errors, baseline comparison, install scope, chrony, deadlines, environment, native ACL functionality, cleanup, output/timeouts, service policy, success semantics and the separate APT workflow. Its principal admission findings are:

| Finding | Original v2 versus candidate v1 | Required disposition |
|---|---|---|
| Clean absence regression | v2 accepts `unknown ok not-installed`; candidate classifies it as residual (amd64 row) or mismatched (blank architecture), then stops. | Separately versioned correction and tests; distinguish clean absence from config-files, partial states and failed queries. |
| Chrony guard lost from executable bootstrap | v2 checks active chrony before/after install. Candidate bootstrap has no such checks; the later native probe starts its baseline after bootstrap. | Mandatory pre/post ACL-operation chrony guards/evidence in bootstrap or inseparable admitted wrapper. Package equality alone is insufficient. |
| Deadline enforcement moved and ordered too late | v2 has a startup cutoff check; candidate has only per-command timeouts. Proposed absolute timer is armed at step 4, after step 3 ACL work. | Arm cutoff before ACL work, check remaining budget, and admit an exact bounded ACL-unit/wrapper command. Do not reuse the historical expired cutoff. |
| Native ACL success deferred | v2 requires named `_apt` ACL/traversal test before success. Candidate checks binary versions and explicitly defers functionality; later repair performs broader access/denial tests. | Couple the stages with an enforced functional gate or restore immediate probe; PACKAGE_STATE_PASS is not native acceptance. |
| Intended non-equivalent state handling | Candidate adds installed no-op, accepts held installed dependencies, rejects multiple libacl1 architectures and requires both pinned DEBs. | Explicitly review these eligibility changes; never describe the scripts as equivalent. |
| Preserved/stronger controls | Exact ACL/libacl1 pins and dependency limits preserved; one ACL-only dpkg install; no dependency upgrades. Candidate adds trusted paths, full inventories, query-error propagation, rehash/baseline recheck and sanitized commands. | Retain these controls in the next version; no weakening to force a pass. |

The source-retrieval requirement in the original plan below is now satisfied, and its earlier unavailable-source statements are historical. Candidate v1 still must not be admitted as the repaired reusable bootstrap. The next version needs the corrections above plus focused regressions. Immutable image/resource scope, owner cost cap/tax treatment, primary/backup cleanup acceptance, adopted absolute schedule, candidate/hash admission and explicit operation approval remain outstanding. Package bytes/authentication evidence must be admitted before future execution. Service installation and seven application suites remain excluded.

### Review evidence and immutable-history handling

`docs/release-phase-c/batch-2-trial-04b-recovery-review-v1/` contains the full comparison, exact original v1-to-v2 text diff, `comparison-evidence.json`, preservation checks, and a separate review manifest/SHA256SUMS. Five synthetic calls of the unchanged candidate's pure classification helper confirm the state differences; no recovered code or native commands ran. The prior **44 historical + 18 focused passing executions** are unchanged historical results, not rerun or extended by this comparison.

Before editing this report, every v1 candidate-manifest member matched. The prior report is preserved byte-for-byte as `TRIAL-04B-READINESS.pre-recovery.md` in the review directory, matching its established digest `93e0bb302544653f9353b8bf119c589643c67c70ba04796a501d6abdf3d7c20d`. Candidate v1 scripts, manifests, SHA256SUMS, historical artifacts and recovery archive remain unchanged. **The v1 manifest's root-report entry now denotes that historical snapshot; the revised root document will not match that old entry.** Do not waive that mismatch or silently update v1 pins. The separate review manifest authenticates this document revision and records the old snapshot mapping; it is not executable-candidate admission.

## Prior preparation record (retained; recovery findings above take precedence)

The separately versioned candidate is `docs/release-phase-c/batch-2-trial-04b-candidate/`. It remains reconstructed preparation material, not a natively verified replacement for original v2. The original plan below is retained for traceability; its step-3/step-4 deadline ordering and bootstrap guard gaps MUST be corrected in a separately admitted revision before execution.

## Evidence reviewed and provenance

Reviewed the Batch 2 repair report, target procedure, inventory, overlay manifest, SHA256SUMS, repair/gate scripts and all 15 tests; installation-rehearsal design/results, patcher, configuration builder, SHA256SUMS and all 7 tests; installation-approval controls and cleanup watchdog. Read archived `verify.py`, `prepare_repository.py` and `target_preflight.py` directly from the unchanged nested native archive. The historical builder and prepare script are not suitable for transparent relocation: they regenerate paths/configuration and use hardlinks; the old simulation binds an artificial status file.

Read all six Trial 03 archive members without extraction. All five internal SHA-256 entries match their evidence members (`trial03-verification.json`). The logs record ACL 2.3.2-1build1.1 installation, no other package state changes, native named-user ACL functionality, three successful archive transfers, and 461 validated internal hardlinks / zero symbolic links. Native APT security was explicitly PENDING and service installation NOT RUN. The archive contains neither bootstrap source nor the ACL authentication manifest nor a resource-deletion receipt. Trial 03 cleanup success is accepted as the owner's supplied fact; no cloud query was performed and no fresh deletion claim is made. Internal checksums establish consistency; the outer evidence digest must also be matched to the separately retained owner receipt before future admission.

The owner supplied the missing ACL trust anchors in this chat:

| Input | SHA-256 |
|---|---|
| acl_2.3.2-1build1.1_amd64.deb | `0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58` |
| libacl1_2.3.2-1build1.1_amd64.deb | `f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3` |
| Original outer transfer-payload.tar, 743,219,200 bytes | `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c` |
| Unchanged apt-inputs.json | `6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7` |
| Original repair_layout.py | `e3c7d23744d65f595f8f84c561466a04253e90e569b254c2ee7f3798664f27c2` |
| Historical rehearsal SHA256SUMS | `f46ec63e45a974c04a97c82317ef0b89d3bb556165ebefaef1c4260b5530173f` |
| Required patched verifier result | `363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6` |

Full measured source hashes, including Trial 03's outer archive, are in `source-hashes.json`; new candidate hashes/sizes/target allowlist are in `candidate-manifest.json` and `SHA256SUMS`. `preservation.json` records the final unchanged-source check. None of these newly calculated hashes silently replaces an established owner pin. The owner must independently admit the candidate manifest/SHA256SUMS digest. Do not trust a checksum downloaded alongside an untrusted replacement by itself.

## Defects and precise changes

1. **Stale run destination:** the established repair and plan hardcode Trial `-02`. The candidate repair changes exactly one byte-string occurrence, from `/srv/struvocivil-apt-b2i-20261029-02` to `/srv/struvocivil-apt-b2i-20261029-04b`. A regression proves the entire candidate equals the original with only that substitution. Its inventory, exact hashes, five signed sources, six pins, real dpkg status, ownership/link rejection, private sentinel and ACL controls are unchanged. The historical manifest still points to the historical script; a separate manifest admits the candidate.
2. **Unavailable reusable bootstrap source:** local filename/content searches found no ACL bootstrap source in the project or matching Downloads files. Two unrelated access-denied historical gate-2r-incident directories were not bypassed. Cloud Shell source locations supplied by the owner are recorded in ADMISSION.md. The candidate cannot be claimed equivalent to `acl-native-v2.sh` until retrieval and comparison. No defect in that unavailable source is asserted as observed.
3. **Package-state ambiguity:** successful `dpkg-query` or a version alone cannot prove full installation. The reconstructed bootstrap queries all package rows successfully and retains Package, Architecture, Version and full Status. It separates clean absence, installed, residual, partial and mismatched states. Only clean absence can install ACL; exact installed ACL is a no-op. Residual state, any partial/error state, other architecture, version mismatch, or failed query stops. It never uses `dpkg --configure -a`, dependency repair, a glob, APT install, or dependency upgrade.
4. **Dependency and identity checks:** both owner-pinned DEBs must match SHA-256 and package/version/architecture. ACL Depends must be exactly matching libacl1 and libc6 >= 2.38. Installed libacl1 must match exactly; libc6 must already be fully installed and pass dpkg's version comparison. `dpkg --audit` must be empty. The only install command is `dpkg --install` on the exact pinned ACL file, separately authorized. Before/after full inventory comparison allows only ACL's change. Package bytes alone do not prove dependency readiness.
5. **Incomplete unit/probe recipe:** `native_probe_v04b.sh` supplies concrete commands for the previously failing cwd/temp/DEB inspection, unit properties, host-versus-unit network namespace, `_apt` identity, real ACL traversal/read/write/denial checks, repeated pre-APT staging, signed-chain verification, gpgv fingerprints, effective APT configuration, update and simulation exit capture. It never installs a package.
6. **Cache count is not closure:** `cache_closure_v04b.py` binds the successful simulation to the unchanged real package baseline. It rejects warnings, removals, existing-package operations/upgrades, chrony/timesyncd selections and inconsistent summaries. Every selected version must have one hash/size-verified cached DEB with matching native package identity. All six roots must be installed exactly or selected exactly. Conservative syntax/origin ambiguity stops for review; it is not permission to broaden the parser during a run. The owner still reviews every operation against the authenticated index/origin evidence.
7. **Deadlines and service scope:** Trial 04B has no service-install command. The old instruction to drop `--simulate` is superseded for this trial. Absolute deadlines, an outside-unit watcher and independent infrastructure cleanup are mandatory; neither shell connection lifetime nor a relative runtime timer extends the window.

`path-review.json` records 24 relevant references in the repair, rehearsal and approval sources. Historical `-01`, `-02`, `-03` records remain historical. The archived `/home/geoaiplan/struvocivil-apt-fix-20261028` string MUST remain in the candidate's exact archived-source comparator; replacing it would break authentication. The Cloud Shell `/home/geoaiplan/...` bootstrap locations are retrieval references, not Ubuntu execution paths.

## Single Trial 04B path and identity plan

| Role | Exact identity/path |
|---|---|
| Run | `b2i-20261029-04b` |
| VM and target tag | `struvocivil-b2i-20261029-04b` |
| Boot disk | `struvocivil-b2i-20261029-04b-boot` |
| Firewall rules | `struvocivil-b2i-20261029-04b-iap22`, `struvocivil-b2i-20261029-04b-deny-in` |
| Project / zone | `struvocivil-918c9` / `asia-south1-a` |
| Candidate overlay | `/srv/struvocivil-approved-04b` |
| ACL package directory | `/srv/struvocivil-acl-offline-verified-04b` |
| Immutable freshly extracted input | `/srv/struvocivil-qualification/native-input/struvocivil-apt-fix-20261028` |
| Separate verifier working copy | `/srv/struvocivil-qualification/native-verify-04b/struvocivil-apt-fix-20261028` |
| Independent copied APT tree | `/srv/struvocivil-apt-b2i-20261029-04b` |
| Evidence | `/srv/struvocivil-evidence-b2i-20261029-04b` |
| Preparation unit | `struvocivil-b2i-20261029-04b-prep.service` |

All new working destinations must be absent; an existing partial directory stops the trial. Do not overwrite or recursively chmod old worktrees. Admit/extract regular inputs root:root 0600 and directories 0700 into fresh paths, rejecting traversal, duplicates, special files and escaped links. Validate the 461 approved internal hardlinks structurally before extraction; never chmod/ACL their shared inodes. The repair copies 459,570,649 bytes into separate regular inodes before applying ACLs. Retain original archive bytes and manifests.

## Proposed absolute window, resources and cost gate

This is a concrete **unapproved planning window**, not a booking or authorization:

| Milestone, 30 October 2026 | UTC | IST |
|---|---|---|
| Earliest authorized start / T0 | 04:30 | 10:00 |
| Finish transfers and admission | 04:50 | 10:20 |
| Finish separately approved ACL bootstrap and exact-context probe | 05:05 | 10:35 |
| Signed update acceptance | 05:15 | 10:45 |
| Simulation/cache/chrony evidence | 05:25 | 10:55 |
| Absolute stop of all trial cgroups | 05:45 | 11:15 |
| Exported evidence hashes verified off-VM | 06:00 | 11:30 |
| Manual exact-resource deletion completed | 06:15 | 11:45 |
| Fixed VM DELETE backstop | 06:25 | 11:55 |
| Independent final absence check | 06:30 | 12:00 |

Deadlines are RFC3339 UTC (`2026-10-30T05:45:00Z`, etc.), fixed before creation and retained outside all trial resources. Late starts shorten the work; they never reset deadlines. If approval cannot meet this window, issue a newly versioned/admitted schedule before any provisioning. Do not create an automation in this preparation task.

Planning estimate: one e2-standard-8 (8 vCPU, 32 GiB), one 100 GiB pd-balanced auto-delete boot disk, Ubuntu 24.04 amd64 immutable image ID still to be approved. No external IP, attached service account/scopes, IPv6 or application ingress. IAP TCP/22 only from 35.235.240.0/20 at priority 900 to the unique tag; deny other IPv4 ingress at 1000 after effective-rule review. No network/rule change is authorized here. Allocate up to two hours, about 0.46 GB extra APT-tree storage plus original/archive/verification copies and evidence. Measure real free space; require at least 8,589,934,592 bytes plus estimated log/unpack growth reserve. No suites or service install capacity is claimed.

No current cloud price was queried. Owner must approve fresh account-specific VM/disk/ancillary/tax rates and a gross cap: `2 Ã— VM hourly price + 100 Ã— 2 / 730 Ã— disk GiB-month price + ancillary usage + applicable taxes + cleanup-overrun reserve`. Credits are not a spending cap. Confirm quota/availability only in a separately authorized preflight. No spending is approved by this report.

## Exact future sequence â€” DO NOT RUN during local preparation

1. Retrieve/hash the original bootstrap sources and authenticated ACL manifest read-only; compare v2 with this candidate. Resolve discrepancies and independently admit exact candidate hashes. Verify historical 26-file packet and controls plus overlay at source/destination. Record image ID, resource ledger, named cleanup operator and backup, cost cap and the absolute schedule before creation. Any missing prerequisite is STOP.
2. After separate infrastructure/transfer approval, establish exact run IDs and external cleanup ledger. Safely stage/extract the immutable input and independent verifier copy. Verify historical SHA256SUMS.final before applying only the historical admitted patcher to the verifier copy; check the required patched hash. Never run prepare_repository.py against native-input or use the old solver/status configuration.
3. Inventory actual packages, holds, dpkg audit, chrony version/config/active state and services before ACL work. Use the exact root-private candidate/package paths above. The **read-only** bootstrap command is:

```bash
/usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C TMPDIR=/tmp \
 /usr/bin/python3 -I -B /srv/struvocivil-approved-04b/acl_bootstrap_v04b.py \
 --packages /srv/struvocivil-acl-offline-verified-04b
```

Only after separate explicit ACL installation approval, append `--install-approved` to that exact command. Run it in an independently bounded root unit retaining PrivateNetwork, PrivateTmp, ProtectHome, KillMode=control-group, SendSIGKILL, RuntimeMaxSec=300 and TimeoutStopSec=30. Unlike the read-only preparation unit, an ACL install needs real dpkg filesystem writes; approve that difference explicitly. Preserve stdout/stderr and unit exit even on failure. Use the historical exclusively created, hash/inode-tracked policy-rc.d returning 101 only if separately approved and absent; otherwise STOP for review. Its approved SHA-256 remains `c2bcd9decf63ff2c0d9f473f38bc3607900530aad80f99139855d56678456230`. Check no unrelated package/service change and unchanged active chrony immediately afterward. No install approval is inferred from Trial 03's prior authorization.

4. After ACL readiness, run the exact preparation unit below. Host-netns is a generated evidence input, not an overlay payload: write it exclusively after overlay hash admission. A separate root-private control directory is created once for launcher/watchdog evidence. Reject preexisting names/paths. Commands assume all prerequisites have passed:

```bash
sudo mkdir -m 0700 /srv/struvocivil-control-b2i-20261029-04b
sudo sh -c 'set -C; umask 077; readlink /proc/self/ns/net > /srv/struvocivil-approved-04b/host-netns'
# PID 1 calendar timer is outside the preparation cgroup; keep its creation receipt.
sudo systemd-run --unit=struvocivil-b2i-20261029-04b-cutoff \
 --on-calendar='2026-10-30 05:45:00 UTC' --timer-property=AccuracySec=1s \
 /usr/bin/systemctl stop struvocivil-b2i-20261029-04b-prep.service struvocivil-b2i-20261029-04b-acl.service
sudo systemd-run --unit=struvocivil-b2i-20261029-04b-prep --service-type=exec --wait \
 --property=User=root --property=Group=root --property=UMask=0077 \
 --property=PrivateNetwork=yes --property=PrivateTmp=yes --property=ProtectHome=yes \
 --property=ProtectSystem=strict --property=ReadWritePaths=/srv \
 --property=NoNewPrivileges=yes --property=Delegate=no \
 --property=KillMode=control-group --property=SendSIGKILL=yes \
 --property=RuntimeMaxSec=1800 --property=TimeoutStopSec=30 \
 --working-directory=/srv/struvocivil-qualification/native-input/struvocivil-apt-fix-20261028 \
 /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C TMPDIR=/tmp \
 /bin/bash /srv/struvocivil-approved-04b/native_probe_v04b.sh
```

Save launcher exit/log and `systemctl show`/`journalctl -u` evidence externally, including failure before the script opens its own evidence log. Require actual effective properties to match; `ReadWritePaths=/srv` is intentional for fresh staging and the repair's root-private synthetic sentinel, on this disposable host only. `/etc`, `/usr` and `/var/lib/dpkg` remain read-only in this preparation namespace. Validate only loopback and a network namespace distinct from the recorded host namespace. Do not drop protections on a failure. Check that the calendar timer's next firing is the exact absolute deadline and that the external operator's clock agrees; a past deadline is STOP.

5. The admitted shell script is the authoritative expanded command sequence. It reproduces cwd/compile/temp/fsync/dpkg-deb checks, runs the hash-pinned patched verifier, applies layout twice before APT, records `_apt` UID/GID with empty supplementary groups, reads config as `_apt`, captures ACLs and uses the repair's real `_apt` child for all input reads, partial-directory writes and private/config denial. It captures `gpgv --status-fd 1` for each InRelease plus the verifier's signature/index/package chain. Require expected fingerprint/keyring, suite/component, current validity and unchanged hashes; cryptographic signature success alone does not establish freshness.
6. APT executes `update --error-on=any` under the sanitized exact unit with acquisition/gpgv debugging. The unchanged gate rejects nonzero exit, empty/incomplete evidence, W:/E:, root-fallback/unsandboxed, permission-denied, key, signature and expiry warnings, **even on exit zero**. Inspect effective apt-config: `_apt`, five signed local file repositories, real `/var/lib/dpkg/status`, empty fragments/global trust, no hooks or insecure/freshness override. Debug logs, real `_apt` probes and namespace evidence must agree; a synthetic clean log is not native success.
7. The script simulates the six exact Redis/PG/PostGIS pins with `--simulate --no-download --no-remove --no-install-recommends`, records exit, runs the cache-closure gate and compares full actual package/status and chrony baselines afterward. Review every selected version/origin/DEB against the authenticated inventory. Missing cache, changed baseline, hold conflict, unexpected provider, upgrade/downgrade/removal or service change stops. Do not fill cache by downloading. Do not remove `--simulate`. Finish with evidence review only.

## Stop, interruption recovery, evidence and exact cleanup

Any missing/changed admission input, package partial state, unsafe archive member/path/ownership/ACL, stale destination, unsupported unit property, EACCES, missing tool, incorrect namespace, unsigned/expired metadata, warning, cache gap, chrony change, unexpected service, insufficient reserve, nonzero exit, timeout or absent mandatory evidence means FAIL/STOP. No retries that loosen policy, fresh downloads, package repair, clock extension or automatic partial-install resume. Native failure does not retroactively invalidate the local test result; it prevents native acceptance.

On disconnect, the external operator immediately consults the fixed ledger and reconnects independently. Stop only the two named trial cgroups. Preserve unit MainPID, ControlGroup, boot ID, Result, ExecMainStatus and journal; inspect the recorded `/sys/fs/cgroup/.../cgroup.events` for populated=0 and absence of owned descendants. Do not kill by broad process name. If uninterruptible I/O prevents emptying, fail and delete only the authorized disposable VM at the fixed deadline. Remove an owned policy-rc.d only after all owned descendants stop and exact inode/owner/hash match; never overwrite/remove a pre-existing policy. Preserve partial trees and dpkg logs for evidence; do not repair or reuse them in place.

Export command text, timestamps/exits, admission and generated hashes, original source comparisons, full before/after package state, dpkg audit/holds, chrony configurations/status, service lists, ACL/namei/UID/group evidence, mounts, unit properties/cgroups/namespaces, signature fingerprints and signed-index chain, APT debug/update/simulation logs, cache-closure map and free bytes. On failure, collect these through a separate authorized session even if the probe aborted before post-state capture. Exclude credentials, private keys and protected records. Archive only the named evidence/control paths, calculate SHA-256, transfer to a separately admitted private off-VM destination and verify the received hash before normal deletion. Evidence failure never extends the cloud deadline: preserve what is available, record loss, then clean up.

The external ledger must contain project, zone, exact VM/disk/firewall names, numeric IDs, self-links, creation timestamps, unique target tags, autoDelete flag, immutable image and fixed DELETE timestamp. No cleanup may rely on names alone. Before every deletion re-describe and compare all ledger identity fields; on mismatch stop deletion of that resource and escalate to the named owner before the cutoff. Never reuse names or create replacements during cleanup. Deletion is separately authorized only for these four recorded resources. Future operator command forms (not executed here):

```bash
gcloud compute instances describe struvocivil-b2i-20261029-04b --project=struvocivil-918c9 --zone=asia-south1-a --format=json
gcloud compute disks describe struvocivil-b2i-20261029-04b-boot --project=struvocivil-918c9 --zone=asia-south1-a --format=json
gcloud compute firewall-rules describe struvocivil-b2i-20261029-04b-iap22 --project=struvocivil-918c9 --format=json
gcloud compute firewall-rules describe struvocivil-b2i-20261029-04b-deny-in --project=struvocivil-918c9 --format=json
# Only after exact ledger comparisons and separate resource-deletion authorization:
gcloud compute instances delete struvocivil-b2i-20261029-04b --project=struvocivil-918c9 --zone=asia-south1-a --quiet
gcloud compute firewall-rules delete struvocivil-b2i-20261029-04b-iap22 struvocivil-b2i-20261029-04b-deny-in --project=struvocivil-918c9 --quiet
# Boot disk: verify explicit NOT_FOUND after auto-delete; if still present,
# recheck exact numeric ID/self-link/creation time, then and only then:
gcloud compute disks delete struvocivil-b2i-20261029-04b-boot --project=struvocivil-918c9 --zone=asia-south1-a --quiet
```

Repeat all four exact describe queries and retain explicit NOT_FOUND responses; permission, transport or authentication errors are not proof of absence. Also inspect attachments listed in the VM ledger and verify no additional trial-owned resource was created. No wildcard/project-wide deletion, snapshot creation, or unrelated firewall modification. Verify boot auto-delete and fixed instance termination action DELETE at creation; the 06:25 backstop is not proof of firewall or disk cleanup. Complete manual deletion by 06:15 and independent absence checks by 06:30 UTC. Trial 03 evidence and authenticated package archives remain untouched.

## Local validation and remaining admission gates

`local-tests.json` retains exact interpreter, commands, stdout/stderr and exits. Existing repair tests: 15 normal + 15 optimized; existing rehearsal tests: 7 normal + 7 optimized = **44 PASS, zero skips**. Candidate tests: 9 normal + 9 optimized = **18 PASS**, covering package states, errors, dependencies, hash rejection, unrelated package changes, simulation rejection and exact relocation. They are Windows-safe synthetic/contract tests, not ACL/systemd/APT acceptance. `syntax-checks.json` records Python compilation and Git for Windows Bash syntax-only validation; no Linux command was executed.

Reference semantics checked against Ubuntu Noble's primary manuals: [dpkg-query status fields](https://manpages.ubuntu.com/manpages/noble/man1/dpkg-query.1.html), [systemd execution isolation](https://manpages.ubuntu.com/manpages/noble/man5/systemd.exec.5.html), and [APT archive authentication](https://manpages.ubuntu.com/manpages/noble/man8/apt-secure.8.html). Actual installed tools, filesystem ACL support, current signatures/expiry and base-image dependency closure must still pass natively.

Current remaining blockers after recovery: separately version and correct the clean-absence regression, chrony/functional-ACL enforcement and pre-bootstrap absolute-cutoff ordering; test and review those differences; independently admit the resulting candidate and package inputs; approve an immutable Ubuntu image and exact resource/transfer scope; establish current gross cost cap/tax treatment; obtain named primary/backup cleanup-operator acceptance and adopt or replace the proposed absolute window. Retrieval and comparison of original v2 and its package checksum manifest are complete. The 62 prior local passes do not resolve the new findings or authorize execution. **BLOCKED.**
