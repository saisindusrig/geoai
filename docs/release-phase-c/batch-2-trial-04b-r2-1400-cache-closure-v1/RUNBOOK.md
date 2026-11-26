# Trial 04B r2 MANUAL-ONLY 14:00–16:00 proposal — NOT approved for execution

Manual-only plan has NO cloud-level automatic VM termination. The independent owner must accept the heightened unattended-charge risk. Use only after explicit owner admission and separate infrastructure/native-operation approval. Never invoke these commands during local preparation. The launcher and bootstrap intentionally fail on non-Linux, unavailable tool/property, mismatched hash or stale budget. Do not weaken a check during execution.

## Names, artifacts and bounds

Run/VM/tag: `struvocivil-b2i-20261030-04b-r2-1400`; project `struvocivil-918c9`; zone `asia-south1-a`. Proposed boot disk adds `-boot`; unique firewall rules add `-iap22` and `-deny-in`. These are proposed names, not existing resources. Cleanup ledger must bind numeric IDs, creation times and self-links as well as names.

Proposed resources remain one e2-standard-8 (8 vCPU/32 GiB), one auto-delete 100 GiB pd-balanced disk, immutable Ubuntu24.04 amd64 image awaiting owner selection; no external IP, service account/scopes, IPv6 or application ingress. Review effective tag-scoped IAP-only SSH rules separately. No new cloud action or spending is authorized. Budget up to two hours at fresh owner-approved VM/disk/ancillary/tax rates; credits are not a cap. Require >=8,589,934,592 free bytes plus growth reserve; the independent APT copies consume 459,570,649 bytes in addition to immutable archives/working copies/evidence.

| Role | Path/unit |
|---|---|
| Overlay | `/srv/struvocivil-approved-04b-r2-1400` |
| Pinned ACL/libacl1 DEBs | `/srv/struvocivil-acl-offline-verified-r2-1400` |
| Immutable source | `/srv/struvocivil-qualification-r2-1400/native-input/struvocivil-apt-fix-20261028` |
| Separate verifier working copy | `/srv/struvocivil-qualification-r2-1400/native-verify/struvocivil-apt-fix-20261028` |
| New APT tree | `/srv/struvocivil-apt-b2i-20261030-04b-r2-1400` |
| Bootstrap evidence | `/srv/struvocivil-evidence-b2i-20261030-04b-r2-1400-bootstrap` |
| APT evidence | `/srv/struvocivil-evidence-b2i-20261030-04b-r2-1400-apt` |
| Controller evidence | `/srv/struvocivil-control-b2i-20261030-04b-r2-1400` |
| ACL unit | `struvocivil-b2i-20261030-04b-r2-1400-acl.service` |
| Preparation unit | `struvocivil-b2i-20261030-04b-r2-1400-prep.service` |
| External-to-trial-cgroups timer/action | `struvocivil-b2i-20261030-04b-r2-1400-cutoff.timer` / `.service` |

All newly created directories/units must be absent before first use. Do not overwrite/retry a partial run. Overlay/source/package directories are root-private; admit exact regular files and hashes before generating any runtime file. The source comparator's archived `/home/geoaiplan/...20261028` text is intentional and unchanged.

## Fixed schedule and independent cleanup

**Manual-only override:** The retained schedule JSON key `vm_delete` is a **manual operator deadline**, NOT a cloud termination setting. Do NOT set `--termination-time` or `--instance-termination-action=DELETE`. The in-VM work-stop systemd timer remains mandatory and does not delete the VM. No technical cap enforces the ₹500 proposed gross ceiling; an operator disconnection may leave ongoing charges. If no second independently authorized cleanup operator is available, record that explicit single-operator exposure before any VM creation. The boot disk should still have `autoDelete=true` WHEN the VM is manually deleted; this is distinct from automatic VM termination. Do not use this revision as evidence of the original auto-DELETE qualification.


