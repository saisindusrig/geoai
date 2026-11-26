# Batch 2 APT sandbox repair — 29 October 2026

**LOCAL REPAIR READY. TARGET VALIDATION PENDING. INSTALLATION NOT APPROVED. APPLICATION QUALIFICATION BLOCKED.** Security-remediation verification remains **blocked** until the original warning is absent during genuine Ubuntu APT execution. This is a locally tested candidate, not a claim that the native vulnerability is fixed.

## Evidence and root cause

The owner reports trial `b2i-20261029-01` verified 277 packages/five signed repositories, then correctly rejected an exit-zero APT update containing `Download is performed unsandboxed as root` and `_apt` EACCES. The stated root cause is root-owned 0700 ancestors preventing `_apt` traversal. Dependency installation did not start; seven suites remain pending; the owner reports cloud cleanup PASS.

The newer trial handover and raw sandbox-warning/cleanup evidence were **not found** in the reviewed project Batch 2 directories or the Downloads filenames matching handover/evidence/trial dates. These facts are owner-provided, not independently requalified here. No cloud inspection was performed. The available older `recovery-vm-evidence-20261029-IST.tar.gz` contains a distinct preparation subprocess cwd EACCES, not the newer root-fallback warning. Do not merge those diagnoses. Its missing unit properties still prevent independent attribution of that earlier failure.

Read the historical rehearsal RESULTS, INSTALL-DESIGN, manifest, patcher, builder and tests; application qualification report; cleanup watchdog; readiness review; approval report context; archived prepare_repository.py and target_preflight.py; and relevant archive configuration. Archived source hashes:

- prepare_repository.py: 4,665 bytes, `136b6ab7d715a0a961402b2c3886340e58db36bfc566e566b5adae40dbfc8570`.
- target_preflight.py: 2,685 bytes, `72ad474f5bd240a29de2b5b8fb1a9c013761a0c6b07b08bda5bec9e5256d6cb9`.

The builder creates repo DEBs as hardlinks to original package files. `simulate.py target` also creates cache hardlinks. Direct recursive chmod/ACL would affect shared inodes. The old builder requires key/repo paths within its native worktree; it cannot transparently serve an external dedicated layout.

## Chosen boundary

Option A (ACLs in the old worktree) could grant ancestor search, repo/key reads and partial-directory writes without public exposure. It complicates private-evidence ancestry and shared-inode permissions, and requires preserving a precise old ACL baseline.

Choose **Option B: a dedicated APT-only tree**, with named-user ACLs inside that tree. This combines separate data ownership with narrow `_apt` access. New fixed path: `/srv/struvocivil-apt-b2i-20261029-02`. No permission is changed on old private ancestors, package archives or application files. Root-owned files receive only named `_apt` read access; directories receive read/search; group and other entries are empty. Only list/cache `partial` directories are owned by `_apt`, mode0700. Root ownership prevents `_apt` changing repository/configuration permissions. No default ACLs or global changes are used.

`apt-inputs.json` identifies 471 exact archived inputs: 277 repo DEBs, 169 cached DEBs, signed indexes/metadata, three binary keyrings, sources and preferences. Unused ASCII key exports are excluded. Every input is size/hash checked before any destination creation. Fresh file copies have independent inodes; destination hardlinks, symlinks, special files, extra members, unexpected ownership/ACLs or differing bytes fail closed. Input records originate from the pinned archive, not downloaded or fabricated content. Current signatures/expiry still require target verification.

The new script emits its own closed configuration rather than accepting arbitrary APT configuration text. It preserves the exact five signed file repositories and six version pins, uses empty sourceparts/preferencesparts/config-parts/trustedparts, `/dev/null` main/global trust, `_apt` sandbox identity, and **real `/var/lib/dpkg/status`**. The historical `build_install_config.py` is reviewed and unchanged; do not feed the relocated tree to it or install using its old simulation config. The new script never executes APT, dpkg, package installation or service control.

`apply` requires Linux root, existing setfacl/getfacl, trusted root-owned non-group/world-writable source/ancestors, and an idle disposable host. Fresh source extraction must create root-owned0600 files and0700 directories rather than preserve archived0664 permissions. This happens only in a new working copy, never through broad chmod on existing trees. Setfacl/getfacl availability is **not verified** and the `acl` tools package is not assumed present just because `libacl1` was archived. Missing tools stop; no installation/download is authorized.

Idempotence means a second application **before APT starts** verifies the same complete tree without writes. Interrupted staging, mismatches, APT-created files or changed partial ownership are rejected rather than repaired in place. Reconstruct in a fresh disposable run after preserving evidence. The script must run under the exact preparation namespace; its real `_apt` child drops supplementary groups, reads all staged inputs, creates/fsyncs/removes files in both partial dirs, rejects config writes and rejects access to a separate synthetic root-private sentinel. This native probe has not run on Windows.