`schedule.json` proposes **30 October 2026 14:00–16:00 IST**, SHA-256 `5b84e29723b47d7bb6f8540bf0decc83c3d337d2a287ff95bed5a07b33ca139f`. Its UTC fields are fixed: start 08:30Z, work stop 09:45Z, evidence export 10:00Z, cleanup 10:15Z, manual VM deletion 10:25Z, absence verification 10:30Z, all on 30 October UTC. The proposed 14:00 schedule, paid resources, conditional ACL installation and native APT simulation require fresh explicit owner approval. No actual cloud execution has been admitted. The sole operator's personal cleanup commitment is recorded; there is no backup operator or cloud-level VM delete. If prerequisites remain open at 14:00 IST, this window expires; generate a separately hashed future proposal. Do not extend or reset these deadlines. The old 00:30–02:30 IST window is historical only. Review-only cloud creation, evidence export and manual cleanup commands are in `CLOUD-COMMANDS-REVIEW.md`.

Bootstrap requires >=360 seconds remaining before work stop; its unit runtime is 300 seconds plus 30 stop grace. APT entry requires >=1860 seconds remaining for 1800 runtime plus stop/headroom. Schedule loading requires at least 900 seconds for export, another 900 for cleanup, 600 before the manual VM deletion deadline and 300 for absence verification, all within 7200 seconds. Delays shorten work; no automatic rescheduling or extension. Native property verification must show the exact UTC next firing, active/waiting timer, expected trigger, one-second accuracy, zero randomized delay and exact stop action for only the two recorded units.

The PID1 timer is outside the ACL/preparation cgroups but inside the VM. It is NOT a cloud-level VM deletion mechanism. This manual-only variation deliberately omits --termination-time and --instance-termination-action=DELETE; there is NO independent VM-termination backstop. Keep the ledger, clock/schedule, evidence destination and operator acceptance outside the VM/session before creation. No VM reboot/restart or timer rearming is permitted to extend the run.

## Admission and preparation

1. **Before paid VM creation**, verify the delivery ZIP and its `SHA256SUMS`, `candidate-manifest-r2.json`, the historical 11:00 baseline ZIP, outer transfer payload SHA-256 `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c`, both exact ACL DEBs and the historical verifier patcher. Use `extract_native_copies.py` to create two fresh private, independent operator-side copies, checking 1,221 members, 461 contained hardlinks and all 881 original `SHA256SUMS.final` entries. Run `stage_verifier.py` only on the separate verification copy and require output SHA-256 `363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6`; preserve the original verifier and all other members. Run `offline_preflight.py` with the schedule and durable stage receipt. Its `GO_CANDIDATE` is a static result only. Recovery hashes do not replace native signed Ubuntu metadata verification.
2. Obtain fresh owner admission, current cost quote, image/network/IAP/firewall/quota checks and an external ledger before any resource creation. The earliest create is 14:00 IST and the latest new create is 14:15 IST. After separately approved creation, recheck transfer hashes at the VM and stage the same independent source/verification bytes at the exact private `/srv` paths above. The native probe re-verifies the original 881-entry manifest and every unchanged member of the patched verification copy before signed repository work. Never regenerate native-input sources/preferences or run its old solver/status config.
3. Before any ACL work, record initial services/chrony and verify package staging, binaries, space and approved immutable image. If future installation policy requires policy-rc.d, its separate approval and exclusive inode/hash-tracked creation precede launch. Preserve any existing policy and stop for review; never overwrite it. Historical exact policy bytes/hash and ownership controls remain unchanged. No policy is created by this packet.

## Cutoff FIRST, then bootstrap

The following launcher is for a future separately authorized Ubuntu execution only. The fixed schedule hash is pinned in this command, `launch_bootstrap_v2.py` and both APT probe checks. A different digest fails before launch. Owner admission, cloud gates and native action approval are pending:

```bash
sudo /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C TMPDIR=/tmp \
 /usr/bin/python3 -I -B /srv/struvocivil-approved-04b-r2-1400/launch_bootstrap_v2.py \
 --schedule-sha256 5b84e29723b47d7bb6f8540bf0decc83c3d337d2a287ff95bed5a07b33ca139f \
 --launch-approved
```

Only if the owner separately approves installation of the exact ACL/libacl1 DEB scope, append `--install-approved`. That flag cannot authorize itself. If ACL is missing and libacl1 is already installed at the exact pinned version, only ACL is installed. If both are cleanly absent, only the two independently hash-pinned DEBs are passed to `dpkg --install`; an unexpected dependency or partial state fails, with no upgrade or retry. Without approval, missing ACL yields `INSTALL_APPROVAL_REQUIRED_NOT_READY`; already-installed ACL still requires chrony and native functional checks. Do not use the old direct v1 bootstrap command.

The launcher creates the absolute OnCalendar timer before starting the ACL unit. It inspects the real timer/action/deadline and persists the proof BEFORE launch; creation, verification, evidence write or budget failure means no bootstrap start. The admitted `bootstrap_command` in launch_bootstrap_v2.py is the exact command source: root, PrivateNetwork/PrivateTmp/ProtectHome, NoNewPrivileges, control-group kill, SIGKILL escalation, 300-second runtime and 30-second stop grace, sanitized environment, exact script/package/schedule/evidence paths. Its filesystem permits dpkg writes only on the approved disposable VM; unlike preparation, it cannot use ProtectSystem=strict. The bootstrap checks its own PID/cgroup and observed properties, private loopback namespace, live cutoff and remaining budget before work, immediately before install and before readiness.

Chrony must be fully installed, active/running and unchanged in package version/status, PID/unit properties, conffiles (including outside /etc/chrony), all /etc/chrony file hashes and unit fragment across install or no-op and functional probe. Changed, missing, linked or unexpected obsolete configuration fails conservatively. The native ACL probe records its owned synthetic path first, installs/verifies exact named `_apt` ACLs, then actually traverses/reads under `_apt` with zero supplementary groups and must be denied file writes/directory creation. No package-only success can issue the functional receipt. Preserve all failure evidence/probe paths; do not remove them to rerun.

## APT preparation only after functional bootstrap acceptance

Require `bootstrap-ready.json` with status `BOOTSTRAP_NATIVE_FUNCTIONAL_READY` and the correct schedule/boot/package-state binding. Preserve host namespace evidence as a new runtime file after overlay admission:

```bash
sudo sh -c 'set -C; umask 077; readlink /proc/self/ns/net > /srv/struvocivil-approved-04b-r2-1400/host-netns'
sudo systemd-run --unit=struvocivil-b2i-20261030-04b-r2-1400-prep --service-type=exec --wait \
 --property=User=root --property=Group=root --property=UMask=0077 \
 --property=PrivateNetwork=yes --property=PrivateTmp=yes --property=ProtectHome=yes \
 --property=ProtectSystem=strict --property=ReadWritePaths=/srv \
 --property=NoNewPrivileges=yes --property=Delegate=no \
 --property=KillMode=control-group --property=SendSIGKILL=yes \
 --property=RuntimeMaxSec=1800 --property=TimeoutStopSec=30 \
 --working-directory=/srv/struvocivil-qualification-r2-1400/native-input/struvocivil-apt-fix-20261028 \
 /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C TMPDIR=/tmp \
 /bin/bash /srv/struvocivil-approved-04b-r2-1400/native_probe_v04b.sh
```

Capture launcher stdout/stderr/exit externally even if startup fails before local evidence creation. Never pipe away an exit code. The script first executes prep_unit_gate_v3.py and preserves raw unit/interface diagnostics. A pass requires actual MainPID/cgroup, strict filesystem and private namespace properties before any repository or APT command. It then checks the live cutoff, functional receipt, boot and unchanged packages; it cannot recreate/rearm the cutoff. It performs the original cwd/temp/dpkg-deb probe, patched signed-chain verification, repeated pre-APT staging, actual `_apt` ACL tests and five InRelease fingerprint checks. Inspect effective config, namespace/mount/unit evidence and current signed metadata identity/freshness; no insecure/freshness override is allowed.