## Changes and local checks

Only this new repair directory was created. Historical evidence, production code, databases, website and the 26-file packet are unchanged. Files: `repair_layout.py`, `gate_update.py`, `test_repair_layout.py`, `apt-inputs.json`, `local-evidence.json`, `TARGET-PROCEDURE.md`, this report, `overlay-manifest.json`, and `SHA256SUMS`.

Exact local commands (from project root):

```powershell
python -B -m unittest discover -s docs/release-phase-c/batch-2-apt-security-repair -p 'test_*.py' -v
python -O -B -m unittest discover -s docs/release-phase-c/batch-2-apt-security-repair -p 'test_*.py' -v
python -B -m unittest discover -s docs/release-phase-c/batch-2-installation-rehearsal -p 'test_*.py' -v
python -O -B -m unittest discover -s docs/release-phase-c/batch-2-installation-rehearsal -p 'test_*.py' -v
```

**15/15 new tests in each mode; 7/7 historical tests in each mode; 44 executions PASS, zero skips.** Actual commands, interpreter, stdout/stderr and return codes are in local-evidence.json. Tests cover source allowlist/hash rejection, legitimate archived sources, explicit real status, pins, no external/insecure source, ACL policy, mocked metadata/link/ownership rejection, subprocess failure, Windows apply refusal, optimized validation, and real synthetic staging bytes with mocked POSIX ACL/ownership for create/repeat/tamper/interruption. The reproduced exit-zero root-fallback log is rejected; a clean synthetic log is accepted. Earlier development runs had a Windows path-format assertion and two unused ASCII-key inventory entries rejected; corrected before these final results.

The read-only security review found no concrete bypass under the idle disposable-root model, but identified missing idempotence coverage. The new staging fixture addresses that local coverage gap. It does not prove native ACLs. No application/backend/frontend code changed; no application suites were run.

Rehashed five historical overlay members: all match. Historical SHA256SUMS remains `f46ec63e45a974c04a97c82317ef0b89d3bb556165ebefaef1c4260b5530173f`. Historical outer TAR remains 743,219,200 bytes / `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c`. Older evidence archive remains 14,929 bytes / `1d40df8fadccb3a3d75d83ebc8bed74e491068792c9da3c5542b0a03001a6bd2`. See local-evidence.json for exact paths/sizes/hashes. Original patched-verifier expected hash remains `363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6`.

## Admission and remaining gates

TARGET-PROCEDURE.md gives the separately approvable sequence and commands. The fresh repair overlay has its own manifest, absolute source paths, destination-relative names, sizes and SHA256 values. It is **not** part of the historical26-file transfer. SHA256SUMS covers all other files, including the overlay manifest; transmit its digest through the independently trusted owner channel. No transfer happened.

Mandatory remaining prerequisites: newer trial raw evidence/cleanup receipt; ACL tools and filesystem ACL support; exact unit/mount/UID probe; current signed-metadata freshness; real `_apt` effective access and denial; sandboxed warning-free APT update; reviewed real-status simulation and cached archive closure; unchanged chrony; service-start suppression and independent watchdog; installation authorization; measured post-install scratch; native dependency verification; seven genuine Linux suites and failure cleanup. Candidate environment manifest stays PENDING_NATIVE_VALIDATION.

Native risks include ACL support, systemd namespace restrictions, APT changing directory ownership, future metadata expiry, base-image dependency changes, cache gaps (169 cache entries are not proof every target selection is covered), maintainer-script service starts, interrupted dpkg and uninterruptible I/O. Existing archived prepare/preflight/simulate scripts still contain asserts: run them without `-O`, `PYTHONOPTIMIZE` or inherited environment overrides, and independently review their exit/evidence. This task did not silently broaden into rewriting those historical scripts.

No fresh spending cap, current cloud price or named cleanup-operator acceptance is established by this local task. A future trial remains blocked for execution until explicit resource, cost, transfer and bounded runtime approval; package installation requires its own approval after target gates. Public launch and engineering certification remain blocked.

## Recovery

On failure, stop only the recorded run cgroup, confirm no owned descendants, preserve logs/ACL listings/file hashes and status, and export/hash evidence. Do not loosen permissions, disable checks, resume partial installation automatically or delete unrelated paths. Do not reuse a partial destination: review its fixed path, owner, mount and run identity, then reconstruct only on an approved fresh disposable environment. Native evidence must show actual owned-resource deletion; stopping a VM is insufficient. Keep original archives and all previous evidence.