The exact update and simulation commands remain in native_probe_v04b.sh: update uses `--error-on=any` plus acquisition/gpgv debug evidence; its gate rejects all warnings, root fallback and nonzero/incomplete results. Simulation retains the six exact Redis/PG/PostGIS pins and `--simulate --no-download --no-remove --no-install-recommends`, real /var/lib/dpkg/status and five signed file repositories. Cache closure requires a hash/size/identity-matching cached DEB for every selected version and rejects existing-package operations/removals/chrony/timesyncd changes. Review every operation/origin against authenticated indexes. Never drop --simulate; service installation and application suites are outside Trial 04B.

## Failure, evidence export and exact-resource cleanup

Any failed check, unavailable/malformed evidence, unsupported property, EACCES, bad signature/expiry, cache gap, partial package state, hash difference, chrony/service change, insufficient space or expired budget is STOP/FAIL. No policy relaxation, package repair, dependency upgrade, retry over failed paths or automatic resumption. The timer remains armed if launcher/bootstrap fails. On interruption, use the independent operator/session immediately, preserve the fixed schedule and stop only the named trial cgroups. Record MainPID/ControlGroup/boot ID/Result/ExecMainStatus/journals; require recorded cgroup.events populated=0 and no owned descendants. If they cannot stop, preserve available evidence and manually delete only the authorized disposable VM by the fixed deadline.

Capture all per-command JSON/stdout/stderr/exit/timeout records, package/chrony before/after/failure state, owned ACL probe paths/inodes, functional receipt, cutoff creation/verification, unit/namespace/ACL evidence, signed-index chain/fingerprints, update/simulation/cache closure, generated hashes, free bytes and service observations. On SIGKILL or abrupt interruption, an outside session collects missing post-state; absence of evidence is not PASS. Retain private evidence, exclude credentials, export only exact owned evidence/control paths, hash the archive and verify received SHA-256 off-VM before normal deletion. Evidence loss cannot extend cloud deadlines. Remove a separately created policy-rc.d only after descendants stop and inode/owner/hash still match.

The named external operator must re-describe VM, boot disk and the two exact firewall rules immediately before deletion; compare numeric IDs/self-links/creation times/project/zone/tags against the external ledger. Never delete solely by name or wildcard. Delete only that authorized VM and exact rules; verify boot disk autoDelete attachment cleanup/absence or, if still present, recheck its exact identity before separate disk deletion. At the absolute absence deadline require explicit NOT_FOUND for all four resources; permission/network errors are not absence. Manual deletion does not prove firewall/disk cleanup. There is no fixed cloud VM DELETE in this manual-only plan. Record all cleanup receipts outside the VM; preserve every historical archive and candidate packet.

Relevant Ubuntu Noble semantics: [systemd timer scheduling](https://manpages.ubuntu.com/manpages/noble/man5/systemd.timer.5.html) and [transient systemd-run units](https://manpages.ubuntu.com/manpages/noble/man1/systemd-run.1.html). The external timer and bounded cgroup controls are complementary; their actual native operation must be observed in the future approved trial.

## External operator ledger (new guard)

Before creating any resource, run `operator_ledger.py init` on Cloud Shell per `START-HERE.md`. After EACH successful rule or VM creation, run `operator_ledger.py record`. The `guard-delete` command must PASS for the exact resource immediately before any deletion; a failure requires STOP, never delete on name alone. The `absence` command requires four explicit resource 404 responses. The ledger is outside the VM and contains immutable creation identities and append-only audit events as an ordinary file (it is not cryptographically write-once storage). Never rewrite a captured resource identity or replace a partial ledger.

The safe extraction and native source-verifier preparation process from earlier trials must be separately audited; no assumption that a 709MB tar is automatically safe to unpack. Do not launch runtime scripts until their exact destination paths, input hash chains and service-cutoff staging have been verified on the disposable VM.
